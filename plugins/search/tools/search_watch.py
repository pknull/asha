"""Linux inotify and the sole search-index writer."""

from __future__ import annotations

import ctypes
import errno
import os
import select
import stat
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from search_index import (Rules, configure_root, last_write, open_writer, refresh_canon_links, reject_record,
                          remove_records, skip_counts, stamp_write, update_record, visible_directory)
from search_records import IncompleteRecord, rp_file
from okf_io import CONFIG_FILE, IGNORE_FILE
from okf_links import Resolver


MODIFY = 0x00000002
ATTRIB = 0x00000004
CLOSE_WRITE = 0x00000008
MOVED_FROM = 0x00000040
MOVED_TO = 0x00000080
CREATE = 0x00000100
DELETE = 0x00000200
DELETE_SELF = 0x00000400
MOVE_SELF = 0x00000800
UNMOUNT = 0x00002000
OVERFLOW = 0x00004000
IGNORED = 0x00008000
ONLYDIR = 0x01000000
DONT_FOLLOW = 0x02000000
ISDIR = 0x40000000
CONTROLS = {CONFIG_FILE, IGNORE_FILE}
WATCH_MASK = (MODIFY | ATTRIB | CLOSE_WRITE | MOVED_FROM | MOVED_TO | CREATE | DELETE
              | DELETE_SELF | MOVE_SELF | ONLYDIR | DONT_FOLLOW)
EVENT_HEADER = struct.Struct("iIII")


@dataclass(frozen=True)
class Event:
    path: Path | None
    mask: int


class Inotify:
    def __init__(self):
        libc = ctypes.CDLL(None, use_errno=True)
        init = libc.inotify_init1
        init.argtypes = [ctypes.c_int]
        self.add_watch = libc.inotify_add_watch
        self.add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        self.remove_watch = libc.inotify_rm_watch
        self.remove_watch.argtypes = [ctypes.c_int, ctypes.c_int]
        self.fd = init(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "could not open inotify")
        self.paths = {}
        self.descriptors = {}

    def close(self):
        os.close(self.fd)

    def watch(self, directory):
        if directory in self.descriptors:
            return True
        wd = self.add_watch(self.fd, os.fsencode(directory), WATCH_MASK)
        if wd < 0:
            code = ctypes.get_errno()
            if code in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                return False
            raise OSError(code, os.strerror(code), str(directory))
        old = self.paths.get(wd)
        if old is not None:
            self.descriptors.pop(old)
        self.paths[wd] = directory
        self.descriptors[directory] = wd
        return True

    def forget_tree(self, directory):
        for path, wd in list(self.descriptors.items()):
            if path.is_relative_to(directory):
                self.descriptors.pop(path)
                self.paths.pop(wd)
                if self.remove_watch(self.fd, wd) < 0:
                    code = ctypes.get_errno()
                    if code != errno.EINVAL:  # the kernel may have already removed a deleted directory
                        raise OSError(code, os.strerror(code), str(path))

    def read(self, timeout):
        if not select.select([self.fd], [], [], timeout)[0]:
            return []
        events = []
        # Bound a batch so nonstop edits cannot delay publishing unrelated completed writes.
        for _ in range(16):
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            offset = 0
            while offset < len(data):
                wd, mask, _cookie, size = EVENT_HEADER.unpack_from(data, offset)
                offset += EVENT_HEADER.size
                name = data[offset:offset + size].split(b"\0", 1)[0]
                offset += size
                directory = self.paths.get(wd)
                if mask & OVERFLOW:
                    return [Event(None, OVERFLOW)]
                if directory is not None:
                    events.append(Event(directory / os.fsdecode(name) if name else directory, mask))
        return events


def outer_paths(paths):
    """An affected directory covers all the affected directories below it."""
    outer = set()
    for path in sorted(paths, key=lambda path: (len(path.parts), path)):
        if not outer.intersection(path.parents):
            outer.add(path)
    return outer


def source_file(rules, path):
    root = rules.root
    return rp_file(path, root.path) if root.kind == "rp" else path.suffix == ".md"


def candidate(rules, path):
    return source_file(rules, path) and not rules.excludes_path(path)


def valid_filename(path, skips):
    try:
        str(path).encode("utf-8")
    except UnicodeEncodeError:
        skips[path] = "invalid-filename"
        return False
    return True


def os_reason(operation, exc):
    return f"{operation}:{errno.errorcode.get(exc.errno, type(exc).__name__)}"


def watch_directory(watch, directory, skips):
    try:
        return watch.watch(directory)
    except OSError as exc:
        skips[directory] = os_reason("watch", exc)
        return False


def read_directory(rules, start, watch, skips):
    """Watch before enumerating. Canon also collects excluded Markdown for link resolution."""
    paths = set()
    blocked = set()
    if rules.blocked:
        return paths, blocked
    todo = [start]
    while todo:
        directory = todo.pop()
        if any(not visible_directory(part) for part in directory.relative_to(rules.root.path).parts):
            continue
        if rules.root.kind == "rp" and rules.excludes_path(directory):
            continue
        if not valid_filename(directory, skips):
            continue
        if not watch_directory(watch, directory, skips):
            if skips.get(directory, "").startswith("watch:"):
                blocked.add(directory)
            continue
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            todo.append(path)
                        elif source_file(rules, path) and entry.is_file(follow_symlinks=False) and valid_filename(path, skips):
                            paths.add(path)
                    except OSError as exc:
                        skips[path] = os_reason("stat", exc)
                        blocked.add(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            skips[directory] = os_reason("scandir", exc)
            blocked.add(directory)
    return paths, blocked


def regular_file(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


class Daemon:
    def __init__(self, roots, db, *, rebuild=False):
        self.roots = {root.name: root for root in roots}
        self.rules = {}
        self.inventory = {}
        self.files = {}
        self.skips = {}
        self.resolvers = {}
        self.dirty = set()
        self.db = db
        self.rebuild = rebuild
        self.watch = Inotify()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.watch.close()

    def watch_parent(self, path, skips):
        for parent in path.parents:
            if watch_directory(self.watch, parent, skips):
                return

    def root_rules(self, root, skips):
        self.watch_parent(root.path, skips)
        if watch_directory(self.watch, root.path, skips):
            def report_skip(path, exc):
                skips[path] = os_reason("rules", exc) if isinstance(exc, OSError) else f"rules:{type(exc).__name__}"

            return root.rules(self.rules.get(root.name), report_skip)
        return self.rules.get(root.name, Rules(root, root.exclude, "standard" if root.kind == "canon" else ""))

    def publish_root(self, rules, files, current, changed, unavailable, skips, *, force=False, relink=False):
        root = rules.root
        before = self.inventory.get(root.name, set())
        membership = (before ^ current) | (self.files.get(root.name, set()) ^ files)
        configured = configure_root(self.db, rules)
        deleted = remove_records(self.db, root.name, (path.relative_to(root.path).as_posix() for path in before - current))
        written = configured or deleted
        resolver = self.resolvers.get(root.name)
        if root.kind == "canon" and (membership or relink or configured or resolver is None):
            resolver = Resolver(root.path, sorted(current & files), rules.grammar, all_files=sorted(files))
            self.resolvers[root.name] = resolver
        for path in sorted((changed - unavailable) - self.dirty):
            try:
                updated = update_record(self.db, rules, path, resolver, force_hash=force)
            except OSError as exc:
                skips[path] = os_reason("read", exc)
                unavailable.add(path)
                continue
            except IncompleteRecord as exc:
                skips[path] = str(exc)
                unavailable.add(path)
                continue
            written = written or updated
        for path in unavailable:
            updated = reject_record(self.db, root.name, path.relative_to(root.path).as_posix(), discard=self.rebuild)
            written = written or updated
        if resolver is not None and (membership or relink or configured) and before:
            keys = None if relink or configured else {path.stem.lower() for path in membership}
            refreshed = refresh_canon_links(self.db, rules, resolver, skips, keys=keys, rebuild=self.rebuild)
            written = written or refreshed
        self.rules[root.name] = rules
        self.inventory[root.name] = current
        self.files[root.name] = files
        self.skips[root.name] = skips
        return written

    def publish_summary(self, written):
        reasons = Counter(reason for skips in self.skips.values() for reason in skips.values())
        excluded = sum(len(files - self.inventory[name]) for name, files in self.files.items())
        counts = skip_counts(self.db)
        if (written or last_write(self.db) is None or reasons != counts["skip_reasons"]
                or excluded != counts["out_of_scope_count"]):
            stamp_write(self.db, reasons, excluded)

    def retain_blocked(self, before, blocked, rules):
        if self.rebuild or not blocked:
            return set()
        return {path for path in before if candidate(rules, path)
                and (path in blocked or blocked.intersection(path.parents))}

    def reconcile(self, *, force=False):
        """Startup, an explicit rebuild or overflow. No timer calls this method."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            recorded = {row[0] for row in self.db.execute("SELECT name FROM roots")}
            written = False
            for name in recorded - self.roots.keys():
                remove_records(self.db, name)
                self.db.execute("DELETE FROM roots WHERE name = ?", (name,))
                written = True
            for name, root in self.roots.items():
                skips = {}
                rules = self.root_rules(root, skips)
                files, blocked = read_directory(rules, root.path, self.watch, skips)
                prior = {root.path / row[0] for row in
                         self.db.execute("SELECT path FROM records WHERE root = ?", (name,))}
                self.inventory[name] = prior
                available = {path for path in files if candidate(rules, path)}
                retained = self.retain_blocked(prior, blocked, rules)
                updated = self.publish_root(rules, files, available | retained, available, retained, skips,
                                            force=force, relink=True)
                written = written or updated
            self.publish_summary(force or written)

    def apply(self, events):
        if any(event.mask & OVERFLOW for event in events):
            replacement = Inotify()
            self.watch.close()
            self.watch = replacement
            self.dirty.clear()
            self.reconcile()
            return

        directories, touched, controls = set(), set(), set()
        for event in events:
            path, mask = event.path, event.mask
            if mask & (DELETE_SELF | MOVE_SELF | UNMOUNT | IGNORED) or (
                    mask & ISDIR and mask & (CREATE | DELETE | MOVED_FROM | MOVED_TO)):
                if any(root.path.is_relative_to(path) or path.is_relative_to(root.path)
                       for root in self.roots.values()):
                    directories.add(path)
                    if mask & (DELETE | MOVED_FROM | DELETE_SELF | MOVE_SELF):
                        self.dirty = {file for file in self.dirty if not file.is_relative_to(path)}
                continue
            if mask & ISDIR:
                if mask & ATTRIB and any(skipped.is_relative_to(path)
                                         for skips in self.skips.values() for skipped in skips):
                    directories.add(path)
                continue
            if not (path.name in CONTROLS or path.suffix == ".md"):
                continue
            if not any(path.is_relative_to(root.path) for root in self.roots.values()):
                continue
            if mask & (MOVED_FROM | MOVED_TO | DELETE | CLOSE_WRITE):
                self.dirty.discard(path)
                touched.add(path)
                if path.name in CONTROLS:
                    controls.add(path.parent)
            elif mask & (CREATE | MODIFY):
                self.dirty.add(path)
                touched.discard(path)
            elif mask & ATTRIB and path not in self.dirty:
                touched.add(path)
                if path.name in CONTROLS:
                    controls.add(path.parent)

        controls.intersection_update(root.path for root in self.roots.values() if root.kind == "canon")
        directories = outer_paths(directories | controls)
        if not directories and not touched:
            return
        for path in directories:
            self.watch.forget_tree(path)
            self.dirty = {file for file in self.dirty if not file.is_relative_to(path)}
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            written = False
            for name, root in self.roots.items():
                affected = {root.path if root.path.is_relative_to(path) else path
                            for path in directories if path.is_relative_to(root.path) or root.path.is_relative_to(path)}
                affected = outer_paths(affected)
                skips = {path: reason for path, reason in self.skips[name].items()
                         if path not in touched and not any(path.is_relative_to(area) for area in affected)
                         and not (root.path in affected and root.path.is_relative_to(path))}
                rules = self.root_rules(root, skips) if root.path in affected else self.rules[name]
                before = self.inventory[name]
                current = set(before)
                files = set(self.files[name])
                changed = set()
                unavailable = set()
                for area in affected:
                    current = {path for path in current if not path.is_relative_to(area)}
                    files = {path for path in files if not path.is_relative_to(area)}
                    discovered, blocked = read_directory(rules, area, self.watch, skips)
                    admitted = {path for path in discovered if candidate(rules, path)}
                    retained = self.retain_blocked(before, blocked, rules)
                    files.update(discovered)
                    current.update(admitted | retained)
                    changed.update(admitted)
                    unavailable.update(retained)
                for path in touched:
                    if rules.blocked or not path.is_relative_to(root.path) or not source_file(rules, path):
                        continue
                    try:
                        present = path.parent in self.watch.descriptors and regular_file(path)
                    except OSError as exc:
                        skips[path] = os_reason("stat", exc)
                        if path in current:
                            unavailable.add(path)
                        continue
                    if present and valid_filename(path, skips):
                        files.add(path)
                        if candidate(rules, path):
                            current.add(path)
                            changed.add(path)
                    else:
                        files.discard(path)
                        current.discard(path)
                updated = self.publish_root(rules, files, current, changed, unavailable, skips, force=True)
                written = written or updated
            self.publish_summary(written)

    def step(self, timeout=None):
        events = self.watch.read(timeout)
        if events:
            self.apply(events)


def run_writer(roots, index, *, rebuild=False):
    """Both long-running and offline rebuild modes take the same writer lock."""
    with open_writer(index, roots) as db, Daemon(roots, db, rebuild=rebuild) as daemon:
        daemon.reconcile(force=rebuild)
        if rebuild:
            # Catch writes that raced the initial scan, without running an offline daemon indefinitely.
            daemon.step(0)
            return
        while True:
            daemon.step()
