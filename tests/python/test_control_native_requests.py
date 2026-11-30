import tempfile
import unittest
import os
import sys
import json
import threading
import time
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from lib.control.config import load_config
from lib.control.native_requests import NativeRequests
from lib.control.session_store import SessionStore
from lib.control.store import StoreError


class NativeRequestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = load_config({"HOME": str(self.root), "ASHA_HOME": str(self.root / "asha")})
        self.store = SessionStore(self.config, create=True)
        self.addCleanup(self.store.close)
        self.sid = self.store.create(cwd=str(self.root), prompt="Review")["session_id"]
        self.generation = self.store.claim_owner(self.sid)["generation"]
        self.turn = self.store.claim_turn(self.sid, self.generation)["turn_id"]
        self.store.observe(self.sid, self.generation, self.turn, "initialized", {"native_id": "native-test"})
        self.requests = NativeRequests(self.store)
        self.payload = {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "git status"}, "tool_use_id": "tool-1"}

    def open(self, **changes):
        return self.requests.open(self.sid, self.generation, self.turn, "provider-1", {**self.payload, **changes})

    def cli(self, request, *extra, env=None, decision='allow'):
        from lib.control.sessions import main
        values = {'HOME': str(self.root), 'ASHA_HOME': str(self.root / 'asha'),
                  'ASHA_CONFIG': str(self.root / 'missing.json'), **(env or {})}
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            try:
                code = main(['permission', request['request_id'], '--decision', decision,
                             '--digest', request['digest'], '--json', *extra], env=values)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def chair(self, **changes):
        return dict(ASHA_SESSION_PROFILE='chair', ASHA_HARNESS='claude',
                    ASHA_HUB_SESSION_ID='review-1', **changes)

    def refused(self, request, result, message):
        code, out, err = result
        self.assertEqual(code, 2)
        self.assertEqual(out, '')
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertIn(message, err)
        self.assertEqual(self.requests.get(request['request_id'])['state'], 'pending')

    def decision_event(self):
        with self.store.db.transaction() as c:
            return json.loads(c.execute("SELECT payload FROM session_events WHERE kind='native-permission-decided' ORDER BY sequence DESC LIMIT 1").fetchone()[0])

    def test_operator_output_and_event_preserve_existing_values(self):
        from unittest import mock
        request = self.open(input={'command': 'inspect files'})
        who = f'operator:uid:{os.geteuid()}'
        expected = dict(request, state='answered', answer='allow', resolved_at=123.0,
                        response_state='queued', decided_by=who, decision_reason='Operator decision')
        expected['question'] = expected['question'].replace('\n', r'\u000a')
        with mock.patch('lib.control.native_requests.time', mock.Mock(**{'time.return_value': 123.0})):
            code, out, err = self.cli(request)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out, json.dumps(expected, ensure_ascii=True) + '\n')
        self.assertEqual(self.decision_event(), dict(request_id=request['request_id'], decision='allow',
            digest=request['digest'], reason='Operator decision', decided_by=who, basis=None))
        self.assertEqual(self.cli(request), (code, out, err))

    def test_operator_basis_is_refused(self):
        request = self.open(input={'command': 'inspect files'})
        for basis in ('own', 'keeper'):
            with self.subTest(basis=basis):
                self.refused(request, self.cli(request, '--basis', basis), 'operator decision needs no basis')

    def test_session_caller_requires_basis_from_either_label(self):
        request = self.open(input={'command': 'inspect files'})
        for env in (self.chair(), {'ASHA_SESSION_PROFILE': 'room'}, {'ASHA_HARNESS': 'claude'}):
            with self.subTest(env=env):
                result = self.cli(request, env=env)
                self.refused(request, result, '--basis')
                self.assertIn('own', result[2])
                self.assertIn('keeper', result[2])

    def test_own_basis_requires_chair_and_worker_refusal_runs_first(self):
        request = self.open(input={'command': 'inspect files'})
        for profile, message in (('room', 'only the chair decides on its own basis'),
                                 ('worker', 'worker sessions cannot perform session operator actions')):
            with self.subTest(profile=profile):
                result = self.cli(request, '--basis', 'own', '--reason', 'Reviewed step',
                                  env={'ASHA_SESSION_PROFILE': profile, 'ASHA_HARNESS': 'claude'})
                self.refused(request, result, message)
                if profile == 'room':
                    self.assertIn('--basis keeper', result[2])

    def test_own_basis_requires_explicit_bounded_nondefault_reason(self):
        request = self.open(input={'command': 'inspect files'})
        for decision in ('allow', 'deny'):
            for reason in (None, '', '   ', 'Operator decision', ' Operator decision ', 'x' * 301):
                with self.subTest(decision=decision, reason=reason):
                    extra = [] if reason is None else ['--reason', reason]
                    self.refused(request, self.cli(request, '--basis', 'own', *extra,
                        env=self.chair(), decision=decision), '--reason')
        for reason in (None, 17):
            with self.subTest(reason=reason), self.assertRaisesRegex(StoreError, '--reason'):
                self.requests.decide(request['request_id'], 'allow', expected_digest=request['digest'],
                                     profile='chair', harness='claude', basis='own', reason=reason)
        self.assertEqual(self.requests.get(request['request_id'])['state'], 'pending')

    def test_chair_own_allow_records_identity_basis_and_request_json(self):
        from lib.control.sessions import main
        request = self.open(tool_name='Write', input={'file_path': str(self.root / 'notes.txt')})
        code, out, err = self.cli(request, '--basis', 'own', '--reason', 'Reviewed local edit', env=self.chair())
        self.assertEqual((code, err), (0, ''))
        result = json.loads(out)
        self.assertEqual(result['decided_by'], 'session:chair:claude:review-1:own')
        self.assertEqual(result['answer'], 'allow')
        self.assertEqual(self.decision_event()['basis'], 'own')
        self.assertEqual(self.decision_event()['decided_by'], result['decided_by'])
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(['request', request['request_id'], '--json'], env={
                'HOME': str(self.root), 'ASHA_HOME': str(self.root / 'asha')}), 0)
        self.assertEqual(json.loads(out.getvalue())['decided_by'], result['decided_by'])
        self.assertEqual(self.cli(request, '--basis', 'own', '--reason', 'Reviewed local edit',
                                  env=self.chair())[0], 0)

    def test_own_allow_refuses_all_claude_path_keys_and_escapes(self):
        outside = self.root.parent / (self.root.name + '-outside')
        (self.root / 'escape').symlink_to(self.root.parent, target_is_directory=True)
        for key in ('file_path', 'notebook_path', 'path'):
            for path in (str(outside), '../outside.txt', 'escape/outside.txt'):
                with self.subTest(key=key, path=path):
                    request = self.requests.open(self.sid, self.generation, self.turn, key + path,
                        dict(self.payload, tool_name='Write', input={key: path}))
                    result = self.cli(request, '--basis', 'own', '--reason', 'Reviewed edit', env=self.chair())
                    self.refused(request, result, "owner's decision")
                    self.assertIn('--basis keeper', result[2])

    def test_path_check_exempts_keeper_operator_deny_and_commands(self):
        for index, (basis, decision, inputs) in enumerate((
                ('keeper', 'allow', {'file_path': '../outside.txt'}),
                (None, 'allow', {'file_path': '../outside.txt'}),
                ('own', 'deny', {'file_path': '../outside.txt'}),
                ('own', 'allow', {'command': 'inspect ../outside.txt'}),
                ('own', 'allow', {'path': 17}),
                ('own', 'allow', {'path': str(self.root)}))):
            with self.subTest(basis=basis, decision=decision, inputs=inputs):
                request = self.requests.open(self.sid, self.generation, self.turn, str(index),
                    dict(self.payload, input=inputs))
                extra = ['--basis', basis] if basis else []
                if basis == 'own':
                    extra += ['--reason', 'Reviewed refusal or local operation']
                code, _, err = self.cli(request, *extra, env=self.chair() if basis else {}, decision=decision)
                self.assertEqual((code, err), (0, ''))
                self.assertEqual(self.decision_event()['basis'], basis)
                self.assertEqual(self.requests.get(request['request_id'])['answer'], decision)

    def test_session_identity_parts_are_sanitized_bounded_and_defaulted(self):
        cases = [({'ASHA_HUB_SESSION_ID': value}, 'session:chair:claude:' + expected)
                 for value, expected in (('a b', 'invalid'), ('a:b', 'invalid'), ('a\nb', 'invalid'),
                                         ('x' * 200, 'x' * 64), ('x' * 64 + ':', 'invalid'))]
        cases += [({'ASHA_SESSION_PROFILE': 'bad profile'}, 'session:invalid:claude:review-1'),
                  ({'ASHA_HARNESS': 'bad:harness'}, 'session:chair:invalid:review-1'),
                  ({'ASHA_SESSION_PROFILE': '', 'ASHA_HUB_SESSION_ID': ''}, 'session:unknown:claude:unbound'),
                  ({'ASHA_HARNESS': ''}, 'session:chair:unknown:review-1')]
        for index, (changes, expected) in enumerate(cases):
            with self.subTest(changes=changes):
                request = self.requests.open(self.sid, self.generation, self.turn, str(index), self.payload)
                code, out, err = self.cli(request, '--basis', 'keeper', env=dict(self.chair(), **changes))
                self.assertEqual((code, err), (0, ''))
                self.assertEqual(json.loads(out)['decided_by'], expected + ':keeper')
                self.assertEqual(self.decision_event()['decided_by'], expected + ':keeper')

    def test_idempotency_requires_same_basis_and_identity(self):
        request = self.open(input={'command': 'inspect files'})
        args = ('--basis', 'own', '--reason', 'Reviewed step')
        self.assertEqual(self.cli(request, *args, env=self.chair())[0], 0)
        original = self.requests.get(request['request_id'])
        for extra, env in ((('--basis', 'keeper', '--reason', 'Reviewed step'), self.chair()),
                           (args, dict(self.chair(), ASHA_HUB_SESSION_ID='review-2')),
                           (('--reason', 'Reviewed step'), {})):
            with self.subTest(extra=extra, env=env):
                code, out, err = self.cli(request, *extra, env=env)
                self.assertEqual((code, out), (2, ''))
                self.assertIn('already has a different decision', err)
                self.assertEqual(self.requests.get(request['request_id']), original)
        self.assertEqual(len([e for e in self.store.snapshot(self.sid)['events']
                              if e['kind'] == 'native-permission-decided']), 1)

    def policy_case(self, tool, inputs, allowed, **frame):
        import uuid
        request = self.requests.open(self.sid, self.generation, self.turn, str(uuid.uuid4()),
                                     dict(self.payload, tool_name=tool, input=inputs, **frame))
        own = dict(profile='chair', harness='claude', session_id='review',
                   basis='own', reason='Reviewed local operation')
        if allowed:
            result = self.requests.decide(request['request_id'], 'allow',
                                         expected_digest=request['digest'], **own)
            self.assertEqual(result['answer'], 'allow')
            return
        before = self.store.snapshot(self.sid)
        writes = self.store.db._live().total_changes
        with self.assertRaises(StoreError) as caught:
            self.requests.decide(request['request_id'], 'allow', expected_digest=request['digest'], **own)
        self.assertEqual(len(str(caught.exception).splitlines()), 1)
        self.assertIn("owner's decision", str(caught.exception))
        self.assertIn('--basis keeper', str(caught.exception))
        self.assertEqual(self.store.db._live().total_changes, writes)
        self.assertEqual(self.requests.get(request['request_id']), request)
        self.assertEqual(self.store.snapshot(self.sid), before)
        for basis, decision in (('keeper', 'allow'), ('own', 'deny'), (None, 'allow')):
            fresh = self.requests.open(self.sid, self.generation, self.turn, str(uuid.uuid4()),
                                       dict(self.payload, tool_name=tool, input=inputs, **frame))
            caller = dict(own, basis=basis) if basis else {}
            result = self.requests.decide(fresh['request_id'], decision,
                                         expected_digest=fresh['digest'], **caller)
            self.assertEqual(result['answer'], decision)

    def test_own_allow_rejects_unclean_paths_without_writes(self):
        (self.root / 'out').symlink_to('/etc', target_is_directory=True)
        invalid = ('~/.ssh/authorized_keys', '~', ' ~/.bashrc', ' /etc/cron.d/job',
                   '\t/etc/cron.d/job', '\n/etc/cron.d/job', 'out ', 'relative.txt',
                   '', '\x00', '/' + 'x' * 4096, [], {}, 17, None, True,
                   str(self.root / 'notes') + ' ', '\u2003' + str(self.root / 'notes'),
                   str(self.root / 'notes') + '\u2003', str(self.root / 'out') + ' ')
        for path in invalid:
            with self.subTest(path=path):
                self.policy_case('Write', {'file_path': path}, False)

    def test_own_allow_refuses_bom_after_outside_symlink(self):
        (self.root / 'out').symlink_to(self.root.parent / 'outside-note')
        self.policy_case('Write', {'file_path': str(self.root / 'out') + '\ufeff'}, False)

    def test_own_allow_refuses_unsafe_unicode_in_every_position(self):
        for char in ('\ufeff', '\u200b', '\u00a0', '\u2028', '\u2029', '\u0085',
                     '\u001f', '\ue000', '\ud800', '\u0378'):
            for path in (char + str(self.root / 'note'),
                         str(self.root / ('no' + char + 'te')),
                         str(self.root / 'note') + char):
                with self.subTest(char=ascii(char), path=ascii(path)):
                    self.policy_case('Write', {'file_path': path}, False)

    def test_own_allow_space_edges_and_nfc(self):
        for path in (' ' + str(self.root / 'note'), str(self.root / 'note') + ' ',
                     str(self.root / 'cafe\u0301')):
            with self.subTest(path=path):
                self.policy_case('Write', {'file_path': path}, False)
        for name in ('caf\u00e9', 'two notes'):
            self.policy_case('Write', {'file_path': str(self.root / name)}, True)

    def test_own_allow_requires_absolute_path_even_from_project(self):
        from unittest import mock
        previous = os.getcwd()
        (self.root / '~').mkdir()
        try:
            os.chdir(self.root)
            for path in ('note', '~/note'):
                with self.subTest(path=path):
                    with mock.patch('lib.control.native_requests.os.path.realpath', wraps=os.path.realpath) as resolve:
                        self.policy_case('Write', {'file_path': path}, False)
                    # Lexical rejection must precede any filesystem traversal.
                    resolve.assert_not_called()
        finally:
            os.chdir(previous)

    def test_own_allow_path_length_boundary(self):
        prefix = str(self.root) + '/'
        # Short components avoid NAME_MAX; Write need not target an existing file.
        remaining = 4096 - len(prefix)
        path = prefix + 'a/' * ((remaining - 1) // 2) + 'a' * (1 + (remaining - 1) % 2)
        self.assertEqual(len(path), 4096)
        self.policy_case('Write', {'file_path': path}, True)
        self.policy_case('Write', {'file_path': path + 'a'}, False)

    def test_own_allow_refuses_symlinks_below_project(self):
        (self.root / 'local').symlink_to(self.root / 'target')
        (self.root / 'outside').symlink_to(self.root.parent / 'outside-target')
        for name in ('local', 'outside'):
            with self.subTest(name=name):
                self.policy_case('Write', {'file_path': str(self.root / name)}, False)

    def test_own_allow_long_symlink_chain_is_store_error(self):
        for index in range(1100):
            (self.root / ('link-' + str(index))).symlink_to('link-' + str(index + 1))
        self.policy_case('Write', {'file_path': str(self.root / 'link-0')}, False)

    def test_own_allow_path_resolution_errors_are_store_errors(self):
        from unittest import mock
        from lib.control import native_requests
        request = self.open(tool_name='Write', input={'file_path': str(self.root / 'note')})
        own = dict(profile='chair', harness='claude', basis='own', reason='Reviewed note')
        for operation, failure_at in (('realpath', 1), ('realpath', 2), ('normpath', 1)):
            original = getattr(os.path, operation)
            for error in (ValueError, OSError, RecursionError):
                calls = 0
                def resolve(*args, **kwargs):
                    nonlocal calls
                    calls += 1
                    if calls == failure_at:
                        raise error('invented\nresolution failure')
                    return original(*args, **kwargs)
                with self.subTest(operation=operation, failure_at=failure_at, error=error):
                    with mock.patch.object(native_requests.os.path, operation, side_effect=resolve):
                        with self.assertRaises(StoreError) as caught:
                            self.requests.decide(request['request_id'], 'allow',
                                                 expected_digest=request['digest'], **own)
                    self.assertEqual(len(str(caught.exception).splitlines()), 1)
                    self.assertIn("owner's decision", str(caught.exception))
                    self.assertIn('--basis keeper', str(caught.exception))
                    self.assertEqual(self.requests.get(request['request_id']), request)

    def test_own_allow_glob_requires_relative_pattern_without_parent_segments(self):
        for pattern in ('/outside/**/*', '~/notes/*', '../../**/*', 'notes/../*',
                        '..', None, 17, [], {}):
            with self.subTest(pattern=pattern):
                self.policy_case('Glob', {'pattern': pattern}, False)
        self.policy_case('Glob', {}, False)
        for pattern in ('**/*.txt', 'notes..old/*', 'notes/*'):
            self.policy_case('Glob', {'pattern': pattern}, True)

    def test_own_allow_bash_refuses_sandbox_escape(self):
        for value in (True, 1, 0, '', 'false', [], {}):
            with self.subTest(value=value):
                self.policy_case('Bash', {'command': 'inspect notes',
                                        'dangerouslyDisableSandbox': value}, False)
        for value in (None, False):
            self.policy_case('Bash', {'command': 'inspect /outside',
                                    'dangerouslyDisableSandbox': value}, True)
        self.policy_case('Bash', {'command': 'inspect /outside'}, True)

    def test_own_allow_claude_tool_allowlist_and_secondary_paths(self):
        inside, outside = str(self.root / 'notes'), str(self.root.parent / 'notes')
        tools = (('Read', 'file_path'), ('Write', 'file_path'), ('Edit', 'file_path'),
                 ('MultiEdit', 'file_path'), ('NotebookEdit', 'notebook_path'),
                 ('Glob', 'path'), ('Grep', 'path'), ('LS', 'path'))
        for tool, key in tools:
            inputs = {'pattern': '**/*.txt'} if tool == 'Glob' else {}
            for path, allowed in ((inside, True), (outside, False)):
                with self.subTest(tool=tool, path=path):
                    self.policy_case(tool, {**inputs, key: path}, allowed)
            for second in ('file_path', 'notebook_path', 'path'):
                if second != key:
                    with self.subTest(tool=tool, second=second):
                        self.policy_case(tool, {**inputs, key: inside, second: outside}, False)
        for tool in ('Glob', 'Grep', 'LS'):
            inputs = {'pattern': '**/*.txt'} if tool == 'Glob' else {}
            self.policy_case(tool, inputs, True)
            self.policy_case(tool, {**inputs, 'path': None}, False)
        for tool, key in tools[:5]:
            self.policy_case(tool, {}, False)
        self.policy_case('Bash', {'command': 'inspect /outside', 'path': '/outside'}, True)
        for tool in ('WebFetch', 'WebSearch', 'mcp__server__tool', 'Task', 'InventedTool', 'write'):
            with self.subTest(tool=tool):
                self.policy_case(tool, {'file_path': inside}, False)

    def test_own_allow_resolves_project_symlink_ancestor_and_path_escapes(self):
        real = self.root / 'real'
        real.mkdir()
        (real / 'project').mkdir()
        (self.root / 'alias').symlink_to(real, target_is_directory=True)
        project = self.root / 'alias' / 'project'
        # create() rejects aliases; model a directory that is no longer canonical.
        with self.store.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET cwd=? WHERE session_id=?', (str(project), self.sid))
        (project / 'out').symlink_to(self.root, target_is_directory=True)
        for path, allowed in ((project / 'note', False), (real / 'project' / 'note', False),
                              (self.root / 'note', False), (project / '..' / 'note', False),
                              (project / 'out' / 'note', False),
                              (real / 'project-extra' / 'note', False)):
            with self.subTest(path=path):
                self.policy_case('Write', {'file_path': str(path)}, allowed)

    def test_own_allow_refuses_swapped_project_directory(self):
        project, outside = self.root / 'project', self.root / 'outside'
        project.mkdir()
        outside.mkdir()
        with self.store.db.transaction(write=True) as c:
            c.execute('UPDATE managed_sessions SET cwd=? WHERE session_id=?', (str(project), self.sid))
        self.policy_case('Write', {'file_path': str(project / 'note')}, True)
        project.rename(self.root / 'original')
        project.symlink_to(outside, target_is_directory=True)
        for tool, inputs in (('Write', {'file_path': str(project / 'note')}),
                             ('Bash', {'command': 'inspect notes'}),
                             ('Grep', {'pattern': 'Quiet'})):
            with self.subTest(tool=tool):
                self.policy_case(tool, inputs, False)

    def test_own_allow_refuses_symlink_before_parent_segment(self):
        (self.root / 'link').symlink_to(self.root.parent, target_is_directory=True)
        self.policy_case('Write', {'file_path': str(self.root) + '/link/../note'}, False)
        self.policy_case('Write', {'file_path': str(self.root / 'note')}, True)

    def test_own_allow_requires_normalized_path_spelling(self):
        for path in ('/' + str(self.root / 'note'), str(self.root) + '//note',
                     str(self.root) + '/./note', str(self.root / 'note') + '/',
                     str(self.root) + '/new/../note'):
            with self.subTest(path=path):
                self.policy_case('Write', {'file_path': path}, False)
        self.policy_case('Write', {'file_path': str(self.root / 'note')}, True)

    @unittest.skipIf(os.geteuid() == 0, 'root can traverse mode-000 directories')
    def test_own_allow_refuses_unsearchable_parent(self):
        parent = self.root / 'closed'
        parent.mkdir()
        self.policy_case('Write', {'file_path': str(parent / 'note')}, True)
        parent.chmod(0)
        try:
            self.policy_case('Write', {'file_path': str(parent / 'note')}, False)
        finally:
            parent.chmod(0o700)

    def test_own_allow_refuses_self_looping_symlink(self):
        (self.root / 'loop').symlink_to('loop')
        self.policy_case('Write', {'file_path': str(self.root / 'loop')}, False)
        self.policy_case('Write', {'file_path': str(self.root / 'note')}, True)

    def test_own_allow_accepts_new_file_in_new_directories(self):
        self.policy_case('Write', {'file_path': str(self.root / 'new' / 'nested' / 'note')}, True)

    def test_own_allow_refuses_lstat_errors(self):
        from unittest import mock
        for error in (PermissionError, NotADirectoryError, OSError):
            with self.subTest(error=error):
                with mock.patch('lib.control.native_requests.os.lstat',
                                side_effect=error('invented\nstat failure')):
                    self.policy_case('Write', {'file_path': str(self.root / 'note')}, False)
        self.policy_case('Write', {'file_path': str(self.root / 'note')}, True)

    def test_own_allow_refuses_protected_names_for_write_and_read(self):
        names = ('.git', '.claude', '.codex', '.asha', '.mcp.json', '.env', '.env.local', '.netrc')
        for tool in ('Write', 'Read'):
            for name in names:
                with self.subTest(tool=tool, name=name):
                    self.policy_case(tool, {'file_path': str(self.root / 'nested' / name)}, False)
            for name in ('.git', '.claude', '.codex', '.asha'):
                with self.subTest(tool=tool, ancestor=name):
                    self.policy_case(tool, {'file_path': str(self.root / name / 'note')}, False)

    def test_own_allow_protected_names_match_whole_components(self):
        for tool in ('Write', 'Read'):
            for path in (self.root / 'environment.txt', self.root / 'git' / 'note',
                         self.root / '.git-notes' / 'note', self.root / 'sample.env'):
                with self.subTest(tool=tool, path=path):
                    self.policy_case(tool, {'file_path': str(path)}, True)

    def test_own_allow_refuses_read_screenshot_retry_names(self):
        for separator in (' ', '\u202f'):
            for period in ('AM', 'PM'):
                with self.subTest(separator=ascii(separator), period=period):
                    path = str(self.root / ('Screen 10.30' + separator + period + '.png'))
                    self.policy_case('Read', {'file_path': path}, False)
        self.policy_case('Write', {'file_path': str(self.root / 'Screen 10.30 AM.png')}, True)
        for name in ('Screen 10.30 am.png', 'Screen 10.30 PM.PNG', 'Screen AM.txt', ' AM.png'):
            with self.subTest(name=name):
                self.policy_case('Read', {'file_path': str(self.root / name)}, True)

    def test_own_allow_checks_blocked_path(self):
        inputs = {'command': 'inspect notes'}
        for path in (str(self.root.parent / 'outside'), 17, [], {}, False):
            with self.subTest(path=path):
                self.policy_case('Bash', inputs, False, blocked_path=path)
        for path in (str(self.root / 'note'), None):
            with self.subTest(path=path):
                self.policy_case('Bash', inputs, True, blocked_path=path)

    def test_own_allow_accepts_plain_claude_tools(self):
        for tool in ('Write', 'Edit', 'Read', 'Glob', 'Grep', 'Bash'):
            with self.subTest(tool=tool):
                self.policy_case(tool, {'file_path': str(self.root / 'note'),
                                       'path': str(self.root), 'pattern': '*.txt',
                                       'command': 'inspect notes'}, True)

    def test_own_allow_malformed_claude_frames_are_store_errors(self):
        from lib.control.native_requests import _check_project_paths
        valid = {'tool_name': 'Write', 'input': {'file_path': str(self.root / 'note')}}
        frames = [dict(valid, input=value) for value in ([], None, 'note')]
        frames += [dict(valid, tool_name=[]), {'input': valid['input']}, {'tool_name': 'Write'}]
        for request in frames:
            with self.subTest(request=request):
                with self.assertRaises(StoreError) as caught:
                    _check_project_paths({'cwd': str(self.root), 'request': request})
                self.assertEqual(str(caught.exception), "This kind of request is the owner's decision (--basis keeper)")
        self.assertIsNone(_check_project_paths({'cwd': str(self.root), 'request': valid}))

    def test_own_allow_wraps_path_check_exceptions(self):
        from unittest import mock
        from lib.control.native_requests import _check_project_paths
        payload = {'cwd': str(self.root), 'request': {'tool_name': 'Write',
                   'input': {'file_path': str(self.root / 'note')}}}
        for error in (KeyError, TypeError, AttributeError, ValueError, OSError, RecursionError, UnicodeError):
            with self.subTest(error=error):
                with mock.patch('lib.control.native_requests.unicodedata.normalize',
                                side_effect=error('invented\ncheck failure')):
                    with self.assertRaises(StoreError) as caught:
                        _check_project_paths(payload)
                self.assertEqual(str(caught.exception), "This kind of request is the owner's decision (--basis keeper)")
        self.assertIsNone(_check_project_paths(payload))

    def test_own_path_resolution_precedes_writer_and_digest_rechecks_snapshot(self):
        from contextlib import contextmanager
        from unittest import mock
        from lib.control import native_requests
        request = self.open(tool_name='Write', input={'file_path': str(self.root / 'note')})
        transaction = self.store.db.transaction
        writing = False
        resolved = []
        realpath = os.path.realpath
        @contextmanager
        def tracked(*, write=False):
            nonlocal writing
            with transaction(write=write) as c:
                writing = write
                try:
                    yield c
                finally:
                    writing = False
        def resolve(path):
            self.assertFalse(writing, 'path resolution held a database writer')
            resolved.append(path)
            return realpath(path)
        own = dict(profile='chair', harness='claude', basis='own', reason='Reviewed edit')
        with mock.patch.object(self.store.db, 'transaction', tracked), \
                mock.patch.object(native_requests.os.path, 'realpath', side_effect=resolve):
            self.requests.decide(request['request_id'], 'allow', expected_digest=request['digest'], **own)
        self.assertTrue(resolved)
        fresh = self.requests.open(self.sid, self.generation, self.turn, 'raced',
                                   dict(self.payload, tool_name='Write', input={'file_path': str(self.root / 'note')}))
        check = native_requests._check_project_paths
        def changed(payload):
            check(payload)
            with transaction(write=True) as c:
                c.execute("UPDATE session_requests SET digest='changed' WHERE request_id=?", (fresh['request_id'],))
        with mock.patch.object(native_requests, '_check_project_paths', side_effect=changed):
            with self.assertRaisesRegex(StoreError, 'digest changed'):
                self.requests.decide(fresh['request_id'], 'allow', expected_digest=fresh['digest'], **own)
        self.assertEqual(self.requests.get(fresh['request_id'])['state'], 'pending')

    def test_exact_reason_limit_and_relay_default(self):
        request = self.open()
        self.refused(request, self.cli(request, '--basis', 'own', '--reason', 'x' * 301,
                                      env=self.chair()), '--reason')
        self.assertEqual(self.cli(request, '--basis', 'own', '--reason', 'x' * 300, env=self.chair())[0], 0)
        fresh = self.requests.open(self.sid, self.generation, self.turn, 'relay', self.payload)
        code, out, err = self.cli(fresh, '--basis', 'keeper', env=self.chair())
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['decision_reason'], 'Relayed owner decision')
        self.assertEqual(self.decision_event()['reason'], 'Relayed owner decision')
        explicit = self.requests.open(self.sid, self.generation, self.turn, 'explicit', self.payload)
        self.assertEqual(self.cli(explicit, '--basis', 'keeper', '--reason', 'Operator decision', env=self.chair())[0], 0)
        self.assertEqual(self.requests.get(explicit['request_id'])['decision_reason'], 'Operator decision')

    def test_exact_request_is_durable_and_replayed_once(self):
        first = self.open()
        self.assertEqual(self.open(), first)
        self.assertEqual(first["kind"], "native-permission")
        self.assertEqual(self.store.snapshot(self.sid)["pending_request_count"], 1)
        with self.assertRaisesRegex(StoreError, "reused"):
            self.open(input={"command": "different command"})

    def test_clarification_cannot_resolve_native_permission(self):
        request = self.open()
        with self.assertRaisesRegex(StoreError, "native permission"):
            self.store.answer(request["request_id"], "yes", expected_digest=request["digest"])
        self.assertEqual(self.requests.get(request["request_id"])["state"], "pending")

    def test_permission_cli_refuses_role_labels_and_trusts_a_label_free_caller(self):
        # Threat model (2026-10-05): role labels decide; the caller's process
        # ancestry is not consulted. This process is also the session owner.
        from lib.control.sessions import main
        request = self.open()
        env = {"HOME": str(self.root), "ASHA_HOME": str(self.root / "asha"),
               "ASHA_CONFIG": str(self.root / "missing.json")}
        args = ["permission", request["request_id"], "--decision", "allow", "--digest", request["digest"]]
        for values in ({**env, "ASHA_MANAGED_SESSION_ID": self.sid}, {**env, "ASHA_SESSION_PROFILE": "worker"},
                       {**env, "ASHA_HARNESS": "codex"}):
            with self.subTest(values=values), redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                self.assertEqual(main(args, env=values), 2)
        self.assertEqual(self.requests.get(request["request_id"])["state"], "pending")
        with redirect_stderr(StringIO()) as error, redirect_stdout(StringIO()):
            self.assertEqual(main(args, env=env), 0, error.getvalue())
        self.assertEqual(self.requests.get(request["request_id"])["answer"], "allow")

    def test_control_decides_native_request_without_enqueuing_a_model_turn(self):
        from unittest import mock
        from lib.control import session_modals
        from lib.control.sessions import overview
        request = self.open()
        self.assertEqual(overview(self.config)["permissions"], 1)
        self.assertEqual(overview(self.config)["questions"], 0)
        model = session_modals.SessionModel()
        with mock.patch("lib.control.sessions.refuse_managed_operator"), \
             mock.patch.object(session_modals, "_native_permission_prompt", return_value="deny") as dialog:
            session_modals._answer_session_request(None, None, model, self.config, {}, request["request_id"])
        self.assertEqual(dialog.call_args.args[2]["digest"], request["digest"])
        self.assertEqual(self.requests.get(request["request_id"])["answer"], "deny")
        self.assertEqual(overview(self.config)["permissions"], 0)
        self.assertEqual(self.store.get(self.sid)["turns"], 1)
        self.assertNotIn("queued", self.store.snapshot(self.sid)["message_counts"])

    def test_allow_binds_exact_input_and_submission_is_not_replayed(self):
        request = self.open()
        with self.assertRaises(StoreError):
            self.requests.decide(request["request_id"], "allow", expected_digest="wrong")
        decision = self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.assertEqual(self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"]), decision)
        responses = self.requests.claim_responses(self.sid, self.generation, self.turn)
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0]["frame"]["response"]["response"], {"behavior": "allow", "updatedInput": {"command": "git status"}})
        self.assertEqual(self.requests.claim_responses(self.sid, self.generation, self.turn), [])
        self.requests.submitted(self.sid, self.generation, self.turn, request["request_id"])
        self.assertEqual(self.requests.get(request["request_id"])["response_state"], "submitted")
        with self.assertRaises(StoreError):
            self.requests.decide(request["request_id"], "deny", expected_digest=request["digest"])

    def test_cancelled_native_request_refuses_late_approval(self):
        request = self.open()
        self.requests.cancel(self.sid, self.generation, self.turn, "provider-1")
        with self.assertRaises(StoreError):
            self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.assertEqual(self.requests.claim_responses(self.sid, self.generation, self.turn), [])

    def test_provider_cancellation_never_erases_submission_evidence(self):
        request = self.open()
        rid = request["request_id"]
        self.requests.decide(rid, "allow", expected_digest=request["digest"])
        self.requests.claim_responses(self.sid, self.generation, self.turn)
        self.requests.cancel(self.sid, self.generation, self.turn, "provider-1")
        self.assertEqual(self.requests.get(rid)["response_state"], "uncertain")
        self.requests.submitted(self.sid, self.generation, self.turn, rid)
        self.requests.cancel(self.sid, self.generation, self.turn, "provider-1")
        self.assertEqual(self.requests.get(rid)["response_state"], "submitted")
        self.assertIsNotNone(self.requests.get(rid)["submitted_at"])

    def test_unclaimed_decision_is_cancelled_with_a_reason_when_turn_closes(self):
        request = self.open()
        self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.store.finish(self.sid, self.generation, self.turn, success=False, reason="provider gone")
        self.assertEqual(self.requests.get(request["request_id"])["response_state"], "cancelled")
        events = [e for e in self.store.snapshot(self.sid)["events"] if e["kind"] == "native-permission-closed"]
        self.assertEqual(events[0]["payload"]["previous_state"], "queued")
        self.assertEqual(events[0]["payload"]["reason"], "provider gone")

    def test_empty_permission_poll_does_not_compete_for_the_sqlite_writer(self):
        from lib.control.database import ControlDatabase
        self.open()
        with ControlDatabase(self.config) as other, other.transaction(write=True):
            self.assertEqual(self.requests.claim_responses(self.sid, self.generation, self.turn), [])

    def test_operator_stop_does_not_erase_an_already_completed_response_write(self):
        request = self.open()
        self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.requests.claim_responses(self.sid, self.generation, self.turn)
        self.store.stop(self.sid)
        self.requests.submitted(self.sid, self.generation, self.turn, request["request_id"])
        self.assertEqual(self.requests.get(request["request_id"])["response_state"], "submitted")

    def test_generation_and_terminal_turn_fence_permission(self):
        request = self.open()
        with self.assertRaises(StoreError):
            self.requests.claim_responses(self.sid, self.generation + 1, self.turn)
        self.store.finish(self.sid, self.generation, self.turn, success=False, reason="provider lost")
        with self.assertRaises(StoreError):
            self.requests.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.assertEqual(self.requests.get(request["request_id"])["state"], "cancelled")

    def test_lost_turn_retains_uncertain_response_without_automatic_replay(self):
        request = self.open()
        self.requests.decide(request["request_id"], "deny", expected_digest=request["digest"])
        self.requests.claim_responses(self.sid, self.generation, self.turn)
        self.store.finish(self.sid, self.generation, self.turn, success=False, reason="owner lost")
        result = self.requests.get(request["request_id"])
        self.assertEqual(result["response_state"], "uncertain")
        self.assertEqual(result["answer"], "deny")

    def test_provider_exit_with_a_pending_permission_cancels_the_request(self):
        from lib.control.session_harness import ClaudeTransport
        from lib.control.sessions import run_turn
        script = '''import json,sys
def send(value): print(json.dumps(value),flush=True)
initialize=json.loads(sys.stdin.readline())
send({'type':'control_response','response':{'subtype':'success','request_id':initialize['request_id']}})
json.loads(sys.stdin.readline())
send({'type':'system','subtype':'init','session_id':'native-test'})
send({'type':'control_request','request_id':'provider-1','request':{'subtype':'can_use_tool','tool_name':'Write','input':{'file_path':'unused','content':'unused'}}})
'''
        def factory(_argv, *, timeout, **kwargs):
            return ClaudeTransport([sys.executable, "-c", script], structured=True, timeout=5, **kwargs)
        with self.assertRaisesRegex(StoreError, "without a structured terminal"):
            run_turn(self.store, self.store.get(self.sid), {"turn_id": self.turn, "body": "Review"},
                     env=dict(os.environ), root=Path(__file__).resolve().parents[2], transport_factory=factory)
        self.assertEqual(self.store.get(self.sid)["state"], "failed")
        self.assertEqual(self.store.snapshot(self.sid)["pending_request_count"], 0)
        with self.store.db.transaction() as c:
            states = [tuple(r) for r in c.execute("SELECT r.state,n.response_state FROM session_requests r JOIN session_native_requests n USING(request_id)")]
        self.assertEqual(states, [("cancelled", "cancelled")])

    def test_streaming_provider_waits_for_exact_permission_and_finishes_one_turn(self):
        from lib.control.session_harness import ClaudeTransport
        from lib.control.sessions import run_turn
        script = self.root / "provider.py"
        script.write_text('''import json,sys
def send(value): print(json.dumps(value),flush=True)
initialize=json.loads(sys.stdin.readline())
send({'type':'control_response','response':{'subtype':'success','request_id':initialize['request_id']}})
user=json.loads(sys.stdin.readline())
assert user['type']=='user'
send({'type':'system','subtype':'init','session_id':'native-test'})
request={'type':'control_request','request_id':'provider-1','request':{'subtype':'can_use_tool','tool_name':'Bash','input':{'command':'git status'},'tool_use_id':'tool-1'}}
send(request)
send(request)
answer=json.loads(sys.stdin.readline())
assert answer['response']['response']=={'behavior':'allow','updatedInput':{'command':'git status'}}
send({'type':'result','subtype':'success','result':'Finished'})
assert sys.stdin.read()==''
''')
        errors = []
        finished = threading.Event()
        def operator():
            try:
                with SessionStore(self.config) as store:
                    for _ in range(250):
                        if finished.is_set():
                            break
                        requests = store.snapshot(self.sid)["requests"]
                        if requests:
                            request = requests[0]
                            # A human wait may outlast the active-work deadline.
                            time.sleep(0.6)
                            NativeRequests(store).decide(request["request_id"], "allow", expected_digest=request["digest"])
                            return
                        time.sleep(0.02)
                    raise AssertionError("permission never became visible")
            except Exception as exc:
                errors.append(exc)
        actor = threading.Thread(target=operator)
        actor.start()
        def factory(_argv, *, timeout, **kwargs):
            return ClaudeTransport([sys.executable, str(script)], structured=True, timeout=0.5, permission_timeout=4, **kwargs)
        try:
            run_turn(self.store, self.store.get(self.sid), {"turn_id": self.turn, "body": "Review"},
                env=dict(os.environ), root=Path(__file__).resolve().parents[2], transport_factory=factory)
        finally:
            finished.set()
            actor.join(6)
        self.assertEqual(errors, [])
        self.assertEqual(self.store.get(self.sid)["state"], "idle")
        self.assertEqual(self.store.get(self.sid)["turns"], 1)
        with self.store.db.transaction() as c:
            rows = c.execute("SELECT response_state FROM session_native_requests").fetchall()
        self.assertEqual([r[0] for r in rows], ["submitted"])
