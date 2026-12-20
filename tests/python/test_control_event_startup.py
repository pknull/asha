"""A tool event starts a fresh interpreter, so what it imports is most of what it costs."""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

from lib.control import hub_cli
from tests.python.test_control_session_closure import ClosureFixture

ROOT = Path(__file__).resolve().parents[2]
# The same entry as lib/control.sh, then a report of what it loaded.
PROGRAM = '''
import json, sys
sys.path.insert(0, sys.argv.pop(1))
from control.cli import main
code = main(sys.argv[1:])
print(json.dumps([code, sorted(sys.modules)]), file=sys.stderr)
'''
# The Memory publisher, database recovery, and the introspection stack that
# dataclasses and (on Python 3.14) argparse load: an observation uses none of them.
UNUSED = {'memory_v2', 'workspace_manifest', 'secrets', 'dataclasses', 'inspect'}


class EventStartupTests(ClosureFixture):
    def test_keystroke_events_apply_without_loading_what_they_never_use(self):
        row = self.launch()
        env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8', **self.env,
               'ASHA_HUB_SESSION_ID': row['session_id'], 'ASHA_HUB_GENERATION': str(row['generation'])}
        for stamp, event in enumerate(('prompt-submitted', 'tool-started', 'tool-completed', 'permission-requested'), 1000):
            with self.subTest(event):
                done = subprocess.run(
                    [sys.executable, '-B', '-I', '-c', PROGRAM, str(ROOT / 'lib'), 'control', 'session', 'event',
                     '--event', event, '--emitted-at', f'{stamp}.0', '--native-id', 'native-1'],
                    env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
                code, modules = json.loads(done.stderr.splitlines()[-1])
                self.assertEqual((0, '{}'), (code, done.stdout.strip()), done.stderr)
                stored = self.hub.get(row['session_id'])
                self.assertEqual((event, float(stamp)), (stored['reason'], stored['native_emitted_at']))
                self.assertEqual(set(), UNUSED & set(modules))

    def test_the_hook_arguments_read_exactly_as_argparse_reads_them(self):
        parser = hub_cli._parser('event')
        hidden = {a.dest for a in parser._actions if a.help == argparse.SUPPRESS} - {'help'}
        values = {'--event': ['tool-started', ''], '--emitted-at': ['1000.5', 'nan', ' 7 '],
                  '--native-id': ['native-1', 'a b=c'], '--cwd': ['/tmp/x y', '', 'été\n']}
        answered = 0
        for count in range(1, 5):
            for flags in itertools.permutations(values, count):
                for chosen in itertools.product(*(values[flag] for flag in flags)):
                    argv = [word for pair in zip(flags, chosen) for word in pair]
                    quick = hub_cli._tool_event_arguments(argv)
                    if '--event' not in flags:
                        self.assertIsNone(quick, argv)
                        continue
                    slow = {k: v for k, v in vars(parser.parse_args(argv)).items() if k not in hidden}
                    self.assertEqual(repr(sorted(slow.items())), repr(sorted(vars(quick).items())), argv)
                    answered += 1
        self.assertGreater(answered, 100)
        repeated = ['--event', 'tool-started', '--cwd', '/a', '--event', 'tool-completed', '--cwd', '/b']
        self.assertEqual(('tool-completed', '/b'),
                         (hub_cli._tool_event_arguments(repeated).event, hub_cli._tool_event_arguments(repeated).cwd))

    def test_anything_else_is_left_to_argparse(self):
        base = ['--event', 'tool-started']
        for argv in ([], ['--event'], ['tool-started'], ['--event=tool-started'], ['--even', 'tool-started'],
                     [*base, '--emitted-at', 'soon'], [*base, '--emitted-at', '-1'], [*base, '--cwd', '--event'],
                     [*base, '--cwd'], [*base, '--text', 'x'], [*base, '--json'], [*base, '--stop-hook-active'],
                     [*base, '--background-tasks', '1'], [*base, '--tool-kind', 'x'], [*base, 'extra'], [*base, '--', 'x'],
                     [*base, '-h', 'x']):
            with self.subTest(argv):
                self.assertIsNone(hub_cli._tool_event_arguments(argv))


if __name__ == '__main__':
    unittest.main()
