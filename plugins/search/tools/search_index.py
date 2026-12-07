"""SQLite storage, configuration and read-only query API for local search."""

from __future__ import annotations

import fcntl
import hashlib
import html
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

from search_records import IncompleteRecord, canon_links, canon_record, canon_status, link_keys, live_lines, rp_record
from okf_io import CONFIG_FILE, IGNORE_FILE, config_link_grammar, is_excluded, parse_config, parse_ignore


SCHEMA_VERSION = 3
APPLICATION_ID = 0x41534853  # ASHS
SCHEMA = """
DROP TABLE IF EXISTS beat_terms;
DROP TABLE IF EXISTS beats;
DROP TABLE IF EXISTS link_dependencies;
DROP TABLE IF EXISTS terms;
DROP TABLE IF EXISTS records;
DROP TABLE IF EXISTS roots;
DROP TABLE IF EXISTS settings;
CREATE TABLE roots (
    name TEXT PRIMARY KEY, kind TEXT NOT NULL, path TEXT NOT NULL, rules TEXT NOT NULL
);
CREATE TABLE records (
    id INTEGER PRIMARY KEY, root TEXT NOT NULL, path TEXT NOT NULL, campaign TEXT,
    mtime INTEGER NOT NULL, size INTEGER NOT NULL, digest TEXT NOT NULL, metadata TEXT NOT NULL,
    stale INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL,
    UNIQUE(root, path)
);
CREATE INDEX records_campaign ON records(campaign);
CREATE TABLE settings (last_write TEXT NOT NULL, skip_reasons TEXT NOT NULL, out_of_scope INTEGER NOT NULL);
CREATE VIRTUAL TABLE terms USING fts5(names, description, body, header, tokenize='unicode61');
CREATE TABLE beats (
    id INTEGER PRIMARY KEY, record INTEGER NOT NULL, number INTEGER NOT NULL, text TEXT NOT NULL
);
CREATE INDEX beats_record ON beats(record, number);
CREATE VIRTUAL TABLE beat_terms USING fts5(body, tokenize='unicode61');
CREATE TABLE link_dependencies (
    record INTEGER NOT NULL, key TEXT NOT NULL, PRIMARY KEY(record, key)
);
CREATE INDEX link_dependencies_key ON link_dependencies(key, record);
"""


class SearchIndexError(ValueError):
    """A search index or its writer is unavailable."""


@dataclass(frozen=True)
class Root:
    name: str
    kind: str
    path: Path
    exclude: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()

    def rules(self, previous=None, report_skip=None):
        if self.kind == "rp":
            return Rules(self, self.exclude, "")

        def load(name, parser):
            path = self.path / name
            try:
                observed = path.lstat()
            except FileNotFoundError:
                return parser("")
            return parser(read_stable(path, observed).decode("utf-8"))

        try:
            ignored = load(IGNORE_FILE, parse_ignore)
        except (OSError, UnicodeError, IncompleteRecord) as exc:
            if report_skip is None:
                raise
            report_skip(self.path / IGNORE_FILE, exc)
            return Rules(self, self.exclude, "standard", blocked=True)
        try:
            grammar = load(CONFIG_FILE, lambda text: config_link_grammar(parse_config(text)))
        except (OSError, ValueError) as exc:
            if report_skip is None:
                raise
            report_skip(self.path / CONFIG_FILE, exc)
            grammar = previous.grammar if previous else "standard"
        return Rules(self, tuple(dict.fromkeys((*ignored, *self.exclude))), grammar)


@dataclass(frozen=True)
class Rules:
    root: Root
    excludes: tuple[str, ...]
    grammar: str
    blocked: bool = False

    def excludes_path(self, path):
        rel = path.relative_to(self.root.path)
        return (self.blocked or any(not visible_directory(part) for part in rel.parts)
                or is_excluded(rel.as_posix(), self.excludes))

    def signature(self):
        return json.dumps([self.excludes, self.grammar, self.root.pending, self.blocked])


def default_index():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "asha/search/index.sqlite3"


def visible_directory(name):
    return not name.startswith(".") and name != "node_modules"


def default_config():
    return Path(os.environ.get("ASHA_HOME") or Path.home() / ".asha") / "search.json"


def load_roots(config, *, allow_empty=False):
    data = json.loads(Path(config).expanduser().read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("roots"), list) or (not allow_empty and not data["roots"]):
        raise ValueError("search config requires a nonempty roots list")
    roots = {}
    for entry in data["roots"]:
        if not isinstance(entry, dict) or set(entry) - {"name", "kind", "path", "exclude", "pending"}:
            raise ValueError("each root needs name, kind, path and optional exclude and pending lists")
        name, kind, path = (entry.get(key) for key in ("name", "kind", "path"))
        if not isinstance(name, str) or not name.strip() or name in roots:
            raise ValueError("root names must be nonempty and unique")
        if kind not in ("rp", "canon") or not isinstance(path, str) or not path:
            raise ValueError(f"root {name}: expected kind rp or canon and an absolute path")
        location = Path(path).expanduser()
        if not location.is_absolute():
            raise ValueError(f"root {name}: use an absolute or home-relative path")
        patterns = []
        for key in ("exclude", "pending"):
            value = entry.get(key, [])
            if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
                raise ValueError(f"root {name}: {key} must be a list of root-relative patterns")
            patterns.append(tuple(value))
        if kind == "rp" and patterns[1]:
            raise ValueError(f"root {name}: pending applies to canon only")
        roots[name] = Root(name, kind, location.resolve(), *patterns)
    return list(roots.values())


def index_path(path=None):
    index = Path(path or default_index()).expanduser().resolve()
    if "Memory" in index.parts:
        raise SearchIndexError("place the search index outside Memory")
    if path is None and any((parent / marker).exists() for parent in index.parents for marker in (".git", ".jj")):
        raise SearchIndexError("place the default search index outside repositories")
    return index


def lock_path(index):
    return index.with_name(index.name + ".lock")


def writer_running(index):
    try:
        handle = lock_path(index).open("rb")
    except FileNotFoundError:
        return False
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def pragma(db, name):
    return db.execute(f"PRAGMA {name}").fetchone()[0]


@contextmanager
def open_writer(index, roots):
    index = index_path(index)
    if any(index.is_relative_to(root.path) for root in roots):
        raise SearchIndexError("place the search index outside every indexed root")
    index.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with os.fdopen(os.open(lock_path(index), os.O_CREAT | os.O_RDWR, 0o600), "rb+") as lock:
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SearchIndexError("search daemon already running for this index") from exc
                time.sleep(min(0.05, remaining))
        try:
            os.close(os.open(index, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        with closing(sqlite3.connect(index)) as db:
            db.row_factory = sqlite3.Row
            owner = pragma(db, "application_id")
            if owner != APPLICATION_ID and (owner or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()):
                raise SearchIndexError("database is not an Asha search index")
            if pragma(db, "journal_mode = WAL") != "wal":
                raise SearchIndexError("search index requires SQLite WAL support")
            if owner != APPLICATION_ID or pragma(db, "user_version") != SCHEMA_VERSION:
                with db:
                    db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA
                                     + f"PRAGMA application_id = {APPLICATION_ID};\n"
                                     + f"PRAGMA user_version = {SCHEMA_VERSION};")
            yield db


@contextmanager
def open_reader(index, *, immutable=False):
    uri = index_path(index).as_uri() + "?mode=ro"
    if immutable:
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        yield db


def read_stable(path, observed):
    """Hash a regular file only after a stat change or a committed write event."""
    def signature(info):
        return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size

    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if os.readlink(f"/proc/self/fd/{fd}") != str(path):
            raise IncompleteRecord("opened path differs from the expected source")
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or signature(before) != signature(observed):
            raise IncompleteRecord("source changed before read")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read()
        after = os.fstat(fd)
    finally:
        os.close(fd)
    if signature(before) != signature(after) or signature(after) != signature(path.lstat()):
        raise IncompleteRecord("source changed during read")
    return raw


def remove_records(db, root, paths=None):
    if paths is None:
        ids = db.execute("SELECT id FROM records WHERE root = ?", (root,))
    else:
        ids = (row for path in paths for row in
               db.execute("SELECT id FROM records WHERE root = ? AND path = ?", (root, path)))
    rows = [(row[0],) for row in ids]
    db.executemany("DELETE FROM beat_terms WHERE rowid IN (SELECT id FROM beats WHERE record = ?)", rows)
    db.executemany("DELETE FROM beats WHERE record = ?", rows)
    db.executemany("DELETE FROM link_dependencies WHERE record = ?", rows)
    db.executemany("DELETE FROM terms WHERE rowid = ?", rows)
    db.executemany("DELETE FROM records WHERE id = ?", rows)
    return bool(rows)


def configure_root(db, rules):
    root = rules.root
    before = db.execute("SELECT kind, path, rules FROM roots WHERE name = ?", (root.name,)).fetchone()
    after = root.kind, str(root.path), rules.signature()
    if before and tuple(before) == after:
        return False
    if before and tuple(before)[:2] != after[:2]:
        remove_records(db, root.name)
    db.execute("INSERT OR REPLACE INTO roots VALUES (?, ?, ?, ?)", (root.name, *after))
    return True


def reject_record(db, root, path, *, discard):
    if discard:
        return remove_records(db, root, (path,))
    return bool(db.execute("UPDATE records SET stale = 1 WHERE root = ? AND path = ? AND stale = 0",
                           (root, path)).rowcount)


def update_record(db, rules, path, resolver, *, force_hash=False):
    root = rules.root
    relative = path.relative_to(root.path).as_posix()
    row = db.execute("SELECT id, mtime, size, digest, stale FROM records WHERE root = ? AND path = ?",
                     (root.name, relative)).fetchone()
    observed = path.lstat()
    if not stat.S_ISREG(observed.st_mode):
        raise IncompleteRecord("source is no longer a regular file")
    stamp = observed.st_mtime_ns, observed.st_size
    if row and (row["mtime"], row["size"]) == stamp and not row["stale"] and not force_hash:
        return False
    raw = read_stable(path, observed)
    digest = hashlib.sha256(raw).hexdigest()
    if row and row["digest"] == digest:
        if (row["mtime"], row["size"]) == stamp and not row["stale"]:
            return False
        db.execute("UPDATE records SET mtime = ?, size = ?, stale = 0 WHERE id = ?", (*stamp, row["id"]))
        return True
    try:
        text = raw.decode("utf-8-sig", errors="replace" if root.kind == "rp" else "strict")
        if "\0" in text:
            raise IncompleteRecord("NUL in Markdown")
        if root.kind == "rp":
            metadata, body, names, description, header, beats = rp_record(path, text)
            source = "\n".join(live_lines(text)) + "\n"
        else:
            metadata, body, names, description = canon_record(path, text, rules, resolver)
            header, beats, source = "", [], text
        # JSON frontmatter can express surrogate values that SQLite cannot bind as text.
        names.encode("utf-8")
        description.encode("utf-8")
        encoded = json.dumps(metadata)
    except IncompleteRecord:
        raise
    except Exception as exc:
        raise IncompleteRecord(f"parse:{type(exc).__name__}") from exc

    campaign = root.path.parent.name if root.kind == "rp" else None
    cursor = db.execute(
        """INSERT INTO records (root, path, campaign, mtime, size, digest, metadata, source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(root, path) DO UPDATE SET
               mtime = excluded.mtime, size = excluded.size, digest = excluded.digest, metadata = excluded.metadata,
               source = excluded.source, stale = 0
           RETURNING id""",
        (root.name, relative, campaign, *stamp, digest, encoded, source))
    record_id = cursor.fetchone()[0]
    cursor.close()
    db.execute("INSERT OR REPLACE INTO terms(rowid, names, description, body, header) VALUES (?, ?, ?, ?, ?)",
               (record_id, names, description, body, header))
    if root.kind == "rp":
        db.execute("DELETE FROM beat_terms WHERE rowid IN (SELECT id FROM beats WHERE record = ?)", (record_id,))
        db.execute("DELETE FROM beats WHERE record = ?", (record_id,))
        for number, beat_text in beats:
            row = db.execute("INSERT INTO beats(record, number, text) VALUES (?, ?, ?)",
                             (record_id, number, beat_text))
            db.execute("INSERT INTO beat_terms(rowid, body) VALUES (?, ?)", (row.lastrowid, beat_text))
    else:
        replace_dependencies(db, record_id, body, rules.grammar)
    return True


def replace_dependencies(db, record, body, grammar):
    keys = set(link_keys(body, grammar))
    db.execute("DELETE FROM link_dependencies WHERE record = ?", (record,))
    db.executemany("INSERT INTO link_dependencies VALUES (?, ?)", ((record, key) for key in keys))


def refresh_canon_links(db, rules, resolver, skips, *, keys=None, rebuild=False):
    """Refresh affected cached edges. A rule change can affect every edge."""
    root = rules.root
    select = "SELECT id, path, metadata, body FROM records JOIN terms ON terms.rowid = id WHERE root = ?"
    if keys is None:
        rows = db.execute(select, (root.name,))
    else:
        rows = db.execute(select + """ AND id IN (
            SELECT record FROM link_dependencies WHERE key IN (SELECT value FROM json_each(?))
        )""", (root.name, json.dumps(sorted(keys))))
    rows = rows.fetchall()
    changed = False
    for row in rows:
        path = root.path / row["path"]
        metadata = json.loads(row["metadata"])
        try:
            links = canon_links(root.path, resolver, path, row["body"])
            status = canon_status(path, root.path, root.pending)
            if keys is None:
                replace_dependencies(db, row["id"], row["body"], rules.grammar)
        except Exception as exc:
            skips.setdefault(path, f"parse:{type(exc).__name__}")
            rejected = reject_record(db, root.name, row["path"], discard=rebuild)
            changed = changed or rejected
            continue
        if links != metadata["links"] or status != metadata["status"]:
            metadata.update(links=links, status=status)
            db.execute("UPDATE records SET metadata = ? WHERE id = ?", (json.dumps(metadata), row["id"]))
            changed = True
    return changed


def last_write(db):
    row = db.execute("SELECT last_write FROM settings").fetchone()
    return row[0] if row else None


def skip_counts(db):
    row = db.execute("SELECT skip_reasons, out_of_scope FROM settings").fetchone()
    reasons = json.loads(row[0]) if row else {}
    failures = sum(reasons.values())
    excluded = row[1] if row else 0
    return {"skip_reasons": reasons, "failure_count": failures, "out_of_scope_count": excluded,
            "skipped_count": failures + excluded}


def stamp_write(db, reasons, excluded):
    db.execute("DELETE FROM settings")
    db.execute("INSERT INTO settings VALUES (?, ?, ?)",
               (datetime.now(timezone.utc).isoformat(), json.dumps(reasons), excluded))


def status(index=None):
    index = index_path(index)
    running = writer_running(index)
    result = {"roots": [], "record_counts": {"rp": 0, "canon": 0}, "last_write": None,
              "schema_version": None, "daemon_running": running, "skipped_count": 0,
              "failure_count": 0, "out_of_scope_count": 0, "skip_reasons": {}}
    if not index.exists():
        return result
    with open_reader(index) as db:
        db.execute("BEGIN")
        version = pragma(db, "user_version")
        owner = pragma(db, "application_id")
        if owner != APPLICATION_ID:
            if running and not owner:
                return result
            raise SearchIndexError("database is not an Asha search index")
        result["schema_version"] = version
        if version == SCHEMA_VERSION:
            result["last_write"] = last_write(db)
            result.update(skip_counts(db))
            for row in db.execute("""
                SELECT name, kind, roots.path, count(records.id) AS count
                FROM roots LEFT JOIN records ON records.root = roots.name
                GROUP BY name ORDER BY name
            """):
                result["roots"].append(dict(row))
                result["record_counts"][row["kind"]] += row["count"]
    return result


MAX_QUERY_TERMS = 32
MAX_QUERY_CHARS = 8192
MAX_TERM_CHARS = 256
QUERY_TERMS = re.compile(r'"([^"]+)"|([^"\s]+)')
SNIPPET_TOKENS = re.compile(r"\x01[^\x02]*\x02|[^\s\x01\x02]+")


def match_expression(text):
    """Treat a bounded number of literal words and quoted phrases as alternatives."""
    parts = {}
    for match in QUERY_TERMS.finditer(text[:MAX_QUERY_CHARS].replace("\0", " ")):
        part = match[1] or match[2]
        if len(part) <= MAX_TERM_CHARS and any(char.isalnum() for char in part):
            parts.setdefault(part.casefold(), part)
            if len(parts) == MAX_QUERY_TERMS:
                break
    return " OR ".join(f'"{part}"' for part in parts.values())


def name_priority(names, query):
    if not query:
        return 0
    names = names.casefold().split("\n")
    if query in names:
        return 2
    return int(any(f" {query} " in f" {name} " for name in names))


def snippet(highlighted, *, limit=700):
    """Choose a compact window rich in distinct matched terms."""
    tokens = list(SNIPPET_TOKENS.finditer(highlighted))
    marks = [(i, token.group()[1:-1].casefold()) for i, token in enumerate(tokens)
             if token.group().startswith("\x01")]
    start = 0
    if marks:
        counts = {}
        right = 0
        best = -1
        weight = 0
        for left, (position, term) in enumerate(marks):
            while right < len(marks) and marks[right][0] < position + 23:
                added = marks[right][1]
                if not counts.get(added):
                    weight += min(len(added), 18)
                counts[added] = counts.get(added, 0) + 1
                right += 1
            if weight > best:
                best = weight
                start = max(0, position - 8)
            counts[term] -= 1
            if not counts[term]:
                weight -= min(len(term), 18)
    result = ["…"] if start else []
    size = sum(len(piece) + 1 for piece in result)
    for token in tokens[start:start + 32]:
        raw = token.group()
        marked = raw.startswith("\x01")
        if marked:
            raw = raw[1:-1]
        value = html.escape(" ".join(raw.split()), quote=False)
        if marked:
            value = f"<mark>{value}</mark>"
        if size + len(value) + 3 > limit:
            if not result or (start and len(result) == 1):
                # Keep the highlight and any HTML entity intact when a single token is huge.
                cut = html.escape(raw[: max(1, (limit - 30) // 5)], quote=False)
                result.append(f"<mark>{cut}</mark>" if marked else cut)
            result.append("…")
            break
        result.append(value)
        size += len(value) + 1
    else:
        if start + 32 < len(tokens):
            result.append("…")
    return " ".join(result)


def query_rows(db, text, *, root=None, kind=None, campaign=None, limit=10, fragments=False, allowed_roots=None):
    """Rank matches in an existing snapshot using the production FTS query."""
    expression = match_expression(text)
    if not expression or not limit:
        return []
    name = " ".join(text[:MAX_QUERY_CHARS].strip().strip('"').split())
    if len(name) <= MAX_TERM_CHARS and name.lower().endswith(".md") and '"' not in name and "\0" not in name:
        name = name[:-3]
        if any(char.isalnum() for char in name):
            expression += f' OR "{name}"'
    db.create_function("name_priority", 2, name_priority, deterministic=True)
    where = ["terms MATCH ?"]
    params = [name.casefold(), expression]
    if allowed_roots is not None:
        where.extend(("records.root IN (SELECT value FROM json_each(?))",
                      "path_allowed(records.root, records.path)"))
        params.append(json.dumps(allowed_roots))
    for column, value in (("records.root", root), ("roots.kind", kind), ("records.campaign", campaign)):
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)
    ranks = f"""
        SELECT records.id, roots.kind, records.root, records.path, records.campaign, records.metadata, records.stale, records.mtime, records.size,
               CASE WHEN roots.kind = 'canon' THEN name_priority(terms.names, ?) ELSE 0 END AS named,
               bm25(terms, 30.0, 3.0, 1.0, 1.0) AS score
        FROM terms JOIN records ON records.id = terms.rowid JOIN roots ON roots.name = records.root
        WHERE {" AND ".join(where)}
        ORDER BY named DESC, score, records.root, records.path LIMIT ?
    """
    if not fragments:
        return db.execute(ranks, (*params, limit)).fetchall()
    # FTS5's snippet() window scorer is expensive with hundreds of distinct
    # terms. Use its tokenizer's highlights only on rows that made the limit.
    return db.execute(f"""
        WITH ranked AS MATERIALIZED ({ranks})
        SELECT ranked.kind, ranked.root, ranked.path, ranked.campaign, ranked.metadata, ranked.score, ranked.stale, ranked.mtime, ranked.size,
               highlight(terms, 3, char(1), char(2)) AS marked_header,
               highlight(terms, 2, char(1), char(2)) AS marked_body,
               highlight(terms, 1, char(1), char(2)) AS marked_description,
               highlight(terms, 0, char(1), char(2)) AS marked_names
        FROM terms JOIN ranked ON ranked.id = terms.rowid WHERE terms MATCH ?
        ORDER BY ranked.named DESC, ranked.score, ranked.root, ranked.path
    """, (*params, limit, expression)).fetchall()


def row_snippet(hit):
    excerpts = [hit.pop(f"marked_{part}") for part in ("body", "header", "names", "description")]
    return snippet(next((value for value in excerpts if "\x01" in value), excerpts[0]))


def search(text, *, index=None, root=None, kind=None, campaign=None, limit=10):
    """Return JSON-ready hits and the last publication time from one WAL snapshot."""
    if type(limit) is not int or not 0 <= limit <= 2**63 - 1:
        raise ValueError("limit must be a nonnegative SQLite integer")
    if kind not in (None, "rp", "canon"):
        raise ValueError("kind must be rp or canon")
    index = index_path(index)
    if not index.exists():
        raise SearchIndexError("search index does not exist; start the search daemon or rebuild")
    running = writer_running(index)
    with open_reader(index) as db:
        db.execute("BEGIN")
        if pragma(db, "application_id") != APPLICATION_ID or pragma(db, "user_version") != SCHEMA_VERSION:
            raise SearchIndexError("search index schema mismatch; start the search daemon or rebuild")
        written = last_write(db)
        if written is None:
            raise SearchIndexError("search daemon has not finished its initial reconcile")
        hits = []
        for row in query_rows(db, text, root=root, kind=kind, campaign=campaign, limit=limit, fragments=True):
            hit = dict(row)
            del hit["mtime"], hit["size"]
            hit["snippet"] = row_snippet(hit)
            hit.update(json.loads(hit.pop("metadata")), last_write=written,
                       writer_running=running, stale=bool(hit["stale"]))
            if hit["campaign"] is None:
                del hit["campaign"]
            hits.append(hit)
        return {"last_write": written, "writer_running": running, "hits": hits,
                **skip_counts(db)}
