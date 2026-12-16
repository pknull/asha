"""Structured Pi wired into Control: the launch gate, owner turns, chair requests and recovery.

The owner runs real turns against tests/fixtures/fake_acp_agent.py, installed
as `pi-acp` on PATH, through the real transport, process group and request
custody. The fake keeps a Pi-format session file under its scratch HOME.
"""
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lib.control.config import load_config
from lib.control.session_store import SessionStore
from lib.control.store import StoreError
from tests.python.test_control_launch_defaults import LaunchFixture

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / "tests" / "fixtures" / "fake_acp_agent.py"


class PiLaunchGateTests(LaunchFixture):
    def test_structured_pi_is_opt_in_and_creates_a_managed_pi_session(self):
        row = self.hub.launch(project=str(self.project), prompt='Sort the pebbles', harness='pi',
                              transport='structured')
        self.assertEqual(row['transport'], 'structured')
        with SessionStore(self.config) as sessions:
            self.assertEqual(sessions.get(row['session_id'])['harness'], 'pi')
        self.assertEqual(self.tmux.created, [])
        self.owner_start.assert_called_once()

    def test_a_pi_launch_without_a_transport_stays_a_terminal_pane(self):
        code, out, err = self.launch_cli('--harness', 'pi')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['transport'], 'terminal')
        self.assertEqual(len(self.tmux.created), 1)
        self.owner_start.assert_not_called()

    def test_structured_pi_selects_no_model_or_effort(self):
        for options in ({'model': 'google/gemini-2.5-pro'}, {'model': 'ollama/gemma4:12b-opencode-128k'},
                        {'effort': 'high'}):
            with self.subTest(options=options):
                with self.assertRaisesRegex(StoreError, 'local default model'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles', harness='pi',
                                    transport='structured', **options)
                self.assert_nothing_created()

    def test_a_moved_session_directory_refuses_the_launch_naming_which(self):
        # Review R4: refused before any record or turn, not failed as unverified after one.
        settings = self.project / '.pi' / 'settings.json'
        for name, env, project_settings in (
                ('PI_CODING_AGENT_SESSION_DIR', {'PI_CODING_AGENT_SESSION_DIR': '/elsewhere'}, None),
                (r"project's \.pi/settings\.json", {}, {'sessionDir': 'sessions'})):
            with self.subTest(name=name):
                if project_settings is not None:
                    settings.parent.mkdir(exist_ok=True)
                    settings.write_text(json.dumps(project_settings))
                self.hub.env = {**self.env, **env}
                with self.assertRaisesRegex(StoreError, name):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles', harness='pi',
                                    transport='structured')
                self.assert_nothing_created()

    def test_the_chair_folder_is_refused(self):
        # Its agents name hosted models; structured Pi has only the local one.
        chair = self.config.asha_home / 'chair'
        (chair / 'Memory').mkdir(parents=True)
        (chair / '.asha').mkdir()
        (chair / '.asha/config.json').write_text(json.dumps(
            {'initialized': True, 'memory_version': 2, 'project_id': 'chair', 'name': 'Chair'}))
        with self.assertRaisesRegex(StoreError, 'chair folder'):
            self.hub.launch(project=str(chair), prompt='Sort the pebbles', harness='pi', transport='structured')
        self.assert_nothing_created()
        from lib.control import sessions
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = sessions.main(['create', '--harness', 'pi', '--cwd', str(chair), '--prompt', 'x'], env=self.env)
        self.assertNotEqual(code, 0)
        self.assertIn('chair folder', err.getvalue())
        self.assert_nothing_created()

    def test_copilot_and_opencode_have_no_structured_adapter(self):
        for harness in ('copilot', 'opencode'):
            with self.subTest(harness=harness):
                with self.assertRaisesRegex(StoreError, 'supported only for Claude, Codex and Pi'):
                    self.hub.launch(project=str(self.project), prompt='Sort the pebbles', harness=harness,
                                    transport='structured')
                self.assert_nothing_created()


class PiOwnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        home, self.project, binaries = root / "home", root / "project", root / "bin"
        for directory in (home, self.project, binaries):
            directory.mkdir()
        for name, body in (("pi-acp", f'exec "{sys.executable}" "{AGENT}" "$@"\n'), ("pi", "exit 0\n")):
            path = binaries / name
            path.write_text("#!/bin/sh\n" + body)
            path.chmod(path.stat().st_mode | stat.S_IXUSR)
        self.log = root / "agent.log"
        self.env = {"HOME": str(home), "ASHA_HOME": str(root / "asha"), "ASHA_CONFIG": str(root / "config.json"),
                    "XDG_RUNTIME_DIR": str(root), "PATH": f"{binaries}:{os.environ['PATH']}",
                    "PYTHONPATH": str(ROOT), "FAKE_ACP_LOG": str(self.log), "FAKE_ACP_ROOT": str(ROOT)}
        self.config = load_config(self.env)
        self.store = SessionStore(self.config, create=True)
        self.addCleanup(self.store.close)
        self.sid = self.store.create(cwd=str(self.project), prompt="Do the work", harness="pi")["session_id"]
        self.generation = self.store.claim_owner(self.sid)["generation"]
        self.addCleanup(self.kill_shells)

    def entries(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def kill_shells(self):
        import signal
        for entry in self.entries():
            if "shell" in entry and isinstance(entry["shell"], int):
                try:
                    os.killpg(entry["shell"], signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass

    def turn(self, store=None, factory=None, **fake):
        from lib.control.sessions import run_turn
        store = store or self.store
        message = store.claim_turn(self.sid, self.generation)
        env = {**self.env, **{"FAKE_ACP_" + key.upper(): value for key, value in fake.items()}}
        run_turn(store, store.get(self.sid), message, env=env, root=ROOT, transport_factory=factory)

    def received(self):
        return [e["received"] for e in self.entries() if e.get("role") == "adapter" and "received" in e]

    def test_first_turn_then_a_follow_up_in_a_fresh_process_loads_the_session(self):
        self.turn()
        session = self.store.get(self.sid)
        self.assertEqual((session["state"], session["native_id"]), ("idle", "fake-session"))
        self.assertEqual(self.received()[:3], ["initialize", "session/new", "session/prompt"])
        from lib.control.acp_protocol import PROMPT_PREFIX
        prompt = next(e["prompt"] for e in self.entries() if "prompt" in e)
        self.assertTrue(prompt.startswith(PROMPT_PREFIX))
        self.store.enqueue(self.sid, "Now the follow-up", key="follow-up")
        self.turn()
        self.assertEqual(self.received()[3:6], ["initialize", "session/load", "session/prompt"])
        session = self.store.get(self.sid)
        self.assertEqual((session["state"], session["turns"]), ("idle", 2))
        events = self.store.events(self.sid)["events"]
        model = [e["payload"].get("model") for e in events if e["kind"] == "initialized"]
        self.assertEqual(model, ["ollama/fake", "ollama/fake"])

    def test_the_pi_child_carries_pi_identity_and_none_of_the_launching_session(self):
        # Review R8: the direct pi-acp launch bypasses bin/asha, which sets the selected harness.
        inherited = {"ASHA_HARNESS": "claude", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "c-1",
                     "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_PROJECT_DIR": "/elsewhere", "AI_AGENT": "claude-code",
                     "ASHA_SESSION_ID": "a-1", "CODEX_THREAD_ID": "t-1", "COPILOT_CLI": "1", "OPENCODE": "1",
                     "OPENCODE_SESSION_ID": "o-1", "PI_SESSION_ID": "p-1", "PI_SESSION_FILE": "/elsewhere.jsonl",
                     "ASHA_SEAT": "1", "ASHA_ORCHESTRATION_INITIATIVE_ID": "i-1"}
        self.env.update(inherited)
        self.turn()
        self.assertEqual(self.store.get(self.sid)["state"], "idle")
        logged = next(e for e in self.entries() if "environ" in e)
        self.assertEqual((logged["harness"], logged["asha_root"], logged["asha_home"]),
                         ("pi", str(ROOT), self.env["ASHA_HOME"]))
        self.assertEqual(sorted(set(logged["environ"]) & (set(inherited) - {"ASHA_HARNESS"})), [])

    def test_a_recorded_429_fails_the_turn_into_quota_recovery(self):
        self.turn(record="error429")
        session = self.store.get(self.sid)
        self.assertEqual(session["state"], "failed")
        recovery = session["recovery"]
        self.assertEqual((recovery["category"], recovery["retry_not_before"]), ("quota", None))
        self.assertEqual(recovery["provider_observation"]["provider"], "pi")
        self.assertEqual(recovery["delivery"], "terminal-failure")

    def test_a_guard_deny_fails_a_structured_pi_turn(self):
        # Keeper, 2026-12-01, kept when a denied Claude call stopped failing its turn (#4).
        # A bash call's block reaches the client as terminal output, any other tool's as
        # content (pi-acp index.js tool_execution_end).
        for route, rule in (("terminal", "no-broad-home-scans"), ("content", "memory-protection")):
            with self.subTest(route=route):
                self.sid = self.store.create(cwd=str(self.project), prompt="Do the work", harness="pi")["session_id"]
                self.generation = self.store.claim_owner(self.sid)["generation"]
                self.turn(blocked=json.dumps({"route": route, "text": f"BLOCKED by Asha policy [{rule}]: no."}))
                session = self.store.get(self.sid)
                self.assertEqual(session["state"], "failed")
                recovery = session["recovery"]
                self.assertEqual((recovery["category"], recovery["delivery"], recovery["provider_observation"]),
                                 ("provider", "terminal-failure", None))
                self.assertEqual(recovery["reason"], f"BLOCKED by Asha policy [{rule}]: no.")
                events = self.store.events(self.sid)["events"]
                failed = [e["payload"] for e in events if e["kind"] == "failed"]
                self.assertEqual((failed[-1]["summary"], failed[-1]["guard_denials"]), ("Started it.", [rule]))
                tools = [e["payload"] for e in events if e["kind"] == "tool"]
                self.assertEqual([t["tool_id"] for t in tools], ["call-1", "call-2", "call-2"])  # the work stays

    def test_a_recorded_429_outranks_a_guard_deny(self):
        self.turn(record="error429", blocked=json.dumps({"route": "terminal", "text": "BLOCKED by Asha policy [x]: no."}))
        recovery = self.store.get(self.sid)["recovery"]
        self.assertEqual((recovery["category"], recovery["reason"]), ("quota", "Pi recorded a provider error (HTTP 429)"))

    def test_a_question_from_the_model_shell_reaches_the_chair(self):
        self.turn(mode="ask")
        self.assertEqual([e.get("ask") for e in self.entries() if "ask" in e], [0])
        requests = self.store.snapshot(self.sid)["requests"]
        self.assertEqual([(r["kind"], r["question"]) for r in requests], [("clarification", "Which chapter?")])
        self.assertEqual(self.store.get(self.sid)["state"], "waiting-input")

    def start_owner(self, mode="permission", kind="native-permission"):
        """Run a permission (or select) turn in an owner thread; return once the request is pending."""
        from lib.control.native_requests import NativeRequests
        self.failures = []

        def owner():
            try:
                with SessionStore(self.config) as store:
                    self.turn(store=store, mode=mode)
            except Exception as exc:  # surfaced by finish_owner
                self.failures.append(exc)
        self.thread = threading.Thread(target=owner, daemon=True)  # a failed wait must not hang the suite
        self.thread.start()
        until, request = time.monotonic() + 20, None
        while request is None and time.monotonic() < until and self.thread.is_alive():
            pending = [r for r in self.store.snapshot(self.sid)["requests"] if r["kind"] == kind]
            request = pending[0] if pending else None
            time.sleep(0.05)
        self.assertIsNotNone(request, f"the {kind} request never reached Control: {self.failures}")
        if kind == "native-permission":
            self.assertIn("Allow this exact pi request", request["question"])
        return NativeRequests(self.store), request

    def finish_owner(self):
        self.thread.join(30)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.failures, [])

    def test_a_permission_request_is_answered_with_the_chair_decision(self):
        native, request = self.start_owner()
        native.decide(request["request_id"], "deny", expected_digest=request["digest"])
        self.finish_owner()
        replies = [e["result"] for e in self.entries() if e.get("received") == "reply"]
        self.assertEqual(replies, [{"outcome": {"outcome": "selected", "optionId": "no"}}])
        self.assertEqual(native.get(request["request_id"])["response_state"], "submitted")
        self.assertEqual(self.store.get(self.sid)["state"], "idle")

    def test_the_chair_cannot_allow_an_acp_request_on_its_own_basis(self):
        native, request = self.start_owner()
        try:
            with self.assertRaisesRegex(StoreError, "owner's decision"):
                native.decide(request["request_id"], "allow", expected_digest=request["digest"], basis="own",
                              reason="inside the project", profile="chair", harness="claude",
                              session_id="00000000-0000-4000-8000-000000000000")
        finally:
            native.decide(request["request_id"], "allow", expected_digest=request["digest"])
            self.finish_owner()
        replies = [e["result"] for e in self.entries() if e.get("received") == "reply"]
        self.assertEqual(replies, [{"outcome": {"outcome": "selected", "optionId": "yes"}}])

    def open_select(self):
        """The Stage 0 recorded select (pi-acp 0.0.35), opened on a claimed turn of this session."""
        from lib.control.native_requests import NativeRequests
        from tests.python.acp_replay import load
        params = next(r["frame"]["params"] for r in load("dialogs-429.jsonl")
                      if r["frame"].get("method") == "session/request_permission"
                      and r["frame"]["params"]["toolCall"]["rawInput"]["method"] == "select")
        turn = self.store.claim_turn(self.sid, self.generation)
        self.store.observe(self.sid, self.generation, turn["turn_id"], "initialized", {"native_id": params["sessionId"]})
        native = NativeRequests(self.store)
        request = native.open(self.sid, self.generation, turn["turn_id"], "acp:1",
                              {"protocol": "acp-v1", "profile": "pi", "rpc_id": 1, "params": params})
        return native, turn, request, params["toolCall"]["toolCallId"]

    def cli(self, *args):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from lib.control.sessions import main
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args), env=self.env)
        return code, out.getvalue(), err.getvalue()

    def test_a_select_dialog_is_a_native_question_with_its_title_and_every_label(self):
        # Keeper, 2026-12-01: a Pi select reaches the chair as a question with choices.
        native, _turn, request, qid = self.open_select()
        self.assertEqual((request["kind"], request["state"]), ("native-clarification", "pending"))
        question = request["question"]
        self.assertIn("Stage0 select probe", question)
        self.assertLess(question.index("allow-like"), question.index("block-like"))
        self.assertIn(qid, question)
        code, out, _ = self.cli("current", "--kind", "requests", "--json")
        self.assertEqual(code, 0)
        self.assertIn(request["request_id"], out)
        code, out, _ = self.cli("request", request["request_id"], "--json")
        shown = json.loads(out)
        self.assertEqual((code, shown["kind"]), (0, "native-clarification"))
        self.assertEqual([o["name"] for o in shown["payload"]["request"]["params"]["options"]], ["allow-like", "block-like"])
        # Not a permission: the permission command refuses it, on any basis.
        with self.assertRaisesRegex(StoreError, "answer-native"):
            native.decide(request["request_id"], "allow", expected_digest=request["digest"])

    def test_only_an_offered_label_is_accepted_and_its_choice_is_sent_once(self):
        native, turn, request, qid = self.open_select()
        for answers in ({"answers": {qid: {"answers": ["maybe"]}}},
                        {"answers": {qid: {"answers": ["allow-like", "block-like"]}}},
                        {"answers": {qid: {"answers": ["choice-1"]}}},
                        {"answers": {"tone": {"answers": ["block-like"]}}},
                        {"answers": {qid: {"answers": ["block-like"]}}, "extra": 1}):
            with self.subTest(answers=answers):
                with self.assertRaises(StoreError):
                    native.answer_native(request["request_id"], answers, expected_digest=request["digest"])
                self.assertEqual(native.get(request["request_id"])["state"], "pending")
                self.assertEqual(native.claim_responses(self.sid, self.generation, turn["turn_id"]), [])
        code, _, err = self.cli("answer-native", request["request_id"], "--digest", request["digest"],
                                "--answers", json.dumps({"answers": {qid: {"answers": ["block-like"]}}}))
        self.assertEqual((code, err), (0, ""))
        claimed = native.claim_responses(self.sid, self.generation, turn["turn_id"])
        self.assertEqual([c["frame"] for c in claimed], [
            {"jsonrpc": "2.0", "id": 1, "result": {"outcome": {"outcome": "selected", "optionId": "choice-1"}}}])
        self.assertEqual(native.claim_responses(self.sid, self.generation, turn["turn_id"]), [])

    def test_the_dashboard_answers_a_select_with_one_of_its_labels(self):
        from lib.control import session_modals
        native, _turn, request, qid = self.open_select()
        model = session_modals.SessionModel()
        with mock.patch("lib.control.sessions.refuse_managed_operator"), \
             mock.patch.object(session_modals, "_prompt_line", side_effect=["block-like"]):
            session_modals._answer_session_request(None, None, model, self.config, {}, request["request_id"])
        self.assertEqual(json.loads(native.get(request["request_id"])["answer"]),
                         {"answers": {qid: {"answers": ["block-like"]}}})

    def test_the_dashboard_prompt_takes_the_longest_label_a_select_may_offer(self):
        # Review finding 5: the answer prompt and the select check read one limit, so they cannot drift.
        from lib.control import session_modals
        from lib.control.acp_native import select_refusal
        native, _turn, request, qid = self.open_select()
        model = session_modals.SessionModel()
        with mock.patch("lib.control.sessions.refuse_managed_operator"), \
             mock.patch.object(session_modals, "_prompt_line", side_effect=["block-like"]) as prompt:
            session_modals._answer_session_request(None, None, model, self.config, {}, request["request_id"])
        limit = prompt.call_args.kwargs["maximum"]
        self.assertEqual(limit, session_modals.ANSWER_LIMIT)
        payload = native.get(request["request_id"])["payload"]["request"]

        def offering(label):
            options = [{**payload["params"]["options"][0], "name": label}, *payload["params"]["options"][1:]]
            return {**payload, "params": {**payload["params"], "options": options}}
        self.assertIsNone(select_refusal(offering("x" * limit)))
        self.assertIn("answer", select_refusal(offering("x" * (limit + 1))))

    def test_a_closed_turn_withdraws_a_pending_select_and_never_replays_it(self):
        native, turn, request, qid = self.open_select()
        self.store.finish(self.sid, self.generation, turn["turn_id"], success=False, reason="closed")
        self.assertEqual(native.get(request["request_id"])["state"], "cancelled")
        self.assertEqual(native.get(request["request_id"])["response_state"], "cancelled")
        with self.assertRaises(StoreError):
            native.answer_native(request["request_id"], {"answers": {qid: {"answers": ["block-like"]}}},
                                 expected_digest=request["digest"])

    def test_a_select_answered_by_the_chair_reaches_pi_as_its_choice(self):
        native, request = self.start_owner(mode="select", kind="native-clarification")
        self.assertIn("Pick a tone", request["question"])
        code, _, err = self.cli("answer-native", request["request_id"], "--digest", request["digest"],
                                "--answers", json.dumps({"answers": {"pi-ui-select-1": {"answers": ["block-like"]}}}))
        self.assertEqual((code, err), (0, ""))
        self.finish_owner()
        replies = [e["result"] for e in self.entries() if e.get("received") == "reply"]
        self.assertEqual(replies, [{"outcome": {"outcome": "selected", "optionId": "choice-1"}}])
        self.assertEqual(native.get(request["request_id"])["response_state"], "submitted")
        self.assertEqual(self.store.get(self.sid)["state"], "idle")

    def test_the_decision_deadline_answers_a_pending_select_cancelled_and_never_replays_it(self):
        # While a request is pending the turn deadline pauses and the decision deadline
        # runs (session_harness.py), for a select as for a permission.
        from lib.control.native_requests import NativeRequests
        from lib.control.session_harness import AcpTransport

        def short(argv, **kwargs):
            transport = AcpTransport(argv, **{**kwargs, "timeout": 5, "permission_timeout": 1.0})
            transport.cancel_grace = transport.settle_grace = 1.0
            return transport
        with self.assertRaisesRegex(StoreError, "permission decision deadline"):
            self.turn(factory=short, mode="select")
        replies = [e["result"] for e in self.entries() if e.get("received") == "reply"]
        self.assertEqual(replies, [{"outcome": {"outcome": "cancelled"}}])
        events = self.store.events(self.sid)["events"]
        opened = [e["payload"]["request_id"] for e in events if e["kind"] == "native-permission-opened"]
        native = NativeRequests(self.store)
        request = native.get(opened[0])
        self.assertEqual((request["kind"], request["state"], request["response_state"]),
                         ("native-clarification", "cancelled", "cancelled"))
        with self.assertRaises(StoreError):
            native.answer_native(request["request_id"], {"answers": {"pi-ui-select-1": {"answers": ["block-like"]}}},
                                 expected_digest=request["digest"])

    def test_a_turn_deadline_cancels_through_the_owner(self):
        from lib.control.session_harness import AcpTransport

        def short(argv, **kwargs):
            transport = AcpTransport(argv, **{**kwargs, "timeout": 1.5})
            transport.cancel_grace = transport.settle_grace = 1.0
            return transport
        with self.assertRaisesRegex(StoreError, "deadline"):
            self.turn(factory=short, mode="hang")
        self.assertIn("session/cancel", self.received())
        session = self.store.get(self.sid)
        self.assertEqual(session["state"], "failed")
        self.assertEqual(session["recovery"]["delivery"], "uncertain")

    def test_control_refuses_an_acp_request_for_another_session_id_or_agent(self):
        from lib.control.native_requests import NativeRequests
        turn = self.store.claim_turn(self.sid, self.generation)
        self.store.observe(self.sid, self.generation, turn["turn_id"], "initialized", {"native_id": "s-1"})
        params = {"sessionId": "s-1", "toolCall": {"toolCallId": "pi-ui-1", "title": "Confirm"},
                  "options": [{"optionId": "yes", "kind": "allow_once"}, {"optionId": "no", "kind": "reject_once"}]}
        native = NativeRequests(self.store)
        for key, payload, error in (
                ("acp:0", {"protocol": "acp-v1", "profile": "pi", "rpc_id": 0,
                           "params": {**params, "sessionId": "s-2"}}, "another provider or session"),
                ("acp:1", {"protocol": "acp-v1", "profile": "pi", "rpc_id": 0, "params": params},
                 "another provider or session"),
                ("acp:0", {"protocol": "acp-v1", "profile": "copilot", "rpc_id": 0, "params": params},
                 "another provider")):
            with self.subTest(key=key, error=error):
                with self.assertRaisesRegex(StoreError, error):
                    native.open(self.sid, self.generation, turn["turn_id"], key, payload)
        opened = native.open(self.sid, self.generation, turn["turn_id"], "acp:0",
                             {"protocol": "acp-v1", "profile": "pi", "rpc_id": 0, "params": params})
        self.assertEqual(opened["kind"], "native-permission")

    def test_a_lost_owner_leaves_the_pi_turn_uncertain_not_replayed(self):
        turn = self.store.claim_turn(self.sid, self.generation)
        with mock.patch("lib.control.session_store.verify_process", return_value=False):
            adopted = self.store.claim_owner(self.sid)
        self.assertEqual(adopted["state"], "uncertain")
        self.assertIsNone(self.store.claim_turn(self.sid, adopted["generation"]))
        self.assertEqual(adopted["recovery"]["turn_id"], turn["turn_id"])
        self.assertEqual(adopted["recovery"]["delivery"], "uncertain")


if __name__ == "__main__":
    unittest.main()
