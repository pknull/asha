"""#102 phase 2: dashboard regions, grouping renders and cell-safe clipping (pure; no curses).

Golden renders live in tests/python/golden/session_dashboard/. After an intended
layout change, regenerate them with ASHA_UPDATE_GOLDEN=1 and review the diff.
"""
import os
import unittest
from pathlib import Path

from lib.control import session_layout, session_modals, session_view
from lib.control.session_view import ViewModel, merge, with_changes

GOLDEN = Path(__file__).resolve().parent / 'golden' / 'session_dashboard'
NOW = 1_000_000.0
SIZES = ((40, 12), (80, 24), (140, 40))


def row(sid, name, *, project='asha', harness='claude', created, age=5, **changes):
    return dict(dict(session_id=sid, generation=1, activity='working', project_name=project, name=name,
                     harness=harness, transport='terminal', profile='worker', lifecycle='open',
                     process_state='live', reason='Observed', pending_messages=0,
                     created_at=float(created), updated_at=NOW - age), **changes)


def fixture_rows():
    return [
        row('00000000-0001', 'lint-sweep', harness='codex', created=1, age=60, activity='needs-input',
            reason='Run make lint in /home/pknull/Code/asha'),
        row('00000000-0002', 'docs-room', created=2, age=180, activity='needs-input', transport='structured',
            profile='room', reason='Which branch?'),
        row('00000000-0003', 'issue-102', created=3, age=4, reason='Tool: Bash'),
        row('00000000-0004', 'close-audit', created=4, age=540, activity='finished', memory_saved_at=NOW - 540),
        row('00000000-0005', 'wrap-up', created=5, age=60, lifecycle='closing', activity='closing',
            closure={'generation': 1, 'state': 'closing', 'requested_at': NOW - 60, 'deadline': NOW}),
        row('00000000-0006', 'refactor-io', project='servitor', harness='codex', created=6, age=12,
            background_tasks=2),
        row('00000000-0007', 'smoke-3', project='servitor', created=7, age=360, activity='unknown',
            observed='launched'),
        row('00000000-0008', 'old-worker', project='servitor', harness='codex', created=8, age=1320,
            activity='exited', process_state='ended', reason='Exited'),
        row('00000000-0009', '幅広い名前のセッション', project='測試プロジェクト', created=9, age=90000),
    ]


def snapshot(model, **extra):
    return dict({'rows': session_view.display_rows(model), 'summary': '7 current; 1 ended; 2 need input',
                 'errors': [], 'grouping': model.grouping, 'now': NOW,
                 'attention': session_view.attention_counts(model)}, **extra)


def model(grouping='project', rows=None):
    return with_changes(merge(ViewModel(), rows or fixture_rows(), observed_at=1.0, complete=True),
                        grouping=grouping)


def render(data, *, width, height, selected=0, anchor=None, **options):
    return session_layout.plain(session_layout.render(
        data, selected=selected, anchor=anchor, width=width, height=height, **options))


class RegionTests(unittest.TestCase):
    def test_breakpoints(self):
        self.assertEqual(session_layout.layout(12, 40).mode, 'narrow')
        # A 120-column terminal paints 119 cells (the last column stays free).
        self.assertEqual(session_layout.layout(24, 118).mode, 'narrow')
        self.assertEqual(session_layout.layout(24, 119).mode, 'wide')
        wide = session_layout.layout(40, 140)
        self.assertEqual(wide.mode, 'wide')
        self.assertGreaterEqual(wide.side_x, wide.list_width)
        self.assertEqual(wide.side_x + wide.side_width, 140)
        self.assertEqual(session_layout.layout(40, 140, preview=False).mode, 'narrow')
        self.assertEqual(session_layout.layout(24, 80, peek=True).mode, 'peek')
        self.assertEqual(session_layout.layout(7, 140).mode, 'tiny')

    def test_the_wide_list_gains_the_detail_lines(self):
        self.assertGreater(session_layout.layout(24, 140).list_height, session_layout.layout(24, 100).list_height)

    def test_errors_take_a_line_from_the_list(self):
        self.assertEqual(session_layout.layout(24, 80, errors=True).list_height + 1,
                         session_layout.layout(24, 80).list_height)


class BoundsTests(unittest.TestCase):
    def test_every_size_and_grouping_fits_with_one_footer(self):
        for grouping in ('project', 'state'):
            data = snapshot(model(grouping))
            for width, height in SIZES + ((20, 8), (8, 5), (1, 1), (119, 30), (120, 30)):
                for selected in (0, 4, 8):
                    with self.subTest(grouping=grouping, width=width, height=height, selected=selected):
                        rendered = render(data, width=width, height=height, selected=selected)
                        self.assertLessEqual(len(rendered), height)
                        self.assertTrue(all(session_modals._cell_width(line) <= width for line in rendered), rendered)
                        self.assertTrue(all('\x1b' not in line for line in rendered))
                        if height >= 8:
                            self.assertEqual(len(rendered), height)
                            self.assertIn('q quit', rendered[-1])

    def test_wide_character_project_names_clip_to_cells(self):
        wide = [row('w1', '名' * 40, project='測試' * 30, created=1),
                row('w2', 'é' * 30, project='ｅｍｏｊｉ😀' * 12, created=2)]
        for grouping in ('project', 'state'):
            data = snapshot(model(grouping, wide))
            for width in (40, 61, 80, 99, 120, 140):
                for selected in (0, 1):
                    with self.subTest(grouping=grouping, width=width, selected=selected):
                        rendered = render(data, width=width, height=24, selected=selected)
                        for line in rendered:
                            self.assertLessEqual(session_modals._cell_width(line), width, line)
                        self.assertTrue(any('…' in line for line in rendered))


class SelectedVisibleTests(unittest.TestCase):
    """Q14-F2: whatever the height, errors or fact sub-lines, the selected row is painted."""

    RECEIPT = dict(completion_readiness={'receipt': 'current', 'status': 'ready'}, activity='idle',
                   memory_saved_at=NOW - 60)

    def cases(self):
        single = [row('s1', 'solo', created=1, **self.RECEIPT)]
        many = [row(f's{i}', f'name{i}', project='p' + str(i % 3), created=i,
                    **(self.RECEIPT if i % 2 else dict(background_tasks=i))) for i in range(1, 9)]
        yield 'single', single
        yield 'many', many

    def test_the_selected_row_is_on_screen(self):
        missing = []
        for label, rows in self.cases():
            for grouping in ('project', 'state'):
                view = model(grouping, rows)
                shown = session_view.display_rows(view)
                for width in (40, 140):
                    for height in range(8, 15):
                        for errors in ([], ['Observation failed: x']):
                            for selected in range(len(shown)):
                                for anchor in (None, 0, 3, 99):
                                    lines = render(snapshot(view, errors=errors), width=width, height=height,
                                                   selected=selected, anchor=anchor)
                                    name = shown[selected]['name']
                                    marked = [line for line in lines if line.startswith('> ') and name in line]
                                    if len(marked) != 1:
                                        missing.append((label, grouping, width, height, bool(errors), selected,
                                                        anchor))
        self.assertEqual(missing, [])

    def test_qa14_case_a_receipt_on_a_40x9_screen(self):
        view = model('project', [row('s1', 'solo', created=1, **self.RECEIPT)])
        for height, errors in ((9, []), (10, ['Observation failed: x'])):
            with self.subTest(height=height, errors=errors):
                lines = render(snapshot(view, errors=errors), width=40, height=height, selected=0)
                self.assertTrue(any(line.startswith('> ') and 'solo' in line for line in lines), lines)
                self.assertEqual(len(lines), height)


class GoldenTests(unittest.TestCase):
    """Golden plain renders at 40x12, 80x24 and 140x40 for each grouping."""

    def test_golden_renders(self):
        update = os.environ.get('ASHA_UPDATE_GOLDEN') == '1'
        for grouping in ('project', 'state'):
            for width, height in SIZES:
                # As the dashboard paints it: fitted to the list height first (§5.6).
                view = session_view.fit(model(grouping), session_layout.layout(height, width).list_height)
                with self.subTest(grouping=grouping, width=width, height=height):
                    text = '\n'.join(render(snapshot(view), width=width, height=height,
                                            selected=session_view.selected_index(view))) + '\n'
                    path = GOLDEN / f'{grouping}-{width}x{height}.txt'
                    if update:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(text, encoding='utf-8')
                    self.assertEqual(text, path.read_text(encoding='utf-8'))


class ContentTests(unittest.TestCase):
    def test_session_decisions_line_follows_facts_and_keeps_reply_cap(self):
        current = row('s1', 'review', project='driftwood', created=1,
                      last_said=dict(text='wordx ' * 100, at=NOW))
        before = session_layout.panel_lines(current, 80)
        for counts, expected in ((dict(own_allowed=2, own_denied=1, relayed=1),
                                  'Decided by chair: 2 allowed, 1 denied; relayed 1'),
                                 (dict(own_allowed=2, own_denied=1, relayed=0),
                                  'Decided by chair: 2 allowed, 1 denied'),
                                 (dict(own_allowed=0, own_denied=0, relayed=1),
                                  'Decided by chair: 0 allowed, 0 denied; relayed 1')):
            with self.subTest(counts=counts):
                lines = session_layout.panel_lines(dict(current, session_decisions=counts), 80)
                index = next(i for i, line in enumerate(lines) if line[0] == expected)
                self.assertEqual(lines[:index] + lines[index + 1:], before)
                reply = next(i for i, line in enumerate(lines) if line[0].startswith('Last said'))
                self.assertLess(index, reply)
                self.assertEqual(len(lines[reply:]), 6)
                self.assertTrue(any(line[0] == 'session s1' for line in lines[:index]))
                for width, height in ((140, 12), (80, 12)):
                    screen = render(dict(rows=[dict(current, session_decisions=counts)]),
                                    width=width, height=height, peek=True)
                    self.assertEqual(len(screen), height)

    def test_helper_block_in_the_session_view(self):
        # #3: what runs now, what started, and what cannot be known; nothing when there is nothing to say.
        current = row('s1', 'review', project='driftwood', created=1)
        before = session_layout.panel_lines(current, 80)
        quiet = dict(label='', started=0, running=[], by_kind=[],
                     subagents=dict(running=0, started=0, detail='hooks'), runs=dict(running=0, detail='table'))
        self.assertEqual(session_layout.panel_lines(dict(current, helpers=quiet), 80), before)
        busy = dict(label='2 helpers (1 subagent, 1 codex run)', started=3,
                    running=[dict(kind='subagent', id='a1', type='Explore', started_at=3600.0),
                             dict(kind='run', harness='codex', pid=4242, started_at=3660.0)],
                    by_kind=[dict(kind='subagent', type='Explore', count=2),
                             dict(kind='run', harness='codex', count=1)],
                    subagents=dict(running=1, started=2, detail='hooks'), runs=dict(running=1, detail='table'))
        text = [line[0] for line in session_layout.panel_lines(dict(current, helpers=busy), 80)]
        start = text.index('Helpers: 2 helpers (1 subagent, 1 codex run)')
        self.assertEqual(text[start:start + 4], [
            'Helpers: 2 helpers (1 subagent, 1 codex run)',
            '  Explore subagent since 01:00 UTC',
            '  codex run, pid 4242, since 01:01 UTC',
            'Started: 3 (2 Explore subagents, 1 codex run)'])
        # Past the cap the totals stop and say so.
        capped = dict(busy, label='32 or more helpers (32 or more subagents)', started=32, started_more=True,
                      running=busy['running'][:1], subagents=dict(running=32, running_more=True, started=32,
                                                                 started_more=True, detail='hooks'))
        text = [line[0] for line in session_layout.panel_lines(dict(current, helpers=capped), 80)]
        self.assertIn('  and more', text)
        self.assertIn('Started: 32 or more (2 or more Explore subagents, 1 codex run)', text)
        unknown = dict(quiet, subagents=dict(running=None, started=None, detail='Codex reports none; unknown'),
                       runs=dict(running=None, detail='process table unreadable; running runs unknown'))
        text = [line[0] for line in session_layout.panel_lines(dict(current, helpers=unknown), 80)]
        self.assertIn('Subagents: Codex reports none; unknown', text)
        self.assertIn('Direct runs: process table unreadable; running runs unknown', text)
        closed = dict(current, helpers=quiet, helpers_at_close=dict(note='Closed with 1 helper (1 codex run) running'))
        self.assertIn('Closed with 1 helper (1 codex run) running',
                      [line[0] for line in session_layout.panel_lines(closed, 80)])
        for value in ('junk', [], dict(label=7, running='x', by_kind=None, subagents=[], runs=None)):
            with self.subTest(value=value):
                self.assertEqual(session_layout.panel_lines(dict(current, helpers=value), 80), before)

    def test_past_the_cap_each_kind_in_the_started_breakdown_reads_or_more(self):
        # D: a kind past its cap shows a floor, never an exact-looking count.
        from lib.control import session_helpers
        log = None
        for n in range(session_helpers.CAP + 1):
            log = session_helpers.subagent_started(log, f'a{n}', 'Explore', at=float(n))
        procs = [dict(harness='claude', pid=2000 + n, start=n) for n in range(session_helpers.CAP + 1)]
        log, _ = session_helpers.runs_seen(log, procs, at=100.0)
        log, _ = session_helpers.runs_seen(log, [dict(harness='codex', pid=1, start=1)], at=100.0)
        view = session_helpers.present(log, harness='claude', runs=[], subagents_live=False)
        current = row('s1', 'review', project='driftwood', created=1)
        text = [line[0] for line in session_layout.panel_lines(dict(current, helpers=view), 80)]
        self.assertIn('Started: 64 or more (32 or more Explore subagents, 32 or more claude runs)', text)
        under = session_helpers.present(session_helpers.subagent_started(None, 'b1', 'Explore', at=1.0),
                                        harness='claude', runs=[], subagents_live=False)
        text = [line[0] for line in session_layout.panel_lines(dict(current, helpers=under), 80)]
        self.assertIn('Started: 1 (1 Explore subagent)', text)

    def test_session_decisions_zero_missing_and_malformed_are_omitted(self):
        current = row('s1', 'review', project='driftwood', created=1)
        before = session_layout.panel_lines(current, 80)
        valid = dict(own_allowed=1, own_denied=0, relayed=0)
        self.assertNotEqual(session_layout.panel_lines(dict(current, session_decisions=valid), 80), before)
        for index, value in enumerate((None, {}, [], 'bad', dict(own_allowed=0, own_denied=0, relayed=0),
                      dict(valid, own_allowed='1'), dict(valid, relayed=-1),
                      dict(valid, own_denied=True), dict(valid, relayed=float('inf')),
                      dict(valid, own_allowed=10 ** 5000))):
            with self.subTest(index=index):
                self.assertEqual(session_layout.panel_lines(dict(current, session_decisions=value), 80), before)

    def test_last_said_panel_wraps_after_facts_without_changing_other_lines(self):
        from lib.control.session_presentation import when
        current = row('s1', 'scanner', created=1, next_step='Ready',
                      last_said=dict(text='Done. Which chapter next?', at=NOW))
        without = dict(current)
        del without['last_said']
        for width in (40, 100):
            with self.subTest(width=width):
                before = session_layout.panel_lines(without, width)
                after = session_layout.panel_lines(current, width)
                extra = session_modals._cell_lines('Last said ' + when(NOW) + ': Done. Which chapter next?', width)
                separator = len(before) + 1
                self.assertEqual(after[len(before)][0], '')
                self.assertEqual([line[0] for line in after[separator:separator + len(extra)]], extra)
                self.assertTrue(after[separator][0].startswith('Last said '))
                self.assertEqual(after[:len(before)] + after[separator + len(extra):], before)
                self.assertEqual(session_layout.panel_lines(dict(without, last_said=None), width), before)
        current['last_said']['text'] = 'Done.\x1b[2J ' + '界😀 ' * 60
        lines = session_layout.panel_lines(current, 40)
        separator = next(i for i, line in enumerate(lines) if line[0].startswith('Last said'))
        self.assertTrue(all(session_modals._cell_width(line[0]) <= 40 and '\x1b' not in line[0]
                            for line in lines[separator:]))

    def test_last_said_six_line_cap(self):
        current = row('s1', 'scanner', created=1, pending_messages=3, lifecycle='closing',
                      closure={'generation': 1, 'state': 'closing', 'requested_at': NOW - 60, 'deadline': NOW},
                      last_said={'text': 'wordx ' * 100, 'at': NOW})
        lines = session_layout.panel_lines(current, 58)
        start = next(i for i, line in enumerate(lines) if line[0].startswith('Last said'))
        block = [line[0] for line in lines[start:]]
        self.assertEqual(len(block), 6)
        self.assertTrue(block[-1].endswith(' ...'))
        self.assertTrue(all(session_modals._cell_width(line) <= 58 for line in block))
        facts = [line[0] for line in lines[:start]]
        self.assertIn('session s1', facts)
        self.assertTrue(any('queued' in fact for fact in facts))
        self.assertTrue(any('closes by' in fact for fact in facts))

    def test_last_said_malformed_values_never_raise(self):
        current = row('s1', 'scanner', created=1)
        before = session_layout.panel_lines(current, 58)
        for value in (None, {}, {'text': 'x'}, {'text': 'x', 'at': None},
                      {'text': 'x', 'at': 9e11}, {'text': 5, 'at': 1.0}, 'plain',
                      {'text': ''}, {'text': '   '}, {'text': 'x', 'at': float('nan')},
                      {'text': 'x', 'at': float('inf')}, {'text': 'x', 'at': -9e11},
                      {'text': 'x', 'at': 'invalid'}, {'text': 'x', 'at': True},
                      {'text': 'x', 'at': 10 ** 1000}):
            with self.subTest(value=value):
                lines = session_layout.panel_lines(dict(current, last_said=value), 58)
                if isinstance(value, dict) and value.get('text') == 'x':
                    self.assertEqual(lines[-1][0], 'Last said: x')
                    self.assertEqual(lines[:len(before)], before)
                else:
                    self.assertEqual(lines, before)

    def test_without_last_said_matches_frozen_rendering(self):
        # Frozen complete text/style output from the pre-excerpt panel, for
        # every existing fixture, width and ASCII mode. No repository lookup.
        import hashlib
        import json
        expected = iter((
            '2c57d010a93b9914a0e61fe0f20eba54b47ea0dc9047847e3256135185d5f54a',
            'a62c2d31f6e41b15b34753b60a8bdba0de483b9757d14db1eb967d1d8a4f6b3b',
            '2c57d010a93b9914a0e61fe0f20eba54b47ea0dc9047847e3256135185d5f54a',
            'a62c2d31f6e41b15b34753b60a8bdba0de483b9757d14db1eb967d1d8a4f6b3b',
            '2c57d010a93b9914a0e61fe0f20eba54b47ea0dc9047847e3256135185d5f54a',
            'a62c2d31f6e41b15b34753b60a8bdba0de483b9757d14db1eb967d1d8a4f6b3b',
            '4c5e3d91fe049bb0248169968197d018e9e4437af74c6bd23e4f9a21586bb573',
            'eea508275c51bed2da172f3ad90528bd64d7f4d905c09dc719c48aa3c6e6902a',
            '4c5e3d91fe049bb0248169968197d018e9e4437af74c6bd23e4f9a21586bb573',
            'eea508275c51bed2da172f3ad90528bd64d7f4d905c09dc719c48aa3c6e6902a',
            '4c5e3d91fe049bb0248169968197d018e9e4437af74c6bd23e4f9a21586bb573',
            'eea508275c51bed2da172f3ad90528bd64d7f4d905c09dc719c48aa3c6e6902a',
            '60ddffcd46798eacb98c82f6f90e3749a971119708a75b562c09cdea2ce6a7f8',
            'cdff84440e00776d0c75d18614ab6a7e97ee08b0c5943626ac923748f4827bf8',
            '60ddffcd46798eacb98c82f6f90e3749a971119708a75b562c09cdea2ce6a7f8',
            'cdff84440e00776d0c75d18614ab6a7e97ee08b0c5943626ac923748f4827bf8',
            '60ddffcd46798eacb98c82f6f90e3749a971119708a75b562c09cdea2ce6a7f8',
            'cdff84440e00776d0c75d18614ab6a7e97ee08b0c5943626ac923748f4827bf8',
            '53cdd0db96f622ca170127bbbff6703ac88731b8b10312ba36e3c175dd8a0417',
            '798cdf70aa259bee0c8ab3a89c3046d842508c31de9bcc7ff2ca1c9baf9cc097',
            '53cdd0db96f622ca170127bbbff6703ac88731b8b10312ba36e3c175dd8a0417',
            '798cdf70aa259bee0c8ab3a89c3046d842508c31de9bcc7ff2ca1c9baf9cc097',
            '53cdd0db96f622ca170127bbbff6703ac88731b8b10312ba36e3c175dd8a0417',
            '798cdf70aa259bee0c8ab3a89c3046d842508c31de9bcc7ff2ca1c9baf9cc097',
            'bc51ea0dfdfdd69f619df990759f22aa04f45e3c0dd5d7e94df62a592d2ed500',
            'cf797bd790f7db162efb94ffb77f9ad45d5de432068e4e2a3ff0719f67b8396c',
            'bc51ea0dfdfdd69f619df990759f22aa04f45e3c0dd5d7e94df62a592d2ed500',
            'cf797bd790f7db162efb94ffb77f9ad45d5de432068e4e2a3ff0719f67b8396c',
            'bc51ea0dfdfdd69f619df990759f22aa04f45e3c0dd5d7e94df62a592d2ed500',
            'cf797bd790f7db162efb94ffb77f9ad45d5de432068e4e2a3ff0719f67b8396c',
            'cea37f1c7ee9076db9fb06a0dd806214a2bc281d15a4ee43928b27644540e16c',
            'c9e9dfee0db2c9dad7c593454ea0b1a12b03fdc16dc6a7f342d266026cbce307',
            'cea37f1c7ee9076db9fb06a0dd806214a2bc281d15a4ee43928b27644540e16c',
            'c9e9dfee0db2c9dad7c593454ea0b1a12b03fdc16dc6a7f342d266026cbce307',
            'cea37f1c7ee9076db9fb06a0dd806214a2bc281d15a4ee43928b27644540e16c',
            'c9e9dfee0db2c9dad7c593454ea0b1a12b03fdc16dc6a7f342d266026cbce307',
            '1d110af5517e0b8b6b353a1975673ee2a9986571e3ae7cc67890cebacceb2c87',
            'fb728f1048393aa0b1baee3af0adc7531a80362e0462d404c849890f6f1278c0',
            '1d110af5517e0b8b6b353a1975673ee2a9986571e3ae7cc67890cebacceb2c87',
            'fb728f1048393aa0b1baee3af0adc7531a80362e0462d404c849890f6f1278c0',
            '1d110af5517e0b8b6b353a1975673ee2a9986571e3ae7cc67890cebacceb2c87',
            'fb728f1048393aa0b1baee3af0adc7531a80362e0462d404c849890f6f1278c0',
            '25f7296dfaaf9b565e1e207c48ab3b1daddc0badcccc6678dabdc664109fa6eb',
            '5b1e3c8516b4ca6402c18dbca6026b003e4527f007cf17d4e63e70cd4a41a8d4',
            '25f7296dfaaf9b565e1e207c48ab3b1daddc0badcccc6678dabdc664109fa6eb',
            '5b1e3c8516b4ca6402c18dbca6026b003e4527f007cf17d4e63e70cd4a41a8d4',
            '25f7296dfaaf9b565e1e207c48ab3b1daddc0badcccc6678dabdc664109fa6eb',
            '5b1e3c8516b4ca6402c18dbca6026b003e4527f007cf17d4e63e70cd4a41a8d4',
            '784188e0c3fb5c9fec638760c7487de877e627c46de28b14b88f74037e883ba5',
            '81bbc5daef95b2d6a346b5dc9fd2fc1cee11b96b9c751a369bcd051ca2fecde0',
            '784188e0c3fb5c9fec638760c7487de877e627c46de28b14b88f74037e883ba5',
            '81bbc5daef95b2d6a346b5dc9fd2fc1cee11b96b9c751a369bcd051ca2fecde0',
            '784188e0c3fb5c9fec638760c7487de877e627c46de28b14b88f74037e883ba5',
            '81bbc5daef95b2d6a346b5dc9fd2fc1cee11b96b9c751a369bcd051ca2fecde0',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '9057e9e2e176f14f7e7298b2e66f2fd0aa1b24ed0b27b314f837695d86875480',
            '6751e52f3b2269f4c1f465ff7591fe21b1ec54de64052b76114807fb854b0bb7',
            '54738fb4f8d4561561e6e150547e5aa648c5d0f5c91a16d2e9cb39364ed141c8',
            '6751e52f3b2269f4c1f465ff7591fe21b1ec54de64052b76114807fb854b0bb7',
            '54738fb4f8d4561561e6e150547e5aa648c5d0f5c91a16d2e9cb39364ed141c8',
            '6751e52f3b2269f4c1f465ff7591fe21b1ec54de64052b76114807fb854b0bb7',
            '54738fb4f8d4561561e6e150547e5aa648c5d0f5c91a16d2e9cb39364ed141c8',
        ))
        for current in fixture_rows() + [None, {'kind': 'section', 'section_title': 'Example', 'count': 1}]:
            for width in (40, 58, 100):
                for ascii_only in (False, True):
                    with self.subTest(row=current, width=width, ascii_only=ascii_only):
                        rendered = session_layout.panel_lines(current, width, ascii_only)
                        digest = hashlib.sha256(json.dumps(rendered, ensure_ascii=True).encode()).hexdigest()
                        self.assertEqual(digest, next(expected), rendered)
        self.assertEqual(list(expected), [])

    def test_project_headings_count_and_rows_carry_glyph_harness_and_age(self):
        rendered = render(snapshot(model()), width=100, height=30)
        text = '\n'.join(rendered)
        heading = next(line for line in rendered if line.startswith('▼ asha'))
        self.assertTrue(heading.rstrip().endswith('5'))
        lint = next(line for line in rendered if 'lint-sweep' in line)
        self.assertIn('▲', lint)
        self.assertIn('codex', lint)
        self.assertTrue(lint.rstrip().endswith('1m'))
        self.assertIn('▼ Ended', text)
        self.assertLess(text.index('▼ servitor'), text.index('▼ Ended'))

    def test_state_grouping_prefixes_the_project(self):
        rendered = render(snapshot(model('state')), width=100, height=30)
        self.assertTrue(any(line.startswith('▼ Needs you') for line in rendered))
        self.assertTrue(any('servitor/refactor-io' in line for line in rendered))
        self.assertIn('by state', rendered[0])

    def test_facts_sub_line_sits_under_its_row(self):
        rendered = render(snapshot(model()), width=100, height=30)
        at = next(i for i, line in enumerate(rendered) if 'wrap-up' in line)
        self.assertIn('close requested', rendered[at + 1])
        self.assertIn('closes by', rendered[at + 1])

    def test_selection_marker_and_side_panel_identity(self):
        view = model()
        index = view.order.index('00000000-0006')
        rendered = render(snapshot(view), width=140, height=40, selected=index)
        selected = [line for line in rendered if line.startswith('> ')]
        self.assertEqual(len(selected), 1)
        self.assertIn('refactor-io', selected[0])
        self.assertTrue(any('servitor / refactor-io · codex · worker' in line for line in rendered))
        self.assertTrue(any('00000000-0006' in line for line in rendered))
        self.assertTrue(any('2 background tasks' in line.split('│', 1)[-1] for line in rendered))

    def test_banner_announces_attention_scrolled_off_screen(self):
        rows = [row(f'a{i:02d}', f'job-{i}', project='alpha', created=i) for i in range(30)]
        rows.append(row('zz', 'asks', project='zulu', created=99, activity='needs-input'))
        data = snapshot(model(rows=rows))
        top = render(data, width=80, height=16, selected=0)
        self.assertIn('! to jump', top[1])
        self.assertIn('1 needs input', top[1])
        bottom = render(data, width=80, height=16, selected=30)
        self.assertNotIn('! to jump', bottom[1])

    def test_banner_announces_attention_in_a_folded_section(self):
        view = model(rows=[row('a', 'one', created=1), row('b', 'two', project='zulu', created=2,
                                                            activity='needs-input')])
        view = session_view.fold(session_view.move(view, 1, visible=10), fold=True)
        rendered = render(snapshot(view), width=80, height=24, selected=session_view.selected_index(view))
        self.assertIn('1 needs input', rendered[1])
        heading = next(line for line in rendered if 'zulu' in line)
        self.assertTrue(heading.startswith('> ▸ zulu (1'))

    def test_ascii_fallback_has_no_structural_unicode(self):
        view = model(rows=[r for r in fixture_rows() if r['project_name'] != '測試プロジェクト'])
        rendered = render(snapshot(view, ascii=True), width=140, height=40)
        self.assertTrue(all(line.isascii() for line in rendered), [l for l in rendered if not l.isascii()])
        self.assertTrue(any(line.startswith('- asha') for line in rendered))

    def test_peek_shows_the_detail_full_width(self):
        view = model()
        rendered = render(snapshot(view), width=80, height=24, peek=True, selected=2)
        self.assertTrue(any('asha / issue-102 · claude · worker' in line for line in rendered))
        self.assertTrue(rendered[-1].startswith('Esc back'))

    def test_raw_rows_without_sections_still_render(self):
        rendered = render({'rows': [dict(session_id='x', activity='working', project_name='asha', name='Job',
                                         harness='claude')]}, width=80, height=24)
        self.assertTrue(any('Job' in line for line in rendered))


if __name__ == '__main__':
    unittest.main()
