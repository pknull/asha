"""Scene storage through the same CLI used by the RP commands."""
import concurrent.futures
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_rp_rotation import rp_gate
import migrate_scene_logs

TOOLS = Path(__file__).resolve().parents[2] / "plugins/rp/tools"
LOG = "Work/rp/sample/log"
STATE = f"{LOG}/campaign-state.md"
MARKER = "Work/markers/rp-active"


def draft(at, place, day=1):
    return f"The latch clicks.\n\nScene: Day {day}, ~{at}, quiet | Place: {place} | Location: at the hinges | Present: None"


class SceneFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / LOG).mkdir(parents=True)
        (self.root / STATE).write_text(
            f'---\nlog_dir: "{LOG}"\ncurrentDate: "Day 1"\nscene:\n  time: "08:00"\n'
            'run:\n  body: {}\n---\n\n# Standing state\n')

    def cli(self, *args, ok=True, script="rp_gate.py"):
        done = subprocess.run([sys.executable, str(TOOLS / script), *args, "--project-dir", str(self.root)],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode == 0, ok, done.stderr + done.stdout)
        return json.loads(done.stdout) if done.stdout else None

    def start(self):
        return self.cli("rotate", "--start", "--session-file", STATE, "--day", "1", "--no-log")["path"]

    def files(self, number, at="08:00", place="Depot, Office", day=1, delta="", extra=""):
        visible = draft(at, place, day)
        turn = (f"KEEPER_INPUT:\nListen.\n\nDRAFT:\n{visible}\n\nGM_SPAWN_LOG:\nnone\n\n"
                f'SOURCE_LOG:\npriced_stake_touched: false\n\nSCENE_STATE_DELTA:\nscene.time: "{at}"\n'
                f'currentDate: "Day {day}"\n{delta}\n')
        beat = f"### B{number} — Day {day}\n\n{extra}{visible}\n"
        for name, content in (("turn", turn), ("beat", beat)):
            (self.root / f"{name}{number}.md").write_text(content)
        return turn, beat

    def ship(self, path, number, *flags, ok=True):
        return self.cli("ship", "--session-file", path, "--turn-file", str(self.root / f"turn{number}.md"),
                        "--append-file", str(self.root / f"beat{number}.md"), "--no-log", *flags, ok=ok)

    def close(self, path, end, *, ok=True, token=None):
        token = token or self.cli("session")["session_token"]
        return self.cli("close", "--session-file", path, "--append-file", str(end), "--session-token", token, ok=ok)

    def test_state_caps_and_beat_pointer_are_linted_and_replacement_is_current(self):
        path = self.start()
        self.files(1, delta='run.body.hand: "sore (B1)"\nscene.power_method: "oath (B1)"')
        self.ship(path, 1)
        self.files(2, delta='run.body.hand: "mending (B2)"\nscene.power_method: "permission (B2)"')
        self.ship(path, 2)
        self.assertIn('mending (B2)', (self.root / STATE).read_text())
        self.assertNotIn('sore (B1)', (self.root / STATE).read_text())
        self.assertNotIn('oath (B1)', (self.root / STATE).read_text())
        log_text = (self.root / path).read_text()
        self.assertNotIn('run:', log_text)
        self.assertIn('run.body.hand: "sore (B1)"', log_text)
        self.assertIn('scene.power_method: "permission (B2)"', log_text)
        self.files(3, delta='run.body.hand: "' + 'é' * 260 + ' (B3)"\nscene.power_method: permission')
        checked = self.cli("check", "--turn-file", str(self.root / "turn3.md"), "--no-log")
        self.assertIn("state_entry_size", [item["check"] for item in checked["lint"]["findings"]])
        self.assertIn("state_beat_pointer", [item["check"] for item in checked["lint"]["findings"]])
        before = (self.root / STATE).read_bytes()
        self.ship(path, 3, ok=False)
        self.assertEqual((self.root / STATE).read_bytes(), before)
        (self.root / STATE).write_bytes(before + b"x" * 17000)
        checked = self.cli("check", "--turn-file", str(self.root / "turn2.md"), "--no-log")
        self.assertIn("state_header_size", [item["check"] for item in checked["lint"]["findings"]])

    def test_place_time_size_and_daily_summary(self):
        path = self.start()
        token = self.cli("session")["session_token"]
        plan = self.root / "plan.md"
        plan.write_text("## Day Plan: Day 1\n\nCount the sealed crates.\n")
        args = ("plan", "--session-file", path, "--session-token", token, "--append-file", str(plan))
        self.assertEqual(self.cli(*args)["action"], "written")
        self.assertEqual(self.cli(*args)["action"], "already_written")
        self.files(1, extra="A sentence. " * 5000 + "\n\n")
        self.ship(path, 1)
        self.files(2, "08:29", extra="Another sentence. " * 3000 + "\n\n")
        part = self.ship(path, 2)
        self.assertEqual(part["transition"], "part")
        self.assertNotEqual(part["path"], path)
        self.assertEqual(self.cli("summary")["days"], [])
        self.files(3, "08:59")
        scene = self.ship(part["path"], 3)
        self.assertEqual(scene["transition"], "scene")
        self.files(4, "09:00", "Depot, Yard")
        move = self.ship(scene["path"], 4)
        self.assertEqual(move["transition"], "scene")
        self.files(5, "09:00", "Depot, Yard", day=2)
        self.ship(move["path"], 5)
        day = self.cli("summary")["days"][0]
        self.assertEqual(sum(span["beats"] for span in day["beat_ranges"]), 4)
        self.assertEqual(len(day["plans"]), 1)
        summary = self.root / "summary.md"
        summary.write_text("## Day 1\n\nThe door opened (B1). By B4 the yard was quiet.\n")
        self.assertEqual(self.cli("summary", "--day", "1", "--publish", str(summary))["action"], "published")
        self.assertEqual(self.cli("session")["resume"]["last_beat"], "5")

    def test_midnight_under_threshold_keeps_scene_id_and_closes_the_day(self):
        path = self.start()
        self.files(1, "23:55")
        self.ship(path, 1)
        self.files(2, "00:10", "depot,  OFFICE", day=2)
        moved = self.ship(path, 2)
        self.assertEqual(moved["transition"], "part")
        self.assertTrue(moved["day_changed"])
        data = rp_gate.read_frontmatter(self.root / moved["path"])
        self.assertEqual((data["log_day"], data["scene_id"], data["scene_part"]), (2, 1, 2))
        self.assertEqual(self.cli("summary")["days"][0]["day"], 1)

    def test_place_format_is_required_in_turn_and_logged_beat(self):
        path = self.start()
        self.files(1, place="unstructured description")
        checked = self.cli("check", "--turn-file", str(self.root / "turn1.md"), "--no-log")
        self.assertIn("anchor_place", [item["check"] for item in checked["lint"]["findings"]])
        self.ship(path, 1, ok=False)
        self.files(1)
        beat = self.root / "beat1.md"
        beat.write_text(beat.read_text().replace("Depot, Office", "Depot, Yard"))
        self.ship(path, 1, ok=False)

    def test_preview_pending_review_and_stale_close(self):
        path = self.start()
        self.files(1)
        self.ship(path, 1)
        self.files(2, "08:01", delta='run.body.hand: "sore (B2)"')
        provisional = self.ship(path, 2, "--provisional", "--max-rewrites", "2")
        self.files(3, "08:31")
        self.ship(path, 3, ok=False)
        end = self.root / "end.md"
        end.write_text("## END\n\nThe door stays shut.\n")
        self.close(path, end, ok=False)
        self.cli("settle", "--key", provisional["key"], "--verdict", "struck", "--no-log")
        self.assertNotIn("sore (B2)", (self.root / STATE).read_text())
        before = (self.root / path).read_bytes()
        self.cli("rotate", "--session-file", path, "--turn-file", str(self.root / "turn3.md"), "--no-log")
        self.assertEqual((self.root / path).read_bytes(), before)
        moved = self.ship(path, 3)["path"]
        self.assertNotEqual(moved, path)
        self.close(path, end, ok=False)
        self.close(moved, end)
        self.assertFalse((self.root / MARKER).exists())
        self.assertEqual((self.root / moved).read_text().count("## END"), 1)

    def test_stale_close_cannot_end_new_session_reusing_same_part(self):
        path = self.start()
        first = self.cli("session")["session_token"]
        end = self.root / "end.md"
        end.write_text("## END\n\nThe lamps dim.\n")
        self.close(path, end, token=first)
        self.assertEqual(self.close(path, end, token=first)["action"], "already_closed")
        self.assertEqual(self.start(), path)
        self.close(path, end, token=first, ok=False)
        self.assertTrue((self.root / MARKER).exists())
        self.assertEqual((self.root / path).read_text().count("## END"), 1)

    def test_concurrent_split_retry_and_struck_stash_publish_once(self):
        path = self.start()
        self.files(1)
        self.ship(path, 1)
        self.files(2, "08:30")
        self.cli("strike", "--session-file", path, "--turn-file", str(self.root / "turn2.md"),
                 "--attempt", "1", "--beat", "2", "--reason", "test ruling", "--no-log")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.ship(path, 2), range(2)))
        self.assertEqual({result["action"] for result in results}, {"shipped", "already_shipped"})
        moved = results[0]["path"]
        self.assertEqual(moved, results[1]["path"])
        text = (self.root / moved).read_text()
        self.assertEqual(text.count("> [!struck]"), 1)
        self.assertEqual(text.count("### B2"), 1)
        self.assertEqual(self.cli("session")["resume"]["beats_today"], 2)
        self.assertFalse(list((self.root / rp_gate.STRIKE_DIR).glob("*.json")))

    def test_settle_retry_after_interrupted_receipt_recovers_corrected_state(self):
        path = self.start()
        self.files(1)
        self.ship(path, 1)
        self.files(2, "08:01", delta='run.body.hand: "sore (B2)"')
        sent = self.ship(path, 2, "--provisional", "--max-rewrites", "2")
        real = rp_gate._write_atomic

        def interrupt(target, data):
            if target.name == "settled.json":
                raise OSError("interrupted before receipt")
            real(target, data)

        with mock.patch.object(rp_gate, "_write_atomic", side_effect=interrupt):
            with self.assertRaises(OSError):
                rp_gate.settle(self.root, sent["key"], verdict="soft", delta_text='run.body.hand: "tender (B2)"')
        settled = self.cli("settle", "--key", sent["key"], "--verdict", "soft", "--no-log")
        self.assertEqual(settled["action"], "already")
        self.assertIn('tender (B2)', (self.root / STATE).read_text())
        self.assertNotIn('sore (B2)', (self.root / STATE).read_text())
        log_text = (self.root / path).read_text()
        self.assertEqual(log_text.count("### B2"), 1)
        self.assertIn('run.body.hand: "tender (B2)"', log_text)

    def test_interrupted_split_rolls_forward_before_resume_and_retry(self):
        path = self.start()
        self.files(1)
        self.ship(path, 1)
        turn, beat = self.files(2, "09:00")
        real_write = rp_gate._write_atomic

        def interrupt(target, data):
            if target == self.root / STATE:
                raise OSError("interrupted before publishing state")
            real_write(target, data)

        with mock.patch.object(rp_gate, "_write_atomic", side_effect=interrupt):
            with self.assertRaises(OSError):
                rp_gate.ship(self.root, path, turn_text=turn, append_text=beat, log=False)
        resumed = self.cli("session")
        self.assertEqual(resumed["resume"]["last_beat"], "2")
        self.assertEqual(resumed["session_files"][0], path)
        self.assertEqual(self.ship(path, 2)["action"], "already_shipped")
        self.files(3, "09:01")
        self.ship(path, 3, ok=False)

    def test_migration_dry_run_active_session_and_exact_beat_bytes(self):
        state = (self.root / STATE).read_bytes()
        (self.root / STATE).unlink()
        old = self.root / LOG / "day-0001.md"
        b1 = b"### B1 \xe2\x80\x94 first\r\n\r\nScene: Day 1, ~08:00 | Location: Depot, Office | Present: None\r\n"
        b2 = b"### B2 \xe2\x80\x94 second\r\n\r\nScene: Day 1, ~08:30 | Location: Depot, Office | Present: None\r\n"
        raw = state.replace(b"  body: {}", b'  body:\n    hand: "old (B1); sore (B2)"') + b1 + b2
        old.write_bytes(raw)
        args = ("--log-dir", LOG)
        dry = self.cli(*args, script="migrate_scene_logs.py")
        self.assertEqual((dry["scenes"], dry["beats_in"]), (2, 2))
        self.assertEqual(old.read_bytes(), raw)
        (self.root / MARKER).parent.mkdir(parents=True)
        (self.root / MARKER).write_text(f"session_file: {LOG}/{old.name}\n")
        self.cli(*args, "--apply", ok=False, script="migrate_scene_logs.py")
        (self.root / MARKER).unlink()
        applied = self.cli(*args, "--apply", script="migrate_scene_logs.py")
        self.assertTrue(applied["byte_identical"])
        self.assertEqual(applied["beats_out"], 2)
        self.assertFalse(old.exists())
        self.assertEqual((self.root / applied["archive"] / old.name).read_bytes(), raw)
        scene_bytes = [p.read_bytes() for p in (self.root / LOG).glob("*scene*.md")]
        self.assertTrue(all(sum(beat in data for data in scene_bytes) == 1 for beat in (b1, b2)))
        self.assertIn(b"old (B1); sore (B2)", (self.root / STATE).read_bytes())
        self.assertNotIn(b"old (B1);", (self.root / applied["proposal"]).read_bytes())
        self.assertEqual(self.cli(*args, "--apply", script="migrate_scene_logs.py")["action"], "already_migrated")

    def test_start_recovers_interrupted_migration_before_resolving_head(self):
        state = (self.root / STATE).read_bytes()
        (self.root / STATE).unlink()
        old = self.root / LOG / "day-0001.md"
        raw = state + b"### B1\n\nScene: Day 1, ~08:00 | Location: Depot, Office | Present: None\n"
        old.write_bytes(raw)
        real = rp_gate._write_atomic

        def interrupt(target, data):
            if target.name == "migration.json":
                raise OSError("interrupted before archiving")
            real(target, data)

        with mock.patch.object(migrate_scene_logs.gate, "_write_atomic", side_effect=interrupt):
            with self.assertRaises(OSError):
                migrate_scene_logs.migrate(self.root, Path(LOG), True)
        self.assertTrue(old.exists())
        resumed = self.start()
        self.assertFalse(old.exists())
        self.assertEqual(self.cli("session")["path"], resumed)
        self.assertEqual(self.cli("session")["resume"]["last_beat"], "1")

    def test_migration_refuses_session_opened_by_recovery(self):
        alternate = "Work/rp/other/log"
        log = self.root / alternate
        log.mkdir(parents=True)
        old = log / "day-0001.md"
        old.write_text(f'---\nlog_dir: "{alternate}"\ncurrentDate: "Day 1"\n---\n'
                       "### B1 — Day 1\n\nScene: Day 1, ~08:00 | Location: Depot, Office | Present: None\n")
        real = rp_gate._write_atomic

        def interrupt(target, data):
            if target == self.root / MARKER:
                raise OSError("interrupted before creating marker")
            real(target, data)

        with mock.patch.object(rp_gate, "_write_atomic", side_effect=interrupt):
            with self.assertRaises(OSError):
                rp_gate.rotate(self.root, STATE, start=True, day=1)
        self.assertFalse((self.root / MARKER).exists())
        self.cli("--log-dir", alternate, "--apply", ok=False, script="migrate_scene_logs.py")
        self.assertTrue((self.root / MARKER).exists())
        self.assertTrue(old.exists())
