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
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

from search_records import IncompleteRecord, canon_links, canon_record, canon_status, rp_record
from okf_io import effective_excludes, is_excluded, link_grammar


SCHEMA_VERSION = 1
APPLICATION_ID = 0x41534853  # ASHS
IGNORED = {".git", ".jj", ".obsidian", ".trash", ".workspaces", "node_modules"}
SCHEMA = """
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
    UNIQUE(root, path)
);
CREATE TABLE settings (last_write TEXT NOT NULL);
CREATE VIRTUAL TABLE terms USING fts5(keywords, body, tokenize='unicode61');
"""


class IndexError(ValueError):
    """A search index or its writer is unavailable."""


@dataclass(frozen=True)
class Root:
    name: str
    kind: str
    path: Path
    exclude: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()

    def rules(self):
        if self.kind == "rp":
            return Rules(self, self.exclude, "")
        return Rules(self, tuple(effective_excludes(self.path, self.exclude)), link_grammar(self.path))


@dataclass(frozen=True)
class Rules:
    root: Root
    excludes: tuple[str, ...]
    grammar: str

    def excludes_path(self, path):
        rel = path.relative_to(self.root.path)
        return bool(IGNORED.intersection(rel.parts)) or is_excluded(rel.as_posix(), self.excludes)

    def signature(self):
        return json.dumps([self.excludes, self.grammar, self.root.pending])


def default_index():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "asha/search/index.sqlite3"


def default_config():
    return Path(os.environ.get("ASHA_HOME") or Path.home() / ".asha") / "search.json"


def load_roots(config):
    data = json.loads(Path(config).expanduser().read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("roots"), list) or not data["roots"]:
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
        raise IndexError("place the search index outside Memory")
    if path is None and any((parent / marker).exists() for parent in index.parents for marker in (".git", ".jj")):
        raise IndexError("place the default search index outside repositories")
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
        raise IndexError("place the search index outside every indexed root")
    index.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with os.fdopen(os.open(lock_path(index), os.O_CREAT | os.O_RDWR, 0o600), "rb+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IndexError("search daemon already running for this index") from exc
        try:
            os.close(os.open(index, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        with closing(sqlite3.connect(index)) as db:
            db.row_factory = sqlite3.Row
            owner = pragma(db, "application_id")
            if owner != APPLICATION_ID and (owner or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()):
                raise IndexError("database is not an Asha search index")
            if pragma(db, "journal_mode = WAL") != "wal":
                raise IndexError("search index requires SQLite WAL support")
            if owner != APPLICATION_ID or pragma(db, "user_version") != SCHEMA_VERSION:
                with db:
                    db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA
                                     + f"PRAGMA application_id = {APPLICATION_ID};\n"
                                     + f"PRAGMA user_version = {SCHEMA_VERSION};")
            yield db


@contextmanager
def open_reader(index):
    uri = index_path(index).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        yield db


def read_stable(path, observed):
    """Hash a regular file only after a stat change or a committed write event."""
    def signature(info):
        return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size

    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or signature(before) != signature(observed):
            raise IncompleteRecord("source changed before read")
        raw = stream.read()
        after = os.fstat(stream.fileno())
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


def update_record(db, rules, path, resolver, *, force_hash=False):
    root = rules.root
    relative = path.relative_to(root.path).as_posix()
    row = db.execute("SELECT id, mtime, size, digest FROM records WHERE root = ? AND path = ?",
                     (root.name, relative)).fetchone()
    try:
        observed = path.lstat()
        if not stat.S_ISREG(observed.st_mode):
            return False
        stamp = observed.st_mtime_ns, observed.st_size
        if row and tuple(row)[1:3] == stamp and not force_hash:
            return False
        raw = read_stable(path, observed)
        digest = hashlib.sha256(raw).hexdigest()
        if row and row["digest"] == digest:
            if tuple(row)[1:3] == stamp:
                return False
            db.execute("UPDATE records SET mtime = ?, size = ? WHERE id = ?", (*stamp, row["id"]))
            return True
        text = raw.decode("utf-8-sig")
        if "\0" in text:
            raise IncompleteRecord("NUL in Markdown")
        if root.kind == "rp":
            metadata, body, keywords = rp_record(path, text)
        else:
            metadata, body, keywords = canon_record(path, text, rules, resolver)
    except (OSError, UnicodeDecodeError, IncompleteRecord):
        return False

    campaign = root.path.parent.name if root.kind == "rp" else None
    cursor = db.execute(
        """INSERT INTO records (root, path, campaign, mtime, size, digest, metadata)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(root, path) DO UPDATE SET
               mtime = excluded.mtime, size = excluded.size, digest = excluded.digest, metadata = excluded.metadata
           RETURNING id""",
        (root.name, relative, campaign, *stamp, digest, json.dumps(metadata)))
    record_id = cursor.fetchone()[0]
    cursor.close()
    db.execute("INSERT OR REPLACE INTO terms(rowid, keywords, body) VALUES (?, ?, ?)", (record_id, keywords, body))
    return True


def refresh_canon_links(db, rules, resolver):
    """Refresh edges from cached text when the bundle's names or grammar change."""
    root = rules.root
    rows = db.execute(
        "SELECT id, path, metadata, body FROM records JOIN terms ON terms.rowid = id WHERE root = ?", (root.name,)
    ).fetchall()
    changed = False
    for row in rows:
        path = root.path / row["path"]
        metadata = json.loads(row["metadata"])
        links = canon_links(root.path, resolver, path, row["body"])
        status = canon_status(path, root.path, root.pending)
        if links != metadata["links"] or status != metadata["status"]:
            metadata.update(links=links, status=status)
            db.execute("UPDATE records SET metadata = ? WHERE id = ?", (json.dumps(metadata), row["id"]))
            changed = True
    return changed


def last_write(db):
    row = db.execute("SELECT last_write FROM settings").fetchone()
    return row[0] if row else None


def stamp_write(db):
    db.execute("DELETE FROM settings")
    db.execute("INSERT INTO settings VALUES (?)", (datetime.now(timezone.utc).isoformat(),))


def status(index=None):
    index = index_path(index)
    running = writer_running(index)
    result = {"roots": [], "record_counts": {"rp": 0, "canon": 0}, "last_write": None,
              "schema_version": None, "daemon_running": running}
    if not index.exists():
        return result
    with open_reader(index) as db:
        db.execute("BEGIN")
        version = pragma(db, "user_version")
        owner = pragma(db, "application_id")
        if owner != APPLICATION_ID:
            if running and not owner:
                return result
            raise IndexError("database is not an Asha search index")
        result["schema_version"] = version
        if version == SCHEMA_VERSION:
            result["last_write"] = last_write(db)
            for row in db.execute("""
                SELECT name, kind, roots.path, count(records.id) AS count
                FROM roots LEFT JOIN records ON records.root = roots.name
                GROUP BY name ORDER BY name
            """):
                result["roots"].append(dict(row))
                result["record_counts"][row["kind"]] += row["count"]
    return result


QUERY_TERMS = re.compile(r'"([^"]+)"|([^"\s]+)')
SNIPPET_TOKENS = re.compile(r"\x01[^\x02]*\x02|[^\s\x01\x02]+")


def match_expression(text):
    """Treat words as alternatives and quoted spans as phrases, including FTS operators as text."""
    parts = dict.fromkeys(a or b for a, b in QUERY_TERMS.findall(text.replace("\0", " ")))
    return " OR ".join(f'"{part}"' for part in parts if any(char.isalnum() for char in part))


def snippet(highlighted):
    """Clip FTS highlights around the first match, keeping each phrase marker whole."""
    match = highlighted.find("\x01")
    start = 0
    if match > 90:
        start = next((i + 1 for i in range(match - 90, match) if highlighted[i].isspace()), match)
        before_match = list(SNIPPET_TOKENS.finditer(highlighted, start, match))
        if len(before_match) > 10:
            start = before_match[-10].start()
    tokens = list(islice(SNIPPET_TOKENS.finditer(highlighted, start), 33))
    stop = tokens[31].end() if len(tokens) == 33 else len(highlighted)
    content = html.escape(" ".join(highlighted[start:stop].split()), quote=False)
    content = content.replace("\x01", "<mark>").replace("\x02", "</mark>")
    return ("… " if start else "") + content + (" …" if stop < len(highlighted) else "")


def query_rows(db, text, *, root=None, kind=None, campaign=None, limit=10, fragments=False):
    """Rank matches in an existing snapshot using the production FTS query."""
    expression = match_expression(text)
    if not expression or not limit:
        return []
    where = ["terms MATCH ?"]
    params = [expression]
    for column, value in (("records.root", root), ("roots.kind", kind), ("records.campaign", campaign)):
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)
    ranks = f"""
        SELECT records.id, roots.kind, records.root, records.path, records.campaign, records.metadata,
               bm25(terms, 3.0, 1.0) AS score
        FROM terms JOIN records ON records.id = terms.rowid JOIN roots ON roots.name = records.root
        WHERE {" AND ".join(where)}
        ORDER BY score, records.root, records.path LIMIT ?
    """
    if not fragments:
        return db.execute(ranks, (*params, limit)).fetchall()
    # FTS5's snippet() window scorer is expensive with hundreds of distinct
    # terms. Use its tokenizer's highlights only on rows that made the limit.
    return db.execute(f"""
        WITH ranked AS MATERIALIZED ({ranks})
        SELECT ranked.kind, ranked.root, ranked.path, ranked.campaign, ranked.metadata, ranked.score,
               highlight(terms, 1, char(1), char(2)) AS marked_body,
               highlight(terms, 0, char(1), char(2)) AS marked_keywords
        FROM terms JOIN ranked ON ranked.id = terms.rowid WHERE terms MATCH ?
        ORDER BY ranked.score, ranked.root, ranked.path
    """, (*params, limit, expression)).fetchall()


def search(text, *, index=None, root=None, kind=None, campaign=None, limit=10):
    """Return JSON-ready hits and the last publication time from one WAL snapshot."""
    if type(limit) is not int or not 0 <= limit <= 2**63 - 1:
        raise ValueError("limit must be a nonnegative SQLite integer")
    if kind not in (None, "rp", "canon"):
        raise ValueError("kind must be rp or canon")
    index = index_path(index)
    if not index.exists():
        raise IndexError("search index does not exist; start the search daemon or rebuild")
    with open_reader(index) as db:
        db.execute("BEGIN")
        if pragma(db, "application_id") != APPLICATION_ID or pragma(db, "user_version") != SCHEMA_VERSION:
            raise IndexError("search index schema mismatch; start the search daemon or rebuild")
        written = last_write(db)
        if written is None:
            raise IndexError("search daemon has not finished its initial reconcile")
        hits = []
        for row in query_rows(db, text, root=root, kind=kind, campaign=campaign, limit=limit, fragments=True):
            hit = dict(row)
            body, keywords = hit.pop("marked_body"), hit.pop("marked_keywords")
            hit["snippet"] = snippet(body if "\x01" in body else keywords)
            hit.update(json.loads(hit.pop("metadata")), last_write=written)
            if hit["campaign"] is None:
                del hit["campaign"]
            hits.append(hit)
        return {"last_write": written, "hits": hits}
