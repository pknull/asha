"""Read-only lookup operations on a single published search snapshot."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from search_index import (
    APPLICATION_ID, MAX_QUERY_CHARS, SCHEMA_VERSION, SearchIndexError, index_path, last_write, load_roots,
    lock_path, match_expression, open_reader, pragma, query_rows, row_snippet, snippet,
)

MAX_RESULTS = 10
MAX_LINKS = 16
MAX_PATH = 4096
MAX_TOOL_BYTES = 14000
MAX_READ_BYTES = 7200
MAX_READ_UNITS = 8
MAX_INTEGER = 2**63 - 1


def wire_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def size(value):
    return len(wire_json(value).encode())


def number(value, name, low=0, high=MAX_INTEGER):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def text_arg(value, name, maximum=MAX_PATH, *, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or "\0" in value
            or any(0xD800 <= ord(char) <= 0xDFFF for char in value) or not (value or empty)):
        raise ValueError(f"invalid {name}")
    return value


def relative_path(value):
    path = PurePosixPath(text_arg(value, "path"))
    if (path.is_absolute() or path.as_posix() != value or ".." in path.parts or path.suffix != ".md"):
        raise ValueError("path must be a bundle-relative Markdown path")
    return value


@contextmanager
def published_reader(index):
    """Use immutable mode only for a checkpointed database with the writer fenced out."""
    with lock_path(index).open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            running = True
        else:
            running = False

        wal = index.with_name(index.name + "-wal")
        shm = index.with_name(index.name + "-shm")
        try:
            wal_size = wal.stat().st_size
        except FileNotFoundError:
            wal_size = None
        # Checkpointed data can be read without creating or updating auxiliary
        # files. WAL-backed access needs the writer's existing shared memory.
        immutable = not running and not wal_size
        if not immutable and (wal_size is None or not shm.is_file()):
            raise SearchIndexError("search index awaiting writer WAL recovery")
        with open_reader(index, immutable=immutable) as db:
            db.execute("BEGIN")
            if pragma(db, "application_id") != APPLICATION_ID or pragma(db, "user_version") != SCHEMA_VERSION:
                raise SearchIndexError("search index schema mismatch; restart the writer or rebuild")
            written = last_write(db)
            if written is None:
                raise SearchIndexError("search writer has not finished its initial reconcile")
            yield db, {"writer_running": running, "last_write": written}


def freshest(row, path):
    """A cache hit can outlive an edit, even while the writer is up."""
    try:
        info = path.lstat()
        return (not row["stale"] and stat.S_ISREG(info.st_mode) and os.access(path, os.R_OK)
                and path.resolve(strict=True) == path
                and (info.st_mtime_ns, info.st_size) == (row["mtime"], row["size"]))
    except (OSError, RuntimeError):
        return False


def scoped_roots(db, config, *, root=None, project=None):
    configured = load_roots(config, allow_empty=True)
    seen = {row["name"]: (row["kind"], row["path"]) for row in db.execute("SELECT name, kind, path FROM roots")}
    rules = {}
    for item in configured:
        if seen.get(item.name) != (item.kind, str(item.path)):
            continue
        if root is not None and root not in (item.name, str(item.path)):
            continue
        if project is not None and not item.path.is_relative_to(project):
            continue
        current = item.rules(report_skip=lambda *_: None)
        if not current.blocked:
            rules[item.name] = current
    db.create_function("path_allowed", 2, lambda name, path: (
        name in rules and not rules[name].excludes_path(rules[name].root.path / path)
    ), deterministic=True)
    return rules


def scope_clause(alias="records"):
    return (f"{alias}.root IN (SELECT value FROM json_each(?)) "
            f"AND path_allowed({alias}.root, {alias}.path)")


def pointer(row, rules):
    file = rules[row["root"]].root.path / row["path"]
    result = {"root": row["root"], "path": row["path"], "file": str(file),
              "stale": not freshest(row, file)}
    if row["campaign"] is not None:
        result["campaign"] = row["campaign"]
    return result


def compact_links(links, rules):
    allowed = []
    for path in links["resolved"]:
        if rules.excludes_path(rules.root.path / path):
            continue
        allowed.append(path)
    result = {"resolved": [], "unresolved": []}
    # Reserve room for both published link types.
    for key, values in (("resolved", allowed), ("unresolved", links["unresolved"])):
        for entry in values[:MAX_LINKS]:
            if size(result[key] + [entry]) > 580:
                break
            result[key].append(entry)
    return result, len(result["resolved"]) < len(allowed) or len(result["unresolved"]) < len(links["unresolved"])


def search_hit(row, rules, *, masked=False):
    hit = pointer(row, rules)
    hit.update(kind=row["kind"], score=row["score"])
    if masked:
        hit.update(beat=row["number"], beat_range=[row["first_beat"], row["last_beat"]],
                   snippet=snippet(row["marked_body"]))
        hit["links"] = {"resolved": [], "unresolved": []}
    else:
        metadata = json.loads(row["metadata"])
        if row["kind"] == "canon":
            hit.update(status=metadata["status"])
            title = metadata["title"]
            hit["title"] = title[:160]
            hit["links"], hit["links_truncated"] = compact_links(metadata["links"], rules[row["root"]])
        else:
            hit.update(beat_range=metadata["beat_range"], links={"resolved": [], "unresolved": []})
        hit["snippet"] = row_snippet(dict(row))
    return hit


def bounded_hits(state, hits):
    result = {**state, "hits": [], "truncated": False}
    for hit in hits:
        result["hits"].append(hit)
        if size(result) > MAX_TOOL_BYTES:
            result["hits"].pop()
            result["truncated"] = True
            break
    return result


def past_search_rows(db, rules, text, campaign, before, limit):
    expression = match_expression(text)
    if not expression:
        return []
    # Only eligible individual beats participate. A current part can contain
    # both published past beats and beats at or after the requested boundary.
    return db.execute(f"""
        WITH scored AS MATERIALIZED (
            SELECT beats.id, beats.number, beats.record, bm25(beat_terms) AS score
            FROM beat_terms JOIN beats ON beats.id = beat_terms.rowid
            JOIN records ON records.id = beats.record
            WHERE beat_terms MATCH ? AND beats.number < ?
              AND (? IS NULL OR campaign = ?) AND {scope_clause()}
        ),
        ranked AS MATERIALIZED (
            SELECT scored.*, ROW_NUMBER() OVER (PARTITION BY record ORDER BY score, number DESC, id) AS slot
            FROM scored
        ),
        winners AS MATERIALIZED (
            SELECT ranked.*, records.root, records.path, records.campaign,
                   records.stale, records.mtime, records.size
            FROM ranked JOIN records ON records.id = ranked.record
            WHERE slot = 1 ORDER BY score, root, path LIMIT ?
        )
        SELECT winners.*, 'rp' AS kind,
               (SELECT MIN(number) FROM beats WHERE record = winners.record AND number < ?) AS first_beat,
               (SELECT MAX(number) FROM beats WHERE record = winners.record AND number < ?) AS last_beat,
               highlight(beat_terms, 0, char(1), char(2)) AS marked_body
        FROM winners JOIN beat_terms ON beat_terms.rowid = winners.id
        WHERE beat_terms MATCH ? ORDER BY score, root, path
    """, (expression, before, campaign, campaign, json.dumps(list(rules)), limit, before, before, expression))


def recent_rows(db, rules, campaign, before, limit):
    return db.execute(f"""
        WITH latest AS MATERIALIZED (
            SELECT record, MIN(number) AS first_beat, MAX(number) AS last_beat
            FROM beats JOIN records ON records.id = beats.record
            WHERE campaign = ? AND (? IS NULL OR number < ?) AND {scope_clause()}
            GROUP BY record ORDER BY last_beat DESC, records.root, records.path LIMIT ?
        )
        SELECT records.root, records.path, records.campaign, records.mtime, records.size, records.stale,
               latest.first_beat, latest.last_beat,
               (SELECT substr(text, 1, 600) FROM beats
                WHERE record = latest.record AND number = latest.last_beat ORDER BY id LIMIT 1) AS excerpt
        FROM latest JOIN records ON records.id = latest.record
        ORDER BY last_beat DESC, root, path
    """, (campaign, before, before, json.dumps(list(rules)), limit))


def path_rows(db, rules, path, before, position):
    selection = f"FROM records WHERE {scope_clause()} AND path = ?"
    params = (json.dumps(list(rules)), path)
    if before is None:
        return db.execute(f"""
            SELECT root, path, campaign, mtime, size, stale, source AS text, NULL AS number,
                   (SELECT group_concat(number) FROM (
                       SELECT number FROM beats WHERE record = records.id ORDER BY number LIMIT 32
                   )) AS beat_numbers
            {selection} LIMIT 1 OFFSET ?
        """, (*params, position))
    return db.execute(f"""
        SELECT records.root, records.path, records.campaign, records.mtime, records.size, records.stale,
               beats.text, beats.number
        FROM beats JOIN records ON records.id = beats.record
        WHERE {scope_clause()} AND path = ? AND number < ?
        ORDER BY number, beats.id LIMIT ? OFFSET ?
    """, (*params, before, MAX_READ_UNITS + 1, position))


def range_rows(db, rules, campaign, start, end, position):
    return db.execute(f"""
        SELECT records.root, records.path, records.campaign, records.mtime, records.size, records.stale,
               beats.text, beats.number
        FROM beats JOIN records ON records.id = beats.record
        WHERE {scope_clause()} AND campaign = ? AND number BETWEEN ? AND ?
        ORDER BY number, root, path, beats.id LIMIT ? OFFSET ?
    """, (json.dumps(list(rules)), campaign, start, end, MAX_READ_UNITS + 1, position))


def cursor_id(selectors, state, rules):
    authorities = [(name, str(rule.root.path), rule.signature()) for name, rule in rules.items()]
    data = wire_json([state["last_write"], selectors, authorities])
    return hashlib.sha256(data.encode()).hexdigest()


def next_page(selectors, snapshot, position, offset):
    return {**selectors, "cursor": [snapshot, position, offset]}


def read_page(rows, rules, selectors, state, snapshot, position, offset):
    result = {**state, "parts": [], "continuation": None}
    remaining = MAX_READ_BYTES
    for i, row in enumerate(rows):
        if i == MAX_READ_UNITS or remaining <= 0:
            result["continuation"] = next_page(selectors, snapshot, position, 0)
            break
        part = pointer(row, rules)
        if row["number"] is not None:
            part["beats"] = [row["number"]]
        elif row["campaign"] is not None:
            part["beats"] = [int(beat) for beat in (row["beat_numbers"] or "").split(",") if beat]
        source = row["text"]
        if offset > len(source):
            raise ValueError("invalid read cursor")
        # Ensure the continuation fits beside the text even for a long selector.
        continuation = next_page(selectors, snapshot, position, offset)
        overhead = size({**result, "parts": [*result["parts"], {**part, "text": ""}],
                         "continuation": continuation})
        byte_limit = min(remaining, MAX_TOOL_BYTES - overhead - 24)
        if byte_limit <= 0:
            if not result["parts"]:
                raise ValueError("read pointer exceeds the response budget")
            result["continuation"] = continuation
            break
        raw = source[offset:offset + byte_limit].encode()
        chunk = raw[:byte_limit].decode("utf-8", errors="ignore")
        while chunk and size(chunk) - 2 > byte_limit:
            chunk = chunk[:len(chunk) // 2]
        if not chunk and offset < len(source):
            if not result["parts"]:
                raise ValueError("read pointer exceeds the response budget")
            result["continuation"] = continuation
            break
        end = offset + len(chunk)
        if end < len(source):
            # Prefer complete source lines so a quotation can fit on one page.
            newline = chunk.rfind("\n")
            if newline >= len(chunk) // 2:
                chunk = chunk[:newline + 1]
                end = offset + len(chunk)
        result["parts"].append({**part, "text": chunk})
        remaining -= len(chunk.encode())
        if end < len(source):
            result["continuation"] = next_page(selectors, snapshot, position, end)
            break
        position += 1
        offset = 0
    return result


class SearchTools:
    def __init__(self, config, index):
        self.config = config
        self.index = index_path(index)

    @contextmanager
    def snapshot(self, root=None, project=None):
        if root is not None:
            text_arg(root, "root")
        if project is not None:
            project = Path(text_arg(project, "project"))
            if not project.is_absolute() or ".." in project.parts:
                raise ValueError("project must be an absolute project path")
        try:
            with published_reader(self.index) as (db, state):
                try:
                    rules = scoped_roots(db, self.config, root=root, project=project)
                except (OSError, ValueError, RuntimeError) as exc:
                    raise SearchIndexError("search root configuration unavailable or invalid") from exc
                yield db, state, rules
        except (OSError, sqlite3.Error) as exc:
            raise SearchIndexError("search index unavailable") from exc

    def search(self, *, text, kind=None, campaign=None, root=None, project=None, limit=10, before=None):
        text_arg(text, "text", MAX_QUERY_CHARS, empty=True)
        number(limit, "limit", 1, MAX_RESULTS)
        if kind not in (None, "canon", "rp"):
            raise ValueError("kind must be canon or rp")
        if campaign is not None:
            text_arg(campaign, "campaign")
        if before is not None:
            number(before, "before", 1)
            if kind == "canon":
                raise ValueError("before applies to scene beats")
        with self.snapshot(root, project) as (db, state, rules):
            if before is None:
                rows = query_rows(db, text, kind=kind, campaign=campaign, limit=limit, fragments=True,
                                  allowed_roots=list(rules))
            else:
                rows = past_search_rows(db, rules, text, campaign, before, limit)
            return bounded_hits(state, (search_hit(row, rules, masked=before is not None) for row in rows))

    def recent(self, *, campaign, root=None, before=None, limit=10):
        text_arg(campaign, "campaign")
        number(limit, "limit", 1, MAX_RESULTS)
        if before is not None:
            number(before, "before", 1)
        with self.snapshot(root) as (db, state, rules):
            hits = ({**pointer(row, rules), "kind": "rp", "beat": row["last_beat"],
                     "beat_range": [row["first_beat"], row["last_beat"]], "snippet": snippet(row["excerpt"])}
                    for row in recent_rows(db, rules, campaign, before, limit))
            return bounded_hits(state, hits)

    def read(self, *, root=None, path=None, campaign=None, start=None, end=None, before=None, cursor=None):
        if path is not None:
            relative_path(path)
            if root is None or any(value is not None for value in (campaign, start, end)):
                raise ValueError("path reads require a root and no campaign or range")
            selectors = {"root": root, "path": path}
            if before is not None:
                selectors["before"] = number(before, "before", 1)
        else:
            text_arg(campaign, "campaign")
            number(start, "start", 1)
            number(end, "end", start)
            selectors = {"campaign": campaign, "start": start, "end": end}
            if before is not None:
                # The exclusive cutoff clamps the range, as it does for search and recent.
                selectors["before"] = number(before, "before", 1)
                end = min(end, before - 1)
            if root is not None:
                selectors["root"] = root
        position = offset = 0
        with self.snapshot(root) as (db, state, rules):
            if not rules:
                raise ValueError("no matching configured search root")
            snapshot = cursor_id(selectors, state, rules)
            if cursor is not None:
                if not isinstance(cursor, list) or len(cursor) != 3:
                    raise ValueError("invalid read cursor")
                if cursor[0] != snapshot:
                    raise ValueError("index or lookup scope changed; restart the read")
                position = number(cursor[1], "cursor position")
                offset = number(cursor[2], "cursor offset")
            if path is not None:
                rows = path_rows(db, rules, path, before, position)
            else:
                rows = range_rows(db, rules, campaign, start, end, position)
            return read_page(rows, rules, selectors, state, snapshot, position, offset)
