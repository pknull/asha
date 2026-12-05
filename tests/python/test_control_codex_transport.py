import os
from pathlib import Path
import sys
import tempfile
import unittest

from lib.control.session_harness import CodexTransport
from lib.control.store import StoreError


class CodexTransportTests(unittest.TestCase):
    def run_fixture(self, body):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "server.py"
            path.write_text("import sys,json,os\n" + body)
            transport = CodexTransport([sys.executable, str(path)], cwd=directory, env=dict(os.environ), timeout=5)
            transport.message_id = "message-1"
            return list(transport.events("Assignment")), transport

    def test_real_pipe_handshake_and_turn_without_a_model(self):
        events, transport = self.run_fixture('''
def read(): return json.loads(sys.stdin.readline())
def send(frame): print(json.dumps(frame),flush=True)
init=read()
assert init['method']=='initialize'
send({'id':init['id'],'result':{'userAgent':'fake'}})
assert read()['method']=='initialized'
start=read()
assert start['method']=='thread/start'
cwd=start['params']['cwd']
send({'id':start['id'],'result':{'thread':{'id':'native-1'},'cwd':cwd,
 'approvalPolicy':'untrusted','approvalsReviewer':'user','sandbox':{'type':'workspaceWrite','networkAccess':False}}})
turn=read()
assert turn['params']['input'][0]['text']=='Assignment'
assert turn['params']['clientUserMessageId']=='message-1'
send({'id':turn['id'],'result':{'turn':{'id':'turn-1','status':'inProgress','items':[]}}})
send({'method':'item/agentMessage/delta','params':{'threadId':'native-1','turnId':'turn-1','itemId':'text-1','delta':'Finished'}})
send({'method':'turn/completed','params':{'threadId':'native-1','turn':{'id':'turn-1','status':'completed','items':[]}}})
assert sys.stdin.read()==''
''')
        self.assertEqual([kind for kind, _ in events], ["initialized", "progress", "text", "completed"])
        self.assertFalse(transport.input_not_submitted)

    def test_exit_without_native_terminal_is_not_completion(self):
        with self.assertRaisesRegex(StoreError, "without a structured terminal"):
            self.run_fixture("sys.stdin.readline()\n")

    def test_exit_without_native_terminal_names_the_exit_status(self):
        # #120: the launcher's "exec: codex: not found" (127) read only as a
        # missing terminal result; the status is the one safe diagnostic.
        with self.assertRaisesRegex(StoreError, "^provider exited 127 without a structured terminal result$"):
            self.run_fixture("sys.stdin.readline()\nsys.exit(127)\n")

    def test_malformed_protocol_is_not_terminal_text(self):
        with self.assertRaisesRegex(StoreError, "malformed structured"):
            self.run_fixture("sys.stdin.readline()\nprint('not JSON',flush=True)\n")

    def test_protocol_construction_failure_is_known_not_submitted(self):
        transport = CodexTransport(["unused"], cwd="/tmp", env={})
        with self.assertRaises(StoreError):
            list(transport.events("x" * (256 * 1024 + 1)))
        self.assertTrue(transport.input_not_submitted)

    HANDSHAKE = '''
def read(): return json.loads(sys.stdin.readline())
def send(frame): print(json.dumps(frame),flush=True)
init=read()
send({'id':init['id'],'result':{'userAgent':'fake'}})
read()
start=read()
send({'id':start['id'],'result':{'thread':{'id':'native-1'},'cwd':start['params']['cwd'],
 'approvalPolicy':'untrusted','approvalsReviewer':'user','sandbox':{'type':'workspaceWrite','networkAccess':False}}})
turn=read()
send({'id':turn['id'],'result':{'turn':{'id':'turn-1','status':'inProgress','items':[]}}})
'''

    def test_command_record_over_one_mebibyte_is_tolerated(self):
        # #6: a review turn failed with "provider stream record exceeds limit"
        # after ordinary commands; a completed command item carries its whole
        # aggregated output on one line.
        events, _ = self.run_fixture(self.HANDSHAKE + '''
output='line of output\\n'*(3*1024*1024//15)
send({'method':'item/completed','params':{'threadId':'native-1','turnId':'turn-1','item':{
 'id':'cmd-1','type':'commandExecution','command':'git diff','status':'completed','exitCode':0,'aggregatedOutput':output}}})
send({'method':'turn/completed','params':{'threadId':'native-1','turn':{'id':'turn-1','status':'completed','items':[]}}})
sys.stdin.read()
''')
        tool = [payload for kind, payload in events if kind == 'tool'][-1]
        self.assertEqual((tool['tool_id'], tool['output_truncated'], len(tool['output'])), ('cmd-1', True, 16000))
        self.assertEqual(events[-1][0], 'completed')

    def test_record_over_the_codex_limit_names_the_limit(self):
        from lib.control.session_harness import CODEX_RECORD_LIMIT
        with self.assertRaisesRegex(StoreError, f'^Codex sent one record larger than {CODEX_RECORD_LIMIT // (1024 * 1024)} MiB'):
            self.run_fixture(self.HANDSHAKE + f'''
sys.stdout.write('{{"method":"item/completed","params":{{"pad":"' + 'x'*({CODEX_RECORD_LIMIT}+1) + '"}}}}\\n')
sys.stdout.flush()
sys.stdin.read()
''')
