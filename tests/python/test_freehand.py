"""Freehand native adapter contracts; no provider calls or live-home writes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import termios
import unittest
from unittest.mock import patch

from lib import freehand_bridge as bridge
from lib.control import rooms, session_hub, session_selection
from lib.control.session_harness import CAPABILITIES
from lib.control.store import StoreError

ROOT = Path(__file__).resolve().parents[2]


class FreehandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.fh = self.home / '.freehand'
        self.receipt = self.home / '.asha/install-manifests/freehand-hooks.json'
        self.env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
        self.environment = patch.dict(os.environ, self.env, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def configure(self):
        bridge.settings('install', self.fh, self.receipt)

    def command(self, *args, env=None, timeout=30):
        return subprocess.run(args, cwd=ROOT, env=env or self.env, text=True, capture_output=True, timeout=timeout)

    def install(self, *args, timeout=30):
        result = self.command('bash', './install.sh', '--target', 'freehand', *args, timeout=timeout)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def native(self, sid='session-one', prompt='NATIVE PROMPT\n'):
        directory = self.fh / 'sessions' / sid
        self.write(directory / 'prompt.md', prompt)
        self.write(directory / 'config.json', '{}')
        return directory, {'event': 'on_session_start', 'session': sid, 'cwd': str(self.base)}

    def context(self, text='IDENTITY ONE'):
        launch = self.base / 'launch'
        self.write(launch / 'context.md', text)
        os.environ.update(ASHA_HARNESS='freehand', ASHA_FREEHAND_LAUNCH_DIR=str(launch))
        return launch

    def test_settings_preserve_foreign_hooks_and_configuration(self):
        original = {'model': 'invented-local-model', 'hooks': {'pre_bash': ['echo user'], 'other': ['mine']},
                    'mcp_servers': {'mine': {'command': 'example'}}}
        self.write(self.fh / 'config.json', json.dumps(original))
        self.configure()
        self.configure()
        config = bridge.read_json(self.fh / 'config.json')
        self.assertEqual(config['hooks']['pre_bash'][0], 'echo user')
        self.assertEqual(len(config['hooks']['pre_bash']), 2)
        bridge.settings('check', self.fh, self.receipt)
        bridge.settings('uninstall', self.fh, self.receipt)
        self.assertEqual(bridge.read_json(self.fh / 'config.json'), original)
        self.assertFalse(self.receipt.exists())

    def test_dry_run_never_writes_config_or_receipt(self):
        bridge.settings('install', self.fh, self.receipt, dry_run=True)
        self.assertFalse(self.fh.exists())
        self.assertFalse(self.receipt.exists())

    def test_modified_hook_is_not_deleted_or_silently_replaced(self):
        self.configure()
        path = self.fh / 'config.json'
        config = bridge.read_json(path)
        config['hooks']['pre_bash'][0]['command'] = 'echo user changed this'
        path.write_text(json.dumps(config))
        before = path.read_bytes()
        for action in ('check', 'install', 'uninstall'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                bridge.settings(action, self.fh, self.receipt)
            self.assertEqual(path.read_bytes(), before)
        bridge.settings('install', self.fh, self.receipt, force=True)
        bridge.settings('check', self.fh, self.receipt)

    def test_invalid_config_refuses_before_artifact_mounts(self):
        self.write(self.fh / 'config.json', '{"hooks": [], "hooks": {}}')
        result = self.command('bash', './install.sh', '--target', 'freehand', '--only', 'test')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.fh / 'commands').exists())
        self.assertFalse((self.fh / 'skills').exists())

    def test_settings_follow_dotfiles_symlink_and_preserve_mode(self):
        source = self.write(self.base / 'dotfiles/settings.json', '{"model":"mine"}')
        source.chmod(0o640)
        self.fh.mkdir()
        (self.fh / 'config.json').symlink_to(source)
        self.configure()
        self.assertTrue((self.fh / 'config.json').is_symlink())
        self.assertEqual(source.stat().st_mode & 0o777, 0o640)
        bridge.settings('uninstall', self.fh, self.receipt)
        self.assertEqual(bridge.read_json(source), {'model': 'mine'})

    @patch.object(bridge, 'run_handler')
    def test_new_resume_and_fork_replace_only_owned_context(self, handler):
        handler.return_value = subprocess.CompletedProcess([], 0, '{}', '')
        directory, payload = self.native()
        launch = self.context()
        bridge.startup(payload)
        text = (directory / 'prompt.md').read_text()
        self.assertEqual(bridge.stripped(text), 'NATIVE PROMPT\n')
        (launch / 'context.md').write_text('IDENTITY TWO')
        bridge.startup(payload)
        refreshed = (directory / 'prompt.md').read_text()
        self.assertNotIn('IDENTITY ONE', refreshed)
        self.assertEqual(refreshed.count(bridge.BEGIN), 1)
        fork, fork_payload = self.native('fork-one', refreshed)
        bridge.startup(fork_payload)
        self.assertEqual((fork / 'prompt.md').read_text().count(bridge.BEGIN), 1)
        self.assertEqual(bridge.stripped((fork / 'prompt.md').read_text()), 'NATIVE PROMPT\n')

    @patch.object(bridge, 'run_handler')
    def test_plain_and_worker_starts_strip_owned_prompt_not_history(self, handler):
        handler.return_value = subprocess.CompletedProcess([], 0, '{}', '')
        directory, payload = self.native()
        self.context()
        bridge.startup(payload)
        self.write(directory / 'transcript.json', 'HISTORICAL CONVERSATION')
        os.environ.pop('ASHA_FREEHAND_LAUNCH_DIR')
        bridge.startup(payload)
        self.assertEqual((directory / 'prompt.md').read_text(), 'NATIVE PROMPT\n')
        self.context()
        os.environ['ASHA_SESSION_PROFILE'] = 'worker'
        handler.reset_mock()
        bridge.startup(payload)
        handler.assert_not_called()
        self.assertEqual((directory / 'prompt.md').read_text(), 'NATIVE PROMPT\n')
        self.assertEqual((directory / 'transcript.json').read_text(), 'HISTORICAL CONVERSATION')

    def test_nested_native_launch_does_not_inherit_identity(self):
        directory, payload = self.native()
        self.context()
        os.environ['FREEHAND_SESSION'] = str(self.fh / 'sessions' / 'outer-session')
        bridge.startup(payload)
        self.assertNotIn('IDENTITY', (directory / 'prompt.md').read_text())

    @patch.object(bridge, 'run_handler')
    def test_memory_is_shared_startup_reader_output_not_transcript_extraction(self, handler):
        handler.return_value = subprocess.CompletedProcess([], 0, 'Published Memory: verify against live disk', '')
        directory, payload = self.native()
        self.context()
        bridge.startup(payload)
        self.assertIn('Published Memory:', (directory / 'prompt.md').read_text())
        self.assertEqual(handler.call_args.args[0], 'session-start.sh')
        self.assertEqual(handler.call_args.args[1]['session_id'], payload['session'])

    def test_malformed_owned_block_refuses_without_rewriting_prompt(self):
        directory, payload = self.native(prompt='NATIVE' + bridge.BEGIN + 'broken')
        before = (directory / 'prompt.md').read_bytes()
        with self.assertRaises(ValueError):
            bridge.startup(payload)
        self.assertEqual((directory / 'prompt.md').read_bytes(), before)

    def test_policy_deny_and_ask_use_real_shared_engine(self):
        policy = {'rules': [{'id': 'test-refusal', 'tool': 'Bash', 'command_regex': 'invented-block',
                             'action': 'deny', 'reason': 'invented refusal'}]}
        path = self.write(self.home / '.asha/policies.json', json.dumps(policy))
        for action in ('deny', 'ask'):
            policy['rules'][0]['action'] = action
            path.write_text(json.dumps(policy))
            payload = {'event': 'pre_bash', 'session': 'one', 'cwd': str(self.base), 'command': 'invented-block'}
            result = subprocess.run(['python3', '-I', str(ROOT / 'lib/freehand_bridge.py'), 'hook'],
                                    input=json.dumps(payload), capture_output=True, text=True, env=self.env, timeout=20)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn('invented refusal', result.stderr)

    def test_real_secret_guard_is_called(self):
        payload = {'event': 'pre_bash', 'session': 'one', 'cwd': str(self.base), 'command': 'cat .env'}
        result = subprocess.run(['python3', '-I', str(ROOT / 'lib/freehand_bridge.py'), 'hook'],
                                input=json.dumps(payload), capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    @patch.object(bridge, 'run_handler')
    def test_internal_guard_errors_fail_open(self, handler):
        handler.side_effect = subprocess.TimeoutExpired('test', 1)
        self.assertEqual(bridge.hook({'event': 'pre_bash', 'session': 'one', 'command': 'pwd'}), 0)

    def test_terminal_selection_and_unsupported_structured_contract(self):
        flags = session_selection.terminal_flags('freehand', {'model': 'invented-model', 'effort': 'high'})
        self.assertEqual(flags, ['--model', 'invented-model', '--effort', 'high'])
        with self.assertRaises(StoreError):
            session_selection.normalize('freehand', 'terminal', effort='off')
        argv = rooms.room_launch_argv(ROOT, 'freehand', 'a task', selection={'effort': 'high'})
        self.assertEqual(argv[-3:-1], ['--effort', 'high'])
        self.assertTrue(argv[-1].endswith('\n\na task'))
        self.assertFalse(CAPABILITIES['freehand']['managed'])
        self.assertEqual(session_hub.default_transport('freehand', 'worker'), 'terminal')
        self.assertEqual(rooms.room_harness_command('freehand', {}), ('ASHA_FREEHAND_CMD', 'freehand'))

    def test_foreign_native_conversation_cannot_report_for_room(self):
        row = {'harness': 'freehand', 'generation': 1, 'native_binding': {'generation': 1, 'native_id': 'one'}}
        session_hub.same_conversation(row, '/home/example/.freehand/sessions/one')
        with self.assertRaises(StoreError):
            session_hub.same_conversation(row, '/home/example/.freehand/sessions/two')

    def test_installer_renders_native_commands_without_fake_agents(self):
        self.install('--only', 'code,session,test', '--bin', 'freehand')
        command = self.fh / 'commands/code-review.md'
        self.assertTrue(command.is_file())
        self.assertIn('no native', command.read_text())
        self.assertTrue((self.fh / 'skills/test-ping/SKILL.md').is_file())
        self.assertFalse((self.fh / 'agents').exists())
        self.assertTrue((self.home / '.local/bin/asha-freehand').is_symlink())
        self.assertTrue(os.access(self.fh / 'hooks/asha.sh', os.X_OK))
        self.install('--only', 'code,session,test', '--bin', 'freehand')
        result = self.command('bash', './uninstall.sh', '--target', 'freehand')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(command.exists())
        self.assertFalse((self.home / '.local/bin/asha-freehand').exists())

    def test_dry_run_is_non_mutating(self):
        self.install('--only', 'test', '--dry-run')
        self.assertFalse(self.fh.exists())
        self.assertFalse((self.home / '.asha').exists())

    def test_foreign_command_collision_refuses_and_modified_command_survives_uninstall(self):
        path = self.write(self.fh / 'commands/test-ping.md', 'USER COMMAND')
        result = self.command('bash', './install.sh', '--target', 'freehand', '--only', 'test')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(path.read_text(), 'USER COMMAND')
        self.install('--only', 'test', '--force')
        path.write_text('MODIFIED COMMAND')
        result = self.command('bash', './uninstall.sh', '--target', 'freehand')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_text(), 'MODIFIED COMMAND')

    def test_hook_drift_is_detected(self):
        self.install('--only', 'test')
        (self.fh / 'hooks/asha.sh').write_text('# modified')
        result = self.command('bash', '-c', 'source lib/install.sh; ONLY=test; source harnesses/freehand.sh; freehand_drift_check')
        self.assertNotEqual(result.returncode, 0)

    def test_search_mcp_round_trip_preserves_foreign_settings(self):
        binary = self.base / "bin/freehand"
        binary.parent.mkdir()
        binary.symlink_to(ROOT / "tests/fixtures/fake-freehand.py")
        env = dict(self.env, PATH=str(binary.parent) + ":" + self.env['PATH'])
        self.write(self.fh / 'config.json', '{"model":"mine","mcp_servers":{"foreign":{"command":"example"}}}')
        script = 'source lib/install.sh; asha_search_mcp "$1" freehand'
        for action in ('install', 'install', 'check', 'uninstall'):
            result = self.command('bash', '-c', script, '_', action, env=env)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(bridge.read_json(self.fh / 'config.json'),
                         {'model': 'mine', 'mcp_servers': {'foreign': {'command': 'example'}}})

    def fake_native(self):
        binary = self.base / 'bin/freehand'
        binary.parent.mkdir(exist_ok=True)
        binary.write_text("""#!/usr/bin/python3
import json, os, pathlib, subprocess, sys
if sys.argv[1:] == ['--version']:
    print('freehand 0.1.6'); sys.exit(0)
home = pathlib.Path(os.environ['HOME']) / '.freehand'
sid = 'native-test'
directory = home / 'sessions' / sid
directory.mkdir(parents=True, exist_ok=True)
prompt = directory / 'prompt.md'
if not prompt.exists(): prompt.write_text('NATIVE BASE\\n')
if os.environ.get('BAD_NATIVE_PROMPT'): prompt.write_text('bad\\n<!-- asha:freehand-context:start -->\\n')
config = json.loads((home / 'config.json').read_text()) if (home / 'config.json').exists() else {}
for spec in config.get('hooks', {}).get('on_session_start', []):
    subprocess.run(spec['command'], input=json.dumps({'event':'on_session_start', 'session':sid, 'cwd':os.getcwd()}), text=True, shell=True)
pathlib.Path(os.environ['CAPTURE']).write_text(json.dumps({'prompt':prompt.read_text(),'cwd':os.getcwd(),'args':sys.argv[1:]}))
""")
        binary.chmod(0o700)
        return binary

    def test_wrapped_chair_room_plain_and_worker_launches(self):
        self.install('--only', 'test', '--bin', 'freehand')
        binary = self.fake_native()
        capture = self.base / 'capture.json'
        env = dict(self.env, ASHA_FREEHAND_CMD=str(binary), CAPTURE=str(capture))
        result = self.command('bash', './bin/asha', 'freehand', env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(capture.read_text())
        self.assertEqual(data['cwd'], str(self.home / '.asha/chair'))
        self.assertIn('asha:freehand-context:start', data['prompt'])
        self.assertIn('Asha current activity observation', data['args'][0])
        self.assertFalse(list((self.home / '.asha/cache').glob('freehand-launch.*')))
        env['ASHA_SESSION_PROFILE'] = 'room'
        result = self.command('bash', './bin/asha', 'freehand', 'literal payload', env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(capture.read_text())
        self.assertEqual(data['cwd'], str(ROOT))
        self.assertEqual(data['args'], ['literal payload'])
        env['ASHA_SESSION_PROFILE'] = 'worker'
        result = self.command('bash', './bin/asha', 'freehand', 'worker payload', env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('asha:freehand-context:start', json.loads(capture.read_text())['prompt'])
        result = self.command(str(binary), env=dict(self.env, CAPTURE=str(capture)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('asha:freehand-context:start', json.loads(capture.read_text())['prompt'])

    def test_wrapped_startup_failure_terminates_before_native_task(self):
        self.install('--only', 'test')
        binary = self.fake_native()
        capture = self.base / 'capture.json'
        result = self.command('bash', './bin/asha', 'freehand', 'payload',
                              env=dict(self.env, ASHA_FREEHAND_CMD=str(binary), CAPTURE=str(capture), BAD_NATIVE_PROMPT='1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Freehand Asha bridge:', result.stderr)
        self.assertFalse(capture.exists())
        self.assertFalse(list((self.home / '.asha/cache').glob('freehand-launch.*')))

    def test_room_assignments_cannot_select_native_subcommands_or_slash_commands(self):
        for text in ('status', 'login', '--help', '/review', '-p wrong', '@file'):
            argv = rooms.room_launch_argv(ROOT, 'freehand', text)
            self.assertTrue(argv[-1].startswith('Asha project assignment follows;'))
            self.assertTrue(argv[-1].endswith('\n\n' + text))

    def test_nested_process_keeps_guard_but_not_room_observation(self):
        os.environ['FREEHAND_SESSION'] = '/home/example/.freehand/sessions/outer'
        with patch.object(bridge, 'run_handler', return_value=subprocess.CompletedProcess([], 2, '', 'test denial')) as handler:
            with patch.object(bridge, 'observation') as observer:
                result = bridge.hook({'event': 'pre_bash', 'session': 'inner', 'command': 'pwd'})
                self.assertEqual(result, 2)
                self.assertEqual(handler.call_args.args[0], 'policy-guard.sh')
                observer.assert_not_called()

    def test_supervisor_restores_terminal_attributes(self):
        master, slave = os.openpty()
        try:
            original = termios.tcgetattr(slave)
            launch = self.base / 'launch'
            launch.mkdir()
            result = subprocess.run(['python3', '-I', str(ROOT / 'lib/freehand_launch.py'), str(launch),
                                     'python3', '-c', 'import tty; tty.setraw(0)'],
                                    stdin=slave, capture_output=True, env=self.env, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(termios.tcgetattr(slave), original)
            self.assertFalse(launch.exists())
        finally:
            os.close(master)
            os.close(slave)

    def test_control_bridge_receives_native_event_names_not_hub_event_names(self):
        os.environ['ASHA_HUB_SESSION_ID'] = 'invented-hub-id'
        for event, native in (('session-start', 'SessionStart'), ('tool-started', 'PreToolUse'),
                              ('tool-completed', 'PostToolUse'), ('turn-stopped', 'Stop')):
            with self.subTest(event=event), patch.object(bridge, 'run_handler') as handler:
                payload = {'session_id': 'native-one', 'cwd': str(self.base)}
                bridge.observation(event, payload)
                handler.assert_called_once_with('control-event.sh', payload, args=(native,), timeout=5)

    def test_registry_native_config_is_the_config_file_not_the_home(self):
        result = self.command('bash', '-c', 'source harnesses/registry.sh; asha_harness_native_config freehand')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.fh / 'config.json'))

    def test_command_arguments_use_native_freehand_substitution(self):
        result = self.command('bash', '-c', 'source lib/install.sh; source harnesses/freehand.sh; freehand_render_command plugins/code/commands/review.md')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('$ARGUMENTS', result.stdout)
        self.assertNotIn('allowed-tools:', result.stdout)


if __name__ == '__main__':
    unittest.main()
