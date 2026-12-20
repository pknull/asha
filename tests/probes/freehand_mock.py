#!/usr/bin/env python3
"""Native Freehand 0.1.6 wire and TUI/Control smoke using a loopback mock only.

Usage: python3 tests/probes/freehand_mock.py /path/to/asha [freehand-executable]
Requires Freehand 0.1.6 and tmux. Uses a private throwaway HOME outside /tmp,
a new private tmux server, an invented API key and an in-process mock server.
No paid service, live configuration, credential store or real project is used.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, os
from pathlib import Path
import signal, subprocess, sys, tempfile, threading, shutil

root = Path(sys.argv[1]).resolve()
command = shutil.which(sys.argv[2] if len(sys.argv) > 2 else 'freehand')
if command is None:
    raise SystemExit('Install Freehand 0.1.6 first, or pass its executable as the second argument.')
command = str(Path(command).absolute())
with tempfile.TemporaryDirectory(prefix='asha-freehand-mock-', dir=Path.home()) as temp:
    base = Path(temp); home = base / 'home'; home.mkdir(mode=0o700)
    project = base / 'project'; project.mkdir()
    env = {'HOME': str(home), 'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8',
           'ASHA_FREEHAND_CMD': command, 'ASHA_SESSION_PROFILE': 'room',
           'ASHA_MOCK_API_KEY': 'invented-not-a-real-key'}
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append(request)
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            chunks = [dict(id='invented-reply', object='chat.completion.chunk', model='invented-model',
                           choices=[dict(index=0, delta=dict(role='assistant', content='Offline native smoke passed.'), finish_reason=None)]),
                      dict(id='invented-reply', object='chat.completion.chunk', model='invented-model',
                           choices=[dict(index=0, delta={}, finish_reason='stop')],
                           usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15))]
            for chunk in chunks:
                self.wfile.write(('data: ' + json.dumps(chunk) + '\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n'); self.wfile.flush()
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    def run(argv, *, cwd=root, e=env, timeout=30):
        process = subprocess.Popen(argv, cwd=cwd, env=e, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
        try:
            out, err = process.communicate(timeout=timeout)
        finally:
            try: os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError: pass
        if process.returncode:
            raise AssertionError((argv, process.returncode, out[-4000:], err[-4000:]))
        return out
    try:
        run(['bash', str(root / 'install.sh'), '--target', 'freehand', '--only', 'session'])
        (home / '.asha/soul.md').write_text('INVENTED-NATIVE-SOUL\n')
        (home / '.asha/operation.md').write_text('INVENTED-NATIVE-OPERATIONS\n')
        tools = root / 'plugins/session/tools'
        sys.path.insert(0, str(tools))
        import memory_v2
        with __import__('unittest.mock', fromlist=['patch']).patch.dict(os.environ, env, clear=True):
            memory_v2.initialize(project)
            memory_v2.publish(project,
                '# Objective\n\nINVENTED-NATIVE-MEMORY\n\n# State\n\nFixture ready.\n\n# Next\n\n- Verify.\n\n# Blockers\n\n- None.\n',
                '# Decisions\n\n- Invented fixture.\n')
        address = 'http://127.0.0.1:' + str(server.server_port) + '/v1'
        args = ['bash', str(root / 'bin/asha'), 'freehand', '--provider', 'openai-chat', '--api-base', address,
                '--api-key-env', 'ASHA_MOCK_API_KEY', '--model', 'invented-model', '-p', 'Return the fixture result', '--json']
        out = run(args, cwd=project)
        events = [json.loads(line) for line in out.splitlines()]
        result = next(item for item in reversed(events) if item.get('type') == 'result')
        assert result['summary'] == 'Offline native smoke passed.', result
        assert len(requests) == 1, len(requests)
        system = '\n'.join(str(message.get('content')) for message in requests[0]['messages'] if message['role'] == 'system')
        for marker in ('INVENTED-NATIVE-SOUL', 'INVENTED-NATIVE-OPERATIONS', 'INVENTED-NATIVE-MEMORY'):
            assert marker in system, marker
        assert system.count('<!-- asha:freehand-context:start -->') == 1
        sid = next(item['id'] for item in events if item.get('type') == 'session')
        args = ['bash', str(root / 'bin/asha'), 'freehand', '--resume', sid, '-p', 'Return a continuation', '--json']
        run(args, cwd=project)
        assert len(requests) == 2
        system = '\n'.join(str(m.get('content')) for m in requests[-1]['messages'] if m['role'] == 'system')
        assert system.count('<!-- asha:freehand-context:start -->') == 1
        # A real plain resume removes automatic system context but preserves history.
        args = [command, '--resume', sid, '-p', 'Return a plain continuation', '--json']
        plain_env = {k:v for k,v in env.items() if k not in ('ASHA_SESSION_PROFILE', 'ASHA_FREEHAND_CMD')}
        run(args, cwd=project, e=plain_env)
        system = '\n'.join(str(m.get('content')) for m in requests[-1]['messages'] if m['role'] == 'system')
        assert 'INVENTED-NATIVE-SOUL' not in system
        assert not (home / '.freehand/auth.json').exists()
        assert not list((home / '.asha/cache').glob('freehand-launch.*'))
        print('PASS: three real Freehand headless turns against a loopback mock; identity, operations and published Memory reached the wire once; resume refreshed context; plain resume removed it; no paid calls or saved credentials.')
        native_config = json.loads((home / '.freehand/config.json').read_text())
        native_config.update(provider='openai-chat', api_base=address, api_key_env='ASHA_MOCK_API_KEY',
                             model='invented-model', session_titles='off', next_question=False,
                             projects={str(project.resolve()): 'trusted'})
        (home / '.freehand/config.json').write_text(json.dumps(native_config))
        import time
        with tempfile.TemporaryDirectory(prefix='aft.', dir='/tmp') as socket_dir:
            env['TMUX_TMPDIR'] = socket_dir
            launcher = ['bash', str(root / 'bin/asha'), 'control', 'session']
            try:
                room_request_offset = len(requests)
                result = json.loads(run([*launcher, 'launch', '--project', str(project), '--harness', 'freehand',
                                         '--profile', 'room', '--prompt', 'Return the offline fixture result', '--json'], cwd=project))
                sid = result['session_id']
                deadline = time.monotonic() + 30
                observed = None
                while time.monotonic() < deadline:
                    row = json.loads(run([*launcher, 'show', sid, '--json'], cwd=project))
                    if (row.get('native_id') and row.get('activity') == 'idle'
                            and row.get('reason') == 'turn-stopped' and len(requests) > room_request_offset):
                        observed = row
                        break
                    time.sleep(0.5)
                assert observed is not None, (result, row, len(requests))
                assert observed['harness'] == 'freehand'
                system = '\n'.join(str(m.get('content')) for m in requests[room_request_offset]['messages'] if m['role'] == 'system')
                assert 'INVENTED-NATIVE-SOUL' in system and 'INVENTED-NATIVE-MEMORY' in system
                assert not (home / '.freehand/auth.json').exists()
                print('PASS: a real Freehand TUI Room in an isolated tmux server reached the loopback mock, '
                      'received identity and published Memory, and delivered native session-start and turn-stopped into Control; no paid calls.')
            finally:
                subprocess.run(['tmux', 'kill-server'], env=env, capture_output=True, timeout=5)
    finally:
        server.shutdown(); server.server_close()
