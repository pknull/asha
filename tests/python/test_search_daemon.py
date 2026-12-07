"""Exercise the local CLI, real inotify ordering, and read-only WAL snapshots."""

import errno
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[2] / "plugins/search/tools"
sys.path.insert(0, str(TOOLS))

from search_records import rp_scene


def note(title, body):
    return f"---\ntitle: {title}\ndescription: Record of {title}\ntype: concept\n---\n\n{body}\n"


def beat(number, body, clock="14:10", place="Tidehouse, Store"):
    return (f"### B{number}\n\n{body}\n\n"
            f"**Scene: Day 2, {clock} | Place: {place} | Location: Near the door | Present: The clerk**\n\n")


def tree_digest(root):
    return {p.relative_to(root): (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None,
                                  p.stat().st_mtime_ns)
            for p in (root, *root.rglob("*")) if p.is_file() or p.is_dir()}


@unittest.skipUnless(sys.platform == "linux", "watcher uses Linux inotify")
class SearchDaemonTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.canon = self.base / "lore"
        self.log = self.base / "Copper Almanac" / "log"
        self.index = self.base / "cache" / "search.sqlite3"
        self.config = self.base / "config.json"
        self.local_daemon = None
        self.canon.mkdir()
        self.log.mkdir(parents=True)
        self.config.write_text(json.dumps({"roots": [
            {"name": "notes", "kind": "canon", "path": str(self.canon),
             "pending": ["drafts"], "exclude": ["ignore"]},
            {"name": "run", "kind": "rp", "path": str(self.log)},
        ]}))
        self.scene = self.log / rp_scene.scene_name(2, 13, 1)
        self.scene.write_text(beat(31, "ember shard") + beat(32, "cinder urn", clock="14:20"))

    def command(self, *args, index=None):
        return [sys.executable, "-B", str(TOOLS / "search.py"), "--config", str(self.config),
                "--index", str(index or self.index), *args]

    def run_cli(self, *args, ok=True, index=None):
        result = subprocess.run(self.command(*args, index=index), capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode == 0, ok, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def hits(self, text, *args):
        return self.run_cli("search", text, *args)["hits"]

    def until(self, condition):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.local_daemon is not None:
                self.local_daemon.step(0)
            value = condition()
            if value:
                return value
            time.sleep(0.025)
        self.fail("index did not converge within two seconds")

    def daemon(self):
        log = (self.base / "daemon.log").open("w+")
        self.addCleanup(log.close)
        process = subprocess.Popen(self.command("watch"), stdout=log, stderr=log)

        def cleanup():
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
                raise

        self.addCleanup(cleanup)

        def ready():
            log.seek(0)
            self.assertIsNone(process.poll(), log.read())
            if self.index.exists():
                status = self.run_cli("status")
                return status["daemon_running"] and status["last_write"]

        self.until(ready)
        return process

    def in_process_daemon(self):
        from search_index import load_roots, open_writer
        from search_watch import Daemon

        roots = load_roots(self.config)
        stack = ExitStack()
        self.addCleanup(stack.close)
        db = stack.enter_context(open_writer(self.index, roots))
        self.local_daemon = stack.enter_context(Daemon(roots, db))
        self.local_daemon.reconcile()

    def test_filters_metadata_and_source_hashes(self):
        for name in ("drafts", "ignore", ".git", ".jj", ".obsidian", ".trash", ".workspaces", "node_modules"):
            (self.canon / name).mkdir()
            (self.canon / name / "note.md").write_text(note("Ferrite Ledger", f"needle{name}"))
        (self.log / rp_scene.STATE_NAME).write_text("---\nrun: active\n---\n# Inventory\n\nlantern\n")
        (self.log / rp_scene.scene_name(None, 14, 2)).write_text(beat(33, "unclocked"))
        self.scene.write_text(self.scene.read_text() + "> [!struck]\n> obsoletequartzdraft\n")
        originals = (tree_digest(self.canon), tree_digest(self.log))
        self.daemon()
        rp, = self.hits('"ember shard"', "--kind", "rp", "--campaign", self.log.parent.name)
        self.assertEqual(rp["beat_range"], ["31", "32"])
        self.assertEqual((rp["day"], rp["scene"], rp["part"]), (2, 13, 1))
        self.assertEqual(rp["first_anchor"]["place"], "Tidehouse, Store")
        self.assertIn("14:10", rp["first_anchor"]["time"])
        self.assertIn("14:20", rp["last_anchor"]["time"])
        self.assertIn("<mark>", rp["snippet"])
        self.assertIsInstance(rp["score"], float)
        self.assertTrue(rp["last_write"])
        canon, = self.hits("ferrite", "--root", "notes", "--limit", "1")
        self.assertEqual((canon["path"], canon["status"], canon["type"]),
                         ("drafts/note.md", "pending", "concept"))
        self.assertEqual(canon["description"], "Record of Ferrite Ledger")
        self.assertEqual(self.hits("ferrite", "--kind", "rp"), [])
        self.assertEqual(self.hits("obsoletequartzdraft"), [])
        self.assertEqual(self.hits("lantern")[0]["path"], rp_scene.STATE_NAME)
        self.assertIsNone(self.hits("unclocked")[0]["day"])
        self.assertEqual(self.hits(') OR { malformed : - ^ * "'), [])
        self.assertEqual(self.hits(""), [])
        self.assertEqual(self.hits("ferrite", "--limit", "0"), [])
        self.assertEqual(self.run_cli("status")["record_counts"], {"canon": 1, "rp": 3})
        self.assertEqual(originals, (tree_digest(self.canon), tree_digest(self.log)))

    def test_open_write_waits_for_close(self):
        from search_index import load_roots, open_writer
        from search_watch import Daemon

        target = self.canon / "record.md"
        target.write_text(note("Archive", "originalzephyr"))
        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            daemon.reconcile()
            with target.open("w") as stream:
                stream.write(note("Archive", "openprefix"))
                stream.flush()
                daemon.step(1)
                self.assertIn(target, daemon.dirty)
                self.assertEqual(self.hits("openprefix"), [])
                self.assertTrue(self.hits("originalzephyr"))
                stream.write("completedcobalt\n")
            daemon.step(1)
            self.assertTrue(self.hits("completedcobalt"))

    def test_settled_invalid_hits_go_stale_and_rebuild_drops_them(self):
        from search_index import load_roots, open_writer
        from search_watch import Daemon

        target = self.canon / "record.md"
        original = note("Archive", "originalzephyr")
        target.write_text(original)
        stamp = target.stat()
        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            daemon.reconcile()
            target.write_bytes(b"\xff")
            self.scene.write_text("### B33\n\nhalfruby\n")
            daemon.step(1)
            self.assertTrue(self.hits("originalzephyr")[0]["stale"])
            self.assertTrue(self.hits("cinder")[0]["stale"])
            self.assertEqual(self.hits("halfruby"), [])
            target.write_text(original)
            os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            daemon.step(1)
            self.assertFalse(self.hits("originalzephyr")[0]["stale"])
            replacement = self.base / "replacement"
            replacement.write_text("---\ntitle: Incomplete\n---\n")
            replacement.replace(target)
            daemon.step(1)
            self.assertTrue(self.hits("originalzephyr")[0]["stale"])
        self.run_cli("rebuild")
        self.assertEqual(self.hits("originalzephyr"), [])
        self.assertEqual(self.hits("cinder"), [])

    def test_rp_replacement_decode_and_header_metadata(self):
        self.scene.write_bytes(b"---\nlog_day: 2\nscene_id: 13\nscene_part: 1\nlog_dir: headerzircon\n---\n"
                               + beat(31, "inscribed caf\xe9 quartz").encode("latin-1"))
        (self.log / rp_scene.STATE_NAME).write_text("---\nrun: headerfeldspar\n---\n\nstatecitrine\n")
        self.run_cli("rebuild")
        hit, = self.hits("inscribed")
        self.assertIn("caf\ufffd", hit["snippet"])
        self.assertEqual(hit["frontmatter"]["log_dir"], "headerzircon")
        self.assertEqual(self.hits("statecitrine")[0]["frontmatter"], {"run": "headerfeldspar"})
        self.assertEqual(self.hits("headerzircon"), [])
        header, = self.hits("headerfeldspar")
        self.assertEqual(header["path"], rp_scene.STATE_NAME)
        self.assertIn("<mark>headerfeldspar</mark>", header["snippet"])

    def test_search_reports_writer_lock_with_and_without_hits(self):
        process = self.daemon()
        hit, = self.run_cli("search", "ember")["hits"]
        self.assertTrue(hit["writer_running"])
        self.assertTrue(self.run_cli("search", "nomatch")["writer_running"])
        process.terminate()
        process.wait(timeout=5)
        result = self.run_cli("search", "ember")
        self.assertFalse(result["writer_running"])
        self.assertFalse(result["hits"][0]["writer_running"])

    def test_bad_entries_are_reported_and_other_writes_continue(self):
        from search_index import canon_record, load_roots, open_writer, search, status
        from search_watch import Daemon, Inotify

        denied = self.canon / "denied"
        denied.mkdir()
        unwatched = self.canon / "unwatched"
        unwatched.mkdir()
        invalid_name = self.canon / os.fsdecode(b"note-\xe9.md")
        invalid_name.write_text(note("Archive", "oddname"))
        malformed = self.canon / "malformed.md"
        malformed.write_text('---\n{"a": ' + '[' * 3000 + '0' + ']' * 3000 + '}\n---\n')
        good = self.canon / "good.md"
        good.write_text(note("Archive", "healthyinitial"))
        scandir = os.scandir
        original_watch = Inotify.watch

        def scan(path):
            if path == denied:
                raise PermissionError(errno.EACCES, "Permission denied")
            return scandir(path)

        def watch(watcher, path):
            if path == unwatched:
                raise OSError(errno.ENOSPC, "No space left on device")
            return original_watch(watcher, path)

        def parse(path, *args):
            if path == malformed:
                raise RecursionError("parser nesting limit")
            return canon_record(path, *args)

        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            with (patch("search_watch.os.scandir", side_effect=scan), patch.object(Inotify, "watch", watch),
                  patch("search_index.canon_record", side_effect=parse)):
                daemon.reconcile()
            first = status(self.index)
            self.assertEqual(first["skipped_count"], 4)
            self.assertEqual(set(first["skip_reasons"]), {"scandir:EACCES", "watch:ENOSPC", "invalid-filename",
                                                         "parse:RecursionError"})
            self.assertTrue(self.hits("healthyinitial"))
            unwatched.rmdir()
            invalid_name.unlink()
            malformed.write_text(note("Archive", "repairednote"))
            good.write_text(note("Archive", "healthylater"))
            daemon.step(1)
            result = search("healthylater", index=self.index)
            self.assertTrue(result["hits"])
            self.assertEqual(result["skipped_count"], 1)
            self.assertTrue(self.hits("repairednote"))

    def test_rescan_drops_dirty_paths_when_old_close_cannot_arrive(self):
        from search_index import load_roots, open_writer
        from search_watch import Daemon

        target = self.canon / "record.md"
        target.write_text(note("Archive", "beforeforget"))
        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            daemon.reconcile()
            with target.open("w") as stream:
                stream.write(note("Archive", "afterforget"))
                stream.flush()
                daemon.step(1)
                self.assertIn(target, daemon.dirty)
                forget = daemon.watch.forget_tree

                def close_after_forget(path):
                    forget(path)
                    stream.close()

                (self.canon / ".okfignore").write_text("unused\n")
                with patch.object(daemon.watch, "forget_tree", side_effect=close_after_forget):
                    daemon.step(1)
                self.assertNotIn(target, daemon.dirty)
                self.assertTrue(self.hits("afterforget"))

    def test_cached_link_parser_failure_does_not_rollback_new_note(self):
        from search_index import canon_links, load_roots, open_writer, status
        from search_watch import Daemon

        source = self.canon / "source.md"
        source.write_text(note("Archive", "sourceoctagon [hook](./new.md)"))

        def parse(root, resolver, path, body):
            if path == source:
                raise RecursionError("parser nesting limit")
            return canon_links(root, resolver, path, body)

        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            daemon.reconcile()
            (self.canon / "new.md").write_text(note("Archive", "newoctagon"))
            with patch("search_index.canon_links", side_effect=parse):
                daemon.step(1)
            self.assertTrue(self.hits("newoctagon"))
            self.assertTrue(self.hits("sourceoctagon")[0]["stale"])
            self.assertEqual(status(self.index)["skip_reasons"], {"parse:RecursionError": 1})

    def test_names_rank_long_notes_first(self):
        names = (('"Silver Lantern"', "a-long.md"), ("hiddenbeacon", "b-long.md"),
                 ("Stem Compass", "Stem Compass.md"), ("Stem Compass.md", "Stem Compass.md"))
        filler = "unrelated " * 20_000
        (self.canon / "a-long.md").write_text(note("Silver Lantern", filler))
        (self.canon / "b-long.md").write_text(note("Archive", filler).replace(
            "type: concept\n", "type: concept\naliases:\n  - hiddenbeacon\n"))
        (self.canon / "Stem Compass.md").write_text(note("Shelf", filler))
        for n in range(4):
            (self.canon / f"short-{n}.md").write_text(note("Miscellany", "Silver Lantern hiddenbeacon Stem Compass"))
        self.run_cli("rebuild")
        for query, path in names:
            with self.subTest(query=query):
                hit, = self.hits(query, "--kind", "canon", "--limit", "1")
                self.assertEqual(hit["path"], path)
                self.assertIn("<mark>", hit["snippet"])

    def test_dot_directories_are_skipped_at_startup_and_on_moves(self):
        hidden = self.canon / ".backstage"
        hidden.mkdir()
        (hidden / "record.md").write_text(note("Archive", "privateperidot"))
        self.daemon()
        self.assertEqual(self.hits("privateperidot"), [])
        arrived = self.base / "arrived"
        arrived.mkdir()
        (arrived / "record.md").write_text(note("Archive", "privateruby"))
        arrived.rename(self.canon / ".arrived")
        (self.canon / "fence.md").write_text(note("Archive", "indexedfence"))
        self.until(lambda: self.hits("indexedfence"))
        self.assertEqual(self.hits("privateruby"), [])

    def test_service_limits_writer_priority_and_home_writes(self):
        unit = (TOOLS.parent / "templates/asha-search.service").read_text().splitlines()
        self.assertTrue(any(line.startswith("ExecStart=/usr/bin/python3 -B ") for line in unit))
        self.assertTrue({"Nice=10", "IOSchedulingClass=idle", "ProtectHome=read-only", "CacheDirectoryMode=0700",
                         "ReadWritePaths=%C/asha/search"}.issubset(unit))
        import search_index
        self.assertIs(search_index.SearchIndexError.__base__, ValueError)
        self.assertNotIn("IndexError", vars(search_index))

    def test_atomic_save_and_directory_moves(self):
        nested = self.canon / "first" / "deep"
        nested.mkdir(parents=True)
        target = nested / "record.md"
        target.write_text(note("Archive", "beforeword"))
        self.in_process_daemon()
        stamp = target.stat()
        temp = nested / ".write.tmp"
        temp.write_text(note("Archive", "secondword"))
        os.utime(temp, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(stamp.st_size, temp.stat().st_size)
        temp.replace(target)
        after_save = tree_digest(self.canon)
        self.until(lambda: self.hits("secondword"))
        self.assertEqual(after_save, tree_digest(self.canon))
        relocated = self.canon / "moved"
        nested.parent.rename(relocated)
        self.until(lambda: any(h["path"] == "moved/deep/record.md" for h in self.hits("secondword")))
        (relocated / "deep/record.md").write_text(note("Archive", "afterrelocation"))
        self.until(lambda: self.hits("afterrelocation"))
        removed = self.base / "elsewhere"
        relocated.rename(removed)
        self.until(lambda: not self.hits("afterrelocation"))
        removed.rename(self.canon / "returned")
        self.until(lambda: self.hits("afterrelocation"))
        new = self.canon / "fresh" / "deeper"
        new.mkdir(parents=True)
        (new / "tiny.md").write_text(note("Archive", "freshneedle"))
        self.until(lambda: self.hits("freshneedle"))
        (new / "tiny.md").unlink()
        self.until(lambda: not self.hits("freshneedle"))
        moved_root = self.base / "removed-root"
        self.canon.rename(moved_root)
        self.until(lambda: not self.hits("afterrelocation"))
        moved_root.rename(self.canon)
        self.until(lambda: self.hits("afterrelocation"))
        returned = self.canon / "returned/deep/record.md"
        returned.write_text(note("Archive", "finaleventword"))
        os.utime(returned, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        expected = tree_digest(self.canon)
        self.until(lambda: self.hits("finaleventword"))
        self.assertEqual(expected, tree_digest(self.canon))

    def test_links_refresh_with_membership_and_grammar(self):
        self.in_process_daemon()
        source = self.canon / "record.md"
        source.write_text(note("Archive", "inventarium [[Signal]] [hook](./Anchor.md)"))
        standard = self.until(lambda: self.hits("inventarium"))[0]["links"]
        self.assertEqual(standard, {"resolved": [], "unresolved": [{"target": "./Anchor.md", "kind": "broken"}]})
        (self.canon / ".okfconfig").write_text('{"links":"obsidian"}')
        missing = {"target": "Signal", "kind": "broken"}
        self.until(lambda: missing in self.hits("inventarium")[0]["links"]["unresolved"])
        target = self.canon / "Signal.md"
        target.write_text(note("Signal", "beacon"))
        (self.canon / "Anchor.md").write_text(note("Anchor", "anchorstone"))
        self.until(lambda: self.hits("inventarium")[0]["links"]["resolved"] == ["Anchor.md", "Signal.md"])
        target.unlink()
        self.until(lambda: self.hits("inventarium")[0]["links"]["unresolved"] == [missing])
        (self.canon / ".okfignore").write_text("Anchor.md\n")
        excluded = {"target": "./Anchor.md", "kind": "excluded"}
        self.until(lambda: excluded in self.hits("inventarium")[0]["links"]["unresolved"])
        for folder in ("east", "west"):
            sub = self.canon / folder
            sub.mkdir()
            (sub / "Signal.md").write_text(note("Signal", "beacon"))
        ambiguous = {"target": "Signal", "kind": "ambiguous"}
        self.until(lambda: self.hits("inventarium")[0]["links"]["unresolved"] == [excluded, ambiguous])
        (self.canon / ".okfignore").write_text("Anchor.md\nignore\n")
        ignored = self.canon / "ignore"
        ignored.mkdir()
        ghost = {"target": "Ghost", "kind": "broken"}
        source.write_text(note("Archive", "inventarium [[Ghost]]"))
        self.until(lambda: self.hits("inventarium")[0]["links"]["unresolved"] == [ghost])
        (ignored / "Ghost.md").write_text(note("Ghost", "ghostoctagon"))
        self.until(lambda: self.hits("inventarium")[0]["links"]["unresolved"] == [{**ghost, "kind": "excluded"}])
        source.write_text(note("Archive", "freshinventarium [[Ghost]]"))
        os.utime(source, ns=(1_000_000_000, 1_000_000_000))
        expected = tree_digest(self.canon)
        self.until(lambda: self.hits("freshinventarium"))
        self.assertEqual(expected, tree_digest(self.canon))

    def test_second_writer_and_rebuild_lose_lock(self):
        self.daemon()
        before = self.run_cli("status")["last_write"]
        for command in ("watch", "rebuild"):
            self.assertIn("already running", self.run_cli(command, ok=False)["error"])
        self.assertEqual(self.run_cli("status")["last_write"], before)

    def test_reader_snapshot_does_not_hold_writer(self):
        from search_index import open_reader

        self.daemon()
        with open_reader(self.index) as db:
            db.execute("BEGIN")
            before = db.execute("SELECT count(*) FROM records").fetchone()[0]
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM records")
            (self.canon / "note.md").write_text(note("Archive", "concurrentstone"))
            self.until(lambda: self.hits("concurrentstone"))
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone()[0], before)
            db.rollback()
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone()[0], before + 1)

    def test_schema_rebuild_and_stat_reconcile(self):
        from search_index import SCHEMA_VERSION

        self.run_cli("rebuild")
        before = self.run_cli("status")
        self.assertFalse(before["daemon_running"])
        with closing(sqlite3.connect(self.index)) as db:
            db.execute("ALTER TABLE records ADD COLUMN obsolete")
            db.execute("PRAGMA user_version = 0")
        self.assertIn("schema", self.run_cli("search", "ember", ok=False)["error"])
        self.scene.write_text(beat(31, "aftermismatch"))
        self.daemon()
        self.assertTrue(self.hits("aftermismatch"))
        self.assertEqual(self.hits("ember"), [])
        self.assertEqual(self.run_cli("status")["schema_version"], SCHEMA_VERSION)
        with closing(sqlite3.connect(self.index)) as db:
            self.assertNotIn("obsolete", [row[1] for row in db.execute("PRAGMA table_info(records)")])

    def test_writer_refuses_source_and_foreign_databases(self):
        source_index = self.canon / "unsafe.sqlite3"
        self.assertIn("indexed root", self.run_cli("rebuild", ok=False, index=source_index)["error"])
        self.assertFalse(source_index.exists())
        foreign = self.base / "foreign.sqlite3"
        with closing(sqlite3.connect(foreign)) as db:
            db.execute("CREATE TABLE personal(info TEXT)")
        original = foreign.read_bytes()
        self.assertIn("search index", self.run_cli("rebuild", ok=False, index=foreign)["error"])
        self.assertEqual(original, foreign.read_bytes())

    def test_completed_concept_without_final_newline(self):
        source = self.canon / "record.md"
        source.write_text(note("Archive", "lastlineopal").rstrip("\n"))
        self.run_cli("rebuild")
        self.assertTrue(self.hits("lastlineopal"))

    def test_long_query_marks_matches_without_building_snippets_for_every_candidate(self):
        terms = " ".join(f"field{n}" for n in range(400))
        for n in range(12):
            (self.canon / f"record-{n}.md").write_text(note("Archive", (terms + "\n") * 15))
        self.run_cli("rebuild")
        hits = self.hits(terms, "--limit", "2")
        self.assertEqual(len(hits), 2)
        self.assertIn("<mark>field", hits[0]["snippet"])
        self.assertEqual(hits[0]["snippet"].count("<mark>"), hits[0]["snippet"].count("</mark>"))
        self.assertLess(len(hits[0]["snippet"]), 1000)

    def test_settled_part_with_no_live_beats_replaces_previous_text(self):
        from search_records import rp_gate

        self.daemon()
        block = rp_gate.struck_block(beat(31, "sealedcitrine"), "0123456789abcdef", 31, 1, "test", "2026-01-01")
        self.scene.write_text("---\nlog_day: 2\nscene_id: 13\nscene_part: 1\n---\n" + block)
        self.until(lambda: not self.hits("ember"))
        self.assertEqual(self.hits("sealedcitrine"), [])
        self.assertEqual(self.run_cli("status")["record_counts"]["rp"], 1)

    def test_reconcile_skips_unchanged_files_and_rebuild_rolls_back(self):
        from search_index import load_roots, open_writer, read_stable
        from search_watch import Daemon

        target = self.canon / "record.md"
        target.write_text(note("Archive", "firstversionopal"))
        self.run_cli("rebuild")
        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            with patch("search_index.read_stable", wraps=read_stable) as read:
                daemon.reconcile()
                read.assert_not_called()
            target.write_text(note("Archive", "secondversionopal"))

            def interrupt(path, observed):
                if path == self.scene:
                    raise RuntimeError("interrupted")
                return read_stable(path, observed)

            with patch("search_index.read_stable", side_effect=interrupt):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    daemon.reconcile(force=True)
            self.assertTrue(self.hits("firstversionopal"))
            self.assertEqual(self.hits("secondversionopal"), [])
        self.run_cli("rebuild")
        self.assertTrue(self.hits("secondversionopal"))

    def test_no_symlink_scope_expansion_or_bad_link_crash(self):
        source = self.canon / "record.md"
        source.write_text(note("Archive", "leadneedle [loop](./loop.md)"))
        (self.canon / "loop.md").symlink_to("loop.md")
        self.daemon()
        self.assertEqual(self.hits("leadneedle")[0]["links"]["unresolved"], [{"target": "./loop.md", "kind": "broken"}])
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "record.md").write_text(note("Archive", "externalscope"))
        linked = self.canon / "linked"
        linked.mkdir()
        (linked / "record.md").write_text(note("Archive", "beforelink"))
        self.until(lambda: self.hits("beforelink"))
        # Replace a watched directory with a symlink while old file events are queued.
        (linked / "record.md").write_text(note("Archive", "intermediate"))
        linked.rename(self.base / "former")
        linked.symlink_to(outside, target_is_directory=True)
        self.until(lambda: not self.hits("beforelink"))
        self.assertEqual(self.hits("externalscope"), [])

    def test_open_descriptor_must_match_expected_path(self):
        from search_index import read_stable
        from search_records import IncompleteRecord

        folder = self.base / "outside"
        folder.mkdir()
        (folder / "record.md").write_text(note("Archive", "outsideoctagon"))
        alias = self.canon / "alias"
        alias.symlink_to(folder, target_is_directory=True)
        path = alias / "record.md"
        with self.assertRaisesRegex(IncompleteRecord, "opened path differs"):
            read_stable(path, path.lstat())

    def test_bad_ignore_blocks_bundle_and_recovers(self):
        from search_index import read_stable

        rules = self.canon / ".okfignore"
        rules.write_text("private/\n")
        private = self.canon / "private"
        private.mkdir()
        (private / "note.md").write_text(note("Restricted", "privatesaffron"))
        (self.canon / "open.md").write_text(note("Public", "publiccumin"))

        def unreadable(path, observed):
            if path == rules:
                raise PermissionError(errno.EACCES, "fixture")
            return read_stable(path, observed)

        with patch("search_index.read_stable", side_effect=unreadable):
            self.in_process_daemon()
        self.assertEqual(self.hits("publiccumin privatesaffron"), [])
        self.assertEqual(self.run_cli("status")["failure_count"], 1)
        rules.write_text("private/\n")
        self.until(lambda: self.hits("publiccumin"))
        rules.unlink()
        target = self.base / "ignore.txt"
        target.write_text("private/\n")
        rules.symlink_to(target)
        self.until(lambda: self.run_cli("status")["skip_reasons"].get("rules:ELOOP"))
        self.assertEqual(self.hits("publiccumin privatesaffron"), [])
        rules.unlink()
        rules.write_text("private/\n")
        self.until(lambda: self.hits("publiccumin"))
        self.assertEqual(self.run_cli("status")["out_of_scope_count"], 1)

    def test_parent_attribute_rechecks_skipped_descendant(self):
        from search_index import read_stable
        from search_watch import ATTRIB, ISDIR, Event

        parent = self.canon / "parent"
        parent.mkdir()
        child = parent / "note.md"
        child.write_text(note("Archive", "recoveredthyme"))

        def unreadable(path, observed):
            if path == child:
                raise PermissionError(errno.EACCES, "fixture")
            return read_stable(path, observed)

        with patch("search_index.read_stable", side_effect=unreadable):
            self.in_process_daemon()
        self.assertEqual(self.hits("recoveredthyme"), [])
        self.local_daemon.apply([Event(parent, ATTRIB | ISDIR)])
        self.assertTrue(self.hits("recoveredthyme"))
        self.assertEqual(self.run_cli("status")["failure_count"], 0)

    def test_per_file_read_failure_keeps_previous_record_and_publishes_other_file(self):
        from search_index import read_stable

        failing = self.canon / "failing.md"
        healthy = self.canon / "healthy.md"
        failing.write_text(note("Archive", "oldlavender"))
        self.in_process_daemon()

        def unreadable(path, observed):
            if path == failing:
                raise PermissionError(errno.EACCES, "fixture")
            return read_stable(path, observed)

        failing.write_text(note("Archive", "newlavender"))
        healthy.write_text(note("Archive", "healthyrosemary"))
        with patch("search_index.read_stable", side_effect=unreadable):
            self.local_daemon.step(1)
        self.assertTrue(self.hits("oldlavender")[0]["stale"])
        self.assertFalse(self.hits("newlavender"))
        self.assertTrue(self.hits("healthyrosemary"))
        result = self.run_cli("status")
        self.assertEqual(result["skip_reasons"], {"read:EACCES": 1})
        self.assertEqual(result["failure_count"], 1)
        self.assertEqual(result["out_of_scope_count"], 0)

    def test_only_dependent_links_refresh_on_membership_change(self):
        from search_index import canon_links

        related = self.canon / "related.md"
        innocent = self.canon / "innocent.md"
        related.write_text(note("Archive", "relatedbasil [missing](./target.md)"))
        innocent.write_text(note("Archive", "innocentmint [other](./something.md)"))
        self.in_process_daemon()
        (self.canon / "target.md").write_text(note("Archive", "targetoregano"))
        with patch("search_index.canon_links", wraps=canon_links) as relink:
            self.local_daemon.step(1)
        self.assertEqual([call.args[2] for call in relink.call_args_list], [related])
        self.assertEqual(self.hits("relatedbasil")[0]["links"]["resolved"], ["target.md"])

    def test_query_limit_and_snippet_favors_distinct_evidence(self):
        from search_index import MAX_QUERY_TERMS, match_expression

        path = self.canon / "archive.md"
        path.write_text(note("Archive", "the " + "filler " * 120 + "the cobalt instrument"))
        self.run_cli("rebuild")
        hit, = self.hits("the cobalt instrument", "--kind", "canon")
        self.assertIn("<mark>cobalt</mark>", hit["snippet"])
        query = " ".join(f"field{i}" for i in range(MAX_QUERY_TERMS * 3))
        self.assertEqual(len(match_expression(query).split(" OR ")), MAX_QUERY_TERMS)

    def test_bundle_controls_do_not_read_outside_root(self):
        (self.canon / "record.md").write_text(note("Archive", "inventarium [[Signal]]"))
        elsewhere = self.base / "settings.json"
        elsewhere.write_text('{"links":"obsidian"}')
        (self.canon / ".okfconfig").symlink_to(elsewhere)
        self.run_cli("rebuild")
        self.assertEqual(self.hits("inventarium")[0]["links"]["unresolved"], [])
        self.assertEqual(self.run_cli("status")["skipped_count"], 1)

    def test_event_after_startup_read(self):
        from search_index import load_roots, open_writer, read_stable
        from search_watch import Daemon

        changed = False

        def read(path, *args):
            nonlocal changed
            captured = read_stable(path, *args)
            if path == self.scene and not changed:
                changed = True
                self.scene.write_text(beat(31, "startedafterread"))
            return captured

        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            with patch("search_index.read_stable", side_effect=read):
                daemon.reconcile()
            self.assertTrue(changed)
            daemon.step(1)
            self.assertTrue(self.hits("startedafterread"))

    def test_overflow_restores_inventory_and_watches(self):
        from search_index import load_roots, open_writer
        from search_watch import Daemon, Event, OVERFLOW

        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as daemon:
            daemon.reconcile()
            self.scene.unlink()
            new = self.canon / "unseen"
            new.mkdir()
            target = new / "record.md"
            target.write_text(note("Archive", "lostevent"))
            daemon.apply([Event(None, OVERFLOW)])
            self.assertTrue(self.hits("lostevent"))
            self.assertEqual(self.hits("ember"), [])
            target.write_text(note("Archive", "renewedwatch"))
            daemon.step(1)
            self.assertTrue(self.hits("renewedwatch"))


if __name__ == "__main__":
    unittest.main()
