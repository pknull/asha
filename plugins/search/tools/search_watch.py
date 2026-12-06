"""Linux inotify and the sole search-index writer."""

from __future__ import annotations

import ctypes
import errno
import os
import select
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

from search_index import (Rules, configure_root, last_write, open_writer, refresh_canon_links, remove_records,
                          stamp_write, update_record)
from search_records import rp_file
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


def candidate(rules, path):
    root = rules.root
    if rules.excludes_path(path):
        return False
    return rp_file(path, root.path) if root.kind == "rp" else path.suffix == ".md" and not path.name.startswith(".")


def read_directory(rules, start, watch):
    """Install each directory watch before enumerating it. Return candidate paths."""
    paths = set()
    todo = [start]
    while todo:
        directory = todo.pop()
        if not watch.watch(directory):
            continue
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False) and not rules.excludes_path(path):
                        todo.append(path)
                    elif candidate(rules, path) and entry.is_file(follow_symlinks=False):
                        paths.add(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
    return paths


def regular_file(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


class Daemon:
    def __init__(self, roots, db):
        self.roots = {root.name: root for root in roots}
        self.rules = {}
        self.inventory = {}
        self.resolvers = {}
        self.dirty = set()
        self.db = db
        self.watch = Inotify()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.watch.close()

    def watch_parent(self, path):
        for parent in path.parents:
            if self.watch.watch(parent):
                return

    def root_rules(self, root):
        self.watch_parent(root.path)
        if not self.watch.watch(root.path):
            return self.rules.get(root.name, Rules(root, root.exclude, "standard" if root.kind == "canon" else ""))
        try:
            return root.rules()
        except UnicodeDecodeError:
            if root.name in self.rules:
                return self.rules[root.name]
            raise

    def publish_root(self, rules, current, changed, *, removed=(), force=(), relink=False):
        root = rules.root
        configured = configure_root(self.db, rules)
        deleted = remove_records(self.db, root.name, removed)
        written = configured or deleted
        resolver = self.resolvers.get(root.name)
        if root.kind == "canon" and (relink or configured or resolver is None):
            resolver = Resolver(root.path, sorted(current), rules.grammar)
            self.resolvers[root.name] = resolver
        for path in sorted(changed - self.dirty):
            updated = update_record(self.db, rules, path, resolver, force_hash=path in force)
            written = written or updated
        if resolver is not None and (relink or configured) and self.inventory.get(root.name):
            refreshed = refresh_canon_links(self.db, rules, resolver)
            written = written or refreshed
        self.rules[root.name] = rules
        self.inventory[root.name] = current
        return written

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
                rules = self.root_rules(root)
                current = read_directory(rules, root.path, self.watch)
                prior = {root.path / row[0] for row in
                         self.db.execute("SELECT path FROM records WHERE root = ?", (name,))}
                self.inventory[name] = prior
                updated = self.publish_root(
                    rules, current, current,
                    removed=[path.relative_to(root.path).as_posix() for path in prior - current],
                    force=current if force else (), relink=True)
                written = written or updated
            if force or written or last_write(self.db) is None:
                stamp_write(self.db)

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
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            written = False
            for name, root in self.roots.items():
                affected = {root.path if root.path.is_relative_to(path) else path
                            for path in directories if path.is_relative_to(root.path) or root.path.is_relative_to(path)}
                rules = self.root_rules(root) if root.path in affected else self.rules[name]
                before = self.inventory[name]
                current = set(before)
                changed = set()
                for area in outer_paths(affected):
                    current = {path for path in current if not path.is_relative_to(area)}
                    if not rules.excludes_path(area):
                        discovered = read_directory(rules, area, self.watch)
                        current.update(discovered)
                        changed.update(discovered)
                for path in touched:
                    if path.is_relative_to(root.path) and candidate(rules, path):
                        if path.parent in self.watch.descriptors and regular_file(path):
                            current.add(path)
                            changed.add(path)
                        else:
                            current.discard(path)
                updated = self.publish_root(
                    rules, current, changed,
                    removed=[path.relative_to(root.path).as_posix() for path in before - current],
                    force=changed, relink=before != current)
                written = written or updated
            if written:
                stamp_write(self.db)

    def step(self, timeout=None):
        events = self.watch.read(timeout)
        if events:
            self.apply(events)


def run_writer(roots, index, *, rebuild=False):
    """Both long-running and offline rebuild modes take the same writer lock."""
    with open_writer(index, roots) as db, Daemon(roots, db) as daemon:
        daemon.reconcile(force=rebuild)
        if rebuild:
            # Catch writes that raced the initial scan, without running an offline daemon indefinitely.
            daemon.step(0)
            return
        while True:
            daemon.step()
