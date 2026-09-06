"""Isolated closed-loop WP12 episode and canonical trace/replay boundary."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any
import json
import copy
import time

from provider.live_dreamer_service import LiveProviderClient, PROTOCOL_VERSION
from run_wp11 import PublicDisplacementContext, SAVE_OUTCOMES
from wp12_controller import SerialPolicyController


def emit(events: list[dict], episode_id: str, step: int, phase: str, **data: Any) -> None:
    events.append({"schema": "mbt.evt.v1", "contract_version": "1.0.0",
                   "type": "tick_audit", "run_id": episode_id,
                   "unix_ms": time.time_ns() // 1_000_000, "seq": len(events) + 1,
                   "tick": step, "data": copy.deepcopy({"phase": phase, **data})})


def environment_for(protocol: dict):
    from airhockey_distill.envs import BlackoutSchedule, DefendShotTrackingLoss, MujocoDirectLaunchBackend
    w = protocol["workload"]
    return DefendShotTrackingLoss(MujocoDirectLaunchBackend(),
        blackout=BlackoutSchedule(start_observation_step=0, length_steps=0),
        timeout_steps=w["timeout_steps"], action_lock_steps=w["action_lock_steps"])


def run_episode(index: int, generated: Any, protocol: dict, readiness: dict,
                block_id: int, policy: str, output: str, ready_queue: Any,
                start_event: Any, shared_start: Any) -> dict:
    episode_id = f"b{block_id}-{policy}-episode-{index:04d}"
    directory = Path(output) / episode_id
    directory.mkdir(parents=True, exist_ok=False)
    env = environment_for(protocol)
    client = None
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wp12-provider-client")
    events: list[dict] = []
    requests: dict[str, dict] = {}
    intervals: list[dict] = []
    errors: list[str] = []
    controller = SerialPolicyController(policy, deadline_ms=protocol["authority"]["deadline_ms"],
                                        source_age_limit_steps=protocol["authority"]["source_age_limit_steps"])
    future = None
    pending_id = None
    completed = False
    outcome = "incomplete"
    generation = 0
    try:
        observation, info = env.reset(shot=generated.shot, seed=protocol["episode_seed"])
        observation = [float(x) for x in observation]
        info = dict(info)
        context = PublicDisplacementContext(episode_id, protocol["context_policy"]["displacement_threshold"])
        context.update(observation)
        client = LiveProviderClient(readiness["host"], int(readiness["port"]), timeout_seconds=120)
        reset = client.reset(episode_id, episode_id + "-reset")
        if not reset.get("ok"):
            raise RuntimeError("provider session reset failed")
        emit(events, episode_id, 0, "episode_initialised", observation=observation,
             context_id=context.context_id, reset_response=reset,
             policy=policy, protocol_sha256=protocol["frozen_protocol_sha256"])
        ready_queue.put(episode_id)
        if not start_event.wait(timeout=180):
            raise TimeoutError("cohort start barrier timed out")
        scheduled_start = int(shared_start.value)
        delay = scheduled_start - time.monotonic_ns()
        if delay > 0:
            time.sleep(delay / 1e9)
        started_ns = time.monotonic_ns()
        previous_boundary = None
        reward = 0.0
        period = protocol["workload"]["control_period_ms"] * 1_000_000
        step = 0
        active = True
        while active:
            cycle_started_ns = time.monotonic_ns()
            delivery = None
            if future is not None and future.done():
                try:
                    delivery = future.result()
                except Exception as exc:
                    delivery = {"request_id": pending_id, "transport_error": str(exc)}
                    errors.append(f"provider transport: {exc}")
                requests[pending_id]["response"] = delivery
                future = None
                pending_id = None
            boundary_ns = time.monotonic_ns()
            locked = bool(info.get("action_locked", step < protocol["workload"]["action_lock_steps"]))
            arguments = dict(observation_step=step, monotonic_ns=boundary_ns,
                current_context_id=context.context_id, public_observation=observation,
                delivery=delivery, episode_active=True, action_locked=locked)
            decision = controller.boundary(**arguments)
            emit(events, episode_id, step, "boundary", arguments=arguments, decision=asdict(decision))
            # A dispatching boundary cannot also issue from its pre-command state.
            if not controller.has_active_request and decision.selected_source != "model":
                generation += 1
                request_id = f"{episode_id}-request-{generation:04d}"
                created_ns = time.monotonic_ns()
                request = dict(protocol_version=PROTOCOL_VERSION, op="infer", request_id=request_id,
                    session_id=episode_id, observation=list(observation), reward=reward, is_first=generation == 1)
                authority = dict(request_id=request_id, generation=generation, created_ns=created_ns,
                    source_observation_step=step, captured_context_id=context.context_id)
                controller.start_request(**authority)
                requests[request_id] = {"provider_request": request, "authority": authority}
                emit(events, episode_id, step, "request_started", authority=authority, provider_request=request)
                pending_id = request_id
                future = executor.submit(client.call, request)
            try:
                next_observation, next_reward, terminated, truncated, next_info = env.step(decision.action)
            except Exception as exc:
                if decision.selected_source == "model":
                    accepted_ns = time.monotonic_ns()
                    controller.record_submission(accepted=False, monotonic_ns=accepted_ns, ambiguous=True)
                    emit(events, episode_id, step, "submission_outcome", accepted=False,
                         monotonic_ns=accepted_ns, ambiguous=True)
                raise RuntimeError(f"simulator step failed: {exc}") from exc
            accepted_ns = time.monotonic_ns()
            if decision.selected_source == "model":
                controller.record_submission(accepted=True, monotonic_ns=accepted_ns)
                emit(events, episode_id, step, "submission_outcome", accepted=True,
                     monotonic_ns=accepted_ns, ambiguous=False)
            next_observation = [float(x) for x in next_observation]
            next_info = dict(next_info)
            context.update(next_observation)
            cycle_finished_ns = time.monotonic_ns()
            interval = dict(sim_duration_ns=period, selected_source=decision.selected_source,
                applied_source=decision.applied_source, work_duration_ns=cycle_finished_ns - cycle_started_ns,
                boundary_interval_ns=None if previous_boundary is None else cycle_started_ns - previous_boundary,
                schedule_lateness_ns=max(0, cycle_started_ns - (scheduled_start + step * period)),
                cycle_completion_lateness_ns=max(0, cycle_finished_ns - (scheduled_start + (step + 1) * period)))
            intervals.append(interval)
            emit(events, episode_id, step, "control_interval", **interval,
                 action=decision.action, observation_before=observation, observation_after=next_observation,
                 reward=float(next_reward), terminated=bool(terminated), truncated=bool(truncated),
                 action_locked=locked, model_request_id=decision.request_id)
            observation, reward, info = next_observation, float(next_reward), next_info
            previous_boundary = cycle_started_ns
            step += 1
            active = not (bool(terminated) or bool(truncated))
            if not active:
                completed = True
                outcome = str(info.get("outcome", "unknown"))
                if outcome not in protocol["analysis"]["known_outcomes"]:
                    raise RuntimeError(f"unrecognised terminal simulator outcome: {outcome}")
                break
            if step >= protocol["workload"]["timeout_steps"]:
                raise RuntimeError("simulator did not terminate at frozen episode limit")
            remaining = scheduled_start + step * period - time.monotonic_ns()
            if remaining > 0:
                time.sleep(remaining / 1e9)
        terminal_args = dict(observation_step=step, monotonic_ns=time.monotonic_ns(),
            current_context_id=context.context_id, public_observation=observation,
            episode_active=False, action_locked=False)
        decision = controller.boundary(**terminal_args)
        emit(events, episode_id, step, "boundary", arguments=terminal_args, decision=asdict(decision))
        if future is not None:
            try:
                delivery = future.result(timeout=120)
            except Exception as exc:
                delivery = {"request_id": pending_id, "transport_error": str(exc)}
                errors.append(f"provider terminal drain: {exc}")
            requests[pending_id]["response"] = delivery
            terminal_args = {**terminal_args, "monotonic_ns": time.monotonic_ns(), "delivery": delivery}
            decision = controller.boundary(**terminal_args)
            emit(events, episode_id, step, "boundary", arguments=terminal_args, decision=asdict(decision))
        terminal_records = controller.request_records
        assert len(terminal_records) == len(requests)
        for record in terminal_records:
            capture = requests[record["request_id"]]
            record.update(capture)
            response = capture.get("response", {})
            if "client_received_monotonic_ns" in response:
                record["latency_ns"] = {
                    "end_to_end": response["client_received_monotonic_ns"] - capture["authority"]["created_ns"],
                    "queue": response["server_started_monotonic_ns"] - response["server_received_monotonic_ns"],
                    "inference": response["server_finished_monotonic_ns"] - response["server_started_monotonic_ns"]}
        result = dict(episode_id=episode_id, block_id=block_id, policy=policy, shot_id=generated.shot.shot_id,
            completed=completed, save=completed and outcome in SAVE_OUTCOMES, outcome=outcome,
            requests=terminal_records, control_intervals=intervals, errors=errors,
            actual_start_monotonic_ns=started_ns, scheduled_start_monotonic_ns=scheduled_start,
            context_revisions=context.number)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        result = dict(episode_id=episode_id, block_id=block_id, policy=policy,
            shot_id=generated.shot.shot_id, completed=False, save=None, outcome="incomplete",
            requests=controller.request_records, control_intervals=intervals, errors=errors)
        emit(events, episode_id, len(intervals), "episode_error", error=str(exc))
    finally:
        executor.shutdown(wait=True, cancel_futures=False)
        if future is not None and pending_id in requests and "response" not in requests[pending_id]:
            try:
                drained = future.result()
            except Exception as exc:
                drained = {"request_id": pending_id, "transport_error": str(exc)}
            requests[pending_id]["response"] = drained
            try:
                terminal_args = dict(observation_step=len(intervals), monotonic_ns=time.monotonic_ns(),
                    current_context_id=context.context_id, public_observation=observation,
                    episode_active=False, action_locked=False, delivery=drained)
                decision = controller.boundary(**terminal_args)
                emit(events, episode_id, len(intervals), "boundary", arguments=terminal_args, decision=asdict(decision))
            except Exception as exc:
                errors.append(f"failed-episode drain accounting: {exc}")
        for record in result["requests"]:
            record.update(requests.get(record["request_id"], {}))
        if not result["completed"]:
            result["requests"] = controller.request_records
            for record in result["requests"]:
                record.update(requests.get(record["request_id"], {}))
        if client is not None:
            client.close()
        env.close()
    (directory / "events.jsonl").write_text("".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in events))
    (directory / "episode.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def replay_episode(directory: Path, generated: Any, protocol: dict) -> dict:
    """Replay each policy's own captured deliveries and requested actions."""
    from jsonschema import Draft202012Validator
    schema = json.loads((Path(__file__).resolve().parents[2] / 'schemas/event_log/v1/mbt.evt.v1.schema.json').read_text())
    validator = Draft202012Validator(schema)
    events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines() if line.strip()]
    result = json.loads((directory / "episode.json").read_text())
    controller = SerialPolicyController(result["policy"], deadline_ms=protocol["authority"]["deadline_ms"],
                                        source_age_limit_steps=protocol["authority"]["source_age_limit_steps"])
    env = environment_for(protocol)
    maximum_error = 0.0
    boundaries = submissions = intervals = 0
    try:
        observation, replay_info = env.reset(shot=generated.shot, seed=protocol["episode_seed"])
        observation = [float(x) for x in observation]
        last_decision = None
        for seq, row in enumerate(events, 1):
            validator.validate(row)
            assert row["seq"] == seq and row["run_id"] == result["episode_id"]
            data = row["data"]
            phase = data["phase"]
            if phase == "request_started":
                assert data["provider_request"]["observation"] == observation
                controller.start_request(**data["authority"])
            elif phase == "boundary":
                assert data["arguments"]["public_observation"] == observation
                last_decision = controller.boundary(**data["arguments"])
                assert asdict(last_decision) == data["decision"]
                boundaries += 1
            elif phase == "submission_outcome":
                controller.record_submission(accepted=data["accepted"], monotonic_ns=data["monotonic_ns"], ambiguous=data["ambiguous"])
                submissions += 1
            elif phase == "control_interval":
                assert last_decision is not None
                assert data["action"] == last_decision.action
                assert data["selected_source"] == last_decision.selected_source
                assert data["applied_source"] == last_decision.applied_source
                assert data["model_request_id"] == last_decision.request_id
                assert data["action_locked"] == bool(replay_info.get("action_locked", intervals < protocol["workload"]["action_lock_steps"]))
                assert data["observation_before"] == observation
                next_obs, reward, terminated, truncated, replay_info = env.step(data["action"])
                maximum_error = max(maximum_error, *(abs(float(a) - float(b)) for a, b in zip(next_obs, data["observation_after"])))
                assert abs(float(reward) - data["reward"]) <= 1e-9
                assert bool(terminated) == data["terminated"] and bool(truncated) == data["truncated"]
                # Use captured float values for exact policy replay after checking physics.
                observation = list(data["observation_after"])
                intervals += 1
        assert maximum_error <= 1e-6
        actual_records = {r["request_id"]: r for r in result["requests"]}
        for replayed in controller.request_records:
            actual = actual_records[replayed["request_id"]]
            assert all(actual[key] == value for key, value in replayed.items())
        assert len(actual_records) == len(controller.request_records)
    finally:
        env.close()
    report = dict(status="passed", canonical_events=len(events), policy_boundaries=boundaries,
                  model_submissions=submissions, control_intervals=intervals,
                  maximum_public_observation_error=maximum_error)
    (directory / "replay-report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
