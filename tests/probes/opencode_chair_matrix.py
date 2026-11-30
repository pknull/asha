#!/usr/bin/env python3
"""Run a bounded, sequential chair comparison or summarize its retained evidence.

No installs, model selection, live configuration changes, or automatic retries.
The underlying probe owns isolation and busy-service refusal. A nonzero native
exit, missing wire evidence, or changed cohort inputs stops further inference.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import opencode_chair as probe


def schedule(seeds, profiles):
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError('provide distinct seeds')
    if not profiles or len(set(profiles)) != len(profiles) or not set(profiles) <= set(probe.PROFILES):
        raise ValueError('provide distinct supported profiles')
    return [{'seed': seed, 'profile': profile} for index, seed in enumerate(seeds)
            for profile in profiles[index % len(profiles):] + profiles[:index % len(profiles)]]


def read_json(path):
    return json.loads(path.read_text())


def summarize(output, plan):
    """Small shareable summary; excludes host paths and model conversation text."""
    rows, shared, profile_hashes, model_states, versions = [], None, {}, set(), set()
    for case in plan['schedule']:
        name = f"{case['profile']}-{case['seed']}"
        directory = output / name
        row = {**case, 'case': name, 'valid': False, 'mechanical_pass': None}
        rows.append(row)
        if not (directory / 'result.json').is_file():
            row['status'] = 'refused' if (directory / 'failure.json').is_file() else 'not-completed'
            continue
        result, manifest = (read_json(directory / file) for file in ('result.json', 'manifest.json'))
        frozen = {key: manifest[key] for key in (
            'source_sha256', 'binary_sha256', 'task_sha256', 'requested_model', 'limits')}
        frozen['opencode_version'] = result['opencode_version']
        if shared is None:
            shared = frozen
        profile = case['profile']
        profile_hashes.setdefault(profile, manifest['profile_sha256'])
        inputs_match = (frozen == shared and profile_hashes[profile] == manifest['profile_sha256'] and
                        manifest['variant'] == result['profile'] == profile and
                        manifest['seed'] == result['seed'] == case['seed'] and
                        manifest['requested_model'] == plan['model'] and
                        manifest['limits']['context'] == plan['context'])
        gates = [read_json(p) for p in sorted((directory / 'wire').glob('preflight-*.json'))]
        states = []
        connections_empty = bool(gates)
        for gate in gates:
            connections_empty &= gate.get('connections') == ''
            versions.add(gate['ollama_version']['version'])
            for resident in gate['resident_models']['models']:
                state = (resident.get('name'), resident.get('digest'), resident.get('context_length'))
                states.append(state)
                model_states.add(state)
        resident_matches = bool(states) and all(
            name == plan['model'] and isinstance(sha, str) and bool(sha) and context == plan['context']
            for name, sha, context in states)
        checks = result['score']['checks']
        ignored = result['score'].get('non_gating_checks', [])
        valid = (inputs_match and result['comparison']['comparison_valid'] is True and
                 result['exit_code'] == 0 and not result.get('source_changed_during_run') and
                 not result.get('binary_changed_during_run') and not result.get('proxy_errors') and
                 connections_empty and resident_matches)
        row.update(status='completed', valid=valid, inputs_match=inputs_match,
                   resident_matches=resident_matches, exit_code=result['exit_code'],
                   mechanical_pass=result['score']['mechanical_pass'],
                   checks=checks, failed_gates=[key for key, value in checks.items() if not value and key not in ignored],
                   instruction_bytes=manifest['profile_bytes'], profile_sha256=manifest['profile_sha256'],
                   seconds=result['seconds'], main_requests=len(result['wire']['main_requests']),
                   artifacts_sha256={file: probe.digest(directory / file) for file in (
                       'manifest.json', 'result.json', 'snapshot.json', 'events.jsonl', 'runtime/instructions.md')})
    stable_service = len(model_states) == len(versions) == 1
    complete = bool(rows) and all(row['status'] == 'completed' for row in rows)
    valid = complete and stable_service and all(row['valid'] for row in rows)
    summary = {}
    for profile in plan['profiles']:
        selected = [row for row in rows if row['profile'] == profile]
        eligible = [row for row in selected if row['valid']]
        summary[profile] = {
            'scheduled': len(selected), 'valid_runs': len(eligible),
            # Do not quietly produce a success fraction from a partial/changed cohort.
            'mechanical_passes': sum(row['mechanical_pass'] is True for row in eligible) if valid else None,
            'failed_gates': dict(Counter(key for row in eligible for key in row['failed_gates'])),
        }
    return {'complete': complete, 'comparison_valid': valid, 'stable_service': stable_service,
            'shared': shared, 'resident_models': [dict(zip(('name', 'digest', 'context_length'), state))
                                                for state in sorted(model_states, key=str)],
            'ollama_versions': sorted(versions), 'summary': summary, 'runs': rows,
            'production_qualified': False, 'semantic_review': 'required',
            'interpretation': 'One synthetic task; paired seeds are requests, not proof of determinism. '
                              'Padding matches UTF-8 bytes, not tokens, and changes background content. '
                              'Do not infer a pure length effect or pool different cohorts.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New short directory outside the repo')
    parser.add_argument('--opencode-binary', type=Path)
    parser.add_argument('--model', help='Explicit existing Ollama model name')
    parser.add_argument('--context', type=int, choices=[65536, 131072], default=65536)
    parser.add_argument('--seeds', type=int, nargs='+')
    parser.add_argument('--profiles', choices=probe.PROFILES, nargs='+', default=list(probe.PROFILES))
    parser.add_argument('--timeout', type=int, default=900)
    parser.add_argument('--summarize-only', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    if args.summarize_only:
        result = summarize(output, read_json(output / 'plan.json'))
        print(json.dumps(result, indent=2))
        return 0 if result['comparison_valid'] else 2
    if not args.opencode_binary or not args.model or not args.seeds:
        parser.error('inference requires --opencode-binary, --model and --seeds')
    if not 1 <= args.timeout <= 1800:
        parser.error('--timeout must be between 1 and 1800 seconds')
    if output == probe.ROOT or probe.ROOT in output.parents:
        parser.error('evidence output must be outside the repository')
    cases = schedule(args.seeds, args.profiles)
    binary = args.opencode_binary.resolve(strict=True)
    if len(str(output / 'compact-padded-214/sockets/control.sock').encode()) > 103:
        parser.error('output path is too long for Unix sockets')
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    plan = {'model': args.model, 'context': args.context, 'profiles': args.profiles,
            'schedule': cases, 'timeout_per_run': args.timeout,
            'driver_sha256': probe.digest(__file__)}
    (output / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    for case in cases:
        name = f"{case['profile']}-{case['seed']}"
        print(json.dumps({'starting': name}), flush=True)
        command = [sys.executable, str(Path(probe.__file__)), '--opencode-binary', str(binary),
                   '--model', args.model, '--profile', case['profile'], '--seed', str(case['seed']),
                   '--context', str(args.context), '--timeout', str(args.timeout), '--output', str(output / name)]
        with (output / (name + '.log')).open('w') as log:
            native = subprocess.run(command, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
                                    stdout=log, stderr=subprocess.STDOUT)
        result = summarize(output, plan)
        (output / 'matrix.json').write_text(json.dumps(result, indent=2) + '\n')
        current = next(row for row in result['runs'] if row['case'] == name)
        print(json.dumps({key: current.get(key) for key in (
            'case', 'status', 'valid', 'mechanical_pass', 'failed_gates', 'seconds')}), flush=True)
        if native.returncode or not current['valid'] or not result['stable_service']:
            print('Stopped on invalid evidence or unavailable service; no automatic retry.', flush=True)
            return 2
    return 0 if result['comparison_valid'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
