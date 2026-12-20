"""The aggregate runner schedules each check once and keeps focused wrappers usable."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]

# Only the external interpreter boundary is replaced. The real aggregate
# runner and the real focused wrappers determine which checks are scheduled.
PYTHON_PROBE = r'''
import fnmatch
import os
from pathlib import Path
import sys

args = sys.argv[1:]
if args == ["-c", "import pytest"]:
    raise SystemExit(0 if os.environ.get("PYTEST_AVAILABLE", "1") == "1" else 1)
if args[:2] == ["-m", "pytest"]:
    directory, pattern = Path(args[2]), "test_*.py"
elif args[:3] == ["-m", "unittest", "discover"]:
    directory = Path(args[args.index("-s") + 1])
    pattern = args[args.index("-p") + 1] if "-p" in args else "test*.py"
else:
    raise SystemExit("Unexpected Python invocation: " + repr(args))
files = sorted(p.name for p in directory.iterdir() if fnmatch.fnmatch(p.name, pattern))
with open(os.environ["RUNNER_LOG"], "a") as log:
    for name in files:
        log.write("python:" + name + "\n")
raise SystemExit(1 if os.environ.get("FAIL_PYTHON") in files else 0)
'''

NODE_PROBE = r'''
import os
from pathlib import Path
import sys

name = Path(sys.argv[1]).name
with open(os.environ["RUNNER_LOG"], "a") as log:
    log.write("js:" + name + "\n")
raise SystemExit(1 if os.environ.get("FAIL_JS") == name else 0)
'''


class TestRunnerSchedulingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / "repository"
        self.tests = self.root / "tests"
        self.bin = self.work / "probe-bin"
        self.bin.mkdir()
        self.home = self.work / "home"
        self.home.mkdir(mode=0o700)
        self.log = self.work / "scheduled.log"
        self.log.write_text("")
        for relative in ("tests/python", "tests/js", "plugins", "bin", "lib",
                         "harnesses", "identity"):
            (self.root / relative).mkdir(parents=True)
        runner = (ROOT / "tests/run-tests.sh").read_text()
        shutil.copy2(ROOT / "tests/run-tests.sh", self.tests / "run-tests.sh")
        for name in set(re.findall(r'"\$SCRIPT_DIR/([^"/]+\.sh)"', runner)):
            self.executable(self.tests / name,
                            "#!/bin/sh\n"
                            f"printf 'suite:{name}\\n' >> \"$RUNNER_LOG\"\n"
                            f"[ \"${{FAIL_SUITE:-}}\" != '{name}' ]\n")
        # Keep the real standalone entry points even after the aggregate no
        # longer calls them. They must remain independently useful.
        for name in ("test-pi.sh", "test-freehand.sh"):
            shutil.copy2(ROOT / "tests" / name, self.tests / name)
        for name in ("test_control_pi.py", "test_freehand.py", "test_other.py"):
            (self.tests / "python" / name).write_text("# Scheduling fixture.\n")
        for name in ("pi-extension.test.mjs", "other.test.mjs"):
            (self.tests / "js" / name).write_text("// Scheduling fixture.\n")
        for name in ("install.sh", "uninstall.sh"):
            (self.root / name).write_text("#!/bin/sh\n")
        self.executable(self.bin / "python3", f"#!{sys.executable}\n" + PYTHON_PROBE)
        self.executable(self.bin / "node", f"#!{sys.executable}\n" + NODE_PROBE)
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.bin) + ":/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "RUNNER_LOG": str(self.log),
        }

    @staticmethod
    def executable(path, content):
        path.write_text(content)
        path.chmod(0o700)

    def run_script(self, name="run-tests.sh", **env):
        self.log.write_text("")
        result = subprocess.run(
            ["bash", str(self.tests / name)], cwd=self.root,
            env=dict(self.env, **env), capture_output=True, text=True, timeout=30,
        )
        return result, Counter(self.log.read_text().splitlines())

    def test_aggregate_schedules_each_python_module_once_with_both_discovery_modes(self):
        # Reintroducing focused wrapper calls after discovery must fail this.
        for available in ("1", "0"):
            with self.subTest(pytest_available=available):
                result, counts = self.run_script(PYTEST_AVAILABLE=available)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                for name in ("test_control_pi.py", "test_freehand.py", "test_other.py"):
                    self.assertEqual(1, counts["python:" + name], (name, counts))

    def test_aggregate_schedules_each_js_file_once(self):
        # Calling the Pi wrapper and the JS loop must not both own its file.
        result, counts = self.run_script()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(1, counts["js:pi-extension.test.mjs"], counts)
        self.assertEqual(1, counts["js:other.test.mjs"], counts)

    def test_python_failure_fails_aggregate_in_both_discovery_modes(self):
        # Ignoring a Python suite failure must change the aggregate outcome.
        for available in ("1", "0"):
            with self.subTest(pytest_available=available):
                result, counts = self.run_script(
                    PYTEST_AVAILABLE=available, FAIL_PYTHON="test_control_pi.py",
                )
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertGreater(counts["python:test_control_pi.py"], 0)

    def test_js_failure_fails_aggregate(self):
        # A failed Pi JS check must still fail after its wrapper is removed.
        result, counts = self.run_script(FAIL_JS="pi-extension.test.mjs")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertGreater(counts["js:pi-extension.test.mjs"], 0)

    def test_other_suite_failure_still_fails_aggregate(self):
        # Deduplicating harness checks must not swallow unrelated failures.
        result, counts = self.run_script(FAIL_SUITE="test-hooks.sh")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertEqual(1, counts["suite:test-hooks.sh"])

    def test_focused_wrappers_keep_their_original_checks(self):
        # Removing checks from the standalone wrappers must fail this.
        for name, expected in (
            ("test-pi.sh", Counter({"python:test_control_pi.py": 1,
                                     "js:pi-extension.test.mjs": 1})),
            ("test-freehand.sh", Counter({"python:test_freehand.py": 1})),
        ):
            with self.subTest(wrapper=name):
                result, counts = self.run_script(name)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(expected, counts)


if __name__ == "__main__":
    unittest.main()
