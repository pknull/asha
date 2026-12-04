"""The Git step of an explicit save: the bash blocks in commands/save.md and the manual guide, run as written.

Memory that Git ignores is published and neither committed nor pushed; a project that still tracks it
commits and pushes as before (issue #11).
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "plugins/session/tools"
sys.path.insert(0, str(TOOLS))

import memory_v2  # noqa: E402
import push_retry  # noqa: E402

GUIDES = ("plugins/session/commands/save.md", "docs/save-manual-pipeline.md")
FILES = ("activeContext.md", "decisions.md")


def git_step(guide):
    """Every bash block of the guide that acts on the commit repository, in order."""
    text = (REPO / guide).read_text(encoding="utf-8")
    blocks = re.findall(r"^( *)```bash\n(.*?)^\1```", text, flags=re.M | re.S)
    found = []
    for indent, body in blocks:
        if "$COMMIT_REPO" in body:
            found.append("".join(line[len(indent):] if line.startswith(indent) else line
                                 for line in body.splitlines(True)))
    assert found, f"no Git step in {guide}"
    return "\n".join(found)


class SaveGitStepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        (self.base / "home").mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.base / "home"), "LANG": "C.UTF-8",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.count = 0

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True,
                              text=True, env=self.env).stdout.strip()

    def project(self, memory_rel="Memory"):
        self.count += 1
        self.repo = self.base / f"project{self.count}"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "source.txt").write_text("one\n")
        self.git("add", "source.txt")
        self.git("commit", "-qm", "init")
        self.memory = self.repo / memory_rel if memory_rel else self.repo
        self.memory.mkdir(exist_ok=True)
        for name in FILES:
            (self.memory / name).write_text("before\n")
        self.memory_rel = memory_rel

    def ignore(self, *lines):
        (self.repo / ".gitignore").write_text("".join(line + "\n" for line in lines))
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore")

    def track(self, *names):
        self.git("add", "-f", *(str(self.memory / name) for name in names))
        self.git("commit", "-qm", "track")

    def publish(self):
        for name in FILES:
            (self.memory / name).write_text("after\n")

    def save(self, guide, shell="bash", **extra):
        env = {**self.env, "COMMIT_REPO": str(self.repo), "MEMORY_REL": self.memory_rel, "TOOLS": str(TOOLS),
               "MESSAGE": "checkpoint", **extra}
        return subprocess.run([shell, "-c", git_step(guide)], capture_output=True, text=True, env=env,
                              cwd=self.base)

    def queue(self):
        return push_retry._read_queue(push_retry._queue_path(self.repo))

    def head(self):
        return self.git("rev-parse", "HEAD")

    def shells(self):
        return [shell for shell in ("bash", "zsh") if shutil.which(shell)]

    def assert_skipped(self, done, head):
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("", done.stderr)
        self.assertEqual(1, len(done.stdout.splitlines()), done.stdout)
        self.assertIn("no commit and no push", done.stdout)
        self.assertEqual(head, self.head())
        self.assertEqual("", self.git("diff", "--cached", "--name-only"))
        self.assertEqual([], self.queue())

    def assert_committed(self, done, head, names=FILES):
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotIn("ignored by one of your .gitignore files", done.stderr)
        self.assertNotEqual(head, self.head())
        prefix = f"{self.memory_rel}/" if self.memory_rel else ""
        self.assertEqual(sorted(prefix + name for name in names),
                         sorted(self.git("show", "--name-only", "--format=", "HEAD").splitlines()))
        self.assertEqual("checkpoint", self.git("log", "-1", "--format=%s").removeprefix("Session save: "))

    def test_ignored_memory_is_neither_committed_nor_pushed(self):
        for guide in GUIDES:
            for shell in self.shells():
                with self.subTest(guide=guide, shell=shell):
                    self.project()
                    self.ignore("/Memory/")
                    (self.repo / "source.txt").write_text("unrelated, staged\n")
                    head = self.head()
                    self.publish()
                    self.assert_skipped(self.save(guide, shell), head)
                    self.assertEqual("after\n", (self.memory / "decisions.md").read_text())

    def test_memory_ignored_only_by_the_users_global_rules(self):
        self.project()
        excludes = self.base / "global-ignore"
        excludes.write_text("/Memory/\n")
        self.git("config", "core.excludesFile", str(excludes))
        head = self.head()
        self.assert_skipped(self.save(GUIDES[0]), head)

    def test_tracked_memory_commits_and_pushes_as_before(self):
        for guide in GUIDES:
            for rules in ((), ("/Memory/",)):  # still tracked under ignore rules: as before too
                for shell in self.shells():
                    with self.subTest(guide=guide, rules=rules, shell=shell):
                        self.project()
                        self.track(*FILES)
                        self.ignore(*rules)
                        head = self.head()
                        self.publish()
                        self.assert_committed(self.save(guide, shell), head)
                        self.assertEqual(["no_remote"], [entry["reason"] for entry in self.queue()])

    def assert_nothing_to_commit(self, done, head, pushed=True):
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("nothing to commit", done.stdout)
        self.assertEqual(head, self.head())
        # The push step still ran: without a remote it records the outstanding push.
        self.assertEqual(["no_remote"] if pushed else [], [entry["reason"] for entry in self.queue()])

    def test_unchanged_tracked_memory_succeeds_and_still_pushes(self):
        for guide in GUIDES:
            for rules in ((), ("/Memory/",)):
                for shell in self.shells():
                    with self.subTest(guide=guide, rules=rules, shell=shell):
                        self.project()
                        self.track(*FILES)
                        self.ignore(*rules)
                        (self.repo / "source.txt").write_text("unrelated, staged\n")
                        self.git("add", "source.txt")
                        head = self.head()
                        self.assert_nothing_to_commit(self.save(guide, shell), head)
                        self.assertEqual("source.txt", self.git("diff", "--cached", "--name-only"))

    def test_an_unchanged_tracked_file_beside_an_ignored_one_succeeds(self):
        for guide in GUIDES:
            for shell in self.shells():
                with self.subTest(guide=guide, shell=shell):
                    self.project()
                    self.track("activeContext.md")
                    self.ignore("/Memory/")
                    head = self.head()
                    (self.memory / "decisions.md").write_text("after\n")
                    self.assert_nothing_to_commit(self.save(guide, shell), head)

    def test_nothing_to_commit_with_no_push_queues_nothing(self):
        self.project()
        self.track(*FILES)
        head = self.head()
        self.assert_nothing_to_commit(self.save(GUIDES[0], NO_PUSH="1"), head, pushed=False)

    def test_a_commit_that_git_refuses_still_fails(self):
        for guide in GUIDES:
            with self.subTest(guide=guide):
                self.project()
                self.track(*FILES)
                hook = self.repo / ".git/hooks/pre-commit"
                hook.parent.mkdir(exist_ok=True)
                hook.write_text("#!/bin/sh\nexit 1\n")
                hook.chmod(0o755)
                head = self.head()
                self.publish()
                done = self.save(guide)
                self.assertNotEqual(0, done.returncode, done.stdout)
                self.assertNotIn("nothing to commit", done.stdout)
                self.assertEqual(head, self.head())
                self.assertEqual([], self.queue())

    def test_memory_that_is_new_and_not_ignored_is_committed(self):
        self.project()
        head = self.head()
        self.publish()
        self.assert_committed(self.save(GUIDES[0]), head)

    def test_only_the_tracked_file_is_committed_when_the_other_is_ignored(self):
        self.project()
        self.track("activeContext.md")
        self.ignore("/Memory/")
        head = self.head()
        self.publish()
        self.assert_committed(self.save(GUIDES[0]), head, names=("activeContext.md",))

    def test_a_memory_root_that_is_the_commit_repository(self):
        self.project(memory_rel="")
        head = self.head()
        self.publish()
        self.assert_committed(self.save(GUIDES[0]), head)

    def test_no_push_commits_and_queues_nothing(self):
        self.project()
        head = self.head()
        self.publish()
        self.assert_committed(self.save(GUIDES[0], NO_PUSH="1"), head)
        self.assertEqual([], self.queue())

    def test_a_failing_git_check_is_not_read_as_ignored_or_tracked(self):
        self.project()
        done = subprocess.run(["bash", "-c", git_step(GUIDES[0])], capture_output=True, text=True, cwd=self.base,
                              env={**self.env, "COMMIT_REPO": str(self.base / "home"), "MEMORY_REL": "Memory",
                                   "TOOLS": str(TOOLS)})
        self.assertNotEqual(0, done.returncode)
        self.assertNotIn("no commit and no push", done.stdout)

    def test_a_save_after_init_publishes_and_makes_no_commit(self):
        self.count += 1
        self.repo = self.base / "fresh"
        self.repo.mkdir()
        self.git("init", "-q")
        memory_v2.initialize(self.repo)
        self.git("add", "-A")
        self.git("commit", "-qm", "init")
        self.memory, self.memory_rel = self.repo / "Memory", "Memory"
        head = self.head()
        receipt = memory_v2.publish(self.repo, memory_v2.ACTIVE_TEMPLATE, "# Decisions\n\n- Local.\n")
        self.assertEqual("published", receipt["status"])
        self.assert_skipped(self.save(GUIDES[0]), head)

    def test_the_command_shows_the_check(self):
        for guide in GUIDES:
            self.assertIn("check-ignore", git_step(guide), guide)


if __name__ == "__main__":
    unittest.main()
