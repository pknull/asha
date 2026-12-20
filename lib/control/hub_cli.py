"""Session-first commands; existing structured-session commands remain available."""
from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
import sys
import uuid
import time
from types import SimpleNamespace

from .config import CLOSE_WAIT_DEFAULT, load_config
from .database import DATABASE_NAME
from .session_hub import Hub, default_transport
from .session_store import identifier
from .store import StoreError

# Verbs whose first positional is a session ID `session list` shows (#113).
SESSION_ID_VERBS = frozenset({'show', 'attach', 'close', 'stop', 'resume', 'send'})
# A prefix of the canonical ID form. Four characters keep a stray digit from
# selecting a session; legacy Room names stay selectable where Rooms are.
_ID_PREFIX = re.compile(r'[0-9a-f-]{4,36}')
_ID_CHARACTERS = re.compile(r'[0-9a-f-]+')
# Retired 2026-10-07 (Keeper, subtraction N2). Records already captured stay
# in the Control database; nothing reads or writes them.
EXPERIENCE_RETIRED = (
    'asha control session experience: session experience capture, review and adoption were '
    'retired on 2026-10-07; report results with `asha control session report --state finished --text RESULT`'
)


class _UnavailableTerminal:
    """Stands in for a terminal inventory that could not be read."""
    def __getattr__(self, name):
        from .tmux import TmuxError
        def unavailable(*args, **kwargs):
            raise TmuxError('Terminal observation unavailable')
        return unavailable


def terminal_inventory(deadline):
    """One bounded tmux inventory, or a stand-in that refuses, plus its error."""
    from .tmux import BoundedTmux, TmuxAdapter
    try:
        return BoundedTmux(TmuxAdapter(), deadline).inventory(), []
    except (ValueError, OSError) as exc:
        return _UnavailableTerminal(), ['Terminal observation unavailable: ' + str(exc)]


def overview(config, *, env=None, tmux=None, include_closed=False, tmux_errors=(), deadline=None):
    """The session page. ``tmux`` and ``tmux_errors`` pass in an inventory already read."""
    from .rooms import RoomStore
    from .store import SnapshotBudget
    deadline = time.monotonic() + 2 if deadline is None else deadline
    probe_errors = list(tmux_errors)
    if tmux is None:
        tmux, probe_errors = terminal_inventory(deadline)
    hub = Hub(config, env=env, tmux=tmux)
    try:
        page = hub.list(include_closed=include_closed, deadline=deadline)
    except (ValueError, OSError) as exc:
        page = {'rows': [], 'complete': False, 'error': str(exc)}
    rows = page['rows']
    errors = [page['error']] if page.get('error') else []
    errors += probe_errors
    known_rooms = set()
    known_sessions = set()
    if hub.initialized():
        with hub.database() as db, db.transaction() as c:
            records = [json.loads(r[0]) for r in c.execute('SELECT payload FROM hub_sessions LIMIT 10001')]
            if len(records) > 10000:
                errors.append('Session inventory exceeds this view; showing a partial snapshot')
            known_rooms = {room for r in records for room in [r.get('room_id'), *r.get('room_history', [])]}
            known_sessions = {r['session_id'] for r in records}
    try:
        budget = SnapshotBudget(deadline=deadline, limit=256)
        room_store = RoomStore(config)
        room_records = room_store.bounded_snapshots(budget) if include_closed else room_store.bounded_active_snapshots(budget)
        for room in room_records:
            if room['room_id'] in known_rooms or (room['lifecycle'] == 'ended' and not include_closed):
                continue
            rows.append(_legacy_room_row(room, hub.tmux))
        if budget.truncated or budget.unavailable:
            errors.append('Legacy Room observation is incomplete')
    except (ValueError, OSError) as exc:
        errors.append('Rooms: ' + str(exc))
    try:
        from .sessions import overview as managed_overview
        managed = managed_overview(config, deadline=deadline)
        for item in managed.get('pages', {}).get('sessions', {}).get('rows', []):
            if item['session_id'] in known_sessions:
                continue
            rows.append(dict(session_id=item['session_id'], transport='structured', name=item['session_id'][:8],
                             project=item['cwd'], project_name=item['cwd'].rsplit('/', 1)[-1], profile='worker',
                             harness=item['harness'], lifecycle=item['state'],
                             activity='needs-input' if item['waiting_on'] == 'keeper' else item['state'],
                             reason=item['reason'], pending_messages=int(item['has_queued_input']),
                             observed_at=None, initiative_id=item.get('initiative_id')))
        if managed.get('initialized') and not managed.get('complete'):
            errors.append('Managed session observation is incomplete')
    except (ValueError, OSError) as exc:
        errors.append('Managed sessions: ' + str(exc))
    from .session_presentation import present
    rows = [present(row) for row in rows]
    rows.sort(key=lambda row: {'current': 0, 'ended': 1, 'history': 2}[row['group']])
    complete = page['complete'] and not errors
    from .session_helpers import running_total
    helpers = sum(running_total(r.get('helpers')) for r in rows)
    return {'contract': 'asha.hub-sessions.v1', 'rows': rows, 'complete': complete,
            'errors': errors, 'summary': f"{sum(r['group'] == 'current' for r in rows)} current; {sum(r['group'] == 'ended' for r in rows)} ended; {sum(r['activity'] == 'needs-input' and r['group'] in {'current', 'ended'} for r in rows)} need input"
            + (f"; {helpers} helper{'' if helpers == 1 else 's'} running" if helpers else '')
            + (' (partial observation)' if not complete else '')}


def _legacy_room_row(room, tmux):
    """One legacy Room as `session list` shows it, before presentation."""
    from .rooms import _owned_state
    state, detail = _owned_state(room, tmux)
    return dict(session_id=room['room_id'], room_id=room['room_id'], transport='room',
                name=room['name'], project=room['project_root'], project_name=room['project_name'],
                profile='room', harness=room['harness'], lifecycle=room['lifecycle'],
                activity={'open': 'unknown', 'ended': 'exited', 'missing': 'exited'}.get(state, 'unknown'),
                reason=detail, pending_messages=0, observed_at=None)


def _listed_matches(config, hub, needle, *, room_names):
    """{ID: label} for each ID `session list` can show that starts with ``needle``.

    Hub sessions, structured conversations and legacy Rooms the hub does not
    own; a hub session's own Room ID is never listed, so it never matches.
    ``room_names`` adds Rooms whose exact name is ``needle``, as attach and close
    have always accepted.
    """
    from .rooms import RoomStore
    prefix = _ID_PREFIX.fullmatch(needle) is not None
    named = lambda room: room_names and room['name'].casefold() == needle
    rooms = [room for room in RoomStore(config).list()
             if named(room) or (prefix and room['room_id'].startswith(needle))]
    found, hub_rooms = {}, set()
    if (prefix or rooms) and (config.tasks_dir.parent / DATABASE_NAME).exists():
        with hub.database() as db, db.transaction() as c:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                              "AND name IN ('hub_sessions','managed_sessions')")}
            if prefix and 'hub_sessions' in tables:
                for sid, name in c.execute("SELECT session_id,json_extract(payload,'$.name') FROM hub_sessions "
                                           'WHERE substr(session_id,1,?)=?', (len(needle), needle)):
                    found[sid] = name or 'session'
            if prefix and 'managed_sessions' in tables:
                for (sid,) in c.execute('SELECT session_id FROM managed_sessions WHERE substr(session_id,1,?)=?',
                                        (len(needle), needle)):
                    found.setdefault(sid, 'structured session')
            if 'hub_sessions' in tables:
                hub_rooms = {room['room_id'] for room in rooms if c.execute(
                    "SELECT 1 FROM hub_sessions WHERE json_extract(payload,'$.room_id')=? OR EXISTS("
                    "SELECT 1 FROM json_each(payload,'$.room_history') WHERE value=?) LIMIT 1",
                    (room['room_id'], room['room_id'])).fetchone()}
    for room in rooms:
        if named(room) or room['room_id'] not in hub_rooms:
            found.setdefault(room['room_id'], 'Room ' + room['name'])
    return found


def resolve_session(config, hub, selector, *, room_names=False):
    """The full ID for a unique prefix of one `session list` shows (#113).

    A canonical UUID passes through unchanged and behaves exactly as before.
    An unknown or ambiguous selector names the session it could not find.
    """
    try:
        return identifier(selector)
    except StoreError:
        pass
    needle = selector.strip().casefold()
    found = _listed_matches(config, hub, needle, room_names=room_names)
    if len(found) == 1:
        return next(iter(found))
    if found:
        from .text import terminal_safe
        shown = [f'{sid} ({terminal_safe(label[:48])})' for sid, label in sorted(found.items())]
        more = f'; and {len(shown) - 10} more' if len(shown) > 10 else ''
        raise StoreError(f'session prefix {selector!r} is ambiguous; it matches ' + '; '.join(shown[:10]) + more +
                         '; use more characters')
    short = _ID_CHARACTERS.fullmatch(needle) is not None and len(needle) < 4
    raise StoreError(f'session {selector!r} was not found' +
                     ('; an ID prefix needs at least 4 characters' if short else ''))


def expand_selector(argv, *, env):
    """Expand a short session ID right after its verb, where routing reads it (#113)."""
    if len(argv) < 2 or argv[0] not in SESSION_ID_VERBS or argv[1].startswith('-'):
        return argv
    config = load_config(env)
    selected = resolve_session(config, Hub(config, env=env), argv[1], room_names=argv[0] in {'attach', 'close'})
    return [argv[0], selected, *argv[2:]]


def _bounded_integer(value, minimum, maximum, error):
    """A short ASCII decimal with no sign, whitespace or leading zero."""
    if re.fullmatch(r'[1-9][0-9]{0,4}', value) is None:
        raise StoreError(error)
    number = int(value)
    if not minimum <= number <= maximum:
        raise StoreError(error)
    return number


def _interactive():
    """Whether this command has a terminal for tmux to attach."""
    return all(getattr(stream, 'isatty', lambda: False)() for stream in (sys.stdin, sys.stdout))


def same_server(tmux, pane, env):
    """Whether the caller runs inside tmux on the server holding ``pane``.

    tmux exports ``TMUX=socket_path,server_pid,session`` to its panes.
    """
    fields = env.get('TMUX', '').rsplit(',', 2)
    if len(fields) != 3 or not fields[0] or not fields[1].isascii() or not fields[1].isdigit():
        return False
    return tmux.server_identity(pane) == (fields[0], int(fields[1]))


def attach_terminal(attached, *, tmux, env):
    """Attach this terminal to a verified Room target; the exit status (#113).

    Inside tmux on the Room's server the caller's own client switches to it;
    anywhere else tmux attaches this terminal, and refuses to nest by itself.
    Both forms keep the fail-closed ownership check of the printed command.
    """
    from .text import terminal_safe
    from .rooms import room_switch_argv
    argv = attached['attach_argv']
    if same_server(tmux, attached['pane_id'], env):
        client = tmux.caller_client(env['TMUX_PANE']) if env.get('TMUX_PANE') else None
        if client is None:
            print('asha control session: no tmux client is showing this pane; attach with: ' + attached['attach'],
                  file=sys.stderr)
            return 2
        argv = room_switch_argv(attached, tmux=tmux, client=client)
    status = subprocess.run(argv, check=False).returncode
    if status == 66:
        print(f"asha control session: Room {terminal_safe(attached['name'])} failed its ownership check; "
              'nothing was attached', file=sys.stderr)
        return 2
    if status != 0:
        print(f"asha control session: tmux exited with status {status}; attach with: {attached['attach']}",
              file=sys.stderr)
        return 2
    return 0


def startup_observation():
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    try:
        snapshot = overview(load_config(os.environ), env=os.environ)
        counts = {profile: sum(r.get('profile') == profile for r in snapshot['rows']) for profile in ('room', 'worker')}
        detail = f"{counts['room']} Rooms; {counts['worker']} workers; " + snapshot['summary']
    except (OSError, ValueError):
        detail = 'Session evidence unavailable; counts unknown.'
    return ('Asha current activity observation\nObserved at: ' + stamp + '; freshness: just observed.\n' + detail +
            '\nCounts are observed lower bounds when the snapshot is partial.' +
            '\nRead-only observation; no execution authority. Summarize briefly, then take the Keeper\'s work.\n')


def _refuse_component_conflicts(args):
    """#130: `--component` options are checked before read or publish is chosen, so none is silently ignored.

    A component save never answers a close or attests, so `--request` and
    `--outcome` are refused in both modes; `--read --component` only reads, so
    it also refuses the publication inputs. The plain `--read` is unchanged.
    """
    if args.component is None:
        return
    given = [('--request', args.request), ('--outcome', args.outcome)]
    if args.read:
        given += [('--detail', args.detail), ('--active-file', args.active_file),
                  ('--decisions-file', args.decisions_file), ('--expected-active', args.expected_active),
                  ('--expected-decisions', args.expected_decisions)]
    conflicts = [flag for flag, value in given if value is not None]
    if conflicts:
        mode = 'handoff --read --component only reads the nested project' if args.read else \
            "handoff --component publishes the nested project's Memory and never answers a close or attests"
        raise StoreError(f"{mode}; it takes no {', '.join(conflicts)}")


def _subagent_list(value):
    """``--subagents``: None when absent, [] for 'none', else (id, type) pairs."""
    if value is None:
        return None
    if value == 'none':
        return []
    from .session_hub import SUBAGENT_LIST_LIMIT
    entries = value.split(',')
    if len(entries) > SUBAGENT_LIST_LIMIT:
        raise StoreError('invalid running subagent list')
    return [tuple(entry.partition('=')[::2]) for entry in entries]


def _parser(verb):
    parser = argparse.ArgumentParser(prog='asha control session ' + verb)
    parser.add_argument('--json', action='store_true')
    if verb == 'launch':
        parser.add_argument('--project', required=True)
        parser.add_argument('--prompt', '--intent', dest='prompt', required=True)
        parser.add_argument('--name')
        parser.add_argument('--harness', default='claude', choices=['claude', 'codex', 'copilot', 'opencode', 'pi', 'freehand'])
        parser.add_argument('--profile', default='worker', choices=['worker', 'room'])
        parser.add_argument('--session-id')
        parser.add_argument('--transport', choices=['terminal', 'structured'],
                            help='default: Claude/Codex workers use structured; everything else uses a terminal')
        parser.add_argument('--turn-timeout', metavar='SECONDS',
                            help='structured turn deadline, 60 to 43200 seconds (default: 1800)')
        parser.add_argument('--model', help='native model for this session; omitted means the harness default')
        parser.add_argument('--effort', help='native reasoning effort; omitted means the harness default')
        parser.add_argument('--max-credits', metavar='CREDITS',
                            help='unattended Copilot worker only: its AI credit cap, 30 to 1000 (default: 100)')
    elif verb == 'wait':
        parser.add_argument('session_ids', nargs='+', help='one to 32 session IDs, or unique prefixes')
        parser.add_argument('--until', default='needs-input,finished,failed,ended')
        parser.add_argument('--timeout', type=int, default=600, metavar='SECONDS')
    elif verb == 'read':
        parser.add_argument('session_id', nargs='?', help='a session ID, or a unique prefix; omitted reads this session')
        parser.add_argument('--turns', type=int, default=3)
    elif verb == 'availability':
        parser.add_argument('--live', action='store_true',
                            help='also read Codex account limits now (one app-server start, no thread, no model call)')
    elif verb in SESSION_ID_VERBS:
        parser.add_argument('session_id', help='a session ID, or a unique prefix of one as `list` shows it')
        if verb == 'attach':
            parser.add_argument('--print', action='store_true',
                                help='print the verified tmux command instead of attaching')
        if verb in {'resume', 'send'}:
            parser.add_argument('--text', required=True)
        if verb == 'send':
            parser.add_argument('--key', default=None)
        if verb == 'resume':
            parser.add_argument('--digest')
        if verb == 'close':
            parser.add_argument('--force', action='store_true', help='a zero wait: terminate now without asking for a save')
            parser.add_argument('--await-request', metavar='REQUEST_ID', help=argparse.SUPPRESS)
            parser.add_argument('--wait', type=int, default=None, metavar='SECONDS',
                                help='how long to wait for a Memory save before terminating '
                                     f'(default control.close_wait_seconds, {CLOSE_WAIT_DEFAULT})')
    elif verb == 'handoff':
        parser.add_argument('--request', metavar='REQUEST_ID')
        # Accepted and ignored for one release: close requests in live Rooms still name it.
        parser.add_argument('--attempt', help=argparse.SUPPRESS)
        parser.add_argument('--read', action='store_true', help='print live memory destination facts for this session')
        parser.add_argument('--outcome', choices=['no-durable-update', 'failed', 'blocked'])
        parser.add_argument('--detail')
        parser.add_argument('--active-file')
        parser.add_argument('--decisions-file')
        parser.add_argument('--expected-active', metavar='DIGEST')
        parser.add_argument('--expected-decisions', metavar='DIGEST')
        parser.add_argument('--component', metavar='PATH',
                            help="a Memory v2 project nested inside this session's own project (no hidden folder in its "
                                 "real path): read or publish its Memory instead (never this session's own save)")
    elif verb in {'event', 'report'}:
        parser.add_argument('--event' if verb == 'event' else '--state', required=True)
        if verb == 'event':
            parser.add_argument('--stop-hook-active', action='store_true')
            parser.add_argument('--emitted-at', type=float, help='when the native hook fired (epoch seconds)')
            parser.add_argument('--cwd', help="native hook payload cwd; refused outside the session's project")
            parser.add_argument('--background-tasks', type=int,
                                help='background tasks the native Stop reported still running, WebSocket '
                                     'monitors left out (#99, #151)')
            parser.add_argument('--source', help='native SessionStart payload source; clear may rebind the session (F6)')
            parser.add_argument('--error', help="Claude StopFailure's typed error, such as rate_limit (turn-failed only)")
            # Helper evidence (#3): what the session starts. It updates only the row's helper record.
            parser.add_argument('--agent-id', help='subagent-started/stopped: the native subagent id')
            parser.add_argument('--agent-type', help='subagent-started/stopped: the native subagent type')
            parser.add_argument('--subagents',
                                help="turn-stopped: subagents the Stop lists still running, as ID=TYPE,... or 'none'")
            # Accepted and ignored for one release (D11): hooks in live Rooms still pass them.
            for obsolete in ('--tool-kind', '--tool-token', '--sequence', '--sequence-pane', '--order', '--attempts'):
                parser.add_argument(obsolete, help=argparse.SUPPRESS)
        parser.add_argument('--native-id')
        parser.add_argument('--text')
    elif verb == 'event-lost':
        # The hook bridge's own record of a report it gave up on: a loss metric only.
        parser.add_argument('--event', required=True)
        parser.add_argument('--reason', required=True)
        parser.add_argument('--native-id')
        parser.add_argument('--emitted-at', type=float)
        parser.add_argument('--budget', type=float)
        # Accepted and ignored for one release: the late-Stop delivery it fed is retired.
        parser.add_argument('--background-tasks', type=int, help=argparse.SUPPRESS)
    elif verb == 'messages':
        parser.add_argument('session_id', nargs='?')
        parser.add_argument('--offset', type=int, default=0)
        parser.add_argument('--limit', type=int, default=100)
    elif verb == 'ack-message':
        parser.add_argument('message_id')
        parser.add_argument('--delivery-digest')
    elif verb == 'list':
        parser.add_argument('--all', action='store_true')
    if verb in {'launch', 'resume'}:
        parser.add_argument('--max-turns', metavar='N',
                            help='structured turn budget, 1 to 100 (default: 12)' if verb == 'launch' else
                                 'structured turn budget, 1 to 100; must leave turns and cannot decrease')
    if verb in {'launch', 'resume', 'send'}:
        learning = parser.add_mutually_exclusive_group()
        learning.add_argument('--learning', dest='learning_ids', action='append', default=None)
        learning.add_argument('--no-learning', dest='learning_ids', action='store_const', const=[])
    if verb in {'report', 'handoff'}:
        # Accepted and ignored for one release: workers briefed before N2 still pass them.
        for obsolete in ('--experience-file', '--experience-ref', '--supersedes', '--key'):
            parser.add_argument(obsolete, help=argparse.SUPPRESS)
    return parser


_TOOL_EVENT_FLAGS = {'--event': ('event', str), '--emitted-at': ('emitted_at', float),
                     '--native-id': ('native_id', str), '--cwd': ('cwd', str)}


def _tool_event_arguments(argv):
    """What argparse would return for the arguments a tool call's hook sends, or None to let argparse decide.

    Two of these run per tool call, and building a parser costs more than
    applying one: on Python 3.14 it loads dataclasses and inspect.
    """
    values = dict.fromkeys(('event', 'emitted_at', 'cwd', 'background_tasks', 'source', 'error', 'agent_id',
                            'agent_type', 'subagents', 'native_id', 'text'))
    for flag, value in zip(argv[::2], argv[1::2]):
        if flag not in _TOOL_EVENT_FLAGS or value.startswith('-'):
            return None
        name, convert = _TOOL_EVENT_FLAGS[flag]
        try:
            values[name] = convert(value)
        except ValueError:
            return None
    if len(argv) % 2 or values['event'] is None:
        return None
    return SimpleNamespace(**values, json=False, stop_hook_active=False)


def dispatch(argv, *, env):
    """None means this is an existing structured-session verb."""
    if not argv:
        return None
    verb = argv[0]
    config = load_config(env)
    hub = Hub(config, env=env)
    if verb == 'experience':
        # Retired (N2); refused by name so the word never falls through to another meaning.
        print(EXPERIENCE_RETIRED, file=sys.stderr)
        return 2
    def is_managed(sid):
        from .session_store import SessionStore, SessionsUninitialized
        try:
            with SessionStore(config) as sessions, sessions.db.transaction() as c:
                return c.execute('SELECT 1 FROM managed_sessions WHERE session_id=?', (sid,)).fetchone() is not None
        except SessionsUninitialized:
            return False
    always = {'launch', 'attach', 'close', 'report', 'event', 'event-lost', 'messages', 'ack-message', 'list', 'read',
              'handoff', 'wait', 'availability'}
    def is_legacy_room(sid):
        """A Room `list --all` shows that neither the hub nor the managed store owns."""
        try:
            sid = identifier(sid)
            # The managed check is one indexed read; the listing scans every Room record.
            return not is_managed(sid) and sid in _listed_matches(config, hub, sid, room_names=False)
        except (ValueError, OSError):
            return False
    if verb not in always:
        if verb not in {'show', 'send', 'stop', 'resume'} or len(argv) < 2:
            return None
        # `list --all` shows legacy Rooms, so `show` resolves them too (#127).
        if not hub.owns(argv[1]) and not (verb == 'show' and is_legacy_room(argv[1])):
            return None
    args = _tool_event_arguments(argv[1:]) if verb == 'event' else None
    if args is None:
        parser = _parser(verb)
        args = parser.parse_args(argv[1:])
    try:
        if verb in {'launch', 'resume'} and args.max_turns is not None:
            args.max_turns = _bounded_integer(args.max_turns, 1, 100,
                                             'max turns must be an integer from 1 through 100')
        if verb in SESSION_ID_VERBS:
            args.session_id = resolve_session(config, hub, args.session_id, room_names=verb in {'attach', 'close'})
        if verb in {'list', 'show'}:
            # No daemon schedules structured work: an operator's list or show
            # restarts an owner a crash or reboot left missing.
            from .sessions import restart_missing_owners
            restart_missing_owners(config, env=env, session_id=args.session_id if verb == 'show' else None)
        if verb == 'launch':
            if args.transport is None:
                args.transport = default_transport(args.harness, args.profile)
            if args.turn_timeout is not None:
                args.turn_timeout = _bounded_integer(args.turn_timeout, 60, 43200,
                                                     'turn timeout must be an integer from 60 through 43200 seconds')
            if args.max_credits is not None:
                args.max_credits = _bounded_integer(args.max_credits, 30, 1000,
                                                    'max credits must be an integer from 30 through 1000')
            result = hub.launch(**{k: v for k, v in vars(args).items() if k != 'json'})
        elif verb == 'list':
            result = overview(config, env=env, include_closed=args.all)
        elif verb == 'wait':
            from .session_wait import STATES, wait
            if len(args.session_ids) > 32:
                raise StoreError('wait requires one to 32 session IDs')
            until = {state.strip() for state in args.until.split(',')}
            if until - set(STATES):
                raise StoreError('unknown wait state: ' + ', '.join(sorted(until - set(STATES))) +
                                 '; valid states: ' + ', '.join(STATES))
            if not 1 <= args.timeout <= 43200:
                raise StoreError('timeout must be between 1 and 43200 seconds')
            ids = list(dict.fromkeys(resolve_session(config, hub, selector) for selector in args.session_ids))
            for sid in ids:
                if not hub.owns(sid):
                    raise StoreError(f'session {sid!r} is not owned by the hub')
            result = wait(config, env, ids, until=until, timeout=args.timeout)
            print(json.dumps(result, ensure_ascii=True, indent=None if args.json else 2))
            return {'matched': 0, 'timeout': 3, 'unreachable': 4}[result['outcome']]
        elif verb == 'read':
            from . import session_transcript
            if not 1 <= args.turns <= 20:
                raise StoreError('turns must be between 1 and 20')
            if args.session_id:
                from .sessions import refuse_managed_operator
                refuse_managed_operator(config, env)
                sid = resolve_session(config, hub, args.session_id)
                if not hub.owns(sid):
                    raise StoreError('session read is available only for hub project sessions')
            else:
                if not env.get('ASHA_HUB_SESSION_ID'):
                    raise StoreError('session read needs a SESSION_ID, or must run inside a Control session to read its own record')
                sid = hub.bound_actor()['session_id']
            row = hub.get(sid)
            native_ids = row.get('native_ids') or ([row['native_id']] if row.get('native_id') else [])
            if row.get('transport') == 'structured' and not native_ids:
                from .session_store import SessionStore, SessionsUninitialized
                try:
                    with SessionStore(config) as sessions:
                        state = sessions.get(sid)
                        native_ids = [state['native_id']] if state.get('native_id') else []
                except SessionsUninitialized:
                    pass
                except StoreError as exc:
                    if str(exc) != 'managed session not found':
                        raise
            result = session_transcript.read(row['harness'], list(reversed(native_ids)), env=env, turns=args.turns)
            result.update({key: row[key] for key in ('session_id', 'project_name', 'name', 'profile', 'last_said')
                           if key in row})
        elif verb == 'availability':
            # Recorded limit facts with age and provenance; it never chooses a harness.
            from . import provider_availability
            result = provider_availability.read(config, env, live=args.live)
        elif verb == 'show':
            if hub.owns(args.session_id):
                result = hub.show(args.session_id, refresh_usage=True)
            else:
                from .rooms import RoomStore
                from .session_presentation import present
                result = present(_legacy_room_row(RoomStore(config).read(args.session_id), hub.tmux))
        elif verb == 'send':
            result = hub.send(args.session_id, args.text, key=args.key or str(uuid.uuid4()), learning_ids=args.learning_ids)
        elif verb in {'stop', 'close'}:
            if verb == 'close' and args.force and args.wait is not None:
                parser.error('--force is a zero wait; it cannot be combined with --wait')
            if verb == 'close' and args.await_request is not None and (args.force or args.wait is not None):
                parser.error('--await-request waits out an existing request; it takes no --force or --wait')
            if hub.owns(args.session_id):
                if verb == 'close':
                    if args.await_request is not None:
                        # A detached waiter only waits out its own request; it never opens one (#128).
                        from .sessions import refuse_managed_operator
                        refuse_managed_operator(config, env)
                        result = hub.await_close(args.session_id, args.await_request)
                    else:
                        result = hub.close(args.session_id, force=args.force, wait=args.wait, backstop=True,
                                           notify=(lambda line: print('asha control session: ' + line, file=sys.stderr,
                                                                      flush=True)) if sys.stderr else None)
                else:
                    result = hub.stop(args.session_id)
            else:
                from .sessions import refuse_managed_operator
                refuse_managed_operator(config, env)
                if verb == 'close' and not args.force:
                    raise StoreError('graceful close with a memory handoff is available only for hub project sessions; '
                                     'this legacy Room or managed session has no handoff seam: use `close ID --force` (without --wait) or `stop ID`')
                if is_managed(args.session_id):
                    from .session_store import SessionStore
                    with SessionStore(config) as sessions:
                        result = sessions.stop(args.session_id)
                else:
                    from .rooms import RoomStore, close_room
                    result = close_room(RoomStore(config), args.session_id, tmux=hub.tmux)
        elif verb == 'resume':
            result = hub.resume(args.session_id, prompt=args.text, expected_digest=args.digest,
                                learning_ids=args.learning_ids, max_turns=args.max_turns)
        elif verb == 'attach':
            if hub.owns(args.session_id):
                result = hub.attach(args.session_id)
            else:
                if is_managed(args.session_id):
                    result = {'transport': 'structured', 'session_id': args.session_id}
                else:
                    from .rooms import RoomStore, attach_room
                    result = attach_room(RoomStore(config), args.session_id, tmux=hub.tmux)
            if not args.json:
                if result.get('attach') and not args.print and _interactive():
                    return attach_terminal(result, tmux=hub.tmux, env=env)
                print(result.get('attach', 'Open asha control and press Enter on session ' + args.session_id))
                return 0
        elif verb in {'report', 'event'}:
            if verb == 'report':
                result = hub.report(state=args.state, body=args.text, native_id=args.native_id)
            else:
                said = None
                if args.event in {'turn-stopped', 'turn-failed'} and env.get('ASHA_HOOK_SAID_STDIN') == '1':
                    chunks, remaining = [], 262144
                    while remaining:
                        chunk = sys.stdin.buffer.read(remaining)
                        if not chunk:
                            break
                        chunks.append(chunk)
                        remaining -= len(chunk)
                    said = b''.join(chunks).decode('utf-8', errors='replace')
                result = hub.observe(args.event, body=args.text, native_id=args.native_id, cwd=args.cwd,
                                     background_tasks=args.background_tasks, emitted_at=args.emitted_at,
                                     source=args.source, said=said, error=args.error,
                                     agent_id=args.agent_id, agent_type=args.agent_type,
                                     subagents=_subagent_list(args.subagents))
                if result.get('observation') == 'ignored':
                    from .session_hub import record_loss
                    record_loss(config, env, event=args.event, reason='stale-skip', native_id=args.native_id,
                                emitted_at=args.emitted_at, newest=result.get('native_emitted_at'))
            if verb == 'event':
                # The only instruction this bridge ever carries: a pending close
                # request, returned once as the harness's own Stop decision.
                # A skipped (older) Stop has no delivery effects (D2).
                decision = (hub.stop_decision(result, stop_hook_active=args.stop_hook_active)
                            if args.event == 'turn-stopped' and result.get('observation') != 'ignored' else None)
                print(json.dumps(decision, ensure_ascii=True) if decision else '{}', flush=True)
                if decision:
                    # The line above is the whole answer; a failed confirmation only
                    # means the same request is re-emitted at the next guard-free Stop.
                    try:
                        hub.confirm_delivery(result, receipt=decision.receipt)
                    except (ValueError, OSError, StoreError):
                        pass
                return 0
        elif verb == 'event-lost':
            from .session_hub import EVENTS, LOSS_REASONS, record_loss
            if args.event in EVENTS and args.reason in LOSS_REASONS - {'stale-skip'}:
                record_loss(config, env, event=args.event, reason=args.reason, native_id=args.native_id,
                            emitted_at=args.emitted_at, budget=args.budget)
            print('{}')
            return 0
        elif verb == 'handoff':
            _refuse_component_conflicts(args)
            if args.read:
                result = hub.handoff_read(component=args.component)
            else:
                from .session_closure import parse_digest
                expected = {'activeContext.md': parse_digest(args.expected_active),
                            'decisions.md': parse_digest(args.expected_decisions)}
                result = hub.handoff(args.request, outcome=args.outcome, detail=args.detail,
                                     active_file=args.active_file, decisions_file=args.decisions_file, expected=expected,
                                     component=args.component)
        elif verb == 'messages':
            sid = args.session_id or hub.bound_actor()['session_id']
            result = hub.message_page(sid, offset=args.offset, limit=args.limit)
        elif verb == 'ack-message':
            result = hub.acknowledge(args.message_id, delivery_digest=args.delivery_digest)
        print(json.dumps(result, ensure_ascii=True, indent=None if args.json else 2))
        return 0
    except (ValueError, OSError, StoreError) as exc:
        if verb == 'event-lost':
            print('{}')
            return 0
        if verb == 'event':
            from .session_hub import record_rejection
            record_rejection(config, env, event=args.event, native_id=args.native_id, error=exc, cwd=args.cwd)
            print('{}')
            return 0
        print('asha control session: ' + str(exc), file=sys.stderr)
        return 2
