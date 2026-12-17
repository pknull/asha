"""Pi terminal contract: real argv, rendering, and native binding boundaries."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

from lib.control.harness import validate_harness
from lib.control.rooms import RoomError, room_launch_argv
from lib.control.session_harness import CAPABILITIES
from lib.control.session_hub import native_binding, same_conversation
from lib.control.session_selection import normalize
from lib.control.store import StoreError
from tests.python.test_control_session_closure import ClosureFixture

ROOT = Path(__file__).resolve().parents[2]


class PiControlTests(unittest.TestCase):
    def test_native_selection_and_resume(self):
        self.assertEqual(validate_harness('pi'), 'pi')
        selection = normalize('pi', 'terminal', 'ollama/model:12b', 'low')
        self.assertEqual(room_launch_argv(ROOT, 'pi', '-literal prompt', selection=selection, resume_id='native-id'),
                         [str(ROOT/'bin/asha'), 'pi', '--model', 'ollama/model:12b', '--thinking', 'low', '--session', 'native-id', '--', '-literal prompt'])
        # Structured Pi is opt-in over ACP (Stage 2); the default stays a terminal pane.
        self.assertEqual((CAPABILITIES['pi']['managed'], CAPABILITIES['pi']['transport']), (True, 'acp-stdio'))
        with self.assertRaises(StoreError): normalize('pi', 'terminal', effort='unknown')

    def test_unattended_worker_skips_the_project_trust_prompt(self):
        # Pi 1.7.0 asks at startup whether to trust project-local .pi files and
        # .agents/skills; an unattended worker pane would wait there unseen.
        # --no-approve skips those resources for the run (AGENTS.md and
        # CLAUDE.md still load). A Room is attended and keeps Pi's prompt.
        launcher = str(ROOT/'bin/asha')
        self.assertEqual(room_launch_argv(ROOT, 'pi', 'P', profile='worker'),
                         [launcher, 'pi', '--no-approve', '--', 'P'])
        selection = normalize('pi', 'terminal', 'ollama/model:12b', 'low')
        self.assertEqual(room_launch_argv(ROOT, 'pi', 'P', profile='worker', selection=selection, resume_id='native-id'),
                         [launcher, 'pi', '--no-approve', '--model', 'ollama/model:12b', '--thinking', 'low',
                          '--session', 'native-id', '--', 'P'])
        self.assertEqual(room_launch_argv(ROOT, 'pi', 'P'), [launcher, 'pi', '--', 'P'])
        self.assertEqual(room_launch_argv(ROOT, 'pi', 'P', profile='room'), [launcher, 'pi', '--', 'P'])
        # An unattended Copilot worker has its own prompt-mode argv (test_control_copilot_worker).
        for harness in ('claude', 'codex', 'opencode'):
            with self.subTest(harness=harness):
                self.assertEqual(room_launch_argv(ROOT, harness, 'P', profile='worker'),
                                 room_launch_argv(ROOT, harness, 'P', profile='room'))
        # A misspelt profile must not silently launch an unattended Pi attended.
        with self.assertRaises(RoomError):
            room_launch_argv(ROOT, 'pi', 'P', profile='chair')

    def test_only_native_session_switch_can_rebind(self):
        row = {'harness':'pi', 'generation':1, 'project':str(ROOT), 'native_binding':{'generation':1,'native_id':'old'}}
        with self.assertRaises(StoreError): native_binding(row, 'session-start', 'nested', str(ROOT), 'startup')
        for source in ('pinew', 'piresume', 'pifork'):
            self.assertEqual(native_binding(row, 'session-start', 'new', str(ROOT), source)['native_id'], 'new')
        row['harness'] = 'codex'
        with self.assertRaises(StoreError): native_binding(row, 'session-start', 'new', str(ROOT), 'pinew')

    def test_attachment_prefix_is_transported_as_literal_message(self):
        prompt='@README.md explain this file\nMore instructions'
        argv=room_launch_argv(ROOT,'pi',prompt)
        self.assertEqual(argv[-1],'\n'+prompt)
        self.assertFalse(argv[-1].startswith('@'))

    def test_actor_commands_reject_inherited_other_conversation(self):
        row={'harness':'pi','generation':1,'native_binding':{'generation':1,'native_id':'current'}}
        same_conversation(row,'current')
        with self.assertRaises(StoreError): same_conversation(row,'nested')


class PiWorkerLaunchTests(ClosureFixture):
    """The hub's own launch and resume reach the pane with the trust flag."""

    def setUp(self):
        super().setUp()
        self.hub.env['ASHA_PI_CMD'] = '/usr/bin/true'

    def pi_args(self):
        argv = self.tmux.respawned[-1][1]
        return argv[argv.index('pi') + 1:]

    def test_worker_launch_and_resume_pass_no_approve(self):
        row = self.launch(harness='pi')
        self.assertEqual((row['transport'], row['profile']), ('terminal', 'worker'))
        self.assertEqual(self.pi_args()[0], '--no-approve')
        self.hub.stop(row['session_id'])
        self.hub.resume(row['session_id'], prompt='Continue')
        self.assertEqual(self.pi_args()[0], '--no-approve')

    def test_room_launch_keeps_the_native_trust_prompt(self):
        self.launch(harness='pi', profile='room')
        self.assertNotIn('--no-approve', self.pi_args())


class PiInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.log = self.home/'pi-calls.jsonl'
        self.env = {'HOME':str(self.home), 'PATH':os.environ['PATH'], 'LANG':'C.UTF-8',
                    'ASHA_PI_CMD':str(ROOT/'tests/fixtures/fake-pi.py'), 'FAKE_PI_LOG':str(self.log)}
        self.pi = self.home/'.pi/agent'
        self.chair = self.home/'.asha/chair'

    def run_cli(self, *args, ok=True, env=None):
        result = subprocess.run([str(ROOT/'bin/asha'), *args], env=env or self.env, cwd=ROOT,
                                capture_output=True, text=True, timeout=90)
        if ok: self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def install(self):
        return self.run_cli('install','pi','--only','session')

    def test_install_reinstall_uninstall_preserves_user_files(self):
        self.install()
        extension = self.pi/'extensions/asha.ts'
        before = extension.read_bytes()
        self.assertIn(str(ROOT).encode(), before)
        prompt = (self.pi/'prompts/session-save.md').read_text()
        self.assertIn('When the Agent tool is available', prompt)
        self.assertNotIn('single-agent', prompt)
        self.assertNotIn('allowed-tools:', prompt)
        self.assertFalse((self.pi/'agents').exists())
        self.install()
        self.assertEqual(extension.read_bytes(), before)
        settings = self.pi/'settings.json'; settings.write_text('{"user":true}')
        session = self.pi/'sessions/keep.jsonl'; session.parent.mkdir(); session.write_text('private')
        self.run_cli('uninstall','pi')
        self.assertFalse(extension.exists())
        self.assertEqual(settings.read_text(), '{"user":true}')
        self.assertEqual(session.read_text(), 'private')

    def test_foreign_and_modified_artifacts_refuse_overwrite(self):
        target = self.pi/'extensions/asha.ts'; target.parent.mkdir(parents=True); target.write_text('foreign')
        self.assertNotEqual(self.run_cli('install','pi','--only','session',ok=False).returncode, 0)
        self.assertEqual(target.read_text(), 'foreign')
        target.unlink(); self.install(); target.write_text('modified')
        self.assertNotEqual(self.run_cli('install','pi','--only','session',ok=False).returncode, 0)
        self.assertEqual(target.read_text(), 'modified')

    def test_dry_run_and_profile_arguments(self):
        self.run_cli('install','pi','--only','session','--dry-run')
        self.assertFalse(self.pi.exists())
        self.assertFalse(self.chair.exists())
        self.install()
        identity = self.home/'.asha'
        for name in ('soul','voice','keeper','operation'):
            (identity/(name+'.md')).write_text(name.upper()+' FIXTURE\n')
        for profile in ('worker','room','chair'):
            result=self.run_cli('pi','payload with spaces',env=dict(self.env,ASHA_SESSION_PROFILE=profile))
            args=json.loads(result.stdout)
            self.assertEqual(args[-1],'payload with spaces')
            self.assertEqual('--append-system-prompt' in args,profile!='worker')

    def packages(self):
        return json.loads((self.chair/'.pi/settings.json').read_text())['packages']

    def agent(self, name):
        head, body = (self.chair/f'.pi/agents/{name}.md').read_text()[4:].split('\n---\n', 1)
        return yaml.safe_load(head), body

    def test_chair_gets_agents_hooks_packages_and_search(self):
        self.run_cli('install', 'pi')
        self.assertEqual(self.chair.stat().st_mode & 0o777, 0o700)
        self.assertEqual([p.rpartition('@')[0] for p in self.packages()],
                         ['npm:@tintinweb/pi-subagents', 'npm:@jordyvanvorselen/pi-claude-hooks'])
        # Only the chair: an unattended worker skips project resources, and
        # must not be able to start an agent on a paid model.
        self.assertFalse((self.pi/'agents').exists())
        self.assertFalse((self.pi/'settings.json').exists())
        self.assertIn('asha-search', json.loads((self.pi/'mcp.json').read_text())['mcpServers'])
        hooks = json.loads((self.chair/'.claude/pi-hooks.json').read_text())['hooks']
        self.assertEqual(set(hooks), {'SessionStart', 'UserPromptSubmit', 'PostToolUse', 'Stop', 'SessionEnd'})
        options = json.loads((self.chair/'.pi/claude-hooks.json').read_text())
        # Claude's own hooks would deliver Memory and Control events twice.
        self.assertEqual(options, {'loadUserSettings': False, 'extraFiles': ['pi-hooks.json']})
        result = self.run_cli('doctor', 'pi', ok=False)
        self.assertIn('PASS  Pi artifacts match current source', result.stdout, result.stderr)
        self.assertIn('[pi] search MCP registration matches', result.stdout)
        calls = len(self.log.read_text().splitlines())
        self.run_cli('install', 'pi')
        again = [json.loads(line)['args'] for line in self.log.read_text().splitlines()[calls:]]
        self.assertEqual([args for args in again if args != ['--version']], [])

    def test_every_agent_renders_for_pi(self):
        self.run_cli('install', 'pi')
        sources = {}
        namespaces = json.loads((ROOT/'namespaces.json').read_text())
        for source in ROOT.glob('plugins/*/agents/*.md'):
            sources[namespaces[source.parent.parent.name] + '-' + source.stem] = yaml.safe_load(
                source.read_text()[4:].split('\n---\n', 1)[0])
        rendered = {path.stem for path in (self.chair/'.pi/agents').glob('*.md')}
        self.assertTrue(rendered)
        self.assertLessEqual(rendered, set(sources))
        for name in rendered:
            with self.subTest(agent=name):
                head, _ = self.agent(name)
                tools = head['tools'] or []
                tools = [t.strip() for t in tools.split(',')] if isinstance(tools, str) else tools
                # Pi has these four and MCP tools; its search tools would leave the sandbox.
                self.assertLessEqual({t for t in tools if not t.startswith('mcp__')}, {'Read', 'Bash', 'Edit', 'Write'})
                self.assertEqual(len(tools), len(set(tools)))
                # A caller asking for an isolated agent would get bash with no sandbox and no guard.
                self.assertIs(head['isolated'], False)
                self.assertEqual(head['description'], sources[name]['description'])
                self.assertEqual('allowed_subagents' in head, 'Task' in str(sources[name]['tools']))
                if 'model' in sources[name]:
                    self.assertEqual(head['model'], f"anthropic/claude-{sources[name]['model']}-5-5")
        head, body = self.agent('rp-world-lookup')
        self.assertEqual(head['tools'], 'Read, Bash, mcp__asha_search__*')
        self.assertIn('Use bash only to read and search', body)

    def test_recovery_hook_prints_notes_and_hint(self):
        self.install()
        command = json.loads((self.chair/'.claude/pi-hooks.json').read_text())['hooks']['SessionStart'][0]['hooks'][0]['command']
        run = lambda: subprocess.run(['sh', '-c', command], env=dict(self.env, CLAUDE_PROJECT_DIR=str(self.chair)),
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        quiet = run()
        self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (0, '', ''))
        (self.chair/'.pi/chair-notes.md').write_text('Owner note\n')
        noted = run()
        self.assertEqual((noted.returncode, noted.stdout), (0, 'Owner note\n'))

    def test_chair_packages_keep_the_owners_choice(self):
        settings = self.chair/'.pi/settings.json'
        settings.parent.mkdir(parents=True)
        mine = ['npm:pi-sandbox@0.9.0', 'npm:@tintinweb/pi-subagents@0.1.0']
        settings.write_text(json.dumps({'packages': mine}))
        self.assertIn('keeping your own version of @tintinweb/pi-subagents', self.install().stderr)
        self.assertEqual(self.packages()[:2], mine)
        self.assertEqual(len(self.packages()), 3)
        self.run_cli('uninstall', 'pi')
        self.assertEqual(self.packages(), mine)

    def test_older_asha_pin_is_replaced(self):
        settings = self.chair/'.pi/settings.json'
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({'packages': ['npm:@tintinweb/pi-subagents@0.1.0']}))
        receipt = self.home/'.asha/install-manifests/pi-packages.txt'
        receipt.parent.mkdir(parents=True)
        receipt.write_text('@tintinweb/pi-subagents@0.1.0\n')
        self.install()
        self.assertNotIn('npm:@tintinweb/pi-subagents@0.1.0', self.packages())
        self.assertEqual(sorted('npm:' + pin for pin in receipt.read_text().split()), sorted(self.packages()))

    def test_failed_package_download_is_loud_and_leaves_the_rest(self):
        result = self.run_cli('install', 'pi', ok=False, env=dict(self.env, FAKE_PI_OFFLINE='1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('network unreachable', result.stderr)
        self.assertTrue((self.pi/'extensions/asha.ts').is_file())
        self.assertIn('asha-search', json.loads((self.pi/'mcp.json').read_text())['mcpServers'])
        self.assertIn('Pi chair package missing', (lambda r: r.stdout + r.stderr)(self.run_cli('doctor', 'pi', ok=False)))
        self.install()
        self.assertEqual(len(self.packages()), 2)

    def test_unreadable_chair_settings_keep_the_package_record(self):
        self.install()
        settings = self.chair/'.pi/settings.json'
        good = settings.read_text()
        settings.write_text('{ broken')
        self.assertIn('repair it and uninstall again', self.run_cli('uninstall', 'pi').stderr)
        self.assertEqual(settings.read_text(), '{ broken')
        settings.write_text(good)
        self.run_cli('uninstall', 'pi')
        self.assertEqual(self.packages(), [])

    def test_router_is_excluded_only_where_it_is_set_up(self):
        self.run_cli('install', 'pi')
        self.assertEqual(self.agent('code-reviewer')[0]['exclude_extensions'], 'pi-claude-hooks')
        (self.pi/'pi-router.json').write_text('{}')
        self.run_cli('install', 'pi')
        self.assertEqual(self.agent('code-reviewer')[0]['exclude_extensions'], 'pi-claude-hooks, pi-router')

    def test_uninstall_leaves_only_the_owners_chair_files(self):
        self.run_cli('install', 'pi')
        sandbox = self.chair/'.pi/sandbox.json'
        sandbox.write_text('{}')
        self.run_cli('uninstall', 'pi', '--dry-run')
        self.assertEqual(len(self.packages()), 2)
        self.run_cli('uninstall', 'pi')
        left = sorted(str(p.relative_to(self.chair)) for p in self.chair.rglob('*') if p.is_file())
        self.assertEqual(left, ['.pi/sandbox.json', '.pi/settings.json'])
        self.assertEqual(self.packages(), [])
        self.assertEqual(json.loads((self.pi/'mcp.json').read_text())['mcpServers'], {})

    def test_only_without_session_leaves_the_chair_settings_out(self):
        self.run_cli('install', 'pi', '--only', 'code')
        self.assertTrue((self.chair/'.pi/agents/code-reviewer.md').is_file())
        self.assertFalse((self.chair/'.claude').exists())
        self.assertFalse((self.chair/'.pi/settings.json').exists())

    def test_every_prompt_forwards_what_the_user_typed_once(self):
        # Pi fills $ARGUMENTS, $@, $N, ${N:-d} and ${@:N} in a prompt and appends
        # nothing, so each prompt is expanded here by Pi's own template code.
        pi = shutil.which('pi', path=os.environ['PATH'])
        package = Path(os.path.realpath(pi)).parents[2] if pi else None
        loader = package/'dist/core/prompt-templates.js' if package else None
        if not loader or not loader.is_file(): self.skipTest('the Pi package is not installed')
        plugins = ['code', 'panel', 'rp', 'session', 'test', 'write']
        self.run_cli('install', 'pi', '--only', ','.join(plugins))
        spaces = json.loads((ROOT/'namespaces.json').read_text())
        sources = {}
        for plugin in plugins:
            for path in sorted((ROOT/'plugins'/plugin/'commands').glob('*.md')):
                text = path.read_text()
                body = text.split('\n---\n', 1)[1] if text.startswith('---\n') else text
                sources[f'{spaces[plugin]}-{path.stem}'] = body.lstrip()
        script = (
            "import fs from 'node:fs';\n"
            "const pi = await import(process.argv[1]);\n"
            "const [, , agentDir, typed] = process.argv;\n"
            "const bodies = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            "const {templates} = pi.loadPromptTemplates({cwd: agentDir, agentDir, promptPaths: [], includeDefaults: true});\n"
            "const out = {};\n"
            "for (const t of templates) out[t.name] = {\n"
            "  typed: pi.expandPromptTemplate('/' + t.name + ' ' + typed, templates),\n"
            "  bare: pi.expandPromptTemplate('/' + t.name, templates),\n"
            "  hasPlaceholder: pi.substituteArgs(bodies[t.name], ['X']) !== bodies[t.name]};\n"
            "console.log(JSON.stringify(out));\n")
        typed = 'SENTINEL-first "two words" $1'
        result = subprocess.run([shutil.which('node'), '--input-type=module', '-e', script, str(loader), str(self.pi), typed], input=json.dumps(sources),
                                env={**self.env, **{k: v for k, v in os.environ.items() if k.startswith('ASDF_')}},
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        expanded = json.loads(result.stdout)
        self.assertEqual(sorted(expanded), sorted(sources))
        for name, body in sources.items():
            with self.subTest(prompt=name):
                rendered = (self.pi/f'prompts/{name}.md').read_text()
                if expanded[name]['hasPlaceholder']:
                    # A prompt that already takes its arguments is left as it was.
                    self.assertNotIn('## Command arguments', rendered)
                    self.assertTrue(rendered.endswith(body))
                else:
                    self.assertEqual(expanded[name]['typed'].count('SENTINEL-first two words $1'), 1)
                    self.assertIn('No arguments typed.', expanded[name]['bare'])
                    self.assertNotIn('SENTINEL', expanded[name]['bare'])
                    self.assertNotIn('ARGUMENTS}', expanded[name]['bare'])
        self.assertFalse(expanded['code-orchestrate']['hasPlaceholder'])
        self.assertTrue(expanded['code-review']['hasPlaceholder'])

    def test_native_directory_override(self):
        other=self.home/'alternate'
        self.run_cli('install','pi','--only','session',env=dict(self.env,PI_CODING_AGENT_DIR=str(other)))
        self.assertTrue((other/'extensions/asha.ts').is_file())
        self.assertFalse(self.pi.exists())

    def test_real_policy_adapter_blocks_secret_path(self):
        result=subprocess.run([str(ROOT/'plugins/session/hooks/handlers/pi-policy-adapter.sh')],env=self.env,
            input=json.dumps({'tool_name':'read','tool_input':{'path':str(self.home/'.env')},'cwd':str(self.home),'session_id':'fixture'}),
            text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn('Secrets file access denied',result.stderr)

    def test_doctor_distinguishes_native_only_and_lost_manifest(self):
        native_skill=self.pi/'skills/user/SKILL.md'
        native_skill.parent.mkdir(parents=True)
        native_skill.write_text('---\nname: user\ndescription: User fixture\n---\nUser fixture\n')
        result=self.run_cli('doctor','pi',ok=False)
        self.assertIn('pi not configured by Asha',result.stdout)
        self.run_cli('install','pi')
        (self.home/'.asha/install-manifests/pi.json').unlink()
        result=self.run_cli('doctor','pi',ok=False)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Pi artifact drift',result.stdout)
        self.assertNotIn('pi not configured by Asha',result.stdout)


if __name__ == '__main__': unittest.main()
