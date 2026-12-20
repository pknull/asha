"""The shared generated-artifact helper: same decisions, with fewer interpreter starts."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
KIND = "codex-command-skill"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class GeneratedArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.out = self.home / "out"
        self.manifest = self.home / ".asha/install-manifests/codex.json"
        self.stage = self.home / "stage.jsonl"
        self.calls = self.home / "python-calls"
        self.bin = self.home / "bin"
        self.bin.mkdir()
        shim = self.bin / "python3"
        shim.write_text(f'#!/bin/sh\necho call >> "{self.calls}"\nexec "{sys.executable}" "$@"\n')
        shim.chmod(0o700)
        self.env = {"HOME": str(self.home), "ASHA_HOME": str(self.home / ".asha"), "LANG": "C.UTF-8",
                    "PATH": f"{self.bin}:/usr/local/bin:/usr/bin:/bin"}

    def run_helper(self, statements, *args, options="", path=None):
        self.calls.write_text("")
        env = dict(self.env, PATH=path) if path else self.env
        return subprocess.run(
            ["bash", "-c", 'set -euo pipefail; source "$1/lib/install.sh"; shift; '
             f"DRY_RUN=0; FORCE=0; VERBOSE=0; {options} " + statements, "artifact-test", str(ROOT), *map(str, args)],
            cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    def python_calls(self):
        return len(self.calls.read_text().splitlines())

    def prepare(self, content, name="prepared"):
        path = self.home / name
        path.write_bytes(content)
        return path

    def record(self, *rows):
        self.manifest.parent.mkdir(parents=True, exist_ok=True)
        self.manifest.write_text(json.dumps({"schema_version": 1, "harness": "codex", "artifacts": [
            {"source": "/source", "destination": str(d), "type": KIND, "sha256": h, "orphan": False}
            for d, h in rows]}))

    def install(self, destination, content, options="", source="/source/command.md"):
        """Install one artifact; the stage stays in place for inspection."""
        return self.run_helper(
            'asha_artifact_begin codex; printf "%s" "$ASHA_ARTIFACT_STAGE" > "$HOME/stage-path"; '
            'asha_artifact_install_prepared codex "$1" "$2" ' + KIND + ' "$3"',
            source, destination, self.prepare(content), options=options)

    def staged(self):
        return Path((self.home / "stage-path").read_text()).read_text()

    def seed_many(self, count, version):
        for n in range(count):
            destination = self.out / str(n) / "SKILL.md"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"old %d\n" % n)
            self.prepare(b"%s %d\n" % (version, n), f"prepared-{n}")
        self.record(*((self.out / str(n) / "SKILL.md", sha(b"old %d\n" % n)) for n in range(count)))

    def install_many(self, count):
        done = self.run_helper(
            'asha_artifact_begin codex; for ((n = 0; n < $1; n++)); do '
            'asha_artifact_install_prepared codex "/source/$n.md" "$HOME/out/$n/SKILL.md" ' + KIND +
            ' "$HOME/prepared-$n"; done', count)
        self.assertEqual(0, done.returncode, done.stderr)
        return self.python_calls()

    @unittest.skipUnless(shutil.which("sha256sum"), "without sha256sum each hash costs an interpreter")
    def test_unchanged_files_start_no_interpreter_and_changed_ones_start_one_each(self):
        # Plain paths with sha256sum: a per-file hash or record must fail this. A
        # changed file still costs its own ledger lookup.
        for version, expected in ((b"old", 0), (b"new", 9)):
            with self.subTest(version=version):
                self.seed_many(9, version)
                self.assertEqual(expected, self.install_many(9))
                for n in range(9):
                    self.assertEqual(b"%s %d\n" % (version, n), (self.out / str(n) / "SKILL.md").read_bytes())

    def test_stage_rows_are_the_json_the_finalizer_reads(self):
        # Plain paths and paths that need escaping or normalizing agree on one format.
        names = ("plain/SKILL.md", "with space/a.md", 'quo"te.md', "back\\slash.md", "caf\u00e9.md",
                 "new\nline.md", "tab\there.md", "a/../b.md", "a/./c.md", "a//d.md", "dollar$HOME.md")
        for name in names:
            with self.subTest(name=name):
                destination = f"{self.out}/{name}"
                (self.out / "a").mkdir(parents=True, exist_ok=True)
                source = f"/source/{name}"
                done = self.install(destination, b"generated\n", source=source)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(json.dumps({
                    "source": os.path.abspath(source), "destination": os.path.abspath(destination),
                    "type": KIND, "sha256": sha(b"generated\n"), "orphan": False}, sort_keys=True) + "\n",
                    self.staged())

    def test_a_row_for_an_unusual_destination_still_proves_ownership(self):
        for name in ("plain.md", "with space.md", 'quo"te.md', "caf\u00e9.md", "new\nline.md", "tab\there.md"):
            with self.subTest(name=name):
                destination = self.out / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"old\n")
                self.record((self.out / "other.md", "0" * 64), (destination, sha(b"old\n")))
                done = self.install(destination, b"new\n")
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(b"new\n", destination.read_bytes())

    def test_a_destination_that_is_a_prefix_of_a_recorded_one_is_still_foreign(self):
        # Matching is whole-path: neither a prefix nor a suffix is ownership.
        self.out.mkdir()
        for recorded in ("a.md.bak", "x/a.md"):
            with self.subTest(recorded=recorded):
                destination = self.out / "a.md"
                destination.write_bytes(b"mine\n")
                self.record((self.out / recorded, sha(b"mine\n")))
                done = self.install(destination, b"new\n")
                self.assertEqual(2, done.returncode)
                self.assertIn("foreign generated artifact", done.stderr)
                self.assertEqual(b"mine\n", destination.read_bytes())

    def test_foreign_and_modified_files_are_refused_and_force_replaces_them(self):
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        for recorded, message in ((None, "foreign generated artifact"), (sha(b"old\n"), "modified managed artifact")):
            with self.subTest(message):
                destination.write_bytes(b"edited by hand\n")
                self.record(*([(destination, recorded)] if recorded else []))
                done = self.install(destination, b"new\n")
                self.assertEqual(2, done.returncode)
                self.assertIn(message, done.stderr)
                self.assertEqual(b"edited by hand\n", destination.read_bytes())
                self.assertEqual("", self.staged())
                done = self.install(destination, b"new\n", options="FORCE=1;")
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(b"new\n", destination.read_bytes())
                self.assertEqual(sha(b"new\n"), json.loads(self.staged())["sha256"])

    def test_matching_bytes_are_adopted_without_a_ledger_row(self):
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        destination.write_bytes(b"new\n")
        before = destination.stat()
        done = self.install(destination, b"new\n")
        self.assertEqual(0, done.returncode, done.stderr)
        after = destination.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual(sha(b"new\n"), json.loads(self.staged())["sha256"])

    def test_links_and_directories_keep_their_own_refusals(self):
        self.out.mkdir()
        victim = self.home / "victim"
        victim.write_bytes(b"new\n")
        link = self.out / "link.md"
        link.symlink_to(victim)
        # Even matching bytes behind a link are not an owned file.
        done = self.install(link, b"new\n")
        self.assertEqual((2, True), (done.returncode, link.is_symlink()))
        self.assertIn("foreign symlink artifact", done.stderr)
        done = self.install(link, b"newer\n", options="FORCE=1;")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual((False, b"newer\n", b"new\n"), (link.is_symlink(), link.read_bytes(), victim.read_bytes()))
        (self.out / "folder").mkdir()
        done = self.install(self.out / "folder", b"new\n", options="FORCE=1;")
        self.assertEqual(2, done.returncode)
        self.assertIn("refusing to replace directory", done.stderr)

    def test_an_unreadable_ledger_owns_nothing(self):
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        destination.write_bytes(b"old\n")
        self.manifest.parent.mkdir(parents=True)
        for ledger in ("{broken", "[]", '{"artifacts": [7]}'):
            with self.subTest(ledger):
                self.manifest.write_text(ledger)
                done = self.install(destination, b"new\n")
                self.assertEqual(2, done.returncode)
                self.assertIn("foreign generated artifact", done.stderr)
                self.assertEqual(b"old\n", destination.read_bytes())

    def test_the_first_row_for_a_destination_decides_even_when_its_hash_is_malformed(self):
        # Skipping the bad row would promote the duplicate and overwrite an unproven file.
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        destination.write_bytes(b"mine\n")
        self.record((destination, "invalid\tfirst"), (destination, sha(b"mine\n")))
        done = self.install(destination, b"new\n")
        self.assertEqual((2, b"mine\n"), (done.returncode, destination.read_bytes()))
        self.assertIn("modified managed artifact", done.stderr)

    def test_a_ledger_that_is_not_a_file_refuses_without_waiting_on_it(self):
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        destination.write_bytes(b"mine\n")
        self.manifest.parent.mkdir(parents=True)
        os.mkfifo(self.manifest)
        done = self.install(destination, b"new\n")
        self.assertEqual((2, b"mine\n"), (done.returncode, destination.read_bytes()))

    def test_each_begin_reads_the_current_ledger(self):
        # drift repair runs one begin/finalize cycle per file in one shell.
        destination = self.out / "SKILL.md"
        self.out.mkdir()
        destination.write_bytes(b"one\n")
        self.record((destination, sha(b"one\n")))
        self.prepare(b"two\n", "two")
        self.prepare(b"three\n", "three")
        done = self.run_helper(
            'for version in two three; do asha_artifact_begin codex; '
            'asha_artifact_install_prepared codex /source/a.md "$1" ' + KIND + ' "$HOME/$version"; '
            'asha_artifact_finalize codex 0; done', destination)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(b"three\n", destination.read_bytes())
        self.assertEqual([sha(b"three\n")], [r["sha256"] for r in json.loads(self.manifest.read_text())["artifacts"]])

    def test_retire_removes_owned_bytes_and_preserves_edited_ones(self):
        destination = self.out / "retired.json"
        self.out.mkdir()
        call = ('asha_artifact_begin codex; printf "%s" "$ASHA_ARTIFACT_STAGE" > "$HOME/stage-path"; '
                'asha_artifact_retire_prepared codex /source/a.md "$1" codex-retired "$2"')
        prepared = self.prepare(b"shipped\n")
        for content, recorded, kept, staged in (
                (b"shipped\n", None, False, None), (b"earlier\n", sha(b"earlier\n"), False, None),
                (b"edited\n", sha(b"earlier\n"), True, sha(b"earlier\n")), (b"edited\n", None, True, sha(b"shipped\n"))):
            with self.subTest(content=content, recorded=recorded):
                destination.write_bytes(content)
                self.record(*([(destination, recorded)] if recorded else []))
                done = self.run_helper(call, destination, prepared)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual(kept, destination.exists())
                self.assertEqual(staged, json.loads(self.staged())["sha256"] if self.staged() else None)

    def test_dry_run_changes_nothing_and_still_refuses(self):
        destination = self.out / "SKILL.md"
        done = self.install(destination, b"new\n", options="DRY_RUN=1;")
        self.assertEqual((0, False, ""), (done.returncode, self.out.exists(), self.staged()))
        self.assertIn(f"EMIT [{KIND}]", done.stdout)
        self.out.mkdir()
        destination.write_bytes(b"mine\n")
        done = self.install(destination, b"new\n", options="DRY_RUN=1;")
        self.assertEqual((2, b"mine\n"), (done.returncode, destination.read_bytes()))

    def test_hashing_works_without_sha256sum(self):
        # Stock macOS has no sha256sum; the interpreter remains the fallback.
        bare = self.home / "bare-bin"
        bare.mkdir()
        for tool in ("bash", "cat", "cmp", "dirname", "mkdir", "mktemp", "mv", "rm", "readlink", "ln"):
            for folder in ("/usr/bin", "/bin"):
                if Path(folder, tool).exists():
                    (bare / tool).symlink_to(Path(folder, tool))
                    break
        data = self.prepare(b"generated\n")
        done = self.run_helper('asha_artifact_hash "$1"', data, path=f"{self.bin}:{bare}")
        self.assertEqual((0, sha(b"generated\n") + "\n"), (done.returncode, done.stdout), done.stderr)
        done = self.run_helper('asha_artifact_hash "$1"', data)
        self.assertEqual((0, sha(b"generated\n") + "\n"), (done.returncode, done.stdout), done.stderr)

    def test_an_unreadable_file_is_an_error_not_a_hash(self):
        done = self.run_helper('asha_artifact_hash "$1" || exit 9', self.home / "absent")
        self.assertEqual((9, ""), (done.returncode, done.stdout))


if __name__ == "__main__":
    unittest.main()
