"""The installer refuses a code plugin that lacks either bundled runtime file."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {
    'tools/acceptance_evidence.py': 'code plugin has incomplete bundled helpers',
    'modules/regression-audit.md': 'code plugin is missing a readable regression audit guide',
}


class CodeAssetsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo, self.home = Path(temp.name, 'source'), Path(temp.name, 'home')
        self.repo.mkdir()
        self.home.mkdir()
        # The installer finds its root from its own path, so it and the code
        # plugin are copies; everything else links to the checkout.
        for entry in ROOT.iterdir():
            if entry.name.startswith('.') or entry.name in ('Work', 'Memory', 'memory-local'):
                continue
            target = self.repo / entry.name
            if entry.name in ('lib', 'plugins'):
                target.mkdir()
                for child in entry.iterdir():
                    if child.name == 'install.sh':
                        shutil.copy2(child, target / child.name)
                    elif child.name == 'code':
                        shutil.copytree(child, target / child.name)
                    else:
                        (target / child.name).symlink_to(child, target_is_directory=child.is_dir())
            elif entry.name == 'install.sh':
                shutil.copy2(entry, target)
            else:
                target.symlink_to(entry, target_is_directory=entry.is_dir())

    def install(self, *args):
        env = {'PATH': os.environ['PATH'], 'HOME': str(self.home),
               'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1'}
        return subprocess.run(['bash', str(self.repo / 'install.sh'), '--only', 'code', *args],
                              cwd=self.repo, env=env, text=True, capture_output=True, timeout=120)

    def test_each_missing_file_refuses_before_any_change(self):
        for relative, message in REQUIRED.items():
            with self.subTest(missing=relative):
                path = self.repo / 'plugins/code' / relative
                saved = path.read_bytes()
                path.unlink()
                try:
                    result = self.install('--target', 'claude')
                finally:
                    path.write_bytes(saved)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(message, result.stderr)
                self.assertEqual(list(self.home.iterdir()), [], result.stdout)

    def test_complete_plugin_passes_the_check(self):
        (self.home / '.claude').mkdir()
        (self.home / '.claude/settings.json').write_text('{}\n')
        result = self.install('--target', 'claude', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        for message in REQUIRED.values():
            self.assertNotIn(message, result.stderr)


if __name__ == '__main__':
    unittest.main()
