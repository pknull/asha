"""Offline tests for the errand runner. Control and the desktop are faked."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).parents[2] / "plugins/personal/skills/errand/scripts/run_errand.py"
SPEC = importlib.util.spec_from_file_location("run_errand", SCRIPT)
assert SPEC and SPEC.loader
errand = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(errand)

NOON = datetime(2026, 12, 12, 12, 0).timestamp()


class RunErrandTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = NOON
        self.calls, self.popups = [], []
        self.launch = (0, {"session_id": "S1"})
        self.waits = [(0, "finished")]
        self.result = "All read.\nERRAND: ALERT Groceries is over budget"
        self.refuse_popups = 0
        self.init = 0
        self.alarms, self.at_works = [], True
        (self.home / "config.json").write_text(json.dumps({"asha_root": "/opt/asha"}))
        for patch in (
            mock.patch.dict(os.environ, {"ASHA_HOME": str(self.home)}),
            mock.patch.object(errand.time, "time", lambda: self.now),
            mock.patch.object(errand.time, "sleep", self.sleep),
            mock.patch.object(errand.subprocess, "run", self.fake),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("ASHA_ROOT", None)  # restored by patch.dict

    def sleep(self, seconds):
        self.now += seconds

    def fake(self, argv, **kwargs):
        def done(code, value=None, err=""):
            return subprocess.CompletedProcess(argv, code, json.dumps(value) if value is not None else "", err)
        self.calls.append(argv)
        if argv[0] == "notify-send":
            if self.refuse_popups:
                self.refuse_popups -= 1
                return done(1)
            self.popups.append((argv[-2], argv[-1]))
            return done(0)
        if argv[0] == "at":
            if not self.at_works:
                return done(1, None, "at: cannot connect")
            self.alarms.append((argv[-1], kwargs["input"], kwargs["env"]))
            return done(0, None, "warning: commands will be executed using /bin/sh\njob 7 at Sat Dec 12 15:00:00 2026")
        if argv[0] == "atrm":
            self.popups_before_atrm = len(self.popups)
            self.alarms.pop()
            return done(0)
        if argv[0] == sys.executable:
            if self.init == 0:
                (Path(argv[-1]) / ".asha").mkdir()
                (Path(argv[-1]) / ".asha/config.json").write_text("{}")
            return done(self.init, None, "init refused")
        verb = argv[3]
        if verb == "launch":
            code, value = self.launch
            return done(code, value if code == 0 else None, "" if code == 0 else str(value))
        if verb == "wait":
            code, state = self.waits.pop(0)
            until = argv[argv.index("--until") + 1].split(",")
            if code == 3:
                self.now += int(argv[argv.index("--timeout") + 1])
            if state:
                self.assertIn(state, until)
            return done(code, {"matched": [{"session_id": "S1", "state": state}] if state else []})
        if verb == "show":
            return done(0, {"session_id": "S1", "result": self.result, "reason": "provider stopped"})
        raise AssertionError(argv)

    def run_errand(self, *extra, text="Check the budget."):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(text)), redirect_stdout(out), redirect_stderr(err):
            code = errand.main(["--name", "Budget check", *extra])
        return code, out.getvalue() + err.getvalue()

    def launched(self):
        argv = next(c for c in self.calls if c[0] == "asha" and c[3] == "launch")
        return argv, argv[argv.index("--prompt") + 1]

    def test_alert_reaches_the_desktop(self):
        self.assertEqual(self.run_errand()[0], 0)
        self.assertEqual(self.popups, [("Errand: Budget check", "Groceries is over budget")])

    def test_only_alerts_still_shows_an_alert(self):
        self.assertEqual(self.run_errand("--only-alerts")[0], 0)
        self.assertEqual(self.popups, [("Errand: Budget check", "Groceries is over budget")])

    def test_quiet_only_stays_quiet_when_asked(self):
        self.result = "ERRAND: QUIET All within budget"
        self.run_errand()
        self.assertEqual(self.popups, [("Errand: Budget check", "All within budget")])
        self.popups, self.waits = [], [(0, "finished")]
        self.assertEqual(self.run_errand("--only-alerts")[0], 0)
        self.assertEqual(self.popups, [])

    def test_every_bad_ending_is_reported_even_when_only_alerts(self):
        cases = {
            "worker says it could not": ([(0, "finished")], "ERRAND: FAILED No token", "No token"),
            "no verdict line": ([(0, "finished")], "I looked at it.", "no verdict"),
            "empty result": ([(0, "finished")], None, "no verdict"),
            "verdict not last": ([(0, "finished")], "Expected:\nERRAND: QUIET ok\n\nThe check failed.", "no verdict"),
            "example then failure": ([(0, "finished")], "ERRAND: QUIET ok\nERRAND: FAILED no token", "no token"),
            "cut off": ([(0, "finished")], "x" * 15985 + "\nERRAND: QUIET o", "no verdict"),
            "gave up": ([(3, None)] * 9, None, "gave up"),
            "failed": ([(0, "failed")], None, "provider stopped"),
            "ended": ([(0, "ended")], None, "ended"),
            "unreachable": ([(4, None)], None, "ended"),
            "control broken": ([(2, None)] * 5, None, "lost track"),
        }
        for label, (waits, result, words) in cases.items():
            with self.subTest(label):
                self.popups, self.waits, self.result = [], list(waits), result
                self.assertEqual(self.run_errand("--only-alerts")[0], 1)
                self.assertEqual(len(self.popups), 1)
                self.assertIn("failed", self.popups[0][0])
                self.assertIn(words, self.popups[0][1])

    def test_launch_failure_is_reported(self):
        for value in ((2, "managed work paused"), (0, {}), (0, ["odd"])):
            with self.subTest(value=value):
                self.popups, self.launch = [], value
                self.assertEqual(self.run_errand("--only-alerts")[0], 1)
                self.assertIn("could not start", self.popups[0][1])

    def test_stuck_worker_is_announced_once_then_its_result(self):
        self.waits = [(0, "needs-input"), (0, "finished")]
        self.assertEqual(self.run_errand()[0], 0)
        self.assertEqual(len(self.popups), 2)
        self.assertIn("waiting for you", self.popups[0][1])
        self.assertIn("over budget", self.popups[1][1])
        waits = [c for c in self.calls if c[0] == "asha" and c[3] == "wait"]
        self.assertIn("needs-input", waits[0][waits[0].index("--until") + 1])
        self.assertNotIn("needs-input", waits[1][waits[1].index("--until") + 1])  # else it would spin

    def alarm_during(self, *extra):
        """The alarm as it stood when the worker launched."""
        seen, inner = [], self.fake

        def spy(argv, **kwargs):
            if argv[0] == "asha" and argv[3] == "launch":
                seen.extend(self.alarms)
            return inner(argv, **kwargs)

        with mock.patch.object(errand.subprocess, "run", spy):
            code, _ = self.run_errand(*extra)
        self.assertEqual(len(seen), 1)
        return code, seen[0]

    def test_alarm_outlives_the_runner_and_goes_with_the_result(self):
        code, (when, job, env) = self.alarm_during("--by", "2026-12-12T15:00")
        self.assertEqual((code, when), (0, "202612121500"))
        self.assertIn("notify-send", job)
        self.assertIn("15:00", job)
        self.assertEqual(self.alarms, [])
        self.assertEqual(self.popups_before_atrm, 1)  # removed only after the popup was accepted
        self.assertEqual(set(env), {"HOME", "PATH", "LANG"})

    def test_alarm_without_a_deadline(self):
        self.now = NOON + 30
        self.assertEqual(self.alarm_during()[1][0], "202612121246")  # 45 minutes, rounded up

    def test_alarm_text_is_shell_safe(self):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("x")), redirect_stdout(out):
            seen, inner = [], self.fake
            with mock.patch.object(errand.subprocess, "run",
                                   lambda argv, **k: (seen.append(k["input"]) if argv[0] == "at" else None, inner(argv, **k))[1]):
                errand.main(["--name", "it's $(touch /tmp/x) `id`"])
        argv = shlex.split(seen[0].split("until ")[1].split("; do")[0])
        self.assertEqual(argv[-2], "Errand: it's $(touch /tmp/x) `id`")

    def test_no_alarm_means_no_errand(self):
        self.at_works = False
        self.assertEqual(self.run_errand("--only-alerts")[0], 1)
        self.assertIn("could not start", self.popups[0][1])
        self.assertFalse([c for c in self.calls if c[0] == "asha"])

    def test_started_after_its_deadline_never_launches(self):
        self.now = NOON + 4 * 3600
        self.assertEqual(self.run_errand("--by", "2026-12-12T15:00")[0], 1)
        self.assertFalse([c for c in self.calls if c[0] != "notify-send"])
        self.assertIn("missed", self.popups[0][1])

    def test_gives_up_in_the_end(self):
        self.waits = [(3, None)] * 40
        self.assertEqual(self.run_errand("--by", "2026-12-20T15:00")[0], 1)
        self.assertEqual(len(self.popups), 1)
        self.assertIn("gave up", self.popups[-1][1])
        self.assertEqual(self.now - NOON, errand.GIVE_UP_AFTER)

    def test_popup_is_retried_and_its_text_is_inert(self):
        self.refuse_popups = 3
        self.result = "ERRAND: ALERT <img src=x> & " + "y" * 900 + "\x07"
        self.run_errand()
        body = self.popups[0][1]
        self.assertTrue(body.startswith("&lt;img src=x&gt; &amp; "))
        self.assertNotIn("\x07", body)
        self.assertLess(len(body), 400)
        self.assertEqual([c for c in self.calls if c[0] == "notify-send"][-1][-3], "--")

    def test_worker_gets_the_assignment_and_the_rules(self):
        self.run_errand("--model", "claude-sonnet-5-5", "--effort", "high")
        argv, prompt = self.launched()
        self.assertTrue(prompt.startswith("Check the budget."))
        for words in ("ERRAND: ALERT", "ERRAND: QUIET", "ERRAND: FAILED", "Nobody is watching", "read-only"):
            self.assertIn(words, prompt)
        self.assertEqual(argv[argv.index("--project") + 1], str(self.home / "errands"))
        self.assertEqual(stat.S_IMODE((self.home / "errands").stat().st_mode), 0o700)
        self.assertEqual(argv[argv.index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(argv[argv.index("--name") + 1], "errand: Budget check")

    def test_bad_input_is_refused_before_anything_runs(self):
        for extra, text in (((), "  "), (("--by", "3pm"), "x"), (("--by", "2026-12-12"), "x"),
                            (("--project", "/no/such/dir"), "x")):
            with self.subTest(extra=extra):
                self.calls, self.popups = [], []
                self.assertEqual(self.run_errand(*extra, text=text)[0], 1)
                self.assertEqual([c[0] for c in self.calls], ["notify-send"])

    def inits(self):
        return [c for c in self.calls if c[0] == sys.executable]

    def test_own_directory_is_set_up_once(self):
        self.run_errand()
        self.waits = [(0, "finished")]
        self.run_errand()
        self.assertEqual(self.inits(), [[sys.executable, "/opt/asha/plugins/session/tools/memory_v2.py",
                                         "init", "--project-dir", str(self.home / "errands")]])

    def test_a_named_project_is_never_set_up(self):
        (self.home / "repo").mkdir()
        self.assertEqual(self.run_errand("--project", str(self.home / "repo"))[0], 0)
        self.assertEqual(self.inits(), [])

    def test_failed_setup_is_reported(self):
        self.init = 1
        self.assertEqual(self.run_errand("--only-alerts")[0], 1)
        self.assertIn("could not set up", self.popups[0][1])
        self.init, self.popups = 0, []
        (self.home / "config.json").unlink()
        self.assertEqual(self.run_errand("--only-alerts")[0], 1)
        self.assertIn("could not set up", self.popups[0][1])


if __name__ == "__main__":
    unittest.main()
