"""Public installer, doctor and uninstall coverage for skill sources."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SKILL_DIRS = (
    ".claude/skills",
    ".codex/skills",
    ".copilot/skills",
    ".config/opencode/skills",
    ".pi/agent/skills",
)


class SkillSourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        (self.home / ".claude").mkdir()
        (self.home / ".claude/settings.json").write_text("{}\n")
        (self.home / ".codex").mkdir()
        (self.home / ".codex/config.toml").touch()
        for env_name, version in (
            ("ASHA_OPENCODE_CMD", "1.17.18"),
            ("ASHA_PI_CMD", "1.6.1"),
        ):
            stub = self.home / env_name
            stub.write_text(f"#!/bin/sh\nprintf '%s\\n' '{version}'\n")
            stub.chmod(0o700)
            self.env[env_name] = str(stub)

    def run_asha(self, script, *args, expected_exit=0):
        run = subprocess.run(
            [str(ROOT / script), *args],
            cwd=self.home,
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if expected_exit is not None:
            self.assertEqual(run.returncode, expected_exit, run.stdout)
        return run.stdout

    def make_skill(self, directory, name):
        directory.mkdir(parents=True, exist_ok=True)
        skill = directory / "SKILL.md"
        skill.write_text(f"---\nname: {name}\ndescription: Synthetic skill fixture.\n---\n# Example\n")
        return skill

    def test_default_and_scoped_install(self):
        source = self.make_skill(self.home / ".asha/local-skills/example", "local-example")
        claude_skills = self.home / SKILL_DIRS[0]
        self.run_asha("install.sh", "--target", "claude", "--only", "admin")
        self.assertFalse((claude_skills / "local-example").is_symlink())
        self.run_asha("install.sh", "--target", "claude")
        self.assertEqual((claude_skills / "local-example").resolve(), source.parent)
        source.write_text(source.read_text() + "\nAn authored edit.\n")

        self.run_asha("install.sh", "--target", "all", "--only", "local")
        for directory in SKILL_DIRS:
            with self.subTest(directory=directory):
                mount = self.home / directory / "local-example"
                self.assertTrue(mount.is_symlink())
                self.assertEqual((mount / "SKILL.md").read_text(), source.read_text())
                if directory != SKILL_DIRS[0]:
                    self.assertFalse((self.home / directory / "admin-todoist").is_symlink())
        self.assertFalse((source.parent.parent / "imported.lock.json").exists())

    def test_doctor_and_install_skip_mismatches_and_escaping_links(self):
        asha_home = self.home / "asha-custom"
        asha_home.mkdir()
        self.env["ASHA_HOME"] = str(asha_home)
        store = self.home / "private-repo" / "skills"
        source = self.make_skill(store / "good", "local-good")
        (asha_home / "local-skills").symlink_to(store)
        self.make_skill(store / "wrong", "other-name")
        self.make_skill(self.home / "outside-dir", "local-escaped-dir")
        (store / "escaped-dir").symlink_to(self.home / "outside-dir")
        for name, file_name in (("escaped-file", "SKILL.md"), ("escaped-asset", "notes.md")):
            outside = self.make_skill(self.home / f"outside-{name}", f"local-{name}")
            self.make_skill(store / name, f"local-{name}")
            link = store / name / file_name
            link.unlink(missing_ok=True)
            link.symlink_to(outside)

        # In-root links are allowed, including support files reached through one.
        (source.parent / "notes.md").symlink_to("../shared.md")
        (store / "shared.md").write_text("Shared notes.\n")
        self.run_asha("install.sh", "--target", "claude", "--only", "local")
        skills = self.home / SKILL_DIRS[0]
        self.assertEqual((skills / "local-good").resolve(), source.parent)
        self.assertEqual((skills / "local-good/notes.md").read_text(), "Shared notes.\n")
        for name in ("wrong", "escaped-dir", "escaped-file", "escaped-asset"):
            self.assertFalse((skills / f"local-{name}").is_symlink())

        # Unrelated doctor sections can report missing unscoped artifacts.
        output = self.run_asha("bin/asha", "doctor", "claude", expected_exit=None)
        self.assertIn("Local skills", output)
        self.assertIn("1 local skill(s)", output)
        self.assertIn("WARN: local skill name 'other-name' must equal 'local-wrong'", output)
        for name in ("escaped-dir", "escaped-file", "escaped-asset"):
            self.assertRegex(output, rf"WARN: local skill .*{name}.*outside")

    def test_reinstall_retires_a_local_mount_that_now_escapes(self):
        store = self.home / ".asha/local-skills"
        skill = self.make_skill(store / "example", "local-example")
        self.run_asha("install.sh", "--target", "claude", "--only", "local")
        mount = self.home / SKILL_DIRS[0] / "local-example"
        self.assertTrue(mount.is_symlink())

        outside = self.make_skill(self.home / "outside", "local-example")
        skill.unlink()
        skill.symlink_to(outside)
        output = self.run_asha("install.sh", "--target", "claude", "--only", "local")
        self.assertRegex(output, r"WARN: local skill .*example/SKILL.md.*outside")
        self.assertFalse(mount.is_symlink())
        self.assertTrue(skill.is_symlink())
        self.assertTrue(outside.is_file())

    def test_uninstall_owns_live_and_dangling_local_mounts(self):
        root = self.home / ".asha/local-skills"
        store = self.home / "private-repo" / "skills"
        live = self.make_skill(store / "live", "local-live")
        missing = self.make_skill(store / "missing", "local-missing")
        root.parent.mkdir()
        root.symlink_to(store)
        self.run_asha("install.sh", "--target", "all", "--only", "local,admin")

        outside = self.make_skill(self.home / "foreign", "local-foreign")
        for directory in SKILL_DIRS:
            skills = self.home / directory
            self.assertTrue((skills / "local-live").is_symlink())
            self.assertTrue((skills / "local-missing").is_symlink())
            (skills / "local-foreign").symlink_to(outside.parent)
            (skills / "personal-alias").symlink_to(live.parent)
        missing.parent.rename(store / "renamed")
        self.run_asha("uninstall.sh", "--target", "all")

        for directory in SKILL_DIRS:
            with self.subTest(directory=directory):
                skills = self.home / directory
                self.assertFalse((skills / "local-live").is_symlink())
                self.assertFalse((skills / "local-missing").is_symlink())
                self.assertTrue((skills / "local-foreign").is_symlink())
                self.assertTrue((skills / "personal-alias").is_symlink())
        self.assertTrue(live.is_file())
        self.assertTrue((store / "renamed/SKILL.md").is_file())

    def test_uninstall_after_stow_root_is_unlinked(self):
        root = self.home / ".asha/local-skills"
        store = self.home / "private-repo" / "skills"
        source = self.make_skill(store / "example", "local-example")
        root.parent.mkdir()
        root.symlink_to(store)
        self.run_asha("install.sh", "--target", "claude", "--only", "local")
        mount = self.home / SKILL_DIRS[0] / "local-example"
        self.assertTrue(mount.is_symlink())
        root.unlink()
        self.run_asha("uninstall.sh", "--target", "claude")
        self.assertFalse(mount.is_symlink())
        self.assertTrue(source.is_file())

    def test_bundled_skills_are_available_on_all_harnesses(self):
        self.run_asha("install.sh", "--target", "all", "--only", "admin,write,asha")
        for directory in SKILL_DIRS:
            skills = self.home / directory
            for name in (
                "admin-email-templates",
                "write-persuasion-integrity",
                "asha-prompt-patcher",
            ):
                with self.subTest(directory=directory, name=name):
                    mount = skills / name
                    self.assertTrue(mount.is_symlink())
                    self.assertIn(f"\nname: {name}\n", (mount / "SKILL.md").read_text())
            with self.subTest(directory=directory, name="persuasion reference"):
                corpus = skills / "write-persuasion-integrity/references/anti-dark-pattern-corpus.md"
                self.assertTrue(corpus.is_file())


if __name__ == "__main__":
    unittest.main()
