"""What a session starts (#3): its harness's own subagents and direct harness runs.

Observation only. Nothing here refuses, delays or changes what a session does;
it reads the subagent hook evidence the bridge forwards and the process table,
and keeps a small bounded record on the hub row (``helper_log``).

Two kinds of helper:

* A subagent is a helper the harness starts inside its own process (Claude
  Code's Agent tool). SubagentStart and SubagentStop hooks name it by
  ``agent_id`` and ``agent_type``; a Stop lists the ones still running.
* A direct run is another harness run non-interactively (``claude -p``,
  ``codex exec``, ``copilot -p``, ``opencode run``, ``pi -p``). It is seen only
  in the process table, from the argv the kernel executed, and counts as
  started the first time it is seen there. No shell text is read, and nothing
  is taken from a run's arguments: a run is its harness, pid and start time.
"""
from __future__ import annotations

import os
import re
import threading
import time

HARNESSES = ('claude', 'codex', 'copilot', 'opencode', 'pi', 'freehand')
# A help or version request is never a run.
HELP = frozenset({'-h', '--help', '--version', '-V', '-v', 'help'})
# Options that take a value before the subcommand, so the value is not read as one.
_VALUE_OPTIONS = {
    'codex': {'-c', '--config', '-m', '--model', '-p', '--profile', '-s', '--sandbox', '-a',
              '--ask-for-approval', '-C', '--cd', '-i', '--image', '--add-dir', '--enable', '--disable',
              '--local-provider', '--remote', '--remote-auth-token-env'},
    'opencode': {'--log-level', '-m', '--model', '--port', '--hostname'},
}
_SHELLS = frozenset({'bash', 'sh', 'zsh', 'dash', 'ksh'})
_INTERPRETERS = frozenset({'node', 'nodejs', 'bun', 'deno', 'python', 'python3'})


def _name(token):
    """The harness a program path names, or None: its last part, without a script suffix."""
    if not isinstance(token, str) or not token:
        return None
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
    """``harness`` when ``harness args`` is a non-interactive run, else None. Nothing else is read."""
    if harness not in HARNESSES or any(arg in HELP for arg in args):
        return None
    if harness == 'codex':
        run = _subcommand('codex', args) in {'exec', 'e'}
    elif harness == 'opencode':
        run = _subcommand('opencode', args) == 'run'
    elif harness in {'claude', 'pi', 'freehand'}:
        run = any(arg in {'-p', '--print'} for arg in args)
    else:  # copilot
        run = any(arg in {'-p', '--prompt'} or arg.startswith('--prompt=') for arg in args)
    return harness if run else None


def harness_program(argv):
    """The harness an executed argv runs (``node /x/bin/codex`` included), whatever its arguments."""
    return _program(argv)[0]


def _program(argv):
    """(harness, args) for an argv as the kernel executed it; never parses a shell string."""
    if not argv or not isinstance(argv[0], str):
        return None, []
    head = argv[0].rsplit('/', 1)[-1]
    if head in _INTERPRETERS or head in _SHELLS or re.fullmatch(r"python[23](?:\.\d+)?", head):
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
    """The harness of a direct run from a process's argv, or None."""
    harness, args = _program(list(argv))
    return classify(harness, args) if harness else None


# --- The bounded record kept on the hub row (``helper_log``) -----------------
#
# Totals are identities, never increments: a subagent id or a run's (pid,
# start) is counted when it is first kept, so seeing it again changes nothing.
# Past CAP the identity cannot be kept, so the total stops there and reads
# "CAP or more". Subagents also follow their own order: a stop newer than a
# start wins whichever arrives first (``ended``).

CAP = 32                 # subagent ids, running subagents and run identities kept
ENDED_CAP = 64           # newest subagent stops remembered, so a late older start cannot resurrect one
_ID = re.compile(r'[A-Za-z0-9_.-]{1,64}')
_TYPE = re.compile(r'[A-Za-z0-9_.:@/+-]{1,64}')


def _stamp(value):
    return float(value) if type(value) in {int, float} and 0 < value < 1e12 else None


def _when(value):
    """An evidence time for ordering; unknown is the oldest."""
    return value if value is not None else float('-inf')


def _latest(*values):
    known = [v for v in values if v is not None]
    return max(known) if known else None


def helper_id(value):
    """A subagent id as a hook names it, or None."""
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def helper_type(value):
    """A subagent type as a hook names it; anything unusable reads 'unknown'."""
    return value if isinstance(value, str) and _TYPE.fullmatch(value) else 'unknown'


def _dict(stored, key):
    value = stored.get(key)
    return value if isinstance(value, dict) else {}


def _log(stored):
    """A clean copy of a stored record; anything malformed reads as empty."""
    stored = stored if isinstance(stored, dict) else {}
    runs = stored.get('runs') if isinstance(stored.get('runs'), list) else []
    clean_runs, keys = [], set()
    for run in runs[:CAP]:
        if not (isinstance(run, dict) and run.get('harness') in HARNESSES
                and all(type(run.get(k)) is int and run[k] >= 0 for k in ('pid', 'start'))):
            continue
        if (run['pid'], run['start']) not in keys:
            keys.add((run['pid'], run['start']))
            clean_runs.append(dict(harness=run['harness'], pid=run['pid'], start=run['start'],
                                   first_seen=_stamp(run.get('first_seen'))))
    return dict(
        seen={k: helper_type(v) for k, v in list(_dict(stored, 'seen').items())[:CAP] if helper_id(k)},
        seen_more=stored.get('seen_more') is True,
        running={k: dict(type=helper_type(v.get('type')), at=_stamp(v.get('at')))
                 for k, v in list(_dict(stored, 'running').items())[:CAP] if helper_id(k) and isinstance(v, dict)},
        running_more_at=_stamp(stored.get('running_more_at')),
        ended={k: _stamp(v) for k, v in list(_dict(stored, 'ended').items())[-ENDED_CAP:] if helper_id(k)},
        runs=clean_runs,
        runs_more=stored.get('runs_more') is True,
    )


def _seen(log, agent_id, agent_type):
    """A subagent id counts once, the first time it is kept; past CAP the total reads 'or more'."""
    if agent_id in log['seen']:
        return
    if len(log['seen']) < CAP:
        log['seen'][agent_id] = agent_type
    else:
        log['seen_more'] = True


def _keep_running(log, agent_id, agent_type, at):
    entry = log['running'].get(agent_id)
    if entry is not None:
        entry['at'] = _latest(entry['at'], at)
    elif len(log['running']) < CAP:
        log['running'][agent_id] = dict(type=agent_type, at=at)
    else:
        log['running_more_at'] = _latest(log['running_more_at'], at) or time.time()


def subagent_started(stored, agent_id, agent_type, *, at):
    """A SubagentStart: counted once per id; running unless a newer stop for it is known.

    Claude also fires it when a subagent is resumed and each time a teammate
    takes a message: a start newer than the last stop runs again, uncounted.
    """
    log = _log(stored)
    agent_id, at = helper_id(agent_id), _stamp(at)
    if agent_id is None:
        return log
    agent_type = helper_type(agent_type)
    _seen(log, agent_id, agent_type)
    stopped = log['ended'].get(agent_id)
    if agent_id in log['ended'] and _when(at) <= _when(stopped):
        return log    # a start older than its newest stop arrived late
    log['ended'].pop(agent_id, None)
    _keep_running(log, agent_id, agent_type, at)
    return log


def subagent_stopped(stored, agent_id, *, at):
    """A SubagentStop: the id ends unless it was started again after this stop.

    The stop is remembered either way (newest ENDED_CAP), so a start older
    than it that arrives later cannot resurrect it. Claude also stops internal
    agents it never started; those are remembered and change nothing else.
    """
    log = _log(stored)
    agent_id, at = helper_id(agent_id), _stamp(at)
    if agent_id is None:
        return log
    previous = log['ended'].pop(agent_id, None)
    log['ended'][agent_id] = _latest(previous, at)
    while len(log['ended']) > ENDED_CAP:
        log['ended'].pop(next(iter(log['ended'])))
    entry = log['running'].get(agent_id)
    if entry is not None and _when(entry['at']) <= _when(at):
        del log['running'][agent_id]
    return log


def turn_ended(stored, running, *, at=None):
    """A Stop: ``running`` lists the subagents still running when it was emitted.

    The list replaces what was running before it; a subagent stopped after
    the list was taken stays ended, one started after it stays running.
    None means the payload did not say, and nothing changes.
    """
    log = _log(stored)
    if running is None:
        return log
    at = _stamp(at)
    listed = {}
    for agent_id, agent_type in running:
        agent_id = helper_id(agent_id)
        if agent_id is not None:
            listed.setdefault(agent_id, helper_type(agent_type))
    kept, more = {}, False
    for agent_id, agent_type in listed.items():
        _seen(log, agent_id, agent_type)
        if agent_id in log['ended'] and _when(log['ended'][agent_id]) >= _when(at):
            continue
        if len(kept) < CAP:
            kept[agent_id] = log['running'].get(agent_id) or dict(type=agent_type, at=at)
        else:
            more = True
    for agent_id, entry in log['running'].items():
        if agent_id not in kept and _when(entry['at']) > _when(at):
            if len(kept) < CAP:
                kept[agent_id] = entry
            else:
                more = True
    newer = log['running_more_at'] if _when(log['running_more_at']) > _when(at) else None
    log['running'], log['running_more_at'] = kept, _latest(at if more else None, newer)
    if more and log['running_more_at'] is None:
        log['running_more_at'] = time.time()
    return log


def process_restarted(stored, *, at=None):
    """The harness process started afresh or ended: none of the old one's subagents runs.

    A subagent whose start is newer than ``at`` belongs to the new process and
    stays. Totals are kept.
    """
    log = _log(stored)
    at = _stamp(at)
    log['running'] = {k: v for k, v in log['running'].items() if _when(v['at']) > _when(at)}
    if _when(log['running_more_at']) <= _when(at):
        log['running_more_at'] = None
    return log


def runs_seen(stored, processes, *, at=None):
    """Count each live run process the first time it is seen, by (pid, start).

    Returns ``(log, changed)``. Past CAP an identity cannot be kept, so the
    total stops at CAP and reads "or more"; seeing the same processes again
    never changes it.
    """
    log = _log(stored)
    changed = False
    keys = {(r['pid'], r['start']) for r in log['runs']}
    for proc in processes or ():
        key = (proc['pid'], proc['start'])
        if key in keys:
            continue
        if len(log['runs']) < CAP:
            log['runs'].append(dict(harness=proc['harness'], pid=proc['pid'], start=proc['start'],
                                    first_seen=_stamp(at)))
            keys.add(key)
            changed = True
        elif not log['runs_more']:
            log['runs_more'] = changed = True
    return log, changed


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


def _stat(root, pid):
    """(ppid, start in clock ticks since boot) of a process, or None when it cannot be read."""
    stat = _read(os.path.join(root, str(pid), 'stat'), 4096)
    if stat is None:
        return None    # gone since it was listed
    try:
        fields = stat[stat.rindex(b')') + 2:].split()
        return int(fields[1]), int(fields[19])
    except (TypeError, ValueError, IndexError):
        return None


def _same(root, pid, start):
    """Is ``pid`` still the process that started at ``start``? A pid is reused, a start time never."""
    now = _stat(root, pid)
    return now is not None and now[1] == start


def _is_guardian(argv):
    return any(a.endswith('session_child.py') for a in argv[:3])


def scan(root='/proc'):
    """One look at the process table: each process's parent, start and argv.

    Returns None when the table cannot be read, so running runs read unknown,
    never zero. Cached for SCAN_SECONDS per root; a cached sample is only
    ever trusted for a pid whose start time still matches (session_runs).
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
        stat = _stat(root, name)
        argv = _read(os.path.join(root, name, 'cmdline'))
        if stat is None or argv is None:
            continue
        argv = [a.decode('utf-8', 'replace') for a in argv.split(b'\0')[:-1]][:256]
        table[int(name)] = dict(pid=int(name), ppid=stat[0], start=stat[1], started_at=boot + stat[1] / tick,
                                argv=argv)
    result = dict(root=root, processes=table)
    _CACHE[root] = (time.monotonic(), result)
    return result


def _marker(environ):
    found = {}
    for entry in environ.split(b'\0'):
        for prefix in _MARKERS:
            if entry.startswith(prefix):
                found[prefix] = entry[len(prefix):].decode('utf-8', 'replace')
    return found.get(_MARKERS[0]) or found.get(_MARKERS[1])


def session_runs(table, sid, root_pid=None):
    """The direct runs this session has running now, or None when they cannot be known.

    A run is the session's when its environment carries the session's marker,
    or, with no session's marker, it runs under ``root_pid`` (a Room's pane).
    Only the topmost run in a chain counts. A session's own harness is never
    one of its runs, though a prompt-mode one looks like a run: a structured
    worker's provider (the guardian's child) and a pane's harness (under
    ``root_pid`` with no harness between).

    Identity is established before attribution: a sampled process counts only
    while its pid still has the sampled start time, read after its
    environment. A process under the pane whose environment cannot be read
    may carry another session's marker, so it is never given to the Room by
    fallback: the answer is None (unknown). Elsewhere such a process could
    not be attributed anyway and is left out.
    """
    if table is None:
        return None
    root, procs = table['root'], table['processes']
    runs = {pid: classify_argv(p['argv']) for pid, p in procs.items()}
    runs = {pid: harness for pid, harness in runs.items() if harness}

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
    for pid, harness in runs.items():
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
        under_pane = root_pid is not None and root_pid in ancestors
        start = procs[pid]['start']
        environ = _read(os.path.join(root, str(pid), 'environ'), 1 << 20)
        if not _same(root, pid, start):
            continue    # exited, or the pid now names another process: the sample is not it
        if environ is None:
            if under_pane:
                return None
            continue
        marker = _marker(environ)
        if marker != sid and (marker is not None or not under_pane):
            continue
        found.append(dict(pid=pid, start=start, started_at=round(procs[pid]['started_at'], 3), harness=harness))
    return sorted(found, key=lambda r: (r['started_at'], r['pid']))


# --- One bounded look -----------------------------------------------------------

_OVERDUE = set()
_OVERDUE_LOCK = threading.Lock()


def within(seconds, work, *, key):
    """``(True, work())`` if it finishes within ``seconds`` of wall time, else ``(False, None)``.

    The work runs in a daemon thread, so a read that blocks (a /proc file of a
    process stuck in the kernel, a tmux server that does not answer) can never
    hold the caller past the budget. While an earlier look under the same
    ``key`` is still overdue, a new one answers ``(False, None)`` at once
    rather than start another thread that would block the same way.
    """
    with _OVERDUE_LOCK:
        if key in _OVERDUE:
            return False, None
    box, done = {}, threading.Event()

    def run():
        try:
            box['value'] = work()
        except Exception as exc:    # the caller decides; a failed look is never fatal
            box['error'] = exc
        finally:
            # Under the lock, so a caller that times out at this moment either
            # sees it done or marks it overdue before this clears the mark.
            with _OVERDUE_LOCK:
                done.set()
                _OVERDUE.discard(key)
    threading.Thread(target=run, name='asha-helper-look', daemon=True).start()
    if not done.wait(max(0.0, seconds)):
        with _OVERDUE_LOCK:
            if not done.is_set():
                _OVERDUE.add(key)
        return False, None
    if 'error' in box:
        raise box['error']
    return True, box.get('value')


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
RUNS_SEEN = 'running read from the process table; a run counts as started the first time it is seen there'
RUNS_UNKNOWN = ('running runs unknown: the process table, the Room\'s pane or a process under it '
                'could not be read in time')


def _plural(n, word, more=False):
    if more:
        return f'{n} or more {word}s'
    return f'{n} {word}' if n == 1 else f'{n} {word}s'


def present(stored, *, harness, runs, subagents_live):
    """The row's helper view: what runs now, what has started, and what cannot be known."""
    log = _log(stored)
    reported = harness in SUBAGENT_SEAMS
    live = reported and subagents_live
    subagents = log['running'] if live else {}
    subagents_more = live and log['running_more_at'] is not None
    running = [dict(kind='subagent', id=k, type=v['type'], started_at=v['at']) for k, v in subagents.items()]
    running += [dict(kind='run', harness=r['harness'], pid=r['pid'], started_at=r['started_at'])
                for r in (runs or [])]
    running.sort(key=lambda e: (e['started_at'] is None, e['started_at'] or 0))
    by_kind = []
    for agent_type in dict.fromkeys(log['seen'].values()):
        by_kind.append(dict(kind='subagent', type=agent_type,
                            count=sum(1 for t in log['seen'].values() if t == agent_type)))
    for name in dict.fromkeys(r['harness'] for r in log['runs']):
        by_kind.append(dict(kind='run', harness=name, count=sum(1 for r in log['runs'] if r['harness'] == name)))
    parts = []
    if subagents or subagents_more:
        parts.append(_plural(len(subagents), 'subagent', subagents_more))
    per_harness = {}
    for run in runs or ():
        per_harness[run['harness']] = per_harness.get(run['harness'], 0) + 1
    parts += [_plural(n, f'{h} run') for h, n in per_harness.items()]
    total = len(subagents) + len(runs or ())
    if reported:
        subagent_view = dict(running=len(subagents), running_more=subagents_more, started=len(log['seen']),
                             started_more=log['seen_more'], detail=SUBAGENT_SEAMS[harness])
    else:
        subagent_view = dict(running=None, running_more=False, started=None, started_more=False,
                             detail=SUBAGENT_UNKNOWN.get(harness, 'this harness reports no subagents to Asha')
                             + '; unknown')
    return dict(
        label=f"{_plural(total, 'helper', subagents_more)} ({', '.join(parts)})" if parts else '',
        started=len(log['seen']) + len(log['runs']),
        started_more=log['seen_more'] or log['runs_more'],
        running=running,
        by_kind=by_kind,
        subagents=subagent_view,
        runs=dict(running=None if runs is None else len(runs), started=len(log['runs']),
                  started_more=log['runs_more'], detail=RUNS_UNKNOWN if runs is None else RUNS_SEEN),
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
