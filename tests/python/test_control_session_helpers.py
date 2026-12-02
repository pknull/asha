"""Helpers a session starts (#3): subagents and direct harness runs. Observation only."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from lib.control import session_helpers as helpers


class ProcessArgvTests(unittest.TestCase):
    """The process table classifies argv as executed: no shell strings are parsed."""

    def test_argv_shapes(self):
        cases = [
            (['claude', '-p', '--model', 'haiku', 'q'], 'claude'),
            (['node', '/home/u/.asdf/installs/nodejs/24/bin/codex', 'exec', 'x'], 'codex'),
            (['/home/u/lib/vendor/x86_64/codex/codex', 'exec', '-m', 'o9', 'x'], 'codex'),
            (['node', '/home/u/.local/bin/pi', '-p', 'q'], 'pi'),
            (['/home/u/.local/share/claude/versions/2.1.334', '-p', 'q'], 'claude'),
            (['opencode', 'run', 'hi'], 'opencode'),
            (['bash', '/home/u/.asdf/shims/codex', 'exec', 'x'], 'codex'),
        ]
        for argv, expected in cases:
            with self.subTest(argv=argv):
                self.assertEqual(helpers.classify_argv(argv), expected)
        for argv in (['claude'], ['codex', 'app-server', 'daemon'], ['zsh', '-c', 'codex exec x'],
                     ['timeout', '600', 'codex', 'exec', 'x'], ['grep', 'codex exec'], ['codex', '--version'],
                     ['python3', '/repo/lib/control/session_child.py', '10', '1', '/repo/bin/asha', 'claude', '-p']):
            with self.subTest(argv=argv):
                self.assertIsNone(helpers.classify_argv(argv))
        self.assertEqual(helpers.harness_program(['node', '/x/bin/codex']), 'codex')
        self.assertEqual(helpers.harness_program(['claude', '--resume', 'x']), 'claude')
        self.assertIsNone(helpers.harness_program(['zsh', '-c', 'claude']))

    def test_no_shell_command_parser_remains(self):
        # Decision A: direct runs come from the process table alone.
        for name in ('direct_runs', 'run_started', 'bind'):
            self.assertFalse(hasattr(helpers, name), name)


class HelperLogTests(unittest.TestCase):
    """The bounded per-session record: who was seen, what runs, what ended."""

    def test_subagents_start_stop_and_count_by_type(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=100.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=101.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=102.0)   # a repeated start counts once
        self.assertEqual(log['seen'], {'a1': 'general-purpose', 'a2': 'Explore'})
        self.assertEqual(sorted(log['running']), ['a1', 'a2'])
        log = helpers.subagent_stopped(log, 'a1', at=103.0)
        self.assertEqual(list(log['running']), ['a2'])
        log = helpers.subagent_stopped(log, 'never-started', at=104.0)
        self.assertEqual((list(log['running']), len(log['seen'])), (['a2'], 2))
        # A resumed subagent (or a teammate taking a message) fires SubagentStart
        # again under the same id, after its stop: running again, never counted twice.
        log = helpers.subagent_started(log, 'a1', 'general-purpose', at=105.0)
        self.assertEqual((sorted(log['running']), len(log['seen'])), (['a1', 'a2'], 2))

    def test_a_stop_names_the_subagents_still_running(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=1.0)
        log = helpers.subagent_started(log, 'a2', 'Explore', at=2.0)
        # The payload lists a1 still running: a2 ended unseen.
        kept = helpers.turn_ended(log, [('a1', 'general-purpose')], at=3.0)
        self.assertEqual((list(kept['running']), len(kept['seen'])), (['a1'], 2))
        # An id whose start was lost is added and counted once.
        found = helpers.turn_ended(kept, [('a1', 'general-purpose'), ('a9', 'Plan')], at=4.0)
        self.assertEqual((sorted(found['running']), len(found['seen'])), (['a1', 'a9'], 3))
        self.assertEqual(len(helpers.turn_ended(found, [('a1', 'x'), ('a9', 'Plan')], at=5.0)['seen']), 3)
        ended = helpers.turn_ended(log, [], at=3.0)
        self.assertEqual((ended['running'], ended['running_more_at'], len(ended['seen'])), ({}, None, 2))
        # A Stop that did not say leaves the record as it was.
        self.assertEqual(sorted(helpers.turn_ended(log, None, at=3.0)['running']), ['a1', 'a2'])
        self.assertEqual(helpers.process_restarted(log, at=3.0)['running'], {})

    def test_past_the_caps_totals_stop_and_never_drift(self):
        log = None
        for n in range(helpers.CAP + 3):
            log = helpers.subagent_started(log, f'a{n}', f'type{n}', at=float(n))
        # Detail stops at the cap; the total reads 'or more' instead of growing.
        self.assertEqual((len(log['seen']), log['seen_more']), (helpers.CAP, True))
        self.assertEqual(len(log['running']), helpers.CAP)
        self.assertEqual(log['running_more_at'], float(helpers.CAP + 2))
        # A repeated start or stop past the cap changes nothing it should not.
        again = helpers.subagent_started(log, f'a{helpers.CAP + 1}', 'x', at=float(helpers.CAP + 9))
        self.assertEqual((len(again['seen']), again['seen_more']), (helpers.CAP, True))
        stopped = helpers.subagent_stopped(log, f'a{helpers.CAP + 1}', at=float(helpers.CAP + 9))
        self.assertEqual((len(stopped['seen']), len(stopped['running'])), (helpers.CAP, helpers.CAP))
        processes = [dict(pid=n, start=n, started_at=float(n), harness='codex') for n in range(helpers.CAP + 5)]
        runs, changed = helpers.runs_seen(None, processes, at=1.0)
        self.assertTrue(changed)
        self.assertEqual((len(runs['runs']), runs['runs_more']), (helpers.CAP, True))
        self.assertEqual(helpers.runs_seen(runs, processes, at=2.0), (runs, False))

    def test_the_ended_set_is_bounded(self):
        log = None
        for n in range(helpers.ENDED_CAP + 10):
            log = helpers.subagent_stopped(log, f'z{n}', at=float(n))
        self.assertEqual(len(log['ended']), helpers.ENDED_CAP)
        # The newest stops are the ones kept.
        self.assertIn(f'z{helpers.ENDED_CAP + 9}', log['ended'])
        self.assertNotIn('z0', log['ended'])

    def test_a_malformed_stored_record_reads_as_empty(self):
        for stored in ('junk', {'seen': 'x', 'running': [], 'ended': None, 'runs': 'no'}, 7,
                       {'running': {'bad id!': {'type': 'x', 'at': 'late'}}, 'ended': {'b': 'never'}}):
            log = helpers.subagent_started(stored, 'a1', 'general-purpose', at=1.0)
            self.assertEqual((len(log['seen']), list(log['running'])), (1, ['a1']))

    def test_a_process_counts_once_by_its_identity(self):
        proc = dict(pid=4242, start=777, started_at=1000.4, harness='codex')
        log, changed = helpers.runs_seen(None, [proc], at=1000.5)
        self.assertTrue(changed)
        self.assertEqual(log['runs'], [dict(harness='codex', pid=4242, start=777, first_seen=1000.5)])
        # Seen again: nothing changes and nothing is counted twice.
        self.assertEqual(helpers.runs_seen(log, [proc], at=1001.0), (log, False))
        # The same pid with another start time is another process.
        reused = dict(proc, start=999)
        log, changed = helpers.runs_seen(log, [reused], at=1002.0)
        self.assertEqual((changed, len(log['runs'])), (True, 2))
        # No argument text is kept: a record holds harness, pid, start and first seen only.
        self.assertEqual({frozenset(r) for r in log['runs']}, {frozenset({'harness', 'pid', 'start', 'first_seen'})})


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
        return sorted((r['pid'], r['harness'])
                      for r in helpers.session_runs(helpers.scan(self.proc), sid, root))

    def test_room_runs_by_marker_and_by_pane_tree(self):
        self.assertEqual(self.runs_of('sid-room', 100), [(103, 'claude'), (110, 'codex'), (120, 'claude')])
        # Without the pane, only the marker attributes: the scrubbed run is missed.
        self.assertEqual(self.runs_of('sid-room', None), [(103, 'claude'), (110, 'codex')])

    def test_another_sessions_marker_outranks_the_pane_tree(self):
        self.assertNotIn(140, [pid for pid, _ in self.runs_of('sid-room', 100)])
        self.assertEqual(self.runs_of('sid-inner', None), [(140, 'codex')])

    def test_a_panes_own_harness_is_never_its_helper(self):
        # A prompt-mode harness in its own pane is the session, not a run it started,
        # and the runs it starts are not hidden under it.
        self.assertEqual(self.runs_of('sid-oneshot', 400), [(403, 'claude')])
        self.assertEqual(self.runs_of('sid-solo', 410), [])

    def test_structured_worker_runs_exclude_its_own_provider(self):
        self.assertEqual(self.runs_of('sid-worker', 200), [(204, 'opencode')])
        self.assertEqual(self.runs_of('sid-worker', None), [(204, 'opencode')])

    def test_start_times_are_wall_clock(self):
        run = next(r for r in helpers.session_runs(helpers.scan(self.proc), 'sid-room', 100) if r['pid'] == 103)
        self.assertEqual((run['start'], run['started_at']), (21 * self.tick, 1021.0))

    def test_an_unreadable_table_is_unknown_not_empty(self):
        self.assertIsNone(helpers.scan(os.path.join(self.proc, 'absent')))
        self.assertIsNone(helpers.session_runs(None, 'sid-room', 100))

    def test_a_process_vanishing_mid_scan_is_skipped(self):
        # Listed, then gone before its stat is read: the scan goes on without it.
        Path(self.proc, '999').mkdir()
        table = helpers.scan(self.proc)
        self.assertNotIn(999, table['processes'])
        self.assertFalse(helpers._same(self.proc, 999, 1))

    def test_ordering_13_a_reused_pid_never_inherits_a_cached_sample(self):
        # Sampled: pid 103 is sid-room's claude -p. It exits; another session's
        # process takes pid 103 before the cached table expires.
        table = helpers.scan(self.proc)
        for name in ('stat', 'cmdline', 'environ'):
            Path(self.proc, '103', name).unlink()
        Path(self.proc, '103').rmdir()
        _write_proc(self.proc, 103, 1, 99 * self.tick, ['codex', 'exec', 'b'], {'ASHA_HUB_SESSION_ID': 'sid-b'})
        self.assertIs(helpers.scan(self.proc), table)   # still the cached sample
        self.assertEqual([r['pid'] for r in helpers.session_runs(table, 'sid-b', None)], [])
        self.assertNotIn(103, [r['pid'] for r in helpers.session_runs(table, 'sid-room', 100)])

    def test_ordering_14_an_unreadable_environment_under_the_pane_is_unknown(self):
        # No fallback to the containing Room: the process may carry another session's marker.
        Path(self.proc, '120', 'environ').unlink()
        self.assertIsNone(helpers.session_runs(helpers.scan(self.proc), 'sid-room', 100))
        # Outside any pane it could never be attributed without a marker: left out, nothing unknown.
        self.assertEqual(self.runs_of('sid-room', None), [(103, 'claude'), (110, 'codex')])


class PresentTests(unittest.TestCase):
    def test_nothing_running_keeps_the_row_quiet(self):
        shown = helpers.present(None, harness='claude', runs=[], subagents_live=True)
        self.assertEqual((shown['label'], shown['running'], shown['started']), ('', [], 0))
        self.assertEqual(shown['subagents']['running'], 0)

    def test_running_helpers_and_the_compact_label(self):
        log = helpers.subagent_started(None, 'a1', 'general-purpose', at=1000.0)
        live = [dict(pid=7, start=1, started_at=1001.2, harness='codex')]
        log, _ = helpers.runs_seen(log, live + [dict(pid=8, start=2, started_at=1001.5, harness='claude')], at=1002.0)
        shown = helpers.present(log, harness='claude', runs=live, subagents_live=True)
        self.assertEqual(shown['label'], '2 helpers (1 subagent, 1 codex run)')
        self.assertEqual(shown['started'], 3)
        self.assertEqual([(e['kind'], e.get('type') or e.get('harness'), e['started_at']) for e in shown['running']],
                         [('subagent', 'general-purpose', 1000.0), ('run', 'codex', 1001.2)])
        self.assertEqual(shown['by_kind'], [
            {'kind': 'subagent', 'type': 'general-purpose', 'count': 1},
            {'kind': 'run', 'harness': 'codex', 'count': 1},
            {'kind': 'run', 'harness': 'claude', 'count': 1}])
        # Once the harness process cannot hold subagents, none is shown running.
        quiet = helpers.present(log, harness='claude', runs=[], subagents_live=False)
        self.assertEqual((quiet['label'], quiet['subagents']['running']), ('', 0))

    def test_a_harness_that_cannot_report_says_unknown(self):
        shown = helpers.present(None, harness='copilot', runs=[], subagents_live=True)
        self.assertIsNone(shown['subagents']['running'])
        self.assertIsNone(shown['subagents']['started'])
        self.assertTrue(shown['subagents']['detail'])
        self.assertEqual(shown['runs']['detail'], helpers.RUNS_SEEN)
        # An unreadable process table leaves running runs unknown too.
        blind = helpers.present(None, harness='claude', runs=None, subagents_live=True)
        self.assertIsNone(blind['runs']['running'])
        self.assertEqual(blind['runs']['detail'], helpers.RUNS_UNKNOWN)

    def test_past_the_cap_the_label_reads_or_more(self):
        log = None
        for n in range(helpers.CAP + 2):
            log = helpers.subagent_started(log, f'a{n}', 'general-purpose', at=float(n))
        shown = helpers.present(log, harness='claude', runs=[], subagents_live=True)
        self.assertEqual(shown['subagents']['running'], helpers.CAP)
        self.assertTrue(shown['subagents']['running_more'])
        self.assertEqual(len(shown['running']), helpers.CAP)
        self.assertEqual(shown['label'], f'{helpers.CAP} or more helpers ({helpers.CAP} or more subagents)')
        self.assertEqual((shown['started'], shown['started_more']), (helpers.CAP, True))


if __name__ == '__main__':
    unittest.main()
