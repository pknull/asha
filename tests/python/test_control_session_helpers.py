"""Helpers a session starts (#3): subagents and direct harness runs. Observation only."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from lib.control import session_helpers as helpers


def runs(command):
    return [(run['harness'], run['model']) for run in helpers.direct_runs(command)]


class DirectRunCommandTests(unittest.TestCase):
    """A command counts only where a harness is the program at a command position."""

    def test_mentions_are_not_runs(self):
        mentions = [
            'grep -rn "codex exec" .',
            "rg 'claude -p' docs/",
            'codex --version',
            'codex exec --help',
            'claude --help',
            'claude -p --help',
            'copilot -h',
            'opencode run --help',
            'pi --version',
            "cat > brief.md <<'EOF'\ncodex exec \"do the work\"\nclaude -p hi\nEOF",
            'cat <<-EOF > brief.md\n\tcodex exec x\n\tEOF',
            'echo "claude -p hi" > note.txt',
            'git commit -m "feat: run codex exec in tests"',
            'which codex && codex --version',
            'ps aux | grep claude',
            "pgrep -f 'codex exec'",
            "jq . <<< '{\"cmd\":\"codex exec\"}'",
            '# codex exec later',
            'ls; # claude -p maybe',
            'command -v codex',
            'man opencode',
            'for h in codex claude; do echo "$h"; done',
            'codex',
            'claude --resume abc',
            'opencode',
            'printf "%s\\n" "pi -p x" | tee notes.md',
            'python3 -c "import os; os.system(\'codex exec x\')"',
        ]
        for command in mentions:
            with self.subTest(command=command):
                self.assertEqual(runs(command), [])

    def test_runs_with_harness_and_model(self):
        cases = {
            'codex exec "fix it"': [('codex', None)],
            'cd /tmp/x && codex exec -m gpt-6.2-sol "hi"': [('codex', 'gpt-6.2-sol')],
            'codex -m o9 exec hi': [('codex', 'o9')],
            "codex exec -c model='gpt-6' hi": [('codex', 'gpt-6')],
            'codex e "short alias"': [('codex', None)],
            'timeout 600 codex exec --model o9 x > log 2>&1 &': [('codex', 'o9')],
            'nohup claude -p "hi" --model haiku &': [('claude', 'haiku')],
            'claude --print --model=claude-sonnet-5-5 "q"': [('claude', 'claude-sonnet-5-5')],
            'env -u FOO ASHA_X=1 claude --print q': [('claude', None)],
            "bash -lc 'opencode run \"hi\" -m anthropic/claude-x'": [('opencode', 'anthropic/claude-x')],
            'out="$(pi -p hello --model local-7b)"': [('pi', 'local-7b')],
            'asha codex exec x': [('codex', None)],
            'copilot -p "x" --model gpt-5': [('copilot', 'gpt-5')],
            'copilot --prompt x': [('copilot', None)],
            'npx -y @openai/codex exec hi': [('codex', None)],
            'codex exec "$(cat brief.md)"': [('codex', None)],
            'CODEX_HOME=/x codex e hi': [('codex', None)],
            '$HOME/.local/bin/claude -p hi': [('claude', None)],
            'if claude -p q; then echo ok; fi': [('claude', None)],
            'setsid nohup codex exec x </dev/null >/dev/null 2>&1 &': [('codex', None)],
            'echo start\ncodex exec one\nclaude -p two': [('codex', None), ('claude', None)],
            'cat brief.md | codex exec -': [('codex', None)],
            'systemd-run --user --scope -p MemoryMax=2G codex exec x': [('codex', None)],
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(runs(command), expected)

    def test_unparseable_or_huge_commands_count_nothing(self):
        self.assertEqual(runs('codex exec "unterminated'), [])
        self.assertEqual(runs(''), [])
        self.assertEqual(runs(None), [])
        # Runs in one command are bounded; a generated script cannot flood the row.
        self.assertEqual(len(helpers.direct_runs('codex exec x\n' * 500)), helpers.RUNS_PER_COMMAND)

    def test_a_model_name_is_clipped_to_a_safe_token(self):
        self.assertEqual(runs('codex exec -m "$(evil)" x'), [('codex', None)])
        self.assertEqual(runs('claude -p --model "a b" x'), [('claude', None)])


class ProcessArgvTests(unittest.TestCase):
    """The process table classifies argv as executed: no shell strings are parsed."""

    def test_argv_shapes(self):
        cases = [
            (['claude', '-p', '--model', 'haiku', 'q'], ('claude', 'haiku')),
            (['node', '/home/u/.asdf/installs/nodejs/24/bin/codex', 'exec', 'x'], ('codex', None)),
            (['/home/u/lib/vendor/x86_64/codex/codex', 'exec', '-m', 'o9', 'x'], ('codex', 'o9')),
            (['node', '/home/u/.local/bin/pi', '-p', 'q'], ('pi', None)),
            (['/home/u/.local/share/claude/versions/2.1.334', '-p', 'q'], ('claude', None)),
            (['opencode', 'run', 'hi'], ('opencode', None)),
            (['bash', '/home/u/.asdf/shims/codex', 'exec', 'x'], ('codex', None)),
        ]
        for argv, expected in cases:
            with self.subTest(argv=argv):
                run = helpers.classify_argv(argv)
                self.assertEqual((run['harness'], run['model']), expected)
        for argv in (['claude'], ['codex', 'app-server', 'daemon'], ['zsh', '-c', 'codex exec x'],
                     ['timeout', '600', 'codex', 'exec', 'x'], ['grep', 'codex exec'], ['codex', '--version'],
                     ['python3', '/repo/lib/control/session_child.py', '10', '1', '/repo/bin/asha', 'claude', '-p']):
            with self.subTest(argv=argv):
                self.assertIsNone(helpers.classify_argv(argv))
        self.assertEqual(helpers.harness_program(['node', '/x/bin/codex']), 'codex')
        self.assertEqual(helpers.harness_program(['claude', '--resume', 'x']), 'claude')
        self.assertIsNone(helpers.harness_program(['zsh', '-c', 'claude']))


class HelperLogTests(unittest.TestCase):
    """The bounded per-session record: counts, running subagents, run records."""

    def test_subagents_start_stop_and_count_by_type(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=100.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=101.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=102.0)   # a repeated start counts once
        self.assertEqual(log['started'], 2)
        self.assertEqual(log['kinds'], {'subagent:general-purpose': 1, 'subagent:Explore': 1})
        self.assertEqual(sorted(log['subagents']), ['a1', 'a2'])
        log = helpers.subagent_stopped(log, 'a1')
        self.assertEqual(list(log['subagents']), ['a2'])
        log = helpers.subagent_stopped(log, 'never-started')
        self.assertEqual(list(log['subagents']), ['a2'])
        self.assertEqual(log['started'], 2)
        # A resumed subagent (or a teammate taking a message) fires SubagentStart
        # again under the same id: running again, never counted twice.
        log = helpers.subagent_started(log, 'a1', 'general-purpose', at=103.0)
        self.assertEqual((sorted(log['subagents']), log['started']), (['a1', 'a2'], 2))

    def test_a_stop_names_the_subagents_still_running(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=1.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=2.0)
        # The payload lists a1 still running: a2 ended unseen.
        kept = helpers.turn_ended(log, [('a1', 'general-purpose')], at=3.0)
        self.assertEqual((list(kept['subagents']), kept['started']), (['a1'], 2))
        # An id whose start was lost is added and counted once.
        found = helpers.turn_ended(kept, [('a1', 'general-purpose'), ('a9', 'Plan')], at=4.0)
        self.assertEqual((sorted(found['subagents']), found['started']), (['a1', 'a9'], 3))
        self.assertEqual(helpers.turn_ended(found, [('a1', 'x'), ('a9', 'Plan')], at=5.0)['started'], 3)
        ended = helpers.turn_ended(log, [], at=3.0)
        self.assertEqual((ended['subagents'], ended['untracked'], ended['started']), ({}, 0, 2))
        # A Stop that did not say leaves the record as it was.
        self.assertEqual(sorted(helpers.turn_ended(log, None)['subagents']), ['a1', 'a2'])
        self.assertEqual(helpers.process_restarted(log)['subagents'], {})

    def test_past_the_caps(self):
        log = None
        for n in range(helpers.SUBAGENT_CAP + 3):
            log = helpers.subagent_started(log, f'a{n}', f'type{n}', at=float(n))
        # Ids past the cap are counted as running but not kept.
        self.assertEqual(len(log['subagents']), helpers.SUBAGENT_CAP)
        self.assertEqual(log['untracked'], 3)
        self.assertEqual(log['started'], helpers.SUBAGENT_CAP + 3)
        # Kinds past the cap are counted under one 'other' label per kind.
        self.assertEqual(len([k for k in log['kinds'] if k != 'subagent:other']), helpers.KIND_CAP)
        self.assertEqual(log['kinds']['subagent:other'], helpers.SUBAGENT_CAP + 3 - helpers.KIND_CAP)
        # The stop of an id started past the cap ends one untracked subagent;
        # a stop for an id never started (Claude's internal agents) ends none.
        self.assertEqual(helpers.subagent_stopped(log, f'a{helpers.SUBAGENT_CAP + 1}')['untracked'], 2)
        self.assertEqual(helpers.subagent_stopped(log, 'never-started')['untracked'], 3)
        for n in range(helpers.RUN_RECORD_CAP + 5):
            log = helpers.run_started(log, {'harness': 'codex', 'model': None}, at=float(n), tool_id=f't{n}')
        self.assertEqual(len(log['runs']), helpers.RUN_RECORD_CAP)
        self.assertEqual(log['runs'][0]['tool'], 't5')
        self.assertEqual(log['kinds']['run:codex'], helpers.RUN_RECORD_CAP + 5)

    def test_a_malformed_stored_record_reads_as_empty(self):
        for stored in ('junk', {'started': 'x', 'kinds': [], 'subagents': None, 'runs': 'no'}, 7):
            log = helpers.subagent_started(stored, 'a1', 'general-purpose', at=1.0)
            self.assertEqual((log['started'], list(log['subagents'])), (1, ['a1']))

    def test_processes_bind_to_hook_starts_or_count_once(self):
        log = helpers.run_started(None, {'harness': 'codex', 'model': 'o9'}, at=1000.0, tool_id='toolu_1')
        proc = dict(pid=4242, start=777, started_at=1000.4, harness='codex', model='o9')
        log, changed = helpers.bind(log, [proc])
        self.assertTrue(changed)
        self.assertEqual((log['started'], log['runs'][0]['proc']), (1, [4242, 777]))
        # Seen again: nothing changes and nothing is counted twice.
        self.assertEqual(helpers.bind(log, [proc]), (log, False))
        # A process no hook reported (a script started it) is counted once, as seen.
        script = dict(pid=5000, start=900, started_at=1200.0, harness='claude', model=None)
        log, changed = helpers.bind(log, [proc, script])
        self.assertTrue(changed)
        self.assertEqual(log['started'], 2)
        self.assertEqual(log['kinds'], {'run:codex:o9': 1, 'run:claude': 1})
        self.assertEqual(helpers.bind(log, [proc, script])[1], False)
        # A process far older than an open hook start is not that start.
        log = helpers.run_started(log, {'harness': 'claude', 'model': None}, at=5000.0, tool_id='toolu_2')
        old = dict(pid=6000, start=1, started_at=100.0, harness='claude', model=None)
        log, _ = helpers.bind(log, [old])
        self.assertEqual(log['started'], 4)
        self.assertIsNone(next(r for r in log['runs'] if r['tool'] == 'toolu_2')['proc'])


def _write_proc(root, pid, ppid, start, argv, env=None):
    d = Path(root, str(pid))
    d.mkdir()
    name = (argv[0].rsplit('/', 1)[-1] if argv else 'x')[:15]
    (d / 'stat').write_text(f'{pid} ({name}) S {ppid} {pid} {pid} 0 -1 4194304 0 0 0 0 0 0 0 0 20 0 1 0 {start} 0 0')
    (d / 'cmdline').write_bytes(b'\0'.join(a.encode() for a in argv) + (b'\0' if argv else b''))
    (d / 'environ').write_bytes(b'\0'.join(f'{k}={v}'.encode() for k, v in (env or {}).items()))


class ProcessScanTests(unittest.TestCase):
    """The process table: which harness runs are live, and whose they are."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proc = self.temp.name
        Path(self.proc, 'stat').write_text('cpu  1 2 3\nbtime 1000\n')
        helpers.clear_scan_cache()
        hub = {'ASHA_HUB_SESSION_ID': 'sid-room'}
        managed = {'ASHA_MANAGED_SESSION_ID': 'sid-worker'}
        tick = os.sysconf('SC_CLK_TCK')
        self.tick = tick
        # A Room: pane shell 100 -> its own claude 101 -> tool shell 102 -> claude -p 103.
        _write_proc(self.proc, 100, 1, 10 * tick, ['bash'], hub)
        _write_proc(self.proc, 101, 100, 11 * tick, ['claude', '--append-system-prompt-file', 'x'], hub)
        _write_proc(self.proc, 102, 101, 20 * tick, ['zsh', '-c', 'claude -p hi'], hub)
        _write_proc(self.proc, 103, 102, 21 * tick, ['claude', '-p', '--model', 'haiku', 'hi'], hub)
        # A codex exec the Room backgrounded with setsid: reparented, found by its marker.
        _write_proc(self.proc, 110, 1, 30 * tick, ['node', '/n/bin/codex', 'exec', 'x'], hub)
        _write_proc(self.proc, 111, 110, 30 * tick, ['/n/vendor/codex/codex', 'exec', 'x'], hub)
        # A run whose environment was scrubbed, still under the pane.
        _write_proc(self.proc, 120, 102, 40 * tick, ['claude', '-p', 'scrubbed'], {})
        # A worker started from the Room's pane: its run sits under the pane but is the worker's.
        _write_proc(self.proc, 140, 102, 45 * tick, ['codex', 'exec', 'w'], {'ASHA_MANAGED_SESSION_ID': 'sid-inner'})
        # Only mentions and the session's own harness: never runs.
        _write_proc(self.proc, 130, 101, 41 * tick, ['grep', 'codex exec'], hub)
        _write_proc(self.proc, 131, 101, 42 * tick, ['codex', '--version'], hub)
        # A structured worker: owner 200 -> guardian 201 -> provider claude -p 202 -> its direct run 204.
        _write_proc(self.proc, 200, 1, 50 * tick, ['python3', '-m', 'owner'], {})
        _write_proc(self.proc, 201, 200, 51 * tick,
                    ['/bin/python3', '/r/lib/control/session_child.py', '10', '200', '/r/bin/asha', 'claude', '-p'],
                    managed)
        _write_proc(self.proc, 202, 201, 51 * tick, ['claude', '-p', '--output-format', 'stream-json'], managed)
        _write_proc(self.proc, 203, 202, 60 * tick, ['zsh', '-c', 'x'], managed)
        _write_proc(self.proc, 204, 203, 61 * tick, ['opencode', 'run', '-m', 'p/m', 'hi'], managed)
        # A pane whose own harness is itself a prompt-mode run: launcher 400 -> copilot 401 -> its run 403.
        oneshot = {'ASHA_HUB_SESSION_ID': 'sid-oneshot'}
        _write_proc(self.proc, 400, 1, 80 * tick, ['bash', '/r/bin/asha', 'copilot', '--prompt=go'], oneshot)
        _write_proc(self.proc, 401, 400, 80 * tick, ['node', '/n/bin/copilot', '--prompt=go'], oneshot)
        _write_proc(self.proc, 402, 401, 81 * tick, ['bash', '-c', 'claude -p q'], oneshot)
        _write_proc(self.proc, 403, 402, 82 * tick, ['claude', '-p', 'q'], oneshot)
        # A pane that is the prompt-mode harness itself.
        _write_proc(self.proc, 410, 1, 83 * tick, ['copilot', '--prompt=solo'], {'ASHA_HUB_SESSION_ID': 'sid-solo'})
        # Another session's run, and a stranger's.
        _write_proc(self.proc, 300, 1, 70 * tick, ['codex', 'exec', 'y'], {'ASHA_HUB_SESSION_ID': 'other'})
        _write_proc(self.proc, 301, 1, 71 * tick, ['pi', '-p', 'z'], {})

    def runs_of(self, sid, root):
        return sorted((r['pid'], r['harness'], r['model'])
                      for r in helpers.session_runs(helpers.scan(self.proc), sid, root))

    def test_room_runs_by_marker_and_by_pane_tree(self):
        self.assertEqual(self.runs_of('sid-room', 100),
                         [(103, 'claude', 'haiku'), (110, 'codex', None), (120, 'claude', None)])
        # Without the pane, only the marker attributes: the scrubbed run is missed.
        self.assertEqual(self.runs_of('sid-room', None), [(103, 'claude', 'haiku'), (110, 'codex', None)])

    def test_another_sessions_marker_outranks_the_pane_tree(self):
        self.assertNotIn(140, [pid for pid, _, _ in self.runs_of('sid-room', 100)])
        self.assertEqual(self.runs_of('sid-inner', None), [(140, 'codex', None)])

    def test_a_panes_own_harness_is_never_its_helper(self):
        # A prompt-mode harness in its own pane is the session, not a run it started,
        # and the runs it starts are not hidden under it.
        self.assertEqual(self.runs_of('sid-oneshot', 400), [(403, 'claude', None)])
        self.assertEqual(self.runs_of('sid-solo', 410), [])

    def test_structured_worker_runs_exclude_its_own_provider(self):
        self.assertEqual(self.runs_of('sid-worker', 200), [(204, 'opencode', 'p/m')])
        self.assertEqual(self.runs_of('sid-worker', None), [(204, 'opencode', 'p/m')])

    def test_start_times_are_wall_clock(self):
        run = next(r for r in helpers.session_runs(helpers.scan(self.proc), 'sid-room', 100) if r['pid'] == 103)
        self.assertEqual((run['start'], run['started_at']), (21 * self.tick, 1021.0))

    def test_an_unreadable_table_is_unknown_not_empty(self):
        self.assertIsNone(helpers.scan(os.path.join(self.proc, 'absent')))
        self.assertIsNone(helpers.session_runs(None, 'sid-room', 100))


class PresentTests(unittest.TestCase):
    def test_nothing_running_keeps_the_row_quiet(self):
        shown = helpers.present(None, harness='claude', runs=[], subagents_live=True)
        self.assertEqual((shown['label'], shown['running'], shown['started']), ('', [], 0))
        self.assertEqual(shown['subagents']['running'], 0)

    def test_running_helpers_and_the_compact_label(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=1000.0)
        log = helpers.run_started(log, {'harness': 'codex', 'model': 'o9'}, at=1001.0, tool_id='t1')
        log = helpers.run_started(log, {'harness': 'claude', 'model': None}, at=1002.0, tool_id='t2')
        live = [dict(pid=7, start=1, started_at=1001.2, harness='codex', model='o9')]
        shown = helpers.present(log, harness='claude', runs=live, subagents_live=True)
        self.assertEqual(shown['label'], '2 helpers (1 subagent, 1 codex run)')
        self.assertEqual(shown['started'], 3)
        self.assertEqual([(e['kind'], e.get('type') or e.get('harness'), e['started_at']) for e in shown['running']],
                         [('subagent', 'general-purpose', 1000.0), ('run', 'codex', 1001.2)])
        self.assertEqual(shown['by_kind'], [
            {'kind': 'subagent', 'type': 'general-purpose', 'count': 1},
            {'kind': 'run', 'harness': 'codex', 'model': 'o9', 'count': 1},
            {'kind': 'run', 'harness': 'claude', 'model': None, 'count': 1}])
        # Once the harness process cannot hold subagents, none is shown running.
        quiet = helpers.present(log, harness='claude', runs=[], subagents_live=False)
        self.assertEqual((quiet['label'], quiet['subagents']['running']), ('', 0))

    def test_a_harness_that_cannot_report_says_unknown(self):
        shown = helpers.present(None, harness='copilot', runs=[], subagents_live=True)
        self.assertIsNone(shown['subagents']['running'])
        self.assertIsNone(shown['subagents']['started'])
        self.assertTrue(shown['subagents']['detail'])
        self.assertFalse(shown['runs']['starts_reported'])
        # An unreadable process table leaves running runs unknown too.
        blind = helpers.present(None, harness='claude', runs=None, subagents_live=True)
        self.assertIsNone(blind['runs']['running'])
        self.assertIn('unknown', blind['runs']['detail'])

    def test_untracked_subagents_count_in_the_label(self):
        log = None
        for n in range(helpers.SUBAGENT_CAP + 2):
            log = helpers.subagent_started(log, f'a{n}', 'general-purpose', at=float(n))
        shown = helpers.present(log, harness='claude', runs=[], subagents_live=True)
        self.assertEqual(shown['subagents']['running'], helpers.SUBAGENT_CAP + 2)
        self.assertEqual(len(shown['running']), helpers.SUBAGENT_CAP)
        self.assertEqual(shown['label'], f'{helpers.SUBAGENT_CAP + 2} helpers ({helpers.SUBAGENT_CAP + 2} subagents)')


if __name__ == '__main__':
    unittest.main()
