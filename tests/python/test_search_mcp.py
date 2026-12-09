"""Read-only MCP contract against a real writer and a private index."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tests.python.test_search_daemon import TOOLS, beat, note, rp_scene, tree_digest

from search_index import load_roots, open_writer, update_record
from search_watch import Daemon, run_writer


class SearchMcpTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.lore = self.base / "lore"
        self.log = self.base / "campaign/log"
        self.lore.mkdir()
        self.log.mkdir(parents=True)
        self.config = self.base / "search.json"
        self.index = self.base / "cache/search.sqlite3"
        self.entries = [
            {"name": "lore", "kind": "canon", "path": str(self.lore)},
            {"name": "run", "kind": "rp", "path": str(self.log)},
        ]
        self.configure()
        self.record = self.lore / "record.md"
        self.record.write_text(note("Archive", "oldnectar [missing](./absent.md)"))
        self.scene = self.log / rp_scene.scene_name(2, 1, 1)
        self.scene.write_text(beat(4, "old lantern") + beat(7, "future lantern"))
        self.rebuild()

    def configure(self):
        self.config.write_text(json.dumps({"roots": self.entries}))

    def rebuild(self):
        run_writer(load_roots(self.config), self.index, rebuild=True)

    def reader(self):
        from search_mcp import SearchTools

        return SearchTools(self.config, self.index)

    def test_reader_sees_one_publication_during_writer_transaction(self):
        reader = self.reader()
        old = reader.search(text="oldnectar")
        roots = load_roots(self.config)
        with open_writer(self.index, roots) as db, Daemon(roots, db) as writer:
            writer.reconcile()
            self.record.write_text(note("Archive", "newnectar"))
            db.execute("BEGIN IMMEDIATE")
            update_record(db, writer.rules["lore"], self.record, writer.resolvers["lore"])
            before = reader.search(text="oldnectar")
            self.assertTrue(before["writer_running"])
            self.assertEqual(before["last_write"], old["last_write"])
            self.assertEqual(len(before["hits"]), 1)
            self.assertEqual(reader.search(text="newnectar")["hits"], [])
            writer.publish_summary(True)
            db.commit()
            after = reader.search(text="newnectar")
            self.assertEqual(len(after["hits"]), 1)
            self.assertNotEqual(after["last_write"], old["last_write"])

    def test_writer_absent_uses_last_publication_without_writes(self):
        reader = self.reader()
        before = tree_digest(self.base)
        result = reader.search(text="oldnectar")
        self.assertEqual(len(result["hits"]), 1)
        self.assertFalse(result["writer_running"])
        self.assertTrue(result["last_write"])
        self.assertEqual(tree_digest(self.base), before)

    def test_writer_waits_for_published_reader_shared_lock(self):
        from search_index import fcntl
        from search_lookup import published_reader

        blocked = threading.Event()
        real_flock = fcntl.flock

        def observe_contention(handle, operation):
            try:
                return real_flock(handle, operation)
            except BlockingIOError:
                if operation == fcntl.LOCK_EX | fcntl.LOCK_NB:
                    blocked.set()
                raise

        with ThreadPoolExecutor(max_workers=1) as executor, patch.object(fcntl, "flock", observe_contention):
            with published_reader(self.index):
                rebuild = executor.submit(self.rebuild)
                self.assertTrue(blocked.wait(2), "writer did not contend with the shared lock")
            rebuild.result(timeout=3)
        self.assertTrue(self.reader().search(text="oldnectar")["hits"])

    def test_missing_wal_shared_memory_requires_writer_recovery(self):
        from search_index import SearchIndexError

        wal = self.index.with_name(self.index.name + "-wal")
        shm = self.index.with_name(self.index.name + "-shm")
        with open_writer(self.index, load_roots(self.config)) as db:
            db.execute("PRAGMA user_version = 999")
            saved_wal = wal.read_bytes()
        self.assertTrue(saved_wal)
        wal.write_bytes(saved_wal)
        shm.unlink(missing_ok=True)
        before = tree_digest(self.base)
        with self.assertRaisesRegex(SearchIndexError, "WAL recovery"):
            self.reader().search(text="oldnectar")
        self.assertEqual(tree_digest(self.base), before)

    def test_schema_reset_requires_compatible_publication(self):
        from search_index import SearchIndexError

        reader = self.reader()
        with closing(sqlite3.connect(self.index)) as db:
            db.execute("PRAGMA user_version = 999")
        with self.assertRaisesRegex(SearchIndexError, "schema"):
            reader.search(text="oldnectar")
        with open_writer(self.index, load_roots(self.config)):
            with self.assertRaisesRegex(SearchIndexError, "reconcile"):
                reader.search(text="oldnectar")
        self.rebuild()
        self.assertEqual(len(reader.search(text="oldnectar")["hits"]), 1)

    def test_deleted_index_does_not_get_recreated_by_reader(self):
        from search_index import SearchIndexError

        reader = self.reader()
        self.index.unlink()
        before = tree_digest(self.base)
        with self.assertRaisesRegex(SearchIndexError, "unavailable"):
            reader.recent(campaign="campaign")
        self.assertEqual(tree_digest(self.base), before)
        self.rebuild()
        self.assertTrue(reader.recent(campaign="campaign")["hits"])

    def test_removed_or_replaced_root_cannot_be_queried(self):
        reader = self.reader()
        first = self.entries.pop(0)
        self.configure()
        self.assertFalse(reader.search(text="oldnectar")["hits"])
        with self.assertRaisesRegex(ValueError, "configured"):
            reader.read(root="lore", path="record.md")
        self.entries.append(dict(first, path=str(self.log)))
        self.configure()
        self.assertFalse(reader.search(text="oldnectar")["hits"])
        with self.assertRaisesRegex(ValueError, "configured"):
            reader.read(root="lore", path="record.md")
        self.entries.pop(0)
        self.configure()
        self.assertFalse(reader.recent(campaign="campaign")["hits"])
        with self.assertRaisesRegex(ValueError, "configured"):
            reader.read(campaign="campaign", start=1, end=9)

    def test_recent_and_range_mask_actual_beats_and_preserve_quotes(self):
        older = self.log / rp_scene.scene_name(9, 7, 1)
        older.write_text(beat(1, "past lantern"))
        self.rebuild()
        reader = self.reader()
        hits = reader.recent(campaign="campaign", before=7)["hits"]
        self.assertEqual([hit["beat_range"] for hit in hits], [[4, 4], [1, 1]])
        self.assertFalse(reader.search(text="future", campaign="campaign", before=7)["hits"])
        self.assertTrue(reader.search(text="old", campaign="campaign", before=7)["hits"])
        result = reader.read(campaign="campaign", start=1, end=6)
        self.assertEqual([p["beats"] for p in result["parts"]], [[1], [4]])
        self.assertIn("old lantern", result["parts"][1]["text"].splitlines())
        self.assertNotIn("future lantern", json.dumps(result))
        self.assertEqual(reader.read(root="run", path=self.scene.name)["parts"][0]["beats"], [4, 7])

    def test_read_restricts_paths_and_pages_a_pinned_publication(self):
        reader = self.reader()
        for path in ("../lore/record.md", str(self.record), "./record.md", "dir//record.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                reader.read(root="lore", path=path)
        self.record.write_text(note("Archive", "α" * 10000 + "\nclosing line"))
        self.rebuild()
        results = [reader.read(root="lore", path="record.md")]
        while results[-1]["continuation"]:
            results.append(reader.read(**results[-1]["continuation"]))
        self.assertGreater(len(results), 1)
        received = "".join(part["text"] for page in results for part in page["parts"])
        self.assertEqual(received, self.record.read_text())
        cursor = results[0]["continuation"]
        self.record.write_text(note("Archive", "changed"))
        self.rebuild()
        with self.assertRaisesRegex(ValueError, "restart"):
            reader.read(**cursor)

    def test_one_hop_canon_read_and_current_ignore_scope(self):
        target = self.lore / "target.md"
        target.write_text(note("Procedure", "The brass token must be returned before dawn."))
        self.record.write_text(note("Archive", "cluealmond [spelled out](./target.md)"))
        self.rebuild()
        reader = self.reader()
        hit, = reader.search(text="cluealmond", kind="canon", project=str(self.base))["hits"]
        self.assertEqual(hit["links"]["resolved"], ["target.md"])
        linked, = reader.read(root=hit["root"], path=hit["links"]["resolved"][0])["parts"]
        self.assertIn("The brass token must be returned before dawn.", linked["text"].splitlines())
        self.assertEqual(linked["file"], str(target))
        (self.lore / ".okfignore").write_text("target.md\n")
        self.assertFalse(reader.search(text="brass", kind="canon")["hits"])
        self.assertFalse(reader.read(root="lore", path="target.md")["parts"])
        self.assertFalse(reader.search(text="cluealmond")["hits"][0]["links"]["resolved"])

    def test_read_continuation_streams_scene_ranges_without_repeating_beats(self):
        data = [beat(number, "An exact line.") for number in range(1, 16)]
        self.scene.write_text("".join(data))
        self.rebuild()
        reader = self.reader()
        result = reader.read(campaign="campaign", start=1, end=15)
        collected = [part["beats"][0] for part in result["parts"]]
        while result["continuation"]:
            result = reader.read(**result["continuation"])
            collected.extend(part["beats"][0] for part in result["parts"])
        self.assertEqual(collected, list(range(1, 16)))

    def test_range_read_honors_before_as_an_exclusive_cutoff(self):
        # The lookup agents pass the same exclusive cutoff to every call.
        self.scene.write_text("".join(beat(number, f"line {number}") for number in range(1, 21)))
        self.rebuild()
        reader = self.reader()

        def pages(**selectors):
            result = reader.read(campaign="campaign", **selectors)
            found = [result]
            while result["continuation"]:
                self.assertEqual(result["continuation"]["before"], selectors["before"])
                result = reader.read(**result["continuation"])
                found.append(result)
            beats = [part["beats"][0] for page in found for part in page["parts"]]
            return found, beats, json.dumps(found)

        found, beats, text = pages(start=2, end=20, before=14)
        self.assertGreater(len(found), 1)  # more than one page: the cursor carries the cutoff
        self.assertEqual(beats, list(range(2, 14)))
        self.assertNotIn("line 14", text)
        _, beats, _ = pages(start=3, end=5, before=14)
        self.assertEqual(beats, [3, 4, 5])
        # Nothing is eligible when the whole range lies at or after the cutoff.
        self.assertEqual(reader.read(campaign="campaign", start=14, end=18, before=14)["parts"], [])
        with self.assertRaisesRegex(ValueError, "before must be an integer"):
            reader.read(campaign="campaign", start=3, end=12, before=0)
        cursor = found[0]["continuation"]
        for changed in ({"before": 15}, {"before": None}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "restart"):
                reader.read(**{**cursor, **changed})

    def test_pipe_discovery_bounded_results_errors_and_recovery(self):
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "read", "arguments": {
                "root": "lore", "path": "../elsewhere.md"}}},
            {"id": 4, "method": "tools/call", "params": {"name": "search", "arguments": {"text": "oldnectar"}}},
        ]
        wire = b"".join(json.dumps(dict(req, jsonrpc="2.0")).encode() + b"\n" for req in requests)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        run = subprocess.run(
            [sys.executable, "-B", str(TOOLS / "search_mcp.py"), "--config", str(self.config),
             "--index", str(self.index)], input=wire, capture_output=True, env=env, check=True, timeout=8)
        messages = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([m["id"] for m in messages], [1, 2, 3, 4])
        self.assertEqual({tool["name"] for tool in messages[1]["result"]["tools"]}, {"search", "recent", "read"})
        self.assertTrue(messages[2]["result"]["isError"])
        hit, = json.loads(messages[3]["result"]["content"][0]["text"])["hits"]
        self.assertEqual(hit["path"], "record.md")
        self.assertEqual(hit["links"]["unresolved"], [{"target": "./absent.md", "kind": "broken"}])
        self.assertLess(max(map(len, run.stdout.splitlines())), 32768)
