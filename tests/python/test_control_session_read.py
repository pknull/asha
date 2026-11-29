"""Bounded native conversation reads; every record below is invented."""
import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from lib.control.config import load_config
from lib.control.store import StoreError
from tests.python.test_control_session_usage import UsageFixture, write_jsonl
from tests.python import test_control_rooms as rooms_fixture


STAMP = '2026-11-01T12:00:00Z'


def claude(kind, content, **extra):
    return dict(type=kind, timestamp=STAMP, message={'content': content}, **extra)


def reply(text):
    return claude('assistant', [{'type': 'text', 'text': text}])


def codex(kind, text=None, **extra):
    item = dict(type=kind, **extra)
    if text is not None:
        item['content'] = [{'type': 'text', 'text': text}]
    return {'type': 'event_msg', 'timestamp': STAMP,
            'payload': {'type': 'item_completed', 'item': item}}


class TranscriptTests(UsageFixture):
    def read(self, harness='claude', ids=('conv-a',), **kwargs):
        from lib.control.session_transcript import read
        return read(harness, ids, env=self.env, **kwargs)

    def test_01_claude_exchanges_exclude_tools_and_duplicate_records(self):
        main = write_jsonl(self.claude_path('conv-a'), [
            claude('user', 'First prompt'), reply('First reply'),
            claude('user', [{'type': 'text', 'text': 'Second'}, {'type': 'text', 'text': 'prompt'}]),
            reply('Second reply'),
            claude('assistant', [{'type': 'tool_use', 'name': 'Bash', 'input': 'SECRET_IN_INPUT'}]),
            claude('user', [{'type': 'text', 'text': 'Not a prompt'},
                            {'type': 'tool_result', 'content': 'SECRET_IN_RESULT'}]),
            claude('assistant', [{'type': 'text', 'text': 'SIDECHAIN_TEXT'}], isSidechain=True),
            claude('user', 'META_TEXT', isMeta=True),
            claude('user', 'SUMMARY_TEXT', isCompactSummary=True),
            claude('user', 'Third prompt'), reply('Third reply'),
            claude('api-request-blob', 'Third prompt')], tail='{"type": "assistant",')
        write_jsonl(main.parent / 'conv-a' / 'subagents' / 'agent-x.jsonl',
                    [claude('user', 'SUBAGENT_TEXT'), reply('SUBAGENT_REPLY')])
        result = self.read(turns=2)
        self.assertEqual(result['status'], 'known')
        self.assertEqual(result['contract'], 'asha.session-read.v1')
        exchanges = result['exchanges']
        self.assertEqual([e['prompt'] for e in exchanges], ['Second\nprompt', 'Third prompt'])
        self.assertEqual([[r['text'] for r in e['replies']] for e in exchanges],
                         [['Second reply'], ['Third reply']])
        self.assertEqual(exchanges[0]['tools'], ['Bash'])
        self.assertEqual(exchanges[1]['tools'], [])
        self.assertEqual(exchanges[0]['prompt_at'], STAMP)
        self.assertEqual(exchanges[0]['replies'][0]['at'], STAMP)
        for marker in ('SECRET_IN_INPUT', 'SECRET_IN_RESULT', 'SIDECHAIN_TEXT', 'META_TEXT',
                       'SUMMARY_TEXT', 'SUBAGENT_TEXT', 'SUBAGENT_REPLY', 'Not a prompt'):
            self.assertNotIn(marker, json.dumps(result))
        self.assertGreaterEqual(result['skipped_lines'], 1)
        self.assertTrue(result['complete'])

    def test_claude_system_inputs_do_not_start_exchanges(self):
        write_jsonl(self.claude_path('conv-a'), [
            claude('user', 'Prompt A', promptSource='typed', turnOrigin='human'), reply('Reply A1'),
            claude('user', '<task-notification>\n<task-id>invented-1</task-id>\nNOTICE_BODY',
                   promptSource='system'),
            claude('assistant', [{'type': 'text', 'text': 'Reply A2'},
                                 {'type': 'tool_use', 'name': 'Read'}]),
            claude('user', '<local-command-stdout>\nSTDOUT_BODY'),
            claude('user', '<system-reminder>\nREMINDER_BODY'),
            claude('user', 'Prompt B', promptSource='typed', turnOrigin='human'), reply('Reply B1')])
        result = self.read(turns=3)
        for marker in ('NOTICE_BODY', 'STDOUT_BODY', 'REMINDER_BODY'):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, json.dumps(result))
        exchanges = result['exchanges']
        self.assertEqual(len(exchanges), 2)
        self.assertEqual([e['prompt'] for e in exchanges], ['Prompt A', 'Prompt B'])
        self.assertEqual([[r['text'] for r in e['replies']] for e in exchanges],
                         [['Reply A1', 'Reply A2'], ['Reply B1']])
        self.assertEqual(exchanges[0]['tools'], ['Read'])
        self.assertEqual([e['system_inputs'] for e in exchanges], [3, 0])

    def test_claude_slash_command_lines_remain_prompts(self):
        command = ('<command-name>/invented-command</command-name>\n'
                   '<command-args>the argument text</command-args>')
        write_jsonl(self.claude_path('conv-a'), [claude('user', command), reply('Command reply')])
        exchanges = self.read()['exchanges']
        self.assertEqual(len(exchanges), 1)
        self.assertEqual(exchanges[0]['prompt'], command)
        self.assertEqual([r['text'] for r in exchanges[0]['replies']], ['Command reply'])
        self.assertEqual(exchanges[0]['system_inputs'], 0)

    def test_claude_lines_without_prompt_source_remain_prompts(self):
        write_jsonl(self.claude_path('conv-a'), [
            claude('user', 'Older prompt A'), reply('Older reply A'),
            claude('user', [{'type': 'text', 'text': 'Older prompt B'}]), reply('Older reply B')])
        exchanges = self.read()['exchanges']
        self.assertEqual(len(exchanges), 2)
        self.assertEqual([e['prompt'] for e in exchanges], ['Older prompt A', 'Older prompt B'])
        self.assertEqual([[r['text'] for r in e['replies']] for e in exchanges],
                         [['Older reply A'], ['Older reply B']])
        self.assertEqual([e['system_inputs'] for e in exchanges], [0, 0])

    def test_02_codex_only_completed_conversation_items(self):
        write_jsonl(self.codex_path('thread-a'), [
            {'type': 'session_meta', 'payload': {'id': 'thread-a'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
             'content': [{'type': 'input_text', 'text': 'INJECTED_CONTEXT'}]}},
            codex('UserMessage', 'Plan the lantern'), codex('AgentMessage', 'Checking the design'),
            codex('CommandExecution', command='SECRET_IN_COMMAND', aggregated_output='SECRET_IN_COMMAND'),
            codex('FileChange', changes=[{'path': 'PRIVATE_PATH', 'content': 'PRIVATE_CONTENT'}]),
            codex('AgentMessage', 'The design is ready')])
        result = self.read('codex', ['thread-a'])
        self.assertEqual(result['status'], 'known')
        self.assertEqual(len(result['exchanges']), 1)
        exchange = result['exchanges'][0]
        self.assertEqual(exchange['prompt'], 'Plan the lantern')
        self.assertEqual([r['text'] for r in exchange['replies']], ['Checking the design', 'The design is ready'])
        self.assertEqual(exchange['tools'], ['CommandExecution', 'FileChange'])
        for marker in ('INJECTED_CONTEXT', 'SECRET_IN_COMMAND', 'PRIVATE_PATH', 'PRIVATE_CONTENT'):
            self.assertNotIn(marker, json.dumps(result))

    def test_03_large_records_are_read_backwards_and_long_lines_are_not_parsed(self):
        from lib.control import session_transcript as transcript
        path = self.claude_path('conv-a')
        path.parent.mkdir(parents=True)
        filler = (json.dumps(claude('user', [{'type': 'tool_result', 'content': 'f' * (1 << 19)}])) + '\n').encode()
        huge = (json.dumps(reply('OVERSIZED_MARKER' + 'x' * (3 << 20))) + '\n').encode()
        tail = b''.join((json.dumps(e) + '\n').encode() for n in range(3)
                        for e in (claude('user', f'Prompt {n}'), reply(f'Reply {n}')))
        with path.open('wb') as handle:
            handle.write(filler * 40)
            handle.write(huge)
            handle.write(filler * 40)
            handle.write(tail)
        original_open, original_loads = os.fdopen, json.loads
        for inside in (False, True):
            with self.subTest(oversized_inside_newest=inside):
                if inside:
                    with path.open('ab') as handle:
                        handle.write(huge)
                        handle.write((json.dumps(reply('After oversized')) + '\n').encode())
                sizes = []
                def counted_open(*args, **kwargs):
                    handle = original_open(*args, **kwargs)
                    wrapped = mock.MagicMock(wraps=handle)
                    wrapped.__enter__.return_value = wrapped
                    wrapped.__exit__.side_effect = lambda *unused: handle.close()
                    def counted_read(*args, **kwargs):
                        data = handle.read(*args, **kwargs)
                        sizes.append(len(data))
                        return data
                    wrapped.read.side_effect = counted_read
                    return wrapped
                def bounded_loads(value, *args, **kwargs):
                    self.assertLessEqual(len(value), 2 << 20, 'oversized line reached JSON parser')
                    return original_loads(value, *args, **kwargs)
                with mock.patch.object(transcript.os, 'fdopen', counted_open), \
                        mock.patch.object(transcript.json, 'loads', bounded_loads):
                    result = self.read(turns=3)
                self.assertGreater(sum(sizes), 0)
                self.assertLess(sum(sizes), 8 << 20)
                self.assertEqual([e['prompt'] for e in result['exchanges']], ['Prompt 0', 'Prompt 1', 'Prompt 2'])
                self.assertEqual(result['skipped_lines'], int(inside))
                self.assertNotIn('OVERSIZED_MARKER', json.dumps(result))

    def test_04_text_bounds_redaction_and_controls(self):
        write_jsonl(self.claude_path('conv-a'), [
            claude('user', 'password=hunter2\nNext\x00\x1b\x7f\x85\tline'),
            *(reply(f'Reply {n}') for n in range(11)),
            reply('HEAD_MARKER ' + 'word ' * 4000 + ' TAIL_MARKER')])
        result = self.read()
        exchange = result['exchanges'][0]
        self.assertEqual(exchange['prompt'], 'password=[REDACTED]\nNext   \tline')
        self.assertNotIn('hunter2', json.dumps(result))
        self.assertEqual(len(exchange['replies']), 8)
        self.assertEqual(exchange['replies_omitted'], 4)
        self.assertEqual(exchange['replies'][0]['text'], 'Reply 4')
        last = exchange['replies'][-1]
        self.assertLessEqual(len(last['text']), 4007)
        self.assertTrue(last['text'].startswith('HEAD_MARKER'))
        self.assertTrue(last['text'].endswith('TAIL_MARKER'))
        self.assertIn(' [...] ', last['text'])
        self.assertTrue(last['truncated'])
        self.assertTrue(result['truncated'])

    def test_05_resume_reads_ids_newest_first_exchanges_oldest_first(self):
        write_jsonl(self.claude_path('older'), [claude('user', 'One'), reply('First'),
                                               claude('user', 'Two'), reply('Second')])
        write_jsonl(self.claude_path('newer'), [claude('user', 'Three')])
        result = self.read(ids=['newer', 'older'], turns=3)
        self.assertEqual(result['native_ids'], ['newer', 'older'])
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['One', 'Two', 'Three'])
        self.assertEqual(result['exchanges'][-1]['replies'], [])

    def test_06_unknown_records_and_invalid_turn_counts(self):
        write_jsonl(self.codex_path('thread-a'), [{'type': 'response_item', 'payload': {
            'role': 'user', 'content': [{'type': 'input_text', 'text': 'Injected instructions'}]}}])
        for harness, ids, reason in (
                ('copilot', ['conv-a'], 'reading the native record is not implemented for copilot'),
                ('claude', [], 'no native'), ('claude', ['missing'], 'not found'),
                ('codex', ['thread-a'], 'no conversation items in a recognised shape (Codex record)')):
            with self.subTest(harness=harness, ids=ids):
                result = self.read(harness, ids)
                self.assertEqual(result['status'], 'unknown')
                self.assertIn(reason, result['reason'])
                self.assertEqual(result['exchanges'], [])
        for turns in (0, 21):
            with self.subTest(turns=turns), self.assertRaises(ValueError):
                self.read(turns=turns)

    def test_redaction_import_failure_is_closed(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'password=hunter2')])
        with mock.patch.dict('sys.modules', {'recovery_state': None}), self.assertRaises(StoreError):
            self.read()

    def test_standalone_reader_loads_the_project_redactor(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'password=hunter2')])
        code = ("import json, sys; from lib.control.session_transcript import read; "
                "print(json.dumps(read('claude', ['conv-a'], env={'HOME': sys.argv[1]})))")
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.home)], env=self.env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['exchanges'][0]['prompt'], 'password=[REDACTED]')

    def test_tool_names_are_bounded_unique_and_chronological(self):
        names = ['Zeta', 'Alpha', 'Zeta', '../unsafe', 'A' * 65, 'x\n', '1bad'] + [f'Tool{i}' for i in range(40)]
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'),
            claude('assistant', [{'type': 'tool_use', 'name': n, 'input': 'PRIVATE_INPUT'} for n in names])])
        exchange = self.read()['exchanges'][0]
        self.assertEqual(exchange['tools'], ['Zeta', 'Alpha'] + [f'Tool{i}' for i in range(30)])

    def test_total_text_budget_drops_oldest_exchanges(self):
        write_jsonl(self.claude_path('conv-a'), [e for n in range(20) for e in
            [claude('user', f'Prompt {n} ' + 'p ' * 2500), *(reply('r ' * 2500) for _ in range(8))]])
        result = self.read(turns=20)
        exchanges = result['exchanges']
        total = sum(len(e['prompt']) + sum(len(r['text']) for r in e['replies']) for e in exchanges)
        self.assertLessEqual(total, 200000)
        self.assertEqual(len(exchanges), 5)
        self.assertTrue(exchanges[0]['prompt'].startswith('Prompt 15 '))
        self.assertTrue(exchanges[0]['prompt_truncated'])
        self.assertTrue(result['truncated'])

    def test_scan_budgets_keep_found_exchanges_and_mark_incomplete(self):
        from lib.control import session_transcript as transcript
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Older'),
            claude('user', [{'type': 'tool_result', 'content': 'x' * (2 << 20)}]),
            claude('user', 'Newest'), reply('Recent')])
        with mock.patch.object(transcript, '_SCAN_LIMIT', 1 << 20):
            result = self.read()
        self.assertFalse(result['complete'])
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['Newest'])
        ticks = iter([0, 0])
        with mock.patch.object(transcript, 'monotonic', lambda: next(ticks, 3), create=True):
            result = self.read()
        self.assertFalse(result['complete'])

    def test_odd_records_and_unsafe_ids_do_not_raise(self):
        write_jsonl(self.claude_path('conv-a'), [None, [], {'type': 'user', 'message': None},
            {'type': 'assistant', 'message': {'content': [None, 5]}}, claude('user', 'Valid')], tail='\xff')
        result = self.read()
        self.assertEqual(result['exchanges'][0]['prompt'], 'Valid')
        self.assertGreaterEqual(result['skipped_lines'], 1)
        for native_id in ('../conv-a', '*', 'directory'):
            if native_id == 'directory':
                self.claude_path(native_id).mkdir()
            self.assertEqual(self.read(ids=[native_id])['status'], 'unknown')

    def test_r1_pathological_reply_is_fast_and_keeps_both_exchanges(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'First'), reply('a-' * 6000),
                                               claude('user', 'Second'), reply('Normal reply')])
        started = time.monotonic()
        result = self.read()
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['First', 'Second'])
        text = result['exchanges'][0]['replies'][0]['text']
        self.assertIn('[long-token-omitted]', text)
        self.assertNotIn('a-', text)
        self.assertTrue(result['complete'])

    def test_r1_redactor_sources_are_bounded(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply('word ' * 20000)])
        with mock.patch('recovery_state._redact', side_effect=lambda text: text) as redact:
            result = self.read()
        self.assertEqual(len(result['exchanges']), 1)
        self.assertEqual([len(call.args[0]) for call in redact.call_args_list], [8000, 64000, len('Inspect')])

    def test_r1_short_long_token_is_omitted_too(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply('a-' * 1500)])
        with mock.patch('recovery_state._redact', side_effect=lambda text: text) as redact:
            result = self.read()
        self.assertEqual(redact.call_args_list[0].args[0], '\ue000' + 'a-' * 32)
        self.assertEqual(result['exchanges'][0]['replies'][0]['text'], '[long-token-omitted]')

    def test_r1_secret_labels_and_cut_tokens_do_not_leak(self):
        # The label is outside the kept tail, but within its redaction window.
        secret = 'quartzLanternCredential'
        text = 'word ' * 1100 + 'password: ' + secret + ' ' + 'tail ' * 475
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(text)])
        result = self.read()
        self.assertNotIn(secret, json.dumps(result))
        self.assertIn('[REDACTED]', json.dumps(result))
        # Exercise both the kept-tail cut and the START of its context window.
        # At the latter cut the redactor cannot recognise the token at all.
        token = 'ghp_' + '0123456789abcdefghijklmnopqrstuvwxyz'
        for words in (475, 554):
            text = 'word ' * 1100 + token + ' ' + 'tail ' * words
            write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(text)])
            output = json.dumps(self.read())
            for offset in range(len(token) - 7):
                self.assertNotIn(token[offset:offset + 8], output)

    def test_r1_deadline_checked_between_blocks_and_redactions(self):
        from lib.control import session_transcript as transcript
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Older'),
            claude('assistant', [{'type': 'text', 'text': 'Must not redact'},
                                 {'type': 'text', 'text': 'Slow block'}]),
            claude('user', 'Newest'), reply('Complete reply')])
        now, calls = [0.0], []
        def redact(text):
            calls.append(text)
            if text == 'Slow block':
                now[0] = 3.0
            return text
        with mock.patch.object(transcript, 'monotonic', lambda: now[0], create=True), \
                mock.patch('lib.control.text.time.monotonic', lambda: now[0]), \
                mock.patch('recovery_state._redact', side_effect=redact):
            result = self.read()
        self.assertFalse(result['complete'])
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['Newest'])
        self.assertNotIn('Must not redact', calls)
        # An overshooting head redaction must not start the tail redaction.
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Older'), reply('word ' * 1000)])
        now[0] = 0.0
        def slow(text):
            now[0] = 3.0
            return text
        with mock.patch.object(transcript, 'monotonic', lambda: now[0], create=True), \
                mock.patch('lib.control.text.time.monotonic', lambda: now[0]), \
                mock.patch('recovery_state._redact', side_effect=slow) as redactor:
            result = self.read()
        self.assertFalse(result['complete'])
        self.assertEqual(redactor.call_count, 1)
        self.assertEqual(result['exchanges'], [])

    def test_r2_mixed_blocks_filter_individually(self):
        for blocks, expected in [(['please look', '<system-reminder>HIDDEN_BODY'], 'please look'),
                                 (['<ide_selection>HIDDEN_BODY', 'explain'], 'explain')]:
            with self.subTest(blocks=blocks):
                write_jsonl(self.claude_path('conv-a'), [claude('user', [
                    {'type': 'text', 'text': value} for value in blocks]), reply('Answer')])
                result = self.read()
                self.assertEqual([e['prompt'] for e in result['exchanges']], [expected])
                self.assertNotIn('HIDDEN_BODY', json.dumps(result))

    def test_r2_mid_text_and_similar_names_remain_prompts(self):
        for text in ('Please explain <system-reminder> here', '<system-reminderish>Human',
                     '<bash-inputting>Human'):
            with self.subTest(text=text):
                write_jsonl(self.claude_path('conv-a'), [claude('user', text)])
                self.assertEqual(self.read()['exchanges'][0]['prompt'], text)

    def test_r2_interrupted_line_starts_no_exchange(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Before'),
            claude('user', '[Request interrupted by user for tool use]')])
        result = self.read()
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['Before'])
        self.assertEqual(result['exchanges'][0]['system_inputs'], 1)

    def test_r3_only_system_prompt_source_is_a_notice(self):
        for source in ('typed', 'queued', 'sdk', None, 'system'):
            with self.subTest(source=source):
                extra = {} if source is None else {'promptSource': source}
                write_jsonl(self.claude_path('conv-a'), [claude('user', 'Before'), reply('Earlier'),
                    claude('user', 'Plain text', **extra), reply('Later')])
                exchanges = self.read()['exchanges']
                self.assertEqual([e['prompt'] for e in exchanges],
                                 ['Before'] if source == 'system' else ['Before', 'Plain text'])
                if source != 'system':
                    self.assertEqual([r['text'] for r in exchanges[1]['replies']], ['Later'])
                else:
                    self.assertEqual(exchanges[0]['system_inputs'], 1)

    def test_r5_secret_tool_names_are_dropped(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), claude('assistant', [
            {'type': 'tool_use', 'name': name} for name in ['Read', 'ghp_' + 'a' * 36, 'AKIA' + 'A' * 16]])])
        self.assertEqual(self.read()['exchanges'][0]['tools'], ['Read'])

    def test_r5_timestamps_are_bounded_and_validated(self):
        for stamp in (STAMP, '0' * 10, '0' * 40, '0' * 9, '0' * 41, 'x' * 1500000,
                      '2026-11-01 BAD', 123, None):
            with self.subTest(stamp_size=len(stamp) if isinstance(stamp, str) else stamp):
                prompt, answer = claude('user', 'Inspect'), reply('Answer')
                prompt['timestamp'] = answer['timestamp'] = stamp
                write_jsonl(self.claude_path('conv-a'), [prompt, answer])
                exchange = self.read()['exchanges'][0]
                expected = stamp if stamp in (STAMP, '0' * 10, '0' * 40) else None
                self.assertEqual(exchange['prompt_at'], expected)
                self.assertEqual(exchange['replies'][0]['at'], expected)

    def test_r5_codex_content_types_are_allowlisted(self):
        content = [{'type': kind, 'text': kind} for kind in ('text', 'Text', 'input_text', 'output_text')]
        content += [{'type': 'image', 'text': 'HIDDEN_BODY'}, {'text': 'HIDDEN_BODY'}]
        write_jsonl(self.codex_path('thread-a'), [codex('UserMessage', content=content),
                                                codex('AgentMessage', content=content)])
        exchange = self.read('codex', ['thread-a'])['exchanges'][0]
        self.assertEqual(exchange['prompt'], 'text\nText\ninput_text\noutput_text')
        self.assertEqual(exchange['replies'][0]['text'], exchange['prompt'])

    def test_r5_open_is_nonblocking_and_descriptor_must_be_regular(self):
        from lib.control import session_transcript as transcript
        path = write_jsonl(self.claude_path('conv-a'), [claude('user', 'Must not read')])
        opened, closed = [], []
        real_open, real_close = os.open, os.close
        def opening(name, flags):
            self.assertEqual(flags, os.O_RDONLY | os.O_NONBLOCK)
            fd = real_open(name, flags)
            opened.append(fd)
            return fd
        def closing(fd):
            closed.append(fd)
            return real_close(fd)
        with mock.patch.object(transcript, '_locate', return_value=([path], [])), \
                mock.patch.object(transcript.os, 'open', side_effect=opening), \
                mock.patch.object(transcript.os, 'close', side_effect=closing), \
                mock.patch.object(transcript.os, 'fstat', return_value=type('Mode', (), {'st_mode': stat.S_IFIFO})()):
            result = self.read()
        self.assertEqual(len(opened), 1)
        self.assertEqual(closed, opened)
        self.assertEqual(result['reason'], 'native record unreadable')
        self.assertEqual(result['exchanges'], [])
        with mock.patch.object(transcript, '_locate', return_value=([path], [])), \
                mock.patch.object(transcript.os, 'open', side_effect=OSError('unreadable')):
            self.assertEqual(self.read()['reason'], 'native record unreadable')

    def test_fx3_original_unspaced_reply_and_prompt_are_omitted(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'p' * 5000),
            reply('HEAD_MARKER ' + 'x' * 20000 + ' TAIL_MARKER')])
        exchange = self.read()['exchanges'][0]
        self.assertEqual(exchange['prompt'], '[long-token-omitted]')
        self.assertEqual(exchange['replies'][0]['text'], 'HEAD_MARKER [long-token-omitted] TAIL_MARKER')

    def test_fx3_pem_in_middle_and_poison(self):
        seed = 'FAKEseedC7quartzM9lanternR3'
        pem = '-----BEGIN PRIVATE KEY-----\n' + seed + '\n-----END PRIVATE KEY-----'
        message = 'head ' * 430 + pem
        message += (' tail' * 1000)[:4500 - len(message)]
        self.assertEqual(len(message), 4500)
        for text in (message, '-----BEGIN broken ' + seed, seed + ' PRIVATE KEY-----'):
            write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(text)])
            answer = self.read()['exchanges'][0]['replies'][0]
            for offset in range(len(seed) - 7):
                self.assertNotIn(seed[offset:offset + 8], answer['text'])
            if text != message:
                self.assertEqual(answer, dict(text='[omitted]', at=STAMP, truncated=True))

    def test_fx3_redacted_head_tail_and_cut_tokens(self):
        message = 'First words password=FAKEsecretStart29 ' + 'word ' * 21000 + ' password=FAKEsecretEnd47 Last words'
        message = message[:50000] + message[-50000:]
        self.assertEqual(len(message), 100000)
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(message)])
        text = self.read()['exchanges'][0]['replies'][0]['text']
        self.assertTrue(text.startswith('First words password=[REDACTED]'))
        self.assertTrue(text.endswith('password=[REDACTED] Last words'))
        self.assertLessEqual(len(text), 4007)
        self.assertTrue(set(text.split()) <= {'First', 'words', 'password=[REDACTED]', 'Last', 'word', '[...]'})
        # Deliberately bisect ordinary tokens at both retained boundaries.
        message = 'a ' * 799 + 'crossboundary ' + 'middle ' * 1000 + 'tailboundary ' + 'z ' * 1196
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(message)])
        text = self.read()['exchanges'][0]['replies'][0]['text']
        self.assertTrue(set(text.split()) - {'[...]'} <= set(message.split()))

    def test_fx3_run_limit_and_whole_text_threshold(self):
        for size in (128, 129, 1199):
            write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply('x' * size)])
            text = self.read()['exchanges'][0]['replies'][0]['text']
            self.assertEqual(text, 'x' * size if size == 128 else '[long-token-omitted]')
        for size in (72000, 72001):
            message = ('word ' * 15000)[:size - 1] + 'z'
            write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply(message)])
            with mock.patch('recovery_state._redact', side_effect=str) as redact:
                self.read()
            self.assertEqual([len(c.args[0]) for c in redact.call_args_list],
                             ([72000] if size == 72000 else [8000, 64000]) + [7])

    def test_fx3_deadline_before_prompt_reason(self):
        from lib.control import session_transcript as transcript
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect')])
        with mock.patch.object(transcript, '_READ_SECONDS', 0):
            result = self.read()
        self.assertFalse(result['complete'])
        self.assertEqual(result['reason'], 'read deadline passed before a prompt was found')

    def test_fx3_empty_prompts_and_interruption_block(self):
        for empty in ('', '  \n\t'):
            write_jsonl(self.claude_path('conv-a'), [claude('user', 'Before'), claude('user', empty)])
            result = self.read()
            self.assertEqual([e['prompt'] for e in result['exchanges']], ['Before'])
            self.assertEqual(result['exchanges'][0]['system_inputs'], 1)
        write_jsonl(self.claude_path('conv-a'), [claude('user', [
            {'type': 'text', 'text': '[Request interrupted by user...]'},
            {'type': 'text', 'text': 'Remaining human block'}])])
        self.assertEqual(self.read()['exchanges'][0]['prompt'], 'Remaining human block')

    def test_reply_secrets_are_redacted(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect'), reply('password=quartzCredential')])
        self.assertEqual(self.read()['exchanges'][0]['replies'][0]['text'], 'password=[REDACTED]')

    def test_codex_unknown_item_is_not_a_tool(self):
        write_jsonl(self.codex_path('thread-a'), [codex('UserMessage', 'Inspect'),
            codex('Reasoning', 'HIDDEN_BODY'), codex('MysteryTool'), codex('CommandExecution')])
        self.assertEqual(self.read('codex', ['thread-a'])['exchanges'][0]['tools'], ['CommandExecution'])

    def test_native_ids_are_deduplicated_before_reading(self):
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Only once'), reply('Answer')])
        result = self.read(ids=['conv-a', 'conv-a'])
        self.assertEqual(result['native_ids'], ['conv-a'])
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['Only once'])


class TranscriptCliTests(UsageFixture):
    def setUp(self):
        rooms_fixture.RoomTests.setUp(self)
        self.addCleanup(self.temp.cleanup)
        self.home = self.root
        self.config = load_config(self.env)
        from lib.control.session_hub import Hub
        self.hub = Hub(self.config, env=self.env, tmux=self.tmux)
        self.enterContext(mock.patch('lib.control.session_hub.TmuxAdapter', return_value=self.tmux))
        self.enterContext(mock.patch('lib.control.sessions.ensure_owners', return_value={}))

    def launch(self, **changes):
        values = dict(project=str(self.project), prompt='Inspect the lantern', name='Lantern inspection',
                      harness='claude', profile='worker')
        values.update(changes)
        row = self.hub.launch(**values)
        self.hub._update(row['session_id'], native_id='conv-a', last_said='Ready for review')
        write_jsonl(self.claude_path('conv-a'), [claude('user', 'Inspect the lantern'), reply('Ready')])
        return self.hub.get(row['session_id'])

    def cli(self, *args, env=None):
        from lib.control import sessions
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = sessions.main(list(args), env=self.env if env is None else env)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_07_cli_read_leaves_records_and_control_files_identical(self):
        row = self.launch()
        def snapshot():
            paths = list((self.home / '.claude').rglob('*')) + list(self.config.tasks_dir.parent.rglob('*'))
            return {str(p): (p.stat().st_mtime_ns, p.stat().st_size, p.read_bytes()) for p in paths if p.is_file()}
        before = snapshot()
        self.assertTrue(any('sqlite' in name for name in before))
        code, out, err = self.cli('read', row['session_id'][:8], '--json')
        self.assertEqual(code, 0, err)
        self.assertEqual(snapshot(), before)
        result = json.loads(out)
        for key in ('session_id', 'project_name', 'name', 'profile', 'last_said'):
            self.assertEqual(result[key], row[key])
        self.assertEqual(result['status'], 'known')
        self.assertEqual(len(out.splitlines()), 1)

    def test_08_cli_operator_authority_precedes_record_access(self):
        from lib.control import session_transcript as transcript
        row = self.launch()
        for profile, harness in (('worker', 'claude'), ('room', 'codex')):
            env = dict(self.env, ASHA_SESSION_PROFILE=profile, ASHA_HARNESS=harness,
                       ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='1')
            with self.subTest(profile=profile), mock.patch.object(transcript, 'read',
                    side_effect=AssertionError('record read before authority check')) as reader:
                code, out, err = self.cli('read', row['session_id'], '--json', env=env)
                self.assertEqual(code, 2)
                self.assertIn('cannot perform session operator actions', err)
                reader.assert_not_called()
        self.assertEqual(self.cli('read', row['session_id'], '--json')[0], 0)

    def test_09_cli_codex_chair_reads_claude_room_without_flag(self):
        room, worker = self.launch(profile='room'), self.launch(name='Lantern worker')
        chair = dict(self.env, ASHA_HARNESS='codex', ASHA_SESSION_PROFILE='chair', ASHA_SEAT='1')
        for row, caller in ((room, chair), (worker, chair),
                            (room, dict(chair, ASHA_HARNESS='claude')), (room, self.env)):
            with self.subTest(profile=row['profile'], harness=caller.get('ASHA_HARNESS')):
                code, out, err = self.cli('read', row['session_id'], '--json', env=caller)
                self.assertEqual(code, 0, err)
                result = json.loads(out)
                self.assertEqual(result['status'], 'known')
                self.assertEqual(result['session_id'], row['session_id'])
                self.assertEqual(result['harness'], 'claude')
                self.assertEqual(result['exchanges'][0]['prompt'], 'Inspect the lantern')
                self.assertEqual(result['exchanges'][0]['replies'][0]['text'], 'Ready')

    def test_cli_removed_provider_flag_is_unknown(self):
        room = self.launch(profile='room')
        chair = dict(self.env, ASHA_HARNESS='codex', ASHA_SESSION_PROFILE='chair', ASHA_SEAT='1')
        code, out, err = self.cli('read', room['session_id'], '--cross-provider', '--json', env=chair)
        self.assertEqual(code, 2)
        self.assertEqual(out, '')
        self.assertIn('unrecognized arguments: --cross-provider', err)

    def test_10_cli_worker_self_read_uses_bound_identity(self):
        row = self.launch()
        env = dict(self.env, ASHA_SESSION_PROFILE='worker', ASHA_HARNESS='claude',
                   ASHA_HUB_SESSION_ID=row['session_id'], ASHA_HUB_GENERATION='1',
                   CLAUDE_CODE_SESSION_ID='conv-a')
        code, out, err = self.cli('read', '--json', env=env)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)['session_id'], row['session_id'])
        self.assertEqual(json.loads(out)['exchanges'][0]['prompt'], 'Inspect the lantern')

    def test_11_cli_invalid_turns_unknown_and_unowned_sessions(self):
        row = self.launch()
        for turns in ('0', '21'):
            code, out, err = self.cli('read', row['session_id'], '--turns', turns)
            self.assertEqual(code, 2)
            self.assertIn('turns must be between 1 and 20', err)
        code, out, err = self.cli('read', 'deadbeef')
        self.assertEqual(code, 2)
        self.assertIn('deadbeef', err)
        with mock.patch.object(self.hub.__class__, 'owns', return_value=False):
            code, out, err = self.cli('read', row['session_id'])
        self.assertEqual(code, 2)
        self.assertIn('session read is available only for hub project sessions', err)

    def test_cli_passes_native_history_in_reverse_order(self):
        row = self.launch()
        self.hub._update(row['session_id'], native_ids=['older', 'conv-a'])
        write_jsonl(self.claude_path('older'), [claude('user', 'Earlier assignment'), reply('Earlier answer')])
        code, out, err = self.cli('read', '--json', row['session_id'][:8], '--turns', '3')
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result['native_ids'], ['conv-a', 'older'])
        self.assertEqual([e['prompt'] for e in result['exchanges']], ['Earlier assignment', 'Inspect the lantern'])

    def test_r4_structured_native_id_from_store_without_writes(self):
        from lib.control.session_store import SessionStore
        row = self.launch()
        sid = row['session_id']
        self.hub._update(sid, transport='structured', native_id=None, native_ids=[])
        with SessionStore(self.config, create=True) as sessions:
            with sessions.db.transaction(write=True) as c:
                sessions._create_in_transaction(c, cwd=str(self.project), prompt='Inspect', session_id=sid)
                c.execute('UPDATE managed_sessions SET native_id=? WHERE session_id=?', ('conv-a', sid))
        def tables():
            with self.hub.database() as db, db.transaction() as c:
                names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
                return {n: [tuple(r) for r in c.execute(f'SELECT * FROM "{n}"')] for n in names}
        before = tables()
        with mock.patch.object(self.hub.__class__, '_wake_structured', side_effect=AssertionError('owner start')), \
                mock.patch('lib.control.sessions.restart_missing_owners', side_effect=AssertionError('owner restart')):
            code, out, err = self.cli('read', sid, '--json')
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)['status'], 'known')
        self.assertEqual(json.loads(out)['native_ids'], ['conv-a'])
        self.assertEqual(tables(), before)
        sid = self.launch(name='Missing managed record')['session_id']
        self.hub._update(sid, transport='structured', native_id=None, native_ids=[])
        code, out, err = self.cli('read', sid, '--json')
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)['reason'], 'no native conversation id')

    def test_r4_uninitialized_managed_store_stays_unknown(self):
        row = self.launch()
        self.hub._update(row['session_id'], transport='structured', native_id=None, native_ids=[])
        code, out, err = self.cli('read', row['session_id'], '--json')
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)['reason'], 'no native conversation id')

    def test_fx3_managed_store_errors_use_cli_error_path(self):
        from lib.control.session_store import SessionStore
        from lib.control.store import StoreError
        row = self.launch()
        self.hub._update(row['session_id'], transport='structured', native_id=None, native_ids=[])
        with SessionStore(self.config, create=True):
            pass
        with mock.patch.object(SessionStore, 'get', side_effect=StoreError('fixture store corruption')):
            code, out, err = self.cli('read', row['session_id'], '--json')
        self.assertEqual(code, 2)
        self.assertEqual(out, '')
        self.assertIn('fixture store corruption', err)
        self.assertEqual(len(err.splitlines()), 1)

    def test_r5_self_read_without_identity_explains_how_to_select(self):
        code, _, err = self.cli('read', '--json')
        self.assertEqual(code, 2)
        self.assertIn('session read needs a SESSION_ID, or must run inside a Control session to read its own record', err)

    def test_operator_refusal_precedes_selector_resolution(self):
        from lib.control import hub_cli
        env = dict(self.env, ASHA_SESSION_PROFILE='worker')
        with mock.patch.object(hub_cli, 'resolve_session', side_effect=AssertionError('selector accessed')) as resolve:
            code, _, err = self.cli('read', 'missing-session', '--json', env=env)
        self.assertEqual(code, 2)
        self.assertIn('cannot perform session operator actions', err)
        resolve.assert_not_called()

    def test_self_read_refuses_another_native_conversation(self):
        row = self.launch()
        self.hub._update(row['session_id'], native_binding={'generation': 1, 'native_id': 'conv-a'})
        env = dict(self.env, ASHA_SESSION_PROFILE='worker', ASHA_HUB_SESSION_ID=row['session_id'],
                   ASHA_HUB_GENERATION='1', CLAUDE_CODE_SESSION_ID='conv-other')
        code, _, err = self.cli('read', '--json', env=env)
        self.assertEqual(code, 2)
        self.assertIn('another native conversation', err)


class BackwardsTests(unittest.TestCase):
    def scan(self, data, *, block=4, cap=8, limit=100):
        from lib.control import session_transcript as transcript
        with mock.patch.object(transcript, '_BLOCK_SIZE', block), \
                mock.patch.object(transcript, '_LINE_LIMIT', cap), \
                mock.patch.object(transcript, '_SCAN_LIMIT', limit):
            scan = transcript._Scan()
            return list(transcript._backwards(io.BytesIO(data), scan)), scan

    def test_empty_no_newline_exact_cap_and_newline_boundary(self):
        for data, expected in [(b'', []), (b'abc', [b'abc']), (b'abcdefgh', [b'abcdefgh']),
                               (b'abcdefgh\n', [b'abcdefgh']), (b'abc\ndef\n', [b'def', b'abc'])]:
            with self.subTest(data=data):
                lines, scan = self.scan(data)
                self.assertEqual(lines, expected)
                self.assertTrue(scan.complete)
                self.assertEqual(scan.skipped_lines, 0)

    def test_oversized_line_spanning_three_blocks(self):
        lines, scan = self.scan(b'old\n' + b'x' * 12 + b'\nnew\n')
        self.assertEqual(lines, [b'new', b'old'])
        self.assertEqual(scan.skipped_lines, 1)

    def test_oversized_first_line_never_yields_pending(self):
        lines, scan = self.scan(b'x' * 13 + b'\nnew\n')
        self.assertEqual(lines, [b'new'])
        self.assertEqual(scan.skipped_lines, 1)

    def test_in_loop_line_cap(self):
        # Each piece fits on its own, but joining pending would exceed 2 MiB.
        from lib.control import session_transcript as transcript
        cap = transcript._LINE_LIMIT
        lines, scan = self.scan(b'old\n' + b'x' * (cap + 1) + b'\nnew\n',
                                block=cap, cap=cap, limit=cap * 3)
        self.assertEqual(lines, [b'new', b'old'])
        self.assertEqual(scan.skipped_lines, 1)

    def test_scan_limit_mid_line_never_yields_pending(self):
        lines, scan = self.scan(b'older\nabcdefgh\nnew\n', limit=8)
        self.assertEqual(lines, [b'new'])
        self.assertFalse(scan.complete)
        self.assertEqual(scan.bytes, 8)

    def test_concurrent_truncation_discards_partial_block(self):
        from lib.control import session_transcript as transcript
        class Shrinking(io.BytesIO):
            def read(self, size):
                return super().read(size)[:-1]
        scan = transcript._Scan()
        self.assertEqual(list(transcript._backwards(Shrinking(b'old\nnew\n'), scan)), [])
        self.assertFalse(scan.complete)

    def test_per_line_deadline_stops_inside_one_block(self):
        from lib.control import session_transcript as transcript
        now = [0.0]
        with mock.patch.object(transcript, 'monotonic', lambda: now[0], create=True):
            scan = transcript._Scan()
            lines = transcript._backwards(io.BytesIO(b'first\nsecond\nthird\n'), scan)
            self.assertEqual(next(lines), b'third')
            now[0] = 3.0
            self.assertEqual(list(lines), [])
        self.assertFalse(scan.complete)


def _tag_test(tag):
    def test(self):
        for suffix in ('>', ' source="fixture">'):
            with self.subTest(suffix=suffix):
                write_jsonl(self.claude_path('conv-a'), [claude('user', 'Before'),
                    claude('user', ' \n<' + tag + suffix + 'HIDDEN_BODY')])
                result = self.read()
                self.assertEqual([e['prompt'] for e in result['exchanges']], ['Before'])
                self.assertEqual(result['exchanges'][0]['system_inputs'], 1)
                self.assertNotIn('HIDDEN_BODY', json.dumps(result))
    return test


for _tag in ('task-notification', 'local-command-stdout', 'local-command-stderr', 'system-reminder',
             'bash-input', 'bash-stdout', 'bash-stderr', 'user-prompt-submit-hook', 'new-diagnostics', 'ide_selection'):
    setattr(TranscriptTests, 'test_r2_tag_' + _tag.replace('-', '_'), _tag_test(_tag))


if __name__ == '__main__':
    unittest.main()
