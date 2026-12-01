"""ACP stop orderings through the real transport, pipes and process groups (STAGE2 rows 10-13).

Pi runs its shell tools in their own session, so only Pi can stop them: on
session/cancel, or on a SIGTERM it has time to handle. A SIGKILL first leaves
them running (STAGE0 R15).
"""
import json
import os
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

from lib.control.store import StoreError

AGENT = Path(__file__).resolve().parents[1] / "fixtures" / "fake_acp_agent.py"


class Profile:
    name = harness = "pi"

    def check_agent(self, result):
        pass

    def session_ready(self, result):
        return {}

    def startup_text(self, text):
        return False

    def config_update(self, update):
        pass

    def tool_output(self, update):
        return None

    def tool_detail(self, update, known):
        return {}

    def before_prompt(self, protocol):
        pass

    def verify_turn(self, protocol):
        return [], None


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return handle.read().rsplit(")", 1)[1].split()[0] not in {"Z", "X"}
    except FileNotFoundError:
        return False


class StopOrderingTests(unittest.TestCase):
    def run_agent(self, *, mode, cancel="obey", eof="exit", timeout=30, permission_timeout=86400):
        from lib.control.session_harness import AcpTransport
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        directory = scratch.name
        self.log = Path(directory) / "agent.log"
        env = {**os.environ, "FAKE_ACP_LOG": str(self.log), "FAKE_ACP_MODE": mode,
               "FAKE_ACP_CANCEL": cancel, "FAKE_ACP_EOF": eof}
        transport = AcpTransport([sys.executable, str(AGENT)], cwd=directory, env=env, timeout=timeout,
                                 permission_timeout=permission_timeout)
        transport.profile = Profile()
        transport.cancel_grace = transport.settle_grace = 1.0
        self.opened, self.withdrawn = [], []
        transport.open_request = lambda key, payload: self.opened.append(key)
        transport.cancel_request = lambda key, **evidence: self.withdrawn.append(key)
        transport.poll_responses = lambda: []
        transport.response_submitted = lambda _id: None
        self.addCleanup(self.kill_shells)
        events, error = [], None
        try:
            for event in transport.events("Start a background job"):
                events.append(event)
        except StoreError as exc:
            error = exc
        return events, error

    def entries(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def shell(self):
        return next(e["shell"] for e in self.entries() if "shell" in e)

    def kill_shells(self):
        for entry in self.entries():
            if "shell" in entry and alive(entry["shell"]):
                os.killpg(entry["shell"], signal.SIGKILL)

    def wait_dead(self, pid, seconds=2):
        until = time.monotonic() + seconds
        while alive(pid) and time.monotonic() < until:
            time.sleep(0.05)
        return not alive(pid)

    def test_deadline_sends_session_cancel_before_any_signal(self):
        events, error = self.run_agent(mode="hang", timeout=1.5)
        self.assertRegex(str(error), "deadline")
        log = self.entries()
        cancel = [e["t"] for e in log if e.get("received") == "session/cancel"]
        signals = [e["t"] for e in log if e.get("signal")]
        self.assertTrue(cancel, "the agent never received session/cancel")
        self.assertTrue(signals, "no signal was logged, so their order proves nothing")
        self.assertTrue(all(t > cancel[0] for t in signals), "a signal preceded session/cancel")
        self.assertTrue(any("aborted" in e for e in log))
        self.assertTrue(self.wait_dead(self.shell()))

    def test_an_agent_ignoring_cancel_and_eof_gets_a_sigterm_it_can_act_on(self):
        events, error = self.run_agent(mode="hang", cancel="ignore", eof="ignore", timeout=1.5)
        self.assertRegex(str(error), "deadline")
        log = self.entries()
        self.assertTrue(any(e.get("received") == "session/cancel" for e in log))
        self.assertTrue(any(e.get("role") == "pi" and e.get("signal") == "SIGTERM" for e in log))
        self.assertTrue(any("cleaned" in e for e in log), "Pi was killed before it could stop its shell")
        self.assertTrue(self.wait_dead(self.shell()))

    def test_normal_end_lets_pi_finish_its_cleanup_before_the_group_is_killed(self):
        events, error = self.run_agent(mode="end")
        self.assertIsNone(error)
        self.assertEqual(events[-1][0], "completed")
        self.assertTrue(any("cleaned" in e for e in self.entries()), "the group SIGKILL raced Pi's cleanup")
        self.assertTrue(self.wait_dead(self.shell()))

    def test_a_broken_pipe_on_the_queued_cancel_keeps_the_stop_reason(self):
        # Review R9: the agent is gone (a group member still holds its stdout) when
        # the deadline's session/cancel is written.
        events, error = self.run_agent(mode="vanish", timeout=1.5)
        self.assertTrue(any(e.get("exiting") for e in self.entries()))
        self.assertRegex(str(error), "deadline")

    def test_an_agent_that_exits_on_cancel_still_reports_the_stop_reason(self):
        events, error = self.run_agent(mode="hang", cancel="exit", timeout=1.5)
        self.assertRegex(str(error), "deadline")
        self.assertTrue(any(e.get("received") == "session/cancel" for e in self.entries()))
        self.assertTrue(self.wait_dead(self.shell()))

    def test_permission_deadline_cancels_and_answers_the_pending_request(self):
        events, error = self.run_agent(mode="permission", permission_timeout=0.5)
        self.assertRegex(str(error), "permission decision deadline")
        self.assertEqual(self.opened, ["acp:0"])
        self.assertEqual(self.withdrawn, ["acp:0"])
        received = [(e.get("received"), e.get("id"), e.get("result")) for e in self.entries() if e.get("role") == "adapter"]
        self.assertIn(("session/cancel", None, None), received)
        self.assertIn(("reply", 0, {"outcome": {"outcome": "cancelled"}}), received)
        self.assertTrue(self.wait_dead(self.shell()))

    def test_permission_deadline_cancels_and_answers_a_pending_select(self):
        # A Pi select is a question (Keeper, 2026-12-01); its deadline is a permission's.
        events, error = self.run_agent(mode="select", permission_timeout=0.5)
        self.assertRegex(str(error), "permission decision deadline")
        self.assertEqual((self.opened, self.withdrawn), (["acp:0"], ["acp:0"]))
        received = [(e.get("received"), e.get("id"), e.get("result")) for e in self.entries() if e.get("role") == "adapter"]
        self.assertIn(("session/cancel", None, None), received)
        self.assertEqual([r for r in received if r[0] == "reply"], [("reply", 0, {"outcome": {"outcome": "cancelled"}})])


if __name__ == "__main__":
    unittest.main()
