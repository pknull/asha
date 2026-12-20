#!/usr/bin/env python3
"""Offline lifecycle proof, run with the Freehand 0.1.6 installation's Python.

Usage: /path/to/freehand/python -I tests/probes/freehand_lifecycle.py /path/to/asha
Uses a fresh HOME and FREEHAND_HOME; denies network connections in the probe
process. Creates and opens native Controllers, but never submits a model turn.
A subprocess verifies startup error termination before a resumed turn could run.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch


def main():
    root = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(root))
    from freehand import __version__, control, session, usercommands
    from lib import freehand_bridge as bridge
    assert __version__ == '0.1.6', 'requalify a new native release first'
    with tempfile.TemporaryDirectory(prefix='asha-freehand-native-') as temporary:
        home = Path(temporary)
        fh, launch, project = home / '.freehand', home / 'launch', home / 'project'
        launch.mkdir()
        project.mkdir()
        (launch / 'context.md').write_text('INVENTED ASHA IDENTITY ONE')
        env = {'HOME': str(home), 'FREEHAND_HOME': str(fh), 'PATH': os.environ.get('PATH', os.defpath),
               'LANG': 'C.UTF-8', 'ASHA_HARNESS': 'freehand', 'ASHA_SESSION_PROFILE': 'room',
               'ASHA_FREEHAND_LAUNCH_DIR': str(launch)}
        with patch.dict(os.environ, env, clear=True), patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            shim = fh / 'hooks/asha.sh'
            shim.parent.mkdir(parents=True)
            import shlex
            shim.write_text('#!/bin/sh\nexec python3 -I ' + shlex.quote(str(root / 'lib/freehand_bridge.py')) + ' hook\n')
            shim.chmod(0o700)
            bridge.settings('install', fh, home / '.asha/install-manifests/freehand-hooks.json')
            # Prevent any optional suggestion/title work; no turn is submitted.
            config = bridge.read_json(fh / 'config.json')
            config.update(session_titles='off', next_question=False)
            (fh / 'config.json').write_text(json.dumps(config))
            def opened(directory):
                ctl = control.Controller(directory, project)
                assert ctl.agent.meta.get('model_calls', 0) == 0
                prompt = ctl.agent.prompt
                ctl.closed = True
                ctl.suggestions.cancel()
                if hasattr(ctl.agent.provider, 'close'):
                    ctl.agent.provider.close()
                return prompt
            directory = session.create(project, interactive=True)
            native_prompt = (directory / 'prompt.md').read_text()
            assert 'INVENTED ASHA IDENTITY ONE' in opened(directory)
            assert bridge.stripped((directory / 'prompt.md').read_text()) == native_prompt
            (launch / 'context.md').write_text('INVENTED ASHA IDENTITY TWO')
            resumed = opened(directory)
            assert 'IDENTITY TWO' in resumed and 'IDENTITY ONE' not in resumed
            fork = session.fork(directory)
            assert 'IDENTITY TWO' in opened(fork)
            assert (fork / 'prompt.md').read_text().count(bridge.BEGIN) == 1
            os.environ.pop('ASHA_FREEHAND_LAUNCH_DIR')
            assert 'INVENTED ASHA' not in opened(fork)
            assert (fork / 'prompt.md').read_text() == native_prompt
            os.environ.update(ASHA_FREEHAND_LAUNCH_DIR=str(launch), ASHA_SESSION_PROFILE='worker')
            assert 'INVENTED ASHA' not in opened(directory)
            # Native slash expansion preserves argument data and source body.
            commands = fh / 'commands'
            commands.mkdir()
            (commands / 'sample-task.md').write_text('---\ndescription: invented\n---\nTASK $ARGUMENTS')
            assert usercommands.expand(project, '/sample-task alpha beta') == 'TASK alpha beta'
            os.environ['ASHA_SESSION_PROFILE'] = 'room'
            (launch / 'context.md').unlink()
            traces_before = {p.relative_to(fh): p.read_bytes() for p in (fh / 'trace').rglob('*') if p.is_file()}
            result = subprocess.run([sys.executable, '-I', str(root / 'lib/freehand_launch.py'), str(launch),
                                     sys.executable, '-m', 'freehand', '--resume', directory.name, '-p', 'never submit'],
                                    cwd=project, env=dict(os.environ), capture_output=True, text=True, timeout=15)
            assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
            assert 'Freehand Asha bridge:' in result.stderr, result.stderr
            traces_after = {p.relative_to(fh): p.read_bytes() for p in (fh / 'trace').rglob('*') if p.is_file()}
            assert traces_before == traces_after, 'startup failure must not add a provider trace'
            assert not (fh / 'auth.json').exists()
    print('Freehand 0.1.6 offline native lifecycle: new, resume, fork, plain, worker, arguments and startup failure PASS')


if __name__ == '__main__':
    main()
