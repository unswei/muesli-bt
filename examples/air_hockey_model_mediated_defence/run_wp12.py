#!/usr/bin/env python3
"""Validate, freeze and run the independent WP12 live closed-loop comparison."""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
import platform
import queue
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import run_wp11 as wp11
from wp12_analysis import summarise_campaign
from wp12_report import render_markdown
from wp12_episode import run_episode, replay_episode

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parents[1]
PROTOCOL = ROOT / 'configs/wp12_closed_loop_protocol.json'
SOURCE_FILES = ['run_wp12.py', 'wp12_episode.py', 'wp12_controller.py', 'wp12_analysis.py', 'wp12_report.py',
                'run_wp11.py', 'provider/live_dreamer_service.py', 'provider/adapters.py',
                'configs/wp12_closed_loop_protocol.json', 'configs/wp11_live_provider_protocol.json']


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def load_protocol(acra_root=None, experiment_root=None) -> dict:
    p = json.loads(PROTOCOL.read_text())
    old = wp11.load_protocol(acra_root=acra_root, experiment_root=experiment_root)
    assert p['parent_wp11_protocol_sha256'] == sha(wp11.PROTOCOL_PATH)
    for key in ('provider', 'paper_split', 'context_policy'):
        assert p[key] == old[key], f'{key} differs from frozen WP11'
    assert p['workload']['concurrent_episodes'] == 24
    assert p['workload']['model_command_duration_steps'] == 1
    assert p['workload']['control_period_ms'] == 20
    assert p['workload']['action_lock_steps'] == 5
    assert p['authority']['deadline_ms'] == 120 and p['authority']['source_age_limit_steps'] == 6
    assert p['campaign']['planned_episodes'] == 216
    policies = list(wp11.POLICIES)
    assert p['campaign']['policy_orders'] == [policies, policies[1:] + policies[:1], policies[2:] + policies[:2]]
    p['frozen_protocol_sha256'] = sha(PROTOCOL)
    return p


def selected_shots(protocol: dict, pilot: bool):
    if not pilot:
        return wp11._selected_shots(protocol)
    from airhockey_distill.envs import load_direct_launch_distribution
    distribution = load_direct_launch_distribution(ROOT / protocol['paper_split']['distribution_config'])
    shots = distribution.generate('engineering')
    return wp11.wp7.select_learned_subset(shots, 24)


def current_source() -> dict:
    marker = REPOSITORY / '.muesli-bt-source-revision'
    revision = marker.read_text().strip() if marker.exists() else subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPOSITORY, text=True).strip()
    return {'base_revision': revision, 'files_sha256': {name: sha(ROOT / name) for name in SOURCE_FILES}}


def freeze(output: Path, pilot_path: Path) -> dict:
    assert not output.exists(), 'refuse to overwrite a freeze record'
    protocol = load_protocol()
    assert protocol['status'] == 'frozen_after_engineering_validation'
    pilot_protocol = json.loads((pilot_path / 'protocol.json').read_text())
    assert {k: v for k, v in pilot_protocol.items() if k != 'status'} == {k: v for k, v in protocol.items() if k not in ('status', 'frozen_protocol_sha256')}, 'scientific protocol changed after pilot'
    pilot = json.loads((pilot_path / 'campaign-report.json').read_text())
    assert pilot['status'] == 'passed' and pilot['pilot'] is True
    assert pilot['source']['files_sha256'] == {name: sha(ROOT / name) for name in SOURCE_FILES if name != 'configs/wp12_closed_loop_protocol.json'}, 'controller source changed after pilot'
    value = {'protocol_sha256': sha(PROTOCOL), 'frozen_at_unix_ns': time.time_ns(),
             'source': current_source(), 'pilot_report_sha256': sha(pilot_path / 'campaign-report.json'),
             'planned_policy_orders': protocol['campaign']['policy_orders'], 'planned_episodes': 216}
    write(output, value)
    return value


def run_cohort(protocol: dict, shots, *, policy: str, block_id: int, output: Path,
               acra_root: Path, experiment_root: Path) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    telemetry = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used,memory.total,utilization.gpu', '--format=csv,noheader'], capture_output=True, text=True)
    write(output / 'cohort-environment.json', {'platform': platform.platform(), 'cpu_count': os.cpu_count(), 'gpu_before_provider': telemetry.stdout.strip(), 'gpu_query_returncode': telemetry.returncode, 'exclusive_gpu_claim': False})
    process = None
    stdout = stderr = None
    try:
        process, readiness, stdout, stderr = wp11._start_provider(protocol=protocol,
            acra_root=acra_root, experiment_root=experiment_root, output=output)
        write(output / 'warmup.json', wp11._warm_provider(protocol, readiness))
        spawn = multiprocessing.get_context('spawn')
        with spawn.Manager() as manager:
            ready = manager.Queue()
            start = manager.Event()
            scheduled = manager.Value('q', 0)
            with ProcessPoolExecutor(max_workers=24, mp_context=spawn) as executor:
                futures = [executor.submit(run_episode, index, generated, protocol, readiness,
                    block_id, policy, str(output / 'episodes'), ready, start, scheduled)
                    for index, generated in enumerate(shots, 1)]
                ready_ids = []
                deadline = time.monotonic() + 180
                while len(ready_ids) < 24:
                    try:
                        ready_ids.append(ready.get(timeout=1))
                    except queue.Empty:
                        failures = [f.result() for f in futures if f.done() and not f.result()['completed']]
                        if failures or time.monotonic() > deadline:
                            start.set()
                            raise RuntimeError(f'episode initialisation failed before cohort start: {failures}')
                assert len(set(ready_ids)) == 24
                scheduled.value = time.monotonic_ns() + 500_000_000
                start.set()
                episodes = [future.result(timeout=240) for future in futures]
        write(output / 'cohort-capture.json', {'episodes': episodes, 'policy': policy, 'block_id': block_id})
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        if stdout is not None:
            stdout.close()
        if stderr is not None:
            stderr.close()
    replays = [replay_episode(output / 'episodes' / episode['episode_id'], generated, protocol)
               for episode, generated in zip(episodes, shots)]
    summary = summarise_campaign(episodes, policies=(policy,), expected_shot_ids=[g.shot.shot_id for g in shots],
        expected_blocks=(block_id,), bootstrap_samples=100, control_period_ns=20_000_000)
    report = {'policy': policy, 'block_id': block_id, 'episodes': episodes, 'replays': replays,
              'summary': summary, 'status': 'captured_and_replayed'}
    write(output / 'cohort-report.json', report)
    return report


def gate(summary: dict, episodes: list[dict], protocol: dict) -> list[str]:
    failures = []
    for policy, value in summary['policies'].items():
        if value['incomplete_episodes'] or value['missing_episodes']:
            failures.append(f'{policy}: incomplete or missing episodes')
        if any(ep['errors'] for ep in episodes if ep['policy'] == policy):
            failures.append(f'{policy}: episode errors')
        if any(count for status, count in value['requests']['by_status'].items() if status != 'response'):
            failures.append(f'{policy}: provider response accounting errors')
        if value['requests']['total'] < 24:
            failures.append(f'{policy}: insufficient provider responses')
        if policy == 'invocation_scoped_two_gate' and value['submissions']['obsolete']:
            failures.append(f'{policy}: obsolete submissions')
        overrun_rate = value['timing']['cycle_completion_lateness']['over_budget_rate']
        boundary_p95 = value['timing']['control_boundary_interval']['p95_ms']
        if overrun_rate is None or overrun_rate > protocol['gate']['maximum_cycle_overrun_rate']:
            failures.append(f'{policy}: scheduled-cycle overrun limit')
        if boundary_p95 is None or boundary_p95 > protocol['gate']['maximum_control_boundary_p95_ms']:
            failures.append(f'{policy}: boundary-interval p95 limit')
        if value['submissions']['ambiguous_attempts'] or value['submissions']['unacknowledged_attempts']:
            failures.append(f'{policy}: ambiguous or unacknowledged submission')
    return failures


def run_campaign(args, pilot: bool) -> dict:
    protocol = load_protocol(args.acra_root, args.experiment_root)
    output = args.output.resolve()
    assert not output.exists(), 'refuse to replace existing campaign output'
    output.mkdir(parents=True)
    write(output / 'protocol.json', {k: v for k, v in protocol.items() if k != 'frozen_protocol_sha256'})
    source = current_source()
    if not pilot:
        frozen = json.loads(args.freeze.read_text())
        assert protocol['status'] == 'frozen_after_engineering_validation'
        assert frozen['protocol_sha256'] == sha(PROTOCOL)
        assert frozen['source'] == source, 'source changed after protocol freeze'
        write(output / 'freeze.json', frozen)
    else:
        assert protocol['status'] == 'draft_for_engineering_validation'
    shots = selected_shots(protocol, pilot)
    assert len(shots) == 24
    write(output / 'initial-conditions.json', {'split': 'engineering' if pilot else 'muesli_test',
        'previously_used_in_wp11': not pilot, 'shots': [g.as_dict() for g in shots]})
    cohorts = []
    episodes = []
    order = protocol['campaign']['policy_orders'][:1] if pilot else protocol['campaign']['policy_orders']
    for block_id, policies in enumerate(order, 1):
        for position, policy in enumerate(policies, 1):
            print(f'START block={block_id} position={position} policy={policy}', flush=True)
            name = f'block-{block_id}-cohort-{position}-{policy}'
            cohort = run_cohort(protocol, shots, policy=policy, block_id=block_id, output=output / name,
                acra_root=args.acra_root, experiment_root=args.experiment_root)
            cohorts.append({'path': name, 'policy': policy, 'block_id': block_id})
            episodes.extend(cohort['episodes'])
            # Integrity/timing failure stops before consuming another policy cohort.
            failures = gate(cohort['summary'], cohort['episodes'], protocol)
            print(f'END block={block_id} policy={policy} failures={failures}', flush=True)
            if failures:
                write(output / 'failed-cohort.json', {'failures': failures, 'cohort': name})
                raise RuntimeError(f'cohort gate failed: {failures}')
    summary = summarise_campaign(episodes, expected_shot_ids=[g.shot.shot_id for g in shots],
        expected_blocks=(1,) if pilot else (1, 2, 3), bootstrap_samples=protocol['analysis']['bootstrap_samples'],
        bootstrap_seed=protocol['analysis']['bootstrap_seed'])
    failures = gate(summary, episodes, protocol)
    result = {'status': 'passed' if not failures else 'failed', 'failures': failures,
              'pilot': pilot, 'episode_count': len(episodes), 'cohorts': cohorts,
              'source': {'base_revision': source['base_revision'], 'files_sha256': {k: v for k, v in source['files_sha256'].items() if k != 'configs/wp12_closed_loop_protocol.json'}} if pilot else source,
              'protocol_sha256': sha(PROTOCOL), 'summary': summary,
              'hardware': {'platform': platform.platform(), 'cpu_count': os.cpu_count()},
              'episode_ids': [ep['episode_id'] for ep in episodes]}
    write(output / 'campaign-report.json', result)
    (output / 'report.md').write_text(render_markdown(result))
    # All raw canonical traces, derived reports, protocol and freeze are sealed together.
    hashes = {str(p.relative_to(output)): sha(p) for p in sorted(output.rglob('*')) if p.is_file()}
    write(output / 'artifact-hashes.json', hashes)
    if failures:
        raise RuntimeError(f'campaign gate failed: {failures}')
    print(f'COMPLETE WP12 {"engineering pilot" if pilot else "live comparison"}: {len(episodes)} episodes', flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('check-protocol')
    for name in ('pilot', 'run'):
        sub = subs.add_parser(name)
        sub.add_argument('--acra-root', type=Path, required=True)
        sub.add_argument('--experiment-root', type=Path, required=True)
        sub.add_argument('--output', type=Path, required=True)
        if name == 'run':
            sub.add_argument('--freeze', type=Path, required=True)
    sub = subs.add_parser('freeze')
    sub.add_argument('--output', type=Path, required=True)
    sub.add_argument('--pilot', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'check-protocol':
        load_protocol()
        print('WP12 protocol checks passed')
    elif args.command == 'freeze':
        print(json.dumps(freeze(args.output, args.pilot), indent=2))
    else:
        run_campaign(args, args.command == 'pilot')


if __name__ == '__main__':
    main()
