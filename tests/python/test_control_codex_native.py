"""Codex wire decisions through SQLite, operator surfaces and owner delivery."""
import json
import os
import sys
import threading
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO

from lib.control.config import load_config
from lib.control.codex_protocol import request_key, error_status
from lib.control.native_requests import NativeRequests
from lib.control.session_harness import CAPABILITIES
from lib.control.session_store import SessionStore
from lib.control.store import StoreError


class CodexNativeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.env = {"HOME": str(self.root), "ASHA_HOME": str(self.root / "asha")}
        self.config = load_config(self.env)
        self.store = SessionStore(self.config, create=True)
        self.addCleanup(self.store.close)
        # The production capability remains gated pending adapter acceptance.
        with mock.patch.dict(CAPABILITIES, codex={"managed": True}):
            self.sid = self.store.create(cwd=str(self.root), prompt="Review", harness="codex")["session_id"]
        self.generation = self.store.claim_owner(self.sid)["generation"]
        self.message = self.store.claim_turn(self.sid, self.generation)
        self.turn = self.message["turn_id"]
        self.store.observe(self.sid, self.generation, self.turn, "initialized", {"native_id": "thread-1"})
        self.native = NativeRequests(self.store)

    def open(self, method="item/tool/requestUserInput", rpc_id=7, **params):
        if method == "item/tool/requestUserInput":
            params.setdefault("questions", [{"id": "tone", "header": "Tone", "question": "Which tone?", "isSecret": False}])
        payload = {"protocol": "codex-app-server-v2", "rpc_id": rpc_id, "method": method,
                   "params": {"threadId": "thread-1", "turnId": "native-turn-1", "itemId": "tool-1", "isBlocking": True, "startedAtMs": 0, "cwd": str(self.root), **params}}
        return self.native.open(self.sid, self.generation, self.turn, request_key(rpc_id), payload)

    def answer(self, request, text="Quiet"):
        return self.native.answer_native(request["request_id"], {"answers": {"tone": {"answers": [text]}}}, expected_digest=request["digest"])

    def policy_case(self, method, *, params=None, changes=None, allowed=False, retained=False):
        import copy
        import hashlib
        import uuid
        rpc_id = str(uuid.uuid4())
        payload = {'protocol': 'codex-app-server-v2', 'rpc_id': rpc_id, 'method': method,
                   'params': {'threadId': 'thread-1', 'turnId': 'native-turn-1', 'itemId': 'tool-1',
                              'startedAtMs': 0,
                              **({'cwd': str(self.root), 'command': 'inspect files'}
                                 if method != 'item/fileChange/requestApproval' else {}),
                              **(params or {})}}
        if changes is not None:
            payload['item'] = {'id': 'tool-1', 'type': 'fileChange', 'changes': changes}
            payload['file_changes_complete'] = True
        # Missing cwd/empty changes cannot be opened through describe(). Seed a
        # retained snapshot to exercise the decision boundary independently.
        admission = copy.deepcopy(payload)
        if retained:
            admission['params'].update(cwd=str(self.root), command='inspect files', kind='command')
            admission['params'].pop('grantRoot', None)
            if changes is not None:
                admission['item']['changes'] = [{'path': str(self.root / 'note'),
                                                'kind': {'type': 'add'}, 'diff': 'Quiet.'}]
        request = self.native.open(self.sid, self.generation, self.turn, request_key(rpc_id), admission)
        if retained:
            if params and 'cwd' in params and params['cwd'] is None and method == 'item/commandExecution/requestApproval':
                payload['params'].pop('cwd')
            if params and 'command' in params and params['command'] is None and method == 'item/commandExecution/requestApproval':
                payload['params'].pop('command')
            context = dict(request['payload'], request=payload)
            raw = json.dumps(context, sort_keys=True, separators=(',', ':'))
            with self.store.db.transaction(write=True) as c:
                c.execute('UPDATE session_native_requests SET payload=? WHERE request_id=?', (raw, request['request_id']))
                c.execute('UPDATE session_requests SET digest=? WHERE request_id=?',
                          (hashlib.sha256(raw.encode()).hexdigest(), request['request_id']))
            request = self.native.get(request['request_id'])
        own = dict(profile='chair', harness='codex', session_id='review', basis='own', reason='Reviewed operation')
        if allowed:
            self.assertEqual(self.native.decide(request['request_id'], 'allow',
                             expected_digest=request['digest'], **own)['answer'], 'allow')
            return
        before = self.store.snapshot(self.sid)
        writes = self.store.db._live().total_changes
        with self.assertRaises(StoreError) as caught:
            self.native.decide(request['request_id'], 'allow', expected_digest=request['digest'], **own)
        self.assertEqual(len(str(caught.exception).splitlines()), 1)
        self.assertIn("owner's decision", str(caught.exception))
        self.assertIn('--basis keeper', str(caught.exception))
        self.assertEqual(self.store.db._live().total_changes, writes)
        self.assertEqual(self.native.get(request['request_id']), request)
        self.assertEqual(self.store.snapshot(self.sid), before)
        # Reuse the exact retained payload for each unrestricted decision.
        for basis, decision in (('keeper', 'allow'), ('own', 'deny'), (None, 'allow')):
            caller = dict(own, basis=basis) if basis else {}
            result = self.native.decide(request['request_id'], decision,
                                        expected_digest=request['digest'], **caller)
            self.assertEqual(result['answer'], decision)
            with self.store.db.transaction(write=True) as c:
                c.execute("UPDATE session_requests SET state='pending',answer=NULL,resolved_at=NULL WHERE request_id=?", (request['request_id'],))
                c.execute("UPDATE session_native_requests SET response_state='pending',decided_by=NULL,decision_reason=NULL WHERE request_id=?", (request['request_id'],))

    def test_chair_own_command_checks_cwd_and_additional_permissions(self):
        (self.root / 'escape').symlink_to(self.root.parent, target_is_directory=True)
        for params, allowed in (({}, True), ({'cwd': 'subdir'}, False),
                ({'cwd': str(self.root.parent)}, False), ({'cwd': '../outside'}, False),
                ({'cwd': str(self.root / 'escape')}, False),
                ({'additionalPermissions': None}, True), ({'additionalPermissions': {}}, False),
                ({'additionalPermissions': []}, False), ({'additionalPermissions': ''}, False),
                ({'additionalPermissions': {'network': True}}, False),
                ({'additionalPermissions': {'fileSystem': {'write': ['/elsewhere']}}}, False),
                ({'additionalPermissions': ['network']}, False),
                ({'additionalPermissions': False}, False), ({'additionalPermissions': 0}, False)):
            with self.subTest(params=params):
                self.policy_case('item/commandExecution/requestApproval', params=params, allowed=allowed)
        self.policy_case('item/commandExecution/requestApproval', params={'cwd': None}, retained=True)

    def test_chair_own_command_parameter_allowlist(self):
        # #12: Codex 0.172.0 sends availableDecisions, environmentId and
        # proposedExecpolicyAmendment on every command approval. The reply is
        # one plain accept, never an amendment, so those three are metadata.
        for key in ('additionalPermissions', 'grantRoot', 'inventedPermission', 'type'):
            for value in ({'scope': 'expanded'}, False, None):
                with self.subTest(key=key, value=value):
                    self.policy_case('item/commandExecution/requestApproval',
                                     params={key: value}, allowed=value is None)
        for key, value, allowed in (
                ('networkApprovalContext', None, True),
                ('networkApprovalContext', {'host': 'example.invalid', 'protocol': 'https'}, False),
                ('networkApprovalContext', False, False),
                ('proposedNetworkPolicyAmendments', None, True), ('proposedNetworkPolicyAmendments', [], True),
                ('proposedNetworkPolicyAmendments', [{'host': 'example.invalid', 'action': 'allow'}], False),
                ('proposedNetworkPolicyAmendments', {'scope': 'expanded'}, False),
                ('proposedExecpolicyAmendment', None, True), ('proposedExecpolicyAmendment', ['make', 'check'], True),
                ('proposedExecpolicyAmendment', {'scope': 'expanded'}, False),
                ('proposedExecpolicyAmendment', [7], False),
                ('environmentId', None, True), ('environmentId', 'local', True),
                ('environmentId', 'cloud-box', False), ('environmentId', False, False),
                ('availableDecisions', None, True),
                ('availableDecisions', ['accept', {'acceptWithExecpolicyAmendment': {
                    'execpolicy_amendment': ['make', 'check']}}, 'cancel'], True),
                ('availableDecisions', ['decline', 'cancel'], False), ('availableDecisions', 'accept', False)):
            with self.subTest(key=key, value=value):
                self.policy_case('item/commandExecution/requestApproval', params={key: value}, allowed=allowed)
        self.policy_case('item/commandExecution/requestApproval', params={
            'approvalId': 'approval-note', 'commandActions': [{'type': 'unknown', 'command': 'inspect notes'}],
            'reason': 'Inspect local notes', 'kind': 'command'}, allowed=True)

    def recorded_command(self, **changes):
        """A command approval shaped as Codex 0.172.0 sent one (invented command and paths)."""
        command = "/usr/bin/zsh -lc 'python3 tests/run_suite.py --home local/test-home'"
        return {'availableDecisions': ['accept', {'acceptWithExecpolicyAmendment': {
                    'execpolicy_amendment': ['/usr/bin/zsh', '-lc', 'python3 tests/run_suite.py']}}, 'cancel'],
                'command': command, 'commandActions': [{'command': command, 'type': 'unknown'}],
                'cwd': str(self.root), 'environmentId': 'local', 'itemId': 'exec-1', 'kind': 'command',
                'proposedExecpolicyAmendment': ['/usr/bin/zsh', '-lc', 'python3 tests/run_suite.py'],
                'reason': 'Run the project suite with a throwaway HOME inside the workspace?', **changes}

    def test_chair_own_allows_recorded_0_172_in_project_command_and_file_add(self):
        self.policy_case('item/commandExecution/requestApproval', params=self.recorded_command(), allowed=True)
        (self.root / 'Work').mkdir()
        self.policy_case('item/fileChange/requestApproval', params={'grantRoot': None, 'reason': None},
                         changes=[{'path': str(self.root / 'Work' / 'evidence' / 'run.py'), 'kind': {'type': 'add'},
                                   'diff': '"""Invented helper."""\n'}], allowed=True)

    def own_refusal(self, request):
        own = dict(profile='chair', harness='codex', session_id='review', basis='own', reason='Reviewed operation')
        with self.assertRaises(StoreError) as caught:
            self.native.decide(request['request_id'], 'allow', expected_digest=request['digest'], **own)
        return str(caught.exception)

    def test_owner_only_requests_name_the_rule_in_refusal_and_question(self):
        (self.root / 'escape').symlink_to(self.root.parent, target_is_directory=True)
        cases = (
            ('item/commandExecution/requestApproval', self.recorded_command(
                networkApprovalContext={'host': 'api.example.invalid', 'protocol': 'https'}),
             None, 'network access to api.example.invalid'),
            ('item/commandExecution/requestApproval', self.recorded_command(
                proposedNetworkPolicyAmendments=[{'host': 'example.invalid', 'action': 'allow'}]), None, 'network'),
            ('item/commandExecution/requestApproval', self.recorded_command(environmentId='cloud-box'), None,
             'environment "cloud-box"'),
            ('item/commandExecution/requestApproval', self.recorded_command(cwd=str(self.root.parent)), None,
             'outside the project'),
            ('item/commandExecution/requestApproval', self.recorded_command(kind='writeStdin'), None,
             'input to a running terminal'),
            ('item/commandExecution/requestApproval', self.recorded_command(inventedPermission=True), None,
             'unrecognised Codex request field inventedPermission'),
            ('item/permissions/requestApproval', {'permissions': {'network': {'enabled': True}}}, None,
             'permission profile'),
            ('item/fileChange/requestApproval', {}, [{'path': str(self.root.parent / 'note'), 'kind': {'type': 'add'},
                                                     'diff': 'Quiet.'}], 'outside the project'),
            ('item/fileChange/requestApproval', {}, [{'path': str(self.root / 'escape' / 'note'),
                                                     'kind': {'type': 'add'}, 'diff': 'Quiet.'}], 'symlink'),
            ('item/fileChange/requestApproval', {}, [{'path': str(self.root / '.env'), 'kind': {'type': 'update'},
                                                     'diff': 'Quiet.'}], 'protected'),
        )
        import uuid
        for method, params, changes, rule in cases:
            with self.subTest(rule=rule):
                rpc_id = str(uuid.uuid4())
                payload = {'protocol': 'codex-app-server-v2', 'rpc_id': rpc_id, 'method': method,
                           'params': {'threadId': 'thread-1', 'turnId': 'native-turn-1', 'itemId': 'tool-1',
                                      'startedAtMs': 0, **({'cwd': str(self.root)} if 'permissions' in params else {}),
                                      **params}}
                if changes is not None:
                    payload['item'] = {'id': 'tool-1', 'type': 'fileChange', 'changes': changes}
                    payload['file_changes_complete'] = True
                request = self.native.open(self.sid, self.generation, self.turn, request_key(rpc_id), payload)
                first = request['question'].splitlines()[0]
                self.assertTrue(first.startswith("Own basis: the owner's decision ("), first)
                self.assertIn(rule, first)
                message = self.own_refusal(request)
                self.assertEqual(len(message.splitlines()), 1)
                self.assertTrue(message.startswith("This kind of request is the owner's decision (--basis keeper): "),
                                message)
                self.assertIn(rule, message)
                self.assertEqual(self.native.get(request['request_id'])['state'], 'pending')

    def test_chair_answerable_request_says_so_in_its_question(self):
        import uuid
        rpc_id = str(uuid.uuid4())
        request = self.native.open(self.sid, self.generation, self.turn, request_key(rpc_id), {
            'protocol': 'codex-app-server-v2', 'rpc_id': rpc_id, 'method': 'item/commandExecution/requestApproval',
            'params': {'threadId': 'thread-1', 'turnId': 'native-turn-1', 'startedAtMs': 0, **self.recorded_command()}})
        first = request['question'].splitlines()[0]
        self.assertTrue(first.startswith('Own basis: the chair may decide'), first)
        self.assertIn('read the command', first)

    def test_file_review_requires_complete_scope_before_admission(self):
        for rpc_id, scope in enumerate(({}, {'file_changes_complete': False}), 1):
            with self.subTest(scope=scope):
                payload = {'protocol': 'codex-app-server-v2', 'rpc_id': rpc_id,
                           'method': 'item/fileChange/requestApproval', **scope,
                           'params': {'threadId': 'thread-1', 'turnId': 'native-turn-1',
                                      'itemId': 'note-1', 'startedAtMs': 0},
                           'item': {'id': 'note-1', 'type': 'fileChange', 'changes': [
                               {'path': str(self.root / 'note'), 'kind': {'type': 'add'}, 'diff': 'Draft.'}]}}
                with self.assertRaisesRegex(StoreError, 'requires complete retained changes'):
                    self.native.open(self.sid, self.generation, self.turn, request_key(rpc_id), payload)
                from lib.control.codex_native import frame
                with self.assertRaisesRegex(StoreError, 'requires complete retained changes'):
                    frame({'payload': {'request': payload}, 'kind': 'native-permission', 'answer': 'allow'})

    def test_subagent_request_is_opened_with_its_thread_named(self):
        import uuid
        def payload(**changes):
            rpc_id = str(uuid.uuid4())
            body = {'protocol': 'codex-app-server-v2', 'rpc_id': rpc_id, 'subagent_thread': 'child-1',
                    'method': 'item/commandExecution/requestApproval',
                    'params': {'threadId': 'child-1', 'turnId': 'child-turn', 'startedAtMs': 0,
                               **self.recorded_command()}}
            body.update(changes)
            return request_key(rpc_id), body
        request = self.native.open(self.sid, self.generation, self.turn, *payload())
        self.assertIn('Requested by a Codex subagent (thread "child-1") of this session', request['question'])
        self.assertEqual(self.native.decide(request['request_id'], 'allow', expected_digest=request['digest'],
                                            profile='chair', harness='codex', basis='own',
                                            reason='Reviewed suite run')['answer'], 'allow')
        for changes in ({'subagent_thread': 'child-2'}, {'subagent_thread': 'thread-1'},
                        {'subagent_thread': ''}, {'subagent_thread': None}):
            with self.subTest(changes=changes), self.assertRaises(StoreError):
                self.native.open(self.sid, self.generation, self.turn, *payload(**changes))

    def test_chair_own_command_requires_command_and_plain_kind(self):
        for params in ({'kind': 'writeStdin'}, {'kind': 'invented'}, {'command': None}):
            with self.subTest(params=params):
                self.policy_case('item/commandExecution/requestApproval', params=params, retained=True)
        self.policy_case('item/commandExecution/requestApproval', allowed=True)

    def test_chair_own_file_changes_allow_only_known_parameters(self):
        # #12: in-project file changes are the chair's to decide (Keeper,
        # 2026-11-30); any parameter outside the 0.172.0 schema stays the owner's.
        changes = [{'path': str(self.root / 'note'), 'kind': {'type': 'add'}, 'diff': 'Quiet.'}]
        for key in ('networkApprovalContext', 'proposedNetworkPolicyAmendments',
                    'proposedExecpolicyAmendment', 'additionalPermissions', 'grantRoot',
                    'environmentId', 'inventedPermission', 'cwd', 'command', 'kind', 'type'):
            for value in ({'scope': 'expanded'}, False):
                with self.subTest(key=key, value=value):
                    self.policy_case('item/fileChange/requestApproval', changes=changes,
                                     params={key: value}, retained=True)
        for params in ({'reason': 'Update local notes'}, {'reason': None, 'grantRoot': None}, {}):
            with self.subTest(params=params):
                self.policy_case('item/fileChange/requestApproval', changes=changes, params=params, allowed=True)

    def test_clarification_decision_points_to_answer_native(self):
        request = self.open()
        for basis, decision in (('own', 'allow'), ('own', 'deny'), ('keeper', 'allow'), (None, 'allow')):
            caller = dict(profile='chair', harness='codex', basis=basis,
                          reason='Reviewed question') if basis else {}
            with self.subTest(basis=basis, decision=decision):
                with self.assertRaises(StoreError) as caught:
                    self.native.decide(request['request_id'], decision,
                                       expected_digest=request['digest'], **caller)
                self.assertEqual(len(str(caught.exception).splitlines()), 1)
                self.assertIn('session answer-native', str(caught.exception))
                self.assertNotIn('--basis keeper', str(caught.exception))
                self.assertEqual(self.native.get(request['request_id']), request)

    def test_chair_own_file_changes_check_every_path_and_move(self):
        (self.root / 'escape').symlink_to(self.root.parent, target_is_directory=True)
        local = {'path': str(self.root / 'note'), 'kind': {'type': 'update'}, 'diff': 'Quiet.'}
        for path, allowed in ((str(self.root / 'note'), True), (str(self.root / 'new' / 'dir' / 'note'), True),
                              (str(self.root.parent / 'note'), False),
                              (str(self.root / '..' / 'note'), False), (str(self.root / 'escape' / 'note'), False),
                              ('note', False), ('~/note', False), (str(self.root / 'note') + ' ', False),
                              (str(self.root / '.git' / 'config'), False), (str(self.root / '.env.local'), False),
                              (str(self.root / '.codex' / 'config.toml'), False)):
            with self.subTest(path=path):
                self.policy_case('item/fileChange/requestApproval',
                                 changes=[local, dict(local, path=path)], allowed=allowed)
        for move, allowed in ((str(self.root / 'moved'), True), (str(self.root.parent / 'moved'), False),
                              (str(self.root / '.asha' / 'moved'), False), ('moved', False)):
            with self.subTest(move=move):
                self.policy_case('item/fileChange/requestApproval',
                    changes=[local, dict(local, kind={'type': 'update', 'move_path': move})], allowed=allowed)
        # A delete inside the project is in-project work; outside it is the owner's.
        for path, allowed in ((str(self.root / 'old-note'), True), (str(self.root.parent / 'old-note'), False)):
            with self.subTest(delete=path):
                self.policy_case('item/fileChange/requestApproval',
                                 changes=[dict(local, path=path, kind={'type': 'delete'})], allowed=allowed)
        self.policy_case('item/fileChange/requestApproval', changes=[], retained=True)
        for kind in ({'type': 'rename'}, {'type': 'add', 'move_path': str(self.root / 'x')}, 'add', None):
            with self.subTest(kind=kind):
                self.policy_case('item/fileChange/requestApproval', changes=[dict(local, kind=kind)], retained=True)

    def test_chair_own_malformed_codex_frames_are_store_errors(self):
        from lib.control.native_requests import _check_project_paths
        valid = {'protocol': 'codex-app-server-v2', 'method': 'item/commandExecution/requestApproval',
                 'params': {'cwd': str(self.root), 'command': 'inspect notes'}}
        frames = [dict(valid, params=value) for value in (None, [])]
        frames.append({'protocol': valid['protocol'], 'params': valid['params']})
        for request in frames:
            with self.subTest(request=request):
                with self.assertRaises(StoreError) as caught:
                    _check_project_paths({'cwd': str(self.root), 'request': request})
                self.assertEqual(str(caught.exception), "This kind of request is the owner's decision (--basis keeper)")
        self.assertIsNone(_check_project_paths({'cwd': str(self.root), 'request': valid}))

    def test_chair_own_permission_profile_is_owner_only(self):
        self.policy_case('item/permissions/requestApproval', params={'permissions': {'network': {'enabled': True}}})

    def test_answer_preserves_wire_id_and_does_not_enqueue_another_turn(self):
        from lib.control.sessions import overview
        request = self.open()
        self.assertEqual(overview(self.config)["questions"], 1)
        self.assertEqual(self.store.current_work(kind="requests")["rows"][0]["next_action"], "answer")
        with self.assertRaises(StoreError):
            self.native.decide(request["request_id"], "allow", expected_digest=request["digest"])
        self.answer(request)
        self.answer(request)  # Idempotent retry before delivery.
        replies = self.native.claim_responses(self.sid, self.generation, self.turn)
        self.assertEqual(replies, [{"request_id": request["request_id"], "frame": {
            "id": 7, "result": {"answers": {"tone": {"answers": ["Quiet"]}}}}}])
        self.assertEqual(self.native.claim_responses(self.sid, self.generation, self.turn), [])
        self.native.submitted(self.sid, self.generation, self.turn, request["request_id"])
        self.assertEqual(self.native.get(request["request_id"])["response_state"], "submitted")
        self.assertEqual(self.store.get(self.sid)["turns"], 1)
        self.assertNotIn("queued", self.store.snapshot(self.sid)["message_counts"])
        self.assertEqual(overview(self.config)["questions"], 0)

    def test_native_answer_rejects_malformed_stale_and_conflicting_answers(self):
        request = self.open()
        for answer in (None, [], "yes", {}, {"answers": {"wrong": {"answers": ["yes"]}}},
                       {"answers": {"tone": {"answers": []}}}):
            with self.subTest(answer=answer), self.assertRaises(StoreError):
                self.native.answer_native(request["request_id"], answer, expected_digest=request["digest"])
        with self.assertRaises(StoreError):
            self.native.answer_native(request["request_id"], {"answers": {"tone": {"answers": ["Quiet"]}}}, expected_digest="stale")
        self.answer(request)
        with self.assertRaises(StoreError):
            self.answer(request, "Loud")

    def test_permissions_are_exact_and_turn_scoped(self):
        profile = {"network": {"enabled": True}}
        for rpc_id, decision, expected in ((1, "allow", profile), (2, "deny", {})):
            request = self.open("item/permissions/requestApproval", rpc_id, permissions=profile)
            self.assertIn("turn only", request["question"])
            self.native.decide(request["request_id"], decision, expected_digest=request["digest"])
            frame = self.native.claim_responses(self.sid, self.generation, self.turn)[0]["frame"]
            self.assertEqual(frame, {"id": rpc_id, "result": {"permissions": expected, "scope": "turn"}})

    def test_command_decision_preserves_string_rpc_id(self):
        request = self.open("item/commandExecution/requestApproval", "7", command="git status", cwd=str(self.root))
        self.native.decide(request["request_id"], "deny", expected_digest=request["digest"])
        self.assertEqual(self.native.claim_responses(self.sid, self.generation, self.turn)[0]["frame"],
                         {"id": "7", "result": {"decision": "decline"}})

    def test_secret_input_foreign_threads_and_provider_mismatch_are_refused(self):
        with self.assertRaises(StoreError):
            self.open(questions=[{"id": "secret", "question": "Password?", "isSecret": True}])
        with self.assertRaises(StoreError):
            self.open(threadId="foreign")
        with self.assertRaises(StoreError):
            self.native.open(self.sid, self.generation, self.turn, "claude-id",
                             {"subtype": "can_use_tool", "tool_name": "Bash", "input": {}})

    def test_closed_turn_cancels_unanswered_native_questions(self):
        request = self.open()
        self.store.finish(self.sid, self.generation, self.turn, success=False, reason="server lost")
        self.assertEqual(self.native.get(request["request_id"])["state"], "cancelled")
        with self.assertRaises(StoreError):
            self.answer(request)

    def test_proven_unsent_reply_is_cancelled_without_uncertainty(self):
        request = self.open()
        self.answer(request)
        self.native.claim_responses(self.sid, self.generation, self.turn)
        self.native.cancel(self.sid, self.generation, self.turn, request_key(7), response_not_submitted=True)
        self.assertEqual(self.native.get(request["request_id"])["response_state"], "cancelled")

    def test_stop_intent_allows_terminal_withdrawal_and_status_evidence(self):
        request = self.open()
        self.store.stop(self.sid)
        self.native.cancel(self.sid, self.generation, self.turn, request_key(7), response_not_submitted=True)
        self.store.observe(self.sid, self.generation, self.turn, "provider-status",
            error_status({"codexErrorInfo": "usageLimitExceeded"}, interrupted=True))
        self.store.observe(self.sid, self.generation, self.turn, "failed", {"reason": "interrupted"})
        self.assertEqual(self.native.get(request["request_id"])["response_state"], "cancelled")

    def test_scope_resolution_holds_no_database_writer(self):
        from lib.control.codex_native import scope_note
        from lib.control.database import ControlDatabase
        def resolve(payload, cwd):
            with ControlDatabase(self.config) as other, other.transaction(write=True):
                return scope_note(payload, cwd)
        with mock.patch("lib.control.codex_native.scope_note", side_effect=resolve):
            self.assertEqual(self.open()["state"], "pending")

    def test_outside_execution_directory_is_explicit_in_permission_question(self):
        request = self.open("item/commandExecution/requestApproval", command="git status", cwd="/")
        self.assertIn("Execution directory differs from session directory", request["question"])

    def test_file_scope_and_diff_are_validated_before_operator_review(self):
        from lib.control.codex_native import describe, scope_note
        payload = {"protocol": "codex-app-server-v2", "rpc_id": 1,
            "method": "item/fileChange/requestApproval", "params": {"threadId": "t", "turnId": "u", "itemId": "f", "startedAtMs": 0},
            "file_changes_complete": True,
            "item": {"id": "f", "type": "fileChange", "changes": [{"path": "/elsewhere/chapter.md", "kind": {"type": "add"}, "diff": "Quiet."}]}}
        self.assertEqual(describe(payload)[0], "native-permission")
        self.assertIn("File access outside the session directory", scope_note(payload, str(self.root)))
        payload["item"]["changes"][0].pop("diff")
        with self.assertRaisesRegex(StoreError, "lacks a diff"):
            describe(payload)

    def test_operator_cli_refuses_managed_labels_but_not_the_owner_process(self):
        from lib.control.sessions import main
        request = self.open()
        args = ["answer-native", request["request_id"], "--digest", request["digest"],
                "--answers", json.dumps({"answers": {"tone": {"answers": ["Quiet"]}}})]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(args, env={**self.env, "ASHA_MANAGED_SESSION_ID": self.sid}), 2)
        self.assertEqual(self.native.get(request["request_id"])["state"], "pending")
        # Threat model (2026-10-05): this process is the session owner, but
        # without a role label it is the operator; ancestry is not consulted.
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(args, env=self.env), 0)
        self.assertEqual(self.native.get(request["request_id"])["state"], "answered")

    def test_control_native_question_routes_to_same_turn(self):
        from lib.control import session_modals
        request = self.open()
        model = session_modals.SessionModel()
        with mock.patch("lib.control.sessions.refuse_managed_operator"), \
             mock.patch.object(session_modals, "_prompt_line", side_effect=["Quiet"]):
            session_modals._answer_session_request(None, None, model, self.config, {}, request["request_id"])
        self.assertEqual(json.loads(self.native.get(request["request_id"])["answer"]),
                         {"answers": {"tone": {"answers": ["Quiet"]}}})
        self.assertEqual(self.store.get(self.sid)["turns"], 1)

    def test_typed_codex_quota_retains_recovery_and_rejects_cross_provider_status(self):
        from lib.control.provider_recovery import validate_status
        status = error_status({"codexErrorInfo": "usageLimitExceeded"})
        self.assertEqual(validate_status(status)["provider"], "codex")
        with self.assertRaises(StoreError):
            validate_status({**status, "source": "rate_limit_event"})
        with self.assertRaises(StoreError):
            self.store.observe(self.sid, self.generation, self.turn, "provider-status",
                               {**status, "provider": "claude", "source": "result_status"})
        self.store.observe(self.sid, self.generation, self.turn, "provider-status", status)
        self.store.observe(self.sid, self.generation, self.turn, "failed", {"reason": "native failure"})
        self.store.finish(self.sid, self.generation, self.turn, success=False, reason="native failure")
        recovery = self.store.get(self.sid)["recovery"]
        self.assertEqual(recovery["category"], "quota")
        self.assertIsNone(recovery["retry_not_before"])
        self.assertIsNone(self.store.claim_turn(self.sid, self.generation))

    def test_nonterminal_error_followed_by_success_does_not_park_the_session(self):
        status = {**error_status({"codexErrorInfo": "internalServerError"}), "source": "turn_error"}
        self.store.observe(self.sid, self.generation, self.turn, "provider-status", status)
        self.store.observe(self.sid, self.generation, self.turn, "completed", {"reason": "completed"})
        self.store.finish(self.sid, self.generation, self.turn, success=True)
        self.assertEqual(self.store.get(self.sid)["state"], "idle")
        self.assertIsNone(self.store.get(self.sid)["recovery"])

    def test_backend_transport_deadline_with_in_process_request_server(self):
        # Exercise the same provider exchange and fixture deadline when a Unix
        # socket is unavailable; the socket integration remains a separate test.
        with mock.patch('lib.control.session_ipc.SessionRequestServer'):
            self.test_backend_delivers_question_and_approval_then_resumes_same_thread()

    def test_backend_delivers_question_and_approval_then_resumes_same_thread(self):
        from lib.control.sessions import run_turn
        from lib.control.session_harness import CodexTransport
        server = self.root / "fake_server.py"
        server.write_text('''import json, sys
def read(): return json.loads(sys.stdin.readline())
def send(frame): print(json.dumps(frame), flush=True)
init = read()
send({'id': init['id'], 'result': {'userAgent': 'fake'}})
assert read()['method'] == 'initialized'
start = read()
assert start['method'] == 'thread/resume'
assert start['params']['threadId'] == 'thread-1'
send({'id': start['id'], 'result': {'thread': {'id': 'thread-1'},
 'cwd': start['params']['cwd'], 'approvalPolicy': 'untrusted', 'approvalsReviewer': 'user',
 'sandbox': {'type': 'workspaceWrite', 'networkAccess': False, 'writableRoots': []}}})
turn = read()
assert turn['method'] == 'turn/start'
assert 'approvalPolicy' not in turn['params']
assert 'sandboxPolicy' not in turn['params']
tid = 'native-' + turn['params']['clientUserMessageId']
send({'id': turn['id'], 'result': {'turn': {'id': tid, 'status': 'inProgress', 'items': []}}})
scope = {'threadId': 'thread-1', 'turnId': tid, 'itemId': 'item-1'}
send({'id': 7, 'method': 'item/tool/requestUserInput', 'params': dict(scope,
 isBlocking=True, questions=[{'id': 'tone', 'header': 'Tone', 'question': 'Which tone?', 'isSecret': False}])})
assert read() == {'id': 7, 'result': {'answers': {'tone': {'answers': ['Quiet']}}}}
send({'id': '7', 'method': 'item/commandExecution/requestApproval', 'params': dict(scope,
 command='git status', startedAtMs=0, cwd=start['params']['cwd'])})
assert read() == {'id': '7', 'result': {'decision': 'decline'}}
send({'method': 'turn/completed', 'params': {'threadId': 'thread-1',
 'turn': {'id': tid, 'status': 'completed', 'items': []}}})
assert sys.stdin.read() == ''
''')
        errors = []
        done = threading.Event()
        def answer_requests():
            try:
                with SessionStore(self.config) as other:
                    native = NativeRequests(other)
                    while not done.wait(0.01):
                        for request in other.current_work(kind="requests")["rows"]:
                            if request["kind"] == "native-clarification":
                                native.answer_native(request["request_id"], {"answers": {"tone": {"answers": ["Quiet"]}}},
                                    expected_digest=request["digest"])
                            else:
                                native.decide(request["request_id"], "deny", expected_digest=request["digest"])
            except BaseException as exc:
                errors.append(exc)
        operator = threading.Thread(target=answer_requests)
        operator.start()
        def transport(argv, *, timeout, **kwargs):
            self.assertEqual(argv[1:5], ["codex", "app-server", "--listen", "stdio://"])
            self.assertEqual(kwargs["env"]["ASHA_PERSONA"], "0")
            self.assertEqual(kwargs["env"]["ASHA_SESSION_PROFILE"], "worker")
            return CodexTransport([sys.executable, str(server)], timeout=5, permission_timeout=5, **kwargs)
        try:
            with mock.patch("lib.control.sessions.CodexTransport", side_effect=transport):
                for number in range(2):
                    message = self.message
                    if number:
                        self.store.enqueue(self.sid, "Continue", key="second-turn")
                        message = self.store.claim_turn(self.sid, self.generation)
                    run_turn(self.store, self.store.get(self.sid), message,
                        env={**os.environ, **self.env}, root=Path(__file__).resolve().parents[2])
                    self.assertEqual(self.store.get(self.sid)["state"], "idle")
                    self.assertEqual(self.store.get(self.sid)["native_id"], "thread-1")
        finally:
            done.set()
            operator.join(3)
        self.assertFalse(operator.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(self.store.get(self.sid)["turns"], 2)
        with self.store.db.transaction() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM session_native_requests WHERE response_state='submitted'").fetchone()[0], 4)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM session_messages").fetchone()[0], 2)
