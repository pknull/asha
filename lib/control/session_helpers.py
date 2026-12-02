"""What a session starts (#3): its harness's own subagents and direct harness runs.

Observation only. Nothing here refuses, delays or changes what a session does;
it reads hook evidence the bridge forwards and the process table, and keeps a
small bounded record on the hub row (``helper_log``).

Two kinds of helper:

* A subagent is a helper the harness starts inside its own process (Claude
  Code's Agent tool). SubagentStart and SubagentStop hooks name it by
  ``agent_id`` and ``agent_type``; a Stop that lists no background work proves
  none is still running.
* A direct run is another harness run as a shell command (``codex exec``,
  ``claude -p``, ``copilot -p``, ``opencode run``, ``pi -p``). Its start is read
  from the shell-command hook by parsing the command: only a harness at a
  command position counts, so a grep, a help or version call, or a brief
  written to a file never does. Whether it is running is read from the process
  table, which also finds a run a script started.
"""
from __future__ import annotations

import os
import re
import shlex
import time

HARNESSES = ('claude', 'codex', 'copilot', 'opencode', 'pi')
# npm package names a runner (npx, bunx) may start a harness by.
PACKAGES = {'@openai/codex': 'codex', '@anthropic-ai/claude-code': 'claude', '@github/copilot': 'copilot',
            'opencode-ai': 'opencode', 'opencode': 'opencode', '@earendil-works/pi-coding-agent': 'pi',
            '@mariozechner/pi-coding-agent': 'pi'}
# A help or version request is never a run, whatever else the command says.
HELP = frozenset({'-h', '--help', '--version', '-V', '-v', 'help'})
# Options that take a value before the subcommand, so the value is not read as one.
_VALUE_OPTIONS = {
    'codex': {'-c', '--config', '-m', '--model', '-p', '--profile', '-s', '--sandbox', '-a',
              '--ask-for-approval', '-C', '--cd', '-i', '--image', '--add-dir', '--enable', '--disable',
              '--local-provider', '--remote', '--remote-auth-token-env'},
    'opencode': {'--log-level', '-m', '--model', '--port', '--hostname'},
}
_MODEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,79}')
# One command contributes at most this many runs; a generated script cannot flood a row.
RUNS_PER_COMMAND = 8
# The hook forwards at most this much of a command; a longer one is parsed in that prefix.
COMMAND_LIMIT = 64 * 1024
_SEPARATOR_CHARS = frozenset(';&|()\n')
_ASSIGNMENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*=')
_HEREDOC = re.compile(r'(?<!<)<<(-?)[ \t]*([\'"]?)([A-Za-z_][A-Za-z0-9_.-]*)\2')
# Words that may stand before a command without being its program.
_KEYWORDS = frozenset({'!', '{', '}', 'if', 'then', 'else', 'elif', 'do', 'while', 'until', 'time', 'coproc',
                       'exec', 'builtin', 'nohup', 'unbuffer'})
# Prefix programs that run the command after their own options (option -> takes a value).
_WRAPPERS = {
    'env': {'-u', '--unset', '-C', '--chdir', '-S', '--split-string'},
    'setsid': set(),
    'nice': {'-n', '--adjustment'},
    'ionice': {'-c', '-n', '-p', '-P', '-u', '--class', '--classdata'},
    'stdbuf': {'-i', '-o', '-e'},
    'sudo': {'-u', '-g', '-C', '-D', '-h', '-p', '-r', '-t', '-U', '-R'},
    'xargs': {'-a', '-d', '-E', '-e', '-I', '-i', '-L', '-l', '-n', '-P', '-s', '--arg-file', '--delimiter',
              '--max-args', '--max-procs', '--replace'},
    'systemd-run': {'-p', '--property', '-u', '--unit', '-E', '--setenv', '--slice', '-M', '--machine',
                    '--working-directory', '--uid', '--gid', '--nice', '--description'},
    'timeout': {'-s', '--signal', '-k', '--kill-after'},
}
_SHELLS = frozenset({'bash', 'sh', 'zsh', 'dash', 'ksh'})
_INTERPRETERS = frozenset({'node', 'nodejs', 'bun', 'deno'})
_RUNNERS = frozenset({'npx', 'bunx', 'pnpx'})


def _name(token):
    """The harness a program token names, or None: a path's last part, without a script suffix."""
    if not isinstance(token, str) or not token:
        return None
    if token in PACKAGES:
        return PACKAGES[token]
    name = token.rsplit('/', 1)[-1]
    for suffix in ('.js', '.mjs', '.cjs', '.exe'):
        if name.endswith(suffix):
            name = name[:-len(suffix)]
    if name in HARNESSES:
        return name
    # The native Claude Code binary lives at .../claude/versions/X.Y.Z.
    if re.fullmatch(r'\d+\.\d+\.\d+', name) and token.endswith('/claude/versions/' + name):
        return 'claude'
    return None


def _model(value):
    value = value.strip('\'"') if isinstance(value, str) else ''
    return value if _MODEL.fullmatch(value) else None


def _option(args, names):
    """The value of the first of ``names`` (``--x V``, ``--x=V`` or ``-xV`` for one-letter forms)."""
    for i, arg in enumerate(args):
        for name in names:
            if arg == name and i + 1 < len(args):
                return args[i + 1]
            if name.startswith('--') and arg.startswith(name + '='):
                return arg[len(name) + 1:]
            if len(name) == 2 and arg.startswith(name) and len(arg) > 2 and not arg.startswith('--'):
                return arg[2:]
    return None


def _subcommand(harness, args):
    """The first positional word, skipping options and the values they take."""
    takes = _VALUE_OPTIONS.get(harness, set())
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg == '--':
            return None
        if arg.startswith('-'):
            skip = arg in takes
            continue
        return arg
    return None


def classify(harness, args):
    """``{'harness', 'model'}`` when ``harness args`` is a direct run, else None."""
    if harness not in HARNESSES or any(arg in HELP for arg in args):
        return None
    if harness == 'codex':
        if _subcommand('codex', args) not in {'exec', 'e'}:
            return None
        model = _option(args, ('-m', '--model'))
        if model is None:
            for i, arg in enumerate(args):
                config = args[i + 1] if arg in {'-c', '--config'} and i + 1 < len(args) else (
                    arg[len('--config='):] if arg.startswith('--config=') else None)
                if config and config.replace(' ', '').startswith('model='):
                    model = config.split('=', 1)[1]
                    break
    elif harness == 'opencode':
        if _subcommand('opencode', args) != 'run':
            return None
        model = _option(args, ('-m', '--model'))
    elif harness in {'claude', 'pi'}:
        if not any(arg in {'-p', '--print'} for arg in args):
            return None
        model = _option(args, ('--model',))
    else:  # copilot
        if not any(arg in {'-p', '--prompt'} or arg.startswith('--prompt=') for arg in args):
            return None
        model = _option(args, ('--model',))
    return {'harness': harness, 'model': _model(model)}


def harness_program(argv):
    """The harness an executed argv runs (``node /x/bin/codex`` included), whatever its arguments."""
    return _program(argv)[0]


def _program(argv):
    """(harness, args) for an argv as the kernel executed it; never parses a shell string."""
    if not argv or not isinstance(argv[0], str):
        return None, []
    head = argv[0].rsplit('/', 1)[-1]
    if head in _INTERPRETERS or head in _SHELLS:
        # A script run by its interpreter: node /x/bin/codex, or an asdf shim run by bash.
        for i, arg in enumerate(argv[1:], start=1):
            if arg.startswith('-'):
                if head in _SHELLS and 'c' in arg.lstrip('-') and not arg.startswith('--'):
                    return None, []   # a -c string is shell syntax, not a program
                continue
            return _name(arg), argv[i + 1:]
        return None, []
    return _name(argv[0]), argv[1:]


def classify_argv(argv):
    """A direct run from a process's argv, or None. The session's own interactive harness is not one."""
    harness, args = _program(list(argv))
    return classify(harness, args) if harness else None


def _strip_heredocs(command):
    """Remove here-document bodies: what a brief file says is never a command."""
    lines, out, pending = command.split('\n'), [], []
    for line in lines:
        if pending:
            strip, word = pending[0]
            if (line.lstrip('\t') if strip else line) == word:
                pending.pop(0)
            continue
        out.append(line)
        pending.extend((bool(m.group(1)), m.group(3)) for m in _HEREDOC.finditer(line))
    return '\n'.join(out)


def _tokens(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars='();<>|&\n')
    lexer.commenters = ''
    lexer.whitespace = ' \t\r'
    lexer.whitespace_split = True
    return list(lexer)


def _separator(token):
    return bool(token) and all(ch in _SEPARATOR_CHARS for ch in token)


def _redirect(token):
    return bool(token) and ('<' in token or '>' in token) and all(ch in '<>&|-' for ch in token)


def _substitutions(token):
    """Command substitutions inside one word: ``$(...)`` and backquotes, as their inner text."""
    found, i = [], 0
    while i < len(token):
        if token.startswith('$(', i) and not token.startswith('$((', i):
            depth, j = 1, i + 2
            while j < len(token) and depth:
                depth += {'(': 1, ')': -1}.get(token[j], 0)
                j += 1
            found.append(token[i + 2:j - 1 if not depth else j])
            i = j
        elif token[i] == '`':
            end = token.find('`', i + 1)
            found.append(token[i + 1:] if end < 0 else token[i + 1:end])
            i = len(token) if end < 0 else end + 1
        else:
            i += 1
    return found


def _skip_options(words, i, takes, *, positional=0):
    """Index past a wrapper's options (and ``positional`` leading arguments such as timeout's duration)."""
    while i < len(words):
        word = words[i]
        if word == '--':
            return i + 1
        if word.startswith('-') and len(word) > 1:
            i += 2 if word in takes else 1
            continue
        if _ASSIGNMENT.match(word):
            i += 1
            continue
        if positional:
            positional -= 1
            i += 1
            continue
        return i
    return i


def _command(words, depth):
    """The runs one simple command (its words, redirections already removed) starts."""
    i = 0
    while i < len(words):
        word = words[i]
        if _ASSIGNMENT.match(word) or word in _KEYWORDS:
            i += 1
            continue
        if word == 'command':
            if i + 1 < len(words) and words[i + 1] in {'-v', '-V'}:
                return []
            i += 1
            continue
        if word in _WRAPPERS:
            i = _skip_options(words, i + 1, _WRAPPERS[word], positional=1 if word == 'timeout' else 0)
            continue
        base = word.rsplit('/', 1)[-1]
        if base in _SHELLS:
            j, script = i + 1, False
            while j < len(words) and words[j].startswith('-'):
                script = script or ('c' in words[j].lstrip('-') and not words[j].startswith('--'))
                j += 1
            if script:
                return direct_runs(words[j], _depth=depth + 1) if j < len(words) else []
            i = j   # a script file run by its shell: classify the file
            continue
        if base in _INTERPRETERS:
            i = _skip_options(words, i + 1, {'-r', '--require', '--import', '--loader'})
            continue
        if base in _RUNNERS:
            i = _skip_options(words, i + 1, {'-p', '--package'})
            if i < len(words):
                package = re.sub(r'(?<=.)@[^/@]*$', '', words[i])
                harness = PACKAGES.get(package) or _name(package)
                run = classify(harness, words[i + 1:]) if harness else None
                return [run] if run else []
            return []
        if base == 'asha' and i + 1 < len(words) and words[i + 1] in HARNESSES:
            i += 1
            continue
        harness = _name(word)
        run = classify(harness, words[i + 1:]) if harness else None
        return [run] if run else []
    return []


def direct_runs(command, *, _depth=0):
    """The direct harness runs a shell command starts, in order, at most RUNS_PER_COMMAND.

    Unparseable text counts nothing: an undercount, never a mention counted.
    """
    if not isinstance(command, str) or not command.strip() or _depth > 3:
        return []
    try:
        tokens = _tokens(_strip_heredocs(command[:COMMAND_LIMIT]))
    except ValueError:
        return []
    found, words, skip = [], [], False

    def flush():
        if words:
            found.extend(_command(words, _depth))
            words.clear()

    for token in tokens:
        if skip:
            skip = False
            continue
        if _separator(token):
            flush()
            continue
        if _redirect(token):
            skip = True   # the redirection's target is not an argument
            continue
        for inner in _substitutions(token):
            found.extend(direct_runs(inner, _depth=_depth + 1))
        words.append(token)
    flush()
    return found[:RUNS_PER_COMMAND]


# --- The bounded record kept on the hub row (``helper_log``) -----------------

SUBAGENT_CAP = 32        # running subagents kept by id; more are counted, not kept
KIND_CAP = 16            # kinds kept per family; more are counted under '<family>:other'
RUN_RECORD_CAP = 32      # newest direct-run records kept, to match processes to hook starts
SEEN_CAP = 128           # newest subagent ids remembered, so a resumed one is not counted twice
COUNT_CAP = 10 ** 9
# A process may start a little before the hook that reports its command is
# stamped (clock skew), or well after it (a command that waits first).
BIND_BEFORE_SECONDS = 5.0
BIND_AFTER_SECONDS = 300.0
_ID = re.compile(r'[A-Za-z0-9_.-]{1,64}')
_TYPE = re.compile(r'[A-Za-z0-9_.:@/+-]{1,64}')


def _count(value):
    return value if type(value) is int and 0 <= value <= COUNT_CAP else 0


def _stamp(value):
    return float(value) if type(value) in {int, float} and 0 < value < 1e12 else None


def helper_id(value):
    """A subagent id as a hook names it, or None."""
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def helper_type(value):
    """A subagent type as a hook names it; anything unusable reads 'unknown'."""
    return value if isinstance(value, str) and _TYPE.fullmatch(value) else 'unknown'


def _log(stored):
    """A clean copy of a stored record; anything malformed reads as empty."""
    stored = stored if isinstance(stored, dict) else {}
    kinds = stored.get('kinds') if isinstance(stored.get('kinds'), dict) else {}
    subagents = stored.get('subagents') if isinstance(stored.get('subagents'), dict) else {}
    runs = stored.get('runs') if isinstance(stored.get('runs'), list) else []
    clean_runs = []
    for run in runs[-RUN_RECORD_CAP:]:
        if not isinstance(run, dict) or run.get('harness') not in HARNESSES:
            continue
        proc = run.get('proc')
        proc = list(proc) if (isinstance(proc, list) and len(proc) == 2
                              and all(type(v) is int and v >= 0 for v in proc)) else None
        clean_runs.append(dict(tool=run.get('tool') if isinstance(run.get('tool'), str) else None,
                               harness=run['harness'], model=_model(run.get('model')),
                               at=_stamp(run.get('at')), proc=proc))
    return dict(
        started=_count(stored.get('started')),
        kinds={k: _count(v) for k, v in list(kinds.items())[:2 * KIND_CAP + 2] if isinstance(k, str) and len(k) <= 160},
        subagents={k: dict(type=helper_type(v.get('type')), started_at=_stamp(v.get('started_at')))
                   for k, v in list(subagents.items())[:SUBAGENT_CAP] if helper_id(k) and isinstance(v, dict)},
        untracked=_count(stored.get('untracked')),
        seen=[k for k in (stored.get('seen') if isinstance(stored.get('seen'), list) else [])[-SEEN_CAP:] if helper_id(k)],
        runs=clean_runs,
    )


def _counted(log, kind):
    """Count one start of ``kind`` ('subagent:TYPE', 'run:HARNESS' or 'run:HARNESS:MODEL')."""
    log['started'] = min(log['started'] + 1, COUNT_CAP)
    family = kind.split(':', 1)[0]
    kinds = log['kinds']
    if kind not in kinds and sum(1 for k in kinds if k.split(':', 1)[0] == family and k != family + ':other') >= KIND_CAP:
        kind = family + ':other'
    kinds[kind] = min(kinds.get(kind, 0) + 1, COUNT_CAP)


def _run_kind(harness, model):
    return f'run:{harness}:{model}' if model else f'run:{harness}'


def _seen(log, agent_id):
    """Count a subagent id's first start only; remembers the newest SEEN_CAP ids."""
    first = agent_id not in log['seen']
    log['seen'] = ([k for k in log['seen'] if k != agent_id] + [agent_id])[-SEEN_CAP:]
    return first


def subagent_started(stored, agent_id, agent_type, *, at):
    """A SubagentStart: counted once per id; kept as running up to SUBAGENT_CAP.

    Claude also fires it when a subagent is resumed and each time a teammate
    takes a message, so an id seen before runs again without a second count.
    """
    log = _log(stored)
    agent_id = helper_id(agent_id)
    if agent_id is None or agent_id in log['subagents']:
        return log
    agent_type = helper_type(agent_type)
    if _seen(log, agent_id):
        _counted(log, f'subagent:{agent_type}')
    if len(log['subagents']) < SUBAGENT_CAP:
        log['subagents'][agent_id] = dict(type=agent_type, started_at=_stamp(at))
    else:
        log['untracked'] = min(log['untracked'] + 1, COUNT_CAP)
    return log


def subagent_stopped(stored, agent_id):
    """A SubagentStop: a kept id ends.

    An unknown id is taken as one past the cap only while some are untracked;
    Claude also stops internal agents it never started, which are ignored.
    """
    log = _log(stored)
    agent_id = helper_id(agent_id)
    if agent_id in log['subagents']:
        del log['subagents'][agent_id]
    elif log['untracked'] and agent_id in log['seen']:
        log['untracked'] -= 1
    return log


def turn_ended(stored, running, *, at=None):
    """A Stop: ``running`` is the subagents its payload lists as still running.

    A list replaces the running set (an id the record missed is added and
    counted); None means the payload did not say, and nothing changes.
    """
    log = _log(stored)
    if running is None:
        return log
    listed = {}
    for agent_id, agent_type in running:
        agent_id = helper_id(agent_id)
        if agent_id is not None:
            listed.setdefault(agent_id, helper_type(agent_type))
    kept = {k: v for k, v in log['subagents'].items() if k in listed}
    for agent_id, agent_type in listed.items():
        if agent_id not in kept:
            if _seen(log, agent_id):
                _counted(log, f'subagent:{agent_type}')
            if len(kept) < SUBAGENT_CAP:
                kept[agent_id] = dict(type=agent_type, started_at=_stamp(at))
    log['subagents'] = kept
    log['untracked'] = max(0, min(len(listed), COUNT_CAP) - len(kept))
    return log


def process_restarted(stored):
    """The harness process started afresh or ended: no subagent of the old one runs."""
    log = _log(stored)
    log['subagents'], log['untracked'] = {}, 0
    return log


def run_started(stored, run, *, at, tool_id=None):
    """One direct run read from a shell-command hook: counted now, kept to match its process."""
    log = _log(stored)
    harness, model = run.get('harness'), _model(run.get('model'))
    if harness not in HARNESSES:
        return log
    _counted(log, _run_kind(harness, model))
    tool_id = tool_id if isinstance(tool_id, str) and tool_id.isprintable() and len(tool_id) <= 128 else None
    log['runs'] = (log['runs'] + [dict(tool=tool_id, harness=harness, model=model, at=_stamp(at), proc=None)])[-RUN_RECORD_CAP:]
    return log


def bind(stored, processes):
    """Match live run processes to hook-started records; count a process no hook reported, once.

    Returns ``(log, changed)``. A process is matched to the oldest open record
    of the same harness (and model, where both name one) stamped from
    BIND_BEFORE_SECONDS after to BIND_AFTER_SECONDS before it started.
    """
    log = _log(stored)
    changed = False
    for proc in processes or ():
        key = [proc['pid'], proc['start']]
        if any(r['proc'] == key for r in log['runs']):
            continue
        changed = True
        started = proc.get('started_at')
        for record in log['runs']:
            if (record['proc'] is None and record['harness'] == proc['harness']
                    and (not record['model'] or not proc.get('model') or record['model'] == proc.get('model'))
                    and record['at'] is not None and started is not None
                    and record['at'] - BIND_BEFORE_SECONDS <= started <= record['at'] + BIND_AFTER_SECONDS):
                record['proc'] = key
                break
        else:
            _counted(log, _run_kind(proc['harness'], _model(proc.get('model'))))
            log['runs'] = (log['runs'] + [dict(tool=None, harness=proc['harness'], model=_model(proc.get('model')),
                                               at=started, proc=key)])[-RUN_RECORD_CAP:]
    return (log if changed else _log(stored) if stored is not None else log), changed


# --- The process table --------------------------------------------------------

PROCESS_LIMIT = 65536    # processes read per scan; a larger table is read in part
ANCESTRY_LIMIT = 64
SCAN_SECONDS = 1.0
_MARKERS = (b'ASHA_HUB_SESSION_ID=', b'ASHA_MANAGED_SESSION_ID=')
_CACHE = {}


def clear_scan_cache():
    _CACHE.clear()


def _read(path, limit=65536):
    try:
        with open(path, 'rb') as handle:
            return handle.read(limit)
    except OSError:
        return None


def _boot_time(root):
    data = _read(os.path.join(root, 'stat'), 1 << 20)
    for line in (data or b'').splitlines():
        if line.startswith(b'btime '):
            try:
                return float(line.split()[1])
            except (IndexError, ValueError):
                return None
    return None


def _is_guardian(argv):
    return any(a.endswith('session_child.py') for a in argv[:3])


def scan(root='/proc'):
    """One look at the process table: harness processes and the tree above them.

    Returns None when the table cannot be read, so running runs read unknown,
    never zero. Cached for SCAN_SECONDS per root.
    """
    cached = _CACHE.get(root)
    if cached and time.monotonic() - cached[0] < SCAN_SECONDS:
        return cached[1]
    boot = _boot_time(root)
    try:
        names = os.listdir(root)
    except OSError:
        names = None
    if boot is None or names is None:
        _CACHE[root] = (time.monotonic(), None)
        return None
    tick = os.sysconf('SC_CLK_TCK') or 100
    table = {}
    for name in names:
        if not name.isdigit():
            continue
        if len(table) >= PROCESS_LIMIT:
            break
        stat = _read(os.path.join(root, name, 'stat'), 4096)
        argv = _read(os.path.join(root, name, 'cmdline'))
        if not stat or argv is None:
            continue
        try:
            fields = stat[stat.rindex(b')') + 2:].split()
            ppid, start = int(fields[1]), int(fields[19])
        except (ValueError, IndexError):
            continue
        argv = [a.decode('utf-8', 'replace') for a in argv.split(b'\0')[:-1]][:256]
        table[int(name)] = dict(pid=int(name), ppid=ppid, start=start, started_at=boot + start / tick, argv=argv)
    result = dict(root=root, processes=table)
    _CACHE[root] = (time.monotonic(), result)
    return result


def _marker(root, pid):
    environ = _read(os.path.join(root, str(pid), 'environ'), 1 << 20) or b''
    found = {}
    for entry in environ.split(b'\0'):
        for prefix in _MARKERS:
            if entry.startswith(prefix):
                found[prefix] = entry[len(prefix):].decode('utf-8', 'replace')
    return found.get(_MARKERS[0]) or found.get(_MARKERS[1])


def session_runs(table, sid, root_pid=None):
    """The direct runs this session has running now, or None when the table is unreadable.

    A run is the session's when its environment carries the session's marker,
    or, with no marker of another session, it runs under ``root_pid`` (a Room's
    pane). Only the topmost run in a chain counts. A session's own harness is
    never one of its runs, though a prompt-mode one looks like a run: a
    structured worker's provider (the guardian's child) and a pane's harness
    (under ``root_pid`` with no harness between).
    """
    if table is None:
        return None
    procs = table['processes']
    runs = {pid: classify_argv(p['argv']) for pid, p in procs.items()}
    runs = {pid: run for pid, run in runs.items() if run}

    def provider(pid):
        # Walk up from a run: a guardian before any harness process makes it a provider.
        current = procs[pid]['ppid']
        for _ in range(ANCESTRY_LIMIT):
            parent = procs.get(current)
            if parent is None:
                return False
            if _is_guardian(parent['argv']):
                return True
            if harness_program(parent['argv']):
                return False
            current = parent['ppid']
        return False

    def pane_harness(pid):
        # The pane's own harness: the pane itself, or under it with no harness between.
        if root_pid is None or pid == root_pid:
            return pid == root_pid
        current = procs[pid]['ppid']
        for _ in range(ANCESTRY_LIMIT):
            parent = procs.get(current)
            if parent is None or harness_program(parent['argv']):
                return False
            if current == root_pid:
                return True
            current = parent['ppid']
        return False

    providers = {pid for pid in runs if provider(pid) or pane_harness(pid)}
    found = []
    for pid, run in runs.items():
        if pid in providers:
            continue
        ancestors, current, nested = [], procs[pid]['ppid'], False
        for _ in range(ANCESTRY_LIMIT):
            if current in runs and current not in providers:
                nested = True
                break
            if current not in procs:
                break
            ancestors.append(current)
            current = procs[current]['ppid']
        if nested:
            continue
        marker = _marker(table['root'], pid)
        if marker != sid and (marker is not None or root_pid is None or root_pid not in ancestors):
            continue
        proc = procs[pid]
        found.append(dict(pid=pid, start=proc['start'], started_at=round(proc['started_at'], 3),
                          harness=run['harness'], model=run['model']))
    return sorted(found, key=lambda r: (r['started_at'], r['pid']))


# --- Presentation ---------------------------------------------------------------

# Where each harness's own subagents can be seen; a harness without a seam
# reports unknown, never zero.
SUBAGENT_SEAMS = {
    'claude': 'SubagentStart and SubagentStop hooks; Stop lists the ones still running',
}
SUBAGENT_UNKNOWN = {
    'codex': 'Codex reports no subagent start or end to Asha',
    'copilot': 'Copilot CLI reports no subagent start or end to Asha',
    'opencode': 'OpenCode reports no subagent start or end to Asha',
    'pi': 'Pi has no subagents of its own',
}
# Harnesses whose shell-command hook Asha reads for direct-run starts.
RUN_START_SEAMS = frozenset({'claude'})


def _plural(n, word):
    return f'{n} {word}' if n == 1 else f'{n} {word}s'


def present(stored, *, harness, runs, subagents_live):
    """The row's helper view: what runs now, what has started, and what cannot be known."""
    log = _log(stored)
    reported = harness in SUBAGENT_SEAMS
    subagents = log['subagents'] if (reported and subagents_live) else {}
    untracked = log['untracked'] if (reported and subagents_live) else 0
    running = [dict(kind='subagent', id=k, type=v['type'], started_at=v['started_at']) for k, v in subagents.items()]
    running += [dict(kind='run', harness=r['harness'], model=r['model'], pid=r['pid'], started_at=r['started_at'])
                for r in (runs or [])]
    running.sort(key=lambda e: (e['started_at'] is None, e['started_at'] or 0))
    by_kind = []
    for family in ('subagent', 'run'):
        for kind, count in log['kinds'].items():
            parts = kind.split(':', 2)
            if parts[0] != family or not count:
                continue
            if family == 'subagent':
                by_kind.append(dict(kind='subagent', type=kind.split(':', 1)[1], count=count))
            else:
                by_kind.append(dict(kind='run', harness=parts[1], model=parts[2] if len(parts) > 2 else None, count=count))
    live_subagents = len(subagents) + untracked
    parts = [_plural(live_subagents, 'subagent')] if live_subagents else []
    per_harness = {}
    for run in runs or ():
        per_harness[run['harness']] = per_harness.get(run['harness'], 0) + 1
    parts += [_plural(n, f'{h} run') for h, n in per_harness.items()]
    total = live_subagents + len(runs or ())
    if reported:
        subagent_view = dict(running=live_subagents, started=sum(c for k, c in log['kinds'].items() if k.startswith('subagent:')),
                             detail=SUBAGENT_SEAMS[harness])
    else:
        subagent_view = dict(running=None, started=None,
                             detail=SUBAGENT_UNKNOWN.get(harness, 'this harness reports no subagents to Asha') + '; unknown')
    if runs is None:
        run_detail = 'process table unreadable; running runs unknown'
    else:
        run_detail = 'running read from the process table'
    run_detail += ('; starts read from the shell-command hook' if harness in RUN_START_SEAMS
                   else '; starts counted only when seen running')
    return dict(
        label=f"{_plural(total, 'helper')} ({', '.join(parts)})" if total else '',
        started=log['started'],
        running=running,
        by_kind=by_kind,
        subagents=subagent_view,
        runs=dict(running=None if runs is None else len(runs), starts_reported=harness in RUN_START_SEAMS,
                  detail=run_detail),
    )


def running_total(view):
    """Helpers a presented row has running now; unknown counts none."""
    if not isinstance(view, dict):
        return 0
    total = 0
    for key in ('subagents', 'runs'):
        seam = view.get(key)
        value = seam.get('running') if isinstance(seam, dict) else None
        total += value if type(value) is int and value > 0 else 0
    return total
