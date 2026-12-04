"""Where a project's mode manifests live: plugins/rp/tools/mode_manifest.py and the rp gate's use of it."""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "plugins/rp/tools"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rp_gate = _load("rp_gate")

SESSION = """---
currentDate: "Day 4"
currentLocation: "the yard"
currentTime: "15:00"
participants: ["Wystan", "Sabe"]
---

# Session

## Day Plan: Day 4
"""

TURN = """KEEPER_INPUT:
I keep working.

DRAFT:
Scene: Day 4, ~15:00, calm | Location: the yard | Present: Sabe

Sabe stacks the last crate.

GM_SPAWN_LOG:
- sabe: NOT spawned (routine)

SOURCE_LOG:
priced_stake_touched: false

SCENE_STATE_DELTA:
none
"""

MANIFEST = """turnGate:
  review: every
  rewrites:
    consequential: 1
  models:
    gm: haiku
    typo: nothing
  briefBytes: 3
"""


class Project:
    def __init__(self, testcase):
        tmp = tempfile.TemporaryDirectory()
        testcase.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.outside = self.base / "outside"
        self.outside.mkdir()

    def write(self, rel, text, root=None):
        path = (root or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def config(self, value):
        return self.write(".asha/config.json", value if isinstance(value, str) else json.dumps(value))

    def session(self):
        self.write("Work/rp/rp_session_2026-10-17.md", SESSION)
        self.write("Work/markers/rp-active", "session_file: Work/rp/rp_session_2026-10-17.md\n")
        self.write("Work/rp/.gate/turn.md", TURN)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = rp_gate.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def notices(stderr):
    return [line for line in stderr.splitlines() if line.startswith("NOTICE:")]


def without_timing(value):
    if isinstance(value, dict):
        return {k: without_timing(v) for k, v in value.items() if k != "elapsed_ms"}
    if isinstance(value, list):
        return [without_timing(v) for v in value]
    return value


class ModuleCase(unittest.TestCase):
    def setUp(self):
        self.mm = _load("mode_manifest")
        self.p = Project(self)

    def resolve(self, mode="rp"):
        return self.mm.resolve(self.p.root, mode)

    def refused(self, *expected, mode="rp"):
        with self.assertRaises(self.mm.ModeManifestError) as caught:
            self.resolve(mode)
        for text in expected:
            self.assertIn(text, str(caught.exception))


class LookupOrderTests(ModuleCase):
    def test_the_configured_directory_wins(self):
        self.p.config({"mode_manifest_dir": "table/modes"})
        wanted = self.p.write("table/modes/rp.yaml", "a: 1\n")
        self.p.write("modes/rp.yaml", "a: 2\n")
        self.p.write(".claude/modes/rp.yaml", "a: 3\n")
        got = self.resolve()
        self.assertEqual((got["path"], got["source"], got["notice"]), (wanted, "configured", None))

    def test_without_the_key_the_default_directory_is_modes(self):
        wanted = self.p.write("modes/rp.yaml", "a: 1\n")
        self.p.write(".claude/modes/rp.yaml", "a: 2\n")
        for config in (None, {"project_id": "x"}):
            if config is not None:
                self.p.config(config)
            got = self.resolve()
            self.assertEqual((got["path"], got["source"], got["notice"]), (wanted, "default", None))

    def test_a_manifest_only_in_the_tool_folder_is_used_with_one_notice(self):
        wanted = self.p.write(".claude/modes/rp.yaml", "a: 1\n")
        got = self.resolve()
        self.assertEqual((got["path"], got["source"]), (wanted, "fallback"))
        for text in (".claude/modes/rp.yaml", "modes/rp.yaml", '"mode_manifest_dir"', ".asha/config.json",
                     "one release"):
            self.assertIn(text, got["notice"])
        self.assertEqual(len(got["notice"].splitlines()), 1)

    def test_the_notice_names_the_configured_directory(self):
        self.p.config({"mode_manifest_dir": "table/modes"})
        (self.p.root / "table/modes").mkdir(parents=True)
        self.p.write("modes/rp.yaml", "a: 1\n")  # the key replaces the default
        wanted = self.p.write(".claude/modes/rp.yaml", "a: 2\n")
        got = self.resolve()
        self.assertEqual((got["path"], got["source"]), (wanted, "fallback"))
        self.assertIn("table/modes/rp.yaml", got["notice"])

    def test_no_manifest_says_where_it_looked(self):
        got = self.resolve()
        self.assertEqual((got["path"], got["source"]), (None, "none"))
        self.assertIn("modes/rp.yaml", got["notice"])
        self.assertIn(".claude/modes/rp.yaml", got["notice"])

    def test_the_mode_names_the_file(self):
        wanted = self.p.write("modes/novel-draft.yaml", "a: 1\n")
        self.assertEqual(self.resolve("novel-draft")["path"], wanted)

    def test_the_project_root_itself_may_be_configured(self):
        self.p.config({"mode_manifest_dir": "."})
        wanted = self.p.write("rp.yaml", "a: 1\n")
        self.assertEqual(self.resolve()["path"], wanted)

    def test_a_symlink_that_stays_inside_the_project_is_followed(self):
        self.p.write("shared/rp.yaml", "a: 1\n")
        (self.p.root / "linked").symlink_to("shared")
        self.p.config({"mode_manifest_dir": "linked"})
        self.assertEqual(self.resolve()["source"], "configured")

    def test_the_fallback_follows_links_as_before(self):
        self.p.write("rp.yaml", "a: 1\n", root=self.p.outside)
        (self.p.root / ".claude").mkdir()
        (self.p.root / ".claude/modes").symlink_to(self.p.outside)
        self.assertEqual(self.resolve()["source"], "fallback")


class RefusalTests(ModuleCase):
    def setUp(self):
        super().setUp()
        self.p.write(".claude/modes/rp.yaml", "a: 1\n")  # a refusal never falls back

    def test_an_absolute_path(self):
        (self.p.root / "table").mkdir()
        for value in (str(self.p.outside), str(self.p.root / "table")):
            self.p.config({"mode_manifest_dir": value})
            self.refused("mode_manifest_dir", "relative")

    def test_a_path_that_climbs_out(self):
        (self.p.root / "table").mkdir()
        for value in ("../outside", "table/../../outside", "table/../table", ".."):
            self.p.config({"mode_manifest_dir": value})
            self.refused("mode_manifest_dir", "..")

    def test_a_link_that_leaves_the_project(self):
        self.p.write("rp.yaml", "a: 2\n", root=self.p.outside)
        (self.p.root / "table").symlink_to(self.p.outside)
        self.p.config({"mode_manifest_dir": "table"})
        self.refused("mode_manifest_dir", "outside the project")

    def test_a_missing_directory_or_a_file(self):
        self.p.write("afile", "x\n")
        for value in ("nowhere", "afile"):
            self.p.config({"mode_manifest_dir": value})
            self.refused(value, "not a directory")

    def test_a_value_that_is_not_a_path(self):
        for value in ("", "   ", 5, None, ["modes"], {"dir": "modes"}, "bad\u0000name"):
            self.p.config({"mode_manifest_dir": value})
            self.refused("mode_manifest_dir")

    def test_an_unreadable_configuration(self):
        for text in ("{", "[1]", '"modes"'):
            self.p.config(text)
            self.refused(".asha/config.json")

    def test_a_linked_default_directory_that_leaves_the_project(self):
        self.p.write("rp.yaml", "a: 2\n", root=self.p.outside)
        (self.p.root / "modes").symlink_to(self.p.outside)
        self.refused("modes/rp.yaml", "outside the project")

    def test_a_linked_manifest_that_leaves_the_project(self):
        target = self.p.write("rp.yaml", "a: 2\n", root=self.p.outside)
        (self.p.root / "table").mkdir()
        (self.p.root / "table/rp.yaml").symlink_to(target)
        self.p.config({"mode_manifest_dir": "table"})
        self.refused("table/rp.yaml", "outside the project")

    def test_a_mode_name_that_is_a_path(self):
        for name in ("../rp", "a/b", "", ".hidden", "a\\b"):
            self.refused("mode name", mode=name)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.p = Project(self)

    def cli(self, *argv):
        return subprocess.run([sys.executable, str(TOOLS / "mode_manifest.py"), *argv, "--project-dir",
                               str(self.p.root)], capture_output=True, text=True, cwd=self.p.outside)

    def test_found(self):
        wanted = self.p.write("modes/rp.yaml", "a: 1\n")
        done = self.cli("rp")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(json.loads(done.stdout),
                         {"mode": "rp", "path": str(wanted), "source": "default", "notice": None})

    def test_fallback_and_none_print_the_notice_once(self):
        for source in ("none", "fallback"):
            if source == "fallback":
                self.p.write(".claude/modes/rp.yaml", "a: 1\n")
            done = self.cli("rp")
            self.assertEqual(done.returncode, 0)
            self.assertEqual(json.loads(done.stdout)["source"], source)
            self.assertEqual(len(notices(done.stderr)), 1)

    def test_refusal_exits_2_with_nothing_on_stdout(self):
        self.p.config({"mode_manifest_dir": "../outside"})
        done = self.cli("rp")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("ERROR:", done.stderr)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.p = Project(self)
        self.p.session()
        self.root = str(self.p.root)

    def session_gate(self, *extra):
        code, out, err = run("session", "--project-dir", self.root, *extra)
        self.assertEqual(code, 0, err)
        return json.loads(out)["gate"], err

    def test_the_gate_reads_the_configured_manifest(self):
        self.p.config({"mode_manifest_dir": "table"})
        self.p.write("table/rp.yaml", "turnGate:\n  review: lint-only\n")
        self.p.write(".claude/modes/rp.yaml", "turnGate:\n  review: every\n")
        gate, err = self.session_gate()
        self.assertEqual(gate["review"], "lint-only")
        self.assertEqual(notices(err), [])

    def test_the_gate_reads_the_default_manifest(self):
        self.p.write("modes/rp.yaml", "turnGate:\n  review: every\n")
        gate, err = self.session_gate()
        self.assertEqual(gate["review"], "every")
        self.assertEqual(notices(err), [])

    def test_no_manifest_keeps_the_defaults_and_says_so(self):
        gate, err = self.session_gate()
        self.assertEqual(gate["review"], rp_gate.DEFAULTS["review"])
        self.assertEqual(gate["models"], rp_gate.DEFAULTS["models"])
        self.assertEqual(gate["warnings"], [])
        self.assertEqual(len(notices(err)), 1)
        self.assertIn("modes/rp.yaml", notices(err)[0])
        self.assertIn("defaults apply", notices(err)[0])

    def test_a_tool_folder_manifest_behaves_as_before_apart_from_the_notice(self):
        self.p.write(".claude/modes/rp.yaml", MANIFEST)
        explicit = str(self.p.root / ".claude/modes/rp.yaml")  # --config does no lookup: the behaviour before
        turn = str(self.p.root / "Work/rp/.gate/turn.md")
        for argv in (("session",), ("check", "--turn-file", turn, "--no-log")):
            before = run(*argv, "--project-dir", self.root, "--config", explicit)
            after = run(*argv, "--project-dir", self.root)
            self.assertEqual(before[0], after[0])
            self.assertEqual(without_timing(json.loads(before[1])), without_timing(json.loads(after[1])))
            self.assertEqual(notices(before[2]), [])
            self.assertEqual(len(notices(after[2])), 1)
            self.assertIn(".claude/modes/rp.yaml", notices(after[2])[0])
            self.assertEqual([x for x in after[2].splitlines() if not x.startswith("NOTICE:")],
                             before[2].splitlines())
        gate, _err = self.session_gate()
        self.assertEqual((gate["review"], gate["models"]["gm"]), ("every", "haiku"))
        self.assertTrue(gate["warnings"])

    def test_a_refused_location_stops_the_command_and_writes_nothing(self):
        self.p.write(".claude/modes/rp.yaml", MANIFEST)
        self.p.config({"mode_manifest_dir": "../outside"})
        log = self.p.root / "Work/rp/rp_session_2026-10-17.md"
        turn = str(self.p.root / "Work/rp/.gate/turn.md")
        beat = str(self.p.write("Work/rp/.gate/beat.md", "Sabe stacks the last crate.\n"))
        before = {x: x.read_bytes() for x in self.p.root.rglob("*") if x.is_file()}
        for argv in (("session",), ("check", "--turn-file", turn), ("rotate",), ("pending",),
                     ("ship", "--turn-file", turn, "--append-file", beat),
                     ("brief", "--input-file", beat), ("settle", "--key", "abc", "--verdict", "clean")):
            code, out, err = run(*argv, "--project-dir", self.root)
            self.assertEqual((code, out), (2, ""), argv)
            self.assertIn("ERROR:", err)
            self.assertIn("mode_manifest_dir", err)
        self.assertEqual({x: x.read_bytes() for x in self.p.root.rglob("*") if x.is_file()}, before)
        self.assertTrue(log.is_file())

    def test_an_explicit_config_does_no_lookup(self):
        self.p.config({"mode_manifest_dir": "../outside"})
        explicit = str(self.p.write("elsewhere.yaml", "turnGate:\n  review: every\n"))
        gate, err = self.session_gate("--config", explicit)
        self.assertEqual(gate["review"], "every")
        self.assertEqual(notices(err), [])

    def test_the_script_runs_from_any_directory(self):
        self.p.write("modes/rp.yaml", "turnGate:\n  review: every\n")
        done = subprocess.run([sys.executable, str(TOOLS / "rp_gate.py"), "session", "--project-dir", self.root],
                              capture_output=True, text=True, cwd=self.p.outside)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["gate"]["review"], "every")


class DocumentationTests(unittest.TestCase):
    def test_the_guides_name_the_key_and_the_default(self):
        for rel in ("plugins/rp/README.md", "plugins/rp/commands/turn.md", "plugins/write/engines/README.md"):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn("mode_manifest_dir", text, rel)
            self.assertIn("modes/", text, rel)

    def test_the_write_engine_does_not_send_authors_to_a_tool_folder(self):
        text = (REPO / "plugins/write/engines/rp-draft-loop.js").read_text(encoding="utf-8")
        self.assertNotIn(".claude/modes", text)
        self.assertIn("mode_manifest_dir", text)


if __name__ == "__main__":
    unittest.main()
