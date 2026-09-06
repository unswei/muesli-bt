"""Analyse paired WP12 live episodes without treating provider replies as trials.

The runner supplies one record per scheduled block/policy/shot cell. Requests
include every terminal response or error, including replies drained after an
episode. Control intervals identify the action actually applied by the simulator;
the initial simulator action lock therefore contributes to ``hold``, even when
the host selected a model or recovery action.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

POLICIES = (
    "deadline_only",
    "invocation_scoped_admission_only",
    "invocation_scoped_two_gate",
)
REQUEST_STATUSES = (
    "response",
    "provider_error",
    "invalid_output",
    "transport_error",
    "incomplete",
)
APPLIED_SOURCES = ("model", "recovery", "hold")


class WP12AnalysisError(ValueError):
    """An episode record cannot support the advertised metric accounting."""


def _integer(value: Any, label: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise WP12AnalysisError(f"{label} must be an integer")
    if value < (1 if positive else 0):
        raise WP12AnalysisError(f"{label} is outside its allowed range")
    return value


def _boolean(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise WP12AnalysisError(f"{label} must be a Boolean")
    return value


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def _quantile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower, upper = math.floor(position), math.ceil(position)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _duration_summary(values_ns: Sequence[int], budget_ns: int | None = None) -> dict[str, Any]:
    milliseconds = [value / 1_000_000.0 for value in values_ns]
    result: dict[str, Any] = {
        "sample_count": len(values_ns),
        "minimum_ms": min(milliseconds, default=None),
        "median_ms": _quantile(milliseconds, 0.5),
        "p95_ms": _quantile(milliseconds, 0.95),
        "p99_ms": _quantile(milliseconds, 0.99),
        "maximum_ms": max(milliseconds, default=None),
    }
    if budget_ns is not None:
        over = sum(value > budget_ns for value in values_ns)
        result.update(
            budget_ms=budget_ns / 1_000_000.0,
            over_budget_count=over,
            over_budget_denominator=len(values_ns),
            over_budget_rate=_ratio(over, len(values_ns)),
            over_budget_rule="strictly_greater_than_budget",
        )
    return result


def _validate_episode(episode: dict[str, Any]) -> None:
    _integer(episode["block_id"], "block_id", positive=True)
    for field in ("policy", "shot_id", "episode_id"):
        if not isinstance(episode[field], str) or not episode[field]:
            raise WP12AnalysisError(f"{field} must be a non-empty string")
    completed = _boolean(episode["completed"], "completed")
    if completed:
        _boolean(episode["save"], "save")
    elif episode["save"] is not None:
        raise WP12AnalysisError("an incomplete episode must have save=null")
    if not isinstance(episode["errors"], list):
        raise WP12AnalysisError("episode errors must be a list")
    request_ids: set[str] = set()
    for request in episode["requests"]:
        request_id = request["request_id"]
        if not isinstance(request_id, str) or not request_id or request_id in request_ids:
            raise WP12AnalysisError("request identities must be unique within an episode")
        request_ids.add(request_id)
        if request["status"] not in REQUEST_STATUSES:
            raise WP12AnalysisError(f"unknown request status: {request['status']}")
        _boolean(request["response_after_episode"], "response_after_episode")
        accepted = 0
        for submission in request["submission_attempts"]:
            accepted += _boolean(submission["accepted"], "submission accepted")
            _boolean(submission["obsolete"], "submission obsolete")
            context_obsolete = _boolean(submission["context_obsolete"], "submission context obsolete")
            if context_obsolete and not submission["obsolete"]:
                raise WP12AnalysisError("context obsolescence must also count as full authority loss")
            ambiguous = _boolean(submission.get("ambiguous", False), "submission ambiguous")
            acknowledged = _boolean(submission.get("acknowledged", True), "submission acknowledged")
            if ambiguous and submission["accepted"]:
                raise WP12AnalysisError("ambiguous submission cannot be a known accepted command")
            if submission["accepted"] and not acknowledged:
                raise WP12AnalysisError("a known accepted command requires acknowledgement")
        if accepted > 1:
            raise WP12AnalysisError("more than one accepted model command for a request identity")
        if request["submission_attempts"] and request["status"] != "response":
            raise WP12AnalysisError("a submission requires a valid provider response")
        for name, value in request.get("latency_ns", {}).items():
            if name not in ("end_to_end", "queue", "inference"):
                raise WP12AnalysisError(f"unknown latency quantity: {name}")
            _integer(value, f"{name} latency")
    for interval in episode["control_intervals"]:
        _integer(interval["sim_duration_ns"], "simulation interval", positive=True)
        if interval["applied_source"] not in APPLIED_SOURCES:
            raise WP12AnalysisError(f"unknown applied action source: {interval['applied_source']}")
        _integer(interval["work_duration_ns"], "work duration")
        _integer(interval["schedule_lateness_ns"], "schedule lateness")
        _integer(interval["cycle_completion_lateness_ns"], "cycle completion lateness")
        if interval.get("boundary_interval_ns") is not None:
            _integer(interval["boundary_interval_ns"], "boundary interval", positive=True)


def _totals(episodes: Sequence[dict[str, Any]]) -> dict[str, Any]:
    requests = [request for episode in episodes for request in episode["requests"]]
    intervals = [interval for episode in episodes for interval in episode["control_intervals"]]
    attempts = [submission for request in requests for submission in request["submission_attempts"]]
    accepted = sum(submission["accepted"] for submission in attempts)
    durations = {
        source: sum(interval["sim_duration_ns"] for interval in intervals if interval["applied_source"] == source)
        for source in APPLIED_SOURCES
    }
    return {
        "episodes": len(episodes),
        "completed": sum(episode["completed"] for episode in episodes),
        "saves": sum(episode["save"] is True for episode in episodes),
        "requests": len(requests),
        "submission_attempts": len(attempts),
        "accepted_model_commands": accepted,
        "obsolete_submissions": sum(submission["obsolete"] for submission in attempts),
        "context_obsolete_submissions": sum(submission["context_obsolete"] for submission in attempts),
        "non_context_obsolete_submissions": sum(submission["obsolete"] and not submission["context_obsolete"] for submission in attempts),
        "accepted_obsolete_model_commands": sum(submission["accepted"] and submission["obsolete"] for submission in attempts),
        "sim_duration_ns": sum(durations.values()),
        "source_duration_ns": durations,
    }


def _group_summary(episodes: Sequence[dict[str, Any]], expected_episodes: int, control_period_ns: int) -> dict[str, Any]:
    totals = _totals(episodes)
    requests = [request for episode in episodes for request in episode["requests"]]
    intervals = [interval for episode in episodes for interval in episode["control_intervals"]]
    attempts = [submission for request in requests for submission in request["submission_attempts"]]
    statuses = Counter(request["status"] for request in requests)
    seconds = totals["sim_duration_ns"] / 1_000_000_000.0
    accepted_episodes = sum(
        any(submission["accepted"] for request in episode["requests"] for submission in request["submission_attempts"])
        for episode in episodes
    )
    complete = totals["completed"] == expected_episodes and len(episodes) == expected_episodes
    return {
        "scheduled_episodes": expected_episodes,
        "recorded_episodes": len(episodes),
        "completed_episodes": totals["completed"],
        "incomplete_episodes": len(episodes) - totals["completed"],
        "missing_episodes": expected_episodes - len(episodes),
        "saves": totals["saves"],
        "save_rate": _ratio(totals["saves"], expected_episodes) if complete else None,
        "save_rate_denominator": expected_episodes,
        "completed_episode_save_rate": _ratio(totals["saves"], totals["completed"]),
        "outcomes": dict(sorted(Counter(str(episode.get("outcome", "unknown")) for episode in episodes).items())),
        "requests": {
            "total": len(requests),
            "by_status": {status: statuses[status] for status in REQUEST_STATUSES},
            "response_after_episode": sum(request["response_after_episode"] for request in requests),
            "admission_decisions": dict(sorted(Counter(str(request.get("admission_decision", "none")) for request in requests).items())),
            "dispatch_decisions": dict(sorted(Counter(str(request.get("dispatch_decision", "none")) for request in requests).items())),
        },
        "submissions": {
            "attempts": totals["submission_attempts"],
            "rejected_attempts": sum(submission.get("acknowledged", True) and not submission.get("ambiguous", False) and not submission["accepted"] for submission in attempts),
            "ambiguous_attempts": sum(submission.get("ambiguous", False) for submission in attempts),
            "unacknowledged_attempts": sum(not submission.get("acknowledged", True) and not submission.get("ambiguous", False) for submission in attempts),
            "obsolete": totals["obsolete_submissions"],
            "context_obsolete": totals["context_obsolete_submissions"],
            "obsolete_with_current_context": totals["non_context_obsolete_submissions"],
            "authority_failure_flags": dict(sorted(Counter(reason for submission in attempts for reason in submission.get("authority_failures", [])).items())),
            "authority_failure_flags_can_overlap": True,
            "obsolete_per_attempt": _ratio(totals["obsolete_submissions"], totals["submission_attempts"]),
            "accepted_model_commands": totals["accepted_model_commands"],
            "accepted_obsolete_model_commands": totals["accepted_obsolete_model_commands"],
            "accepted_model_commands_per_sim_second": _ratio(totals["accepted_model_commands"], seconds),
            "accepted_model_commands_per_request": _ratio(totals["accepted_model_commands"], len(requests)),
            "episodes_with_accepted_model_command": accepted_episodes,
            "episodes_with_accepted_model_command_denominator": len(episodes),
            "episodes_with_accepted_model_command_fraction": _ratio(accepted_episodes, len(episodes)),
        },
        "control": {
            "interval_count": len(intervals),
            "sim_seconds": seconds,
            "source_seconds": {source: duration / 1_000_000_000.0 for source, duration in totals["source_duration_ns"].items()},
            "source_occupancy": {source: _ratio(duration, totals["sim_duration_ns"]) for source, duration in totals["source_duration_ns"].items()},
            "occupancy_denominator": "sum_of_completed_simulator_control_interval_durations",
            "initial_action_lock_source": "hold",
            "accepted_commands_are_not_required_to_have_an_effective_model_interval": True,
        },
        "timing": {
            "cycle_work_duration": _duration_summary([interval["work_duration_ns"] for interval in intervals], control_period_ns),
            "control_boundary_interval": _duration_summary([interval["boundary_interval_ns"] for interval in intervals if interval.get("boundary_interval_ns") is not None], control_period_ns),
            "schedule_lateness": _duration_summary([interval["schedule_lateness_ns"] for interval in intervals], 0),
            "cycle_completion_lateness": _duration_summary([interval["cycle_completion_lateness_ns"] for interval in intervals], 0),
            "provider_latency": {
                name: _duration_summary([request["latency_ns"][name] for request in requests if name in request.get("latency_ns", {})])
                for name in ("end_to_end", "queue", "inference")
            },
        },
        "episode_error_count": sum(len(episode["errors"]) for episode in episodes),
        "episodes_with_errors": sum(bool(episode["errors"]) for episode in episodes),
    }


def _difference_totals(treatment: dict[str, Any], comparator: dict[str, Any]) -> dict[str, float | None]:
    def values(totals: dict[str, Any]) -> dict[str, float | None]:
        return {
            "save_rate_difference_pp": 100.0 * totals["saves"] / totals["episodes"],
            "obsolete_submissions_difference_per_episode": totals["obsolete_submissions"] / totals["episodes"],
            "context_obsolete_submissions_difference_per_episode": totals["context_obsolete_submissions"] / totals["episodes"],
            "accepted_model_commands_difference_per_sim_second": _ratio(totals["accepted_model_commands"], totals["sim_duration_ns"] / 1_000_000_000.0),
            "accepted_model_commands_difference_per_request": _ratio(totals["accepted_model_commands"], totals["requests"]),
            "recovery_occupancy_difference_pp": _ratio(100.0 * totals["source_duration_ns"]["recovery"], totals["sim_duration_ns"]),
        }
    left, right = values(treatment), values(comparator)
    return {name: left[name] - right[name] if left[name] is not None and right[name] is not None else None for name in left}


def _difference(treatment: Sequence[dict[str, Any]], comparator: Sequence[dict[str, Any]]) -> dict[str, float | None]:
    return _difference_totals(_totals(treatment), _totals(comparator))


def _pool_totals(groups: Sequence[dict[str, Any]]) -> dict[str, Any]:
    pooled = {key: sum(group[key] for group in groups) for key in groups[0] if key != "source_duration_ns"}
    pooled["source_duration_ns"] = {source: sum(group["source_duration_ns"][source] for group in groups) for source in APPLIED_SOURCES}
    return pooled


def summarise_campaign(
    episodes: Iterable[dict[str, Any]],
    *,
    expected_shot_ids: Sequence[str],
    expected_blocks: Sequence[int] = (1, 2, 3),
    policies: Sequence[str] = POLICIES,
    bootstrap_samples: int = 10000,
    bootstrap_seed: int = 6312,
    control_period_ns: int = 20_000_000,
) -> dict[str, Any]:
    """Return blockwise results and a conditional paired shot-cluster interval.

    Bootstrap draws select an underlying shot and retain all its blocks and
    policies together. They condition on the observed provider queues and do not
    model the queue that would arise after resampling shots. Missing/incomplete
    episode cells suppress the pooled comparison; their counts remain visible.
    """
    rows = list(episodes)
    shots, blocks, policy_order = tuple(expected_shot_ids), tuple(expected_blocks), tuple(policies)
    if not shots or len(set(shots)) != len(shots) or not all(isinstance(shot, str) and shot for shot in shots):
        raise WP12AnalysisError("expected shot identities must be non-empty and unique")
    if not blocks or len(set(blocks)) != len(blocks):
        raise WP12AnalysisError("expected blocks must be non-empty and unique")
    for block in blocks:
        _integer(block, "expected block", positive=True)
    if not policy_order or not set(policy_order).issubset(POLICIES) or len(set(policy_order)) != len(policy_order):
        raise WP12AnalysisError("policies must be a non-empty unique subset of the frozen authority policies")
    _integer(bootstrap_samples, "bootstrap_samples", positive=True)
    _integer(control_period_ns, "control_period_ns", positive=True)
    expected_cells = {(block, policy, shot) for block in blocks for policy in policy_order for shot in shots}
    cells: dict[tuple[int, str, str], dict[str, Any]] = {}
    episode_ids: set[str] = set()
    for episode in rows:
        _validate_episode(episode)
        cell = (episode["block_id"], episode["policy"], episode["shot_id"])
        if cell not in expected_cells:
            raise WP12AnalysisError(f"episode is outside the frozen design: {cell}")
        if cell in cells or episode["episode_id"] in episode_ids:
            raise WP12AnalysisError("duplicate block/policy/shot cell or episode identity")
        cells[cell] = episode
        episode_ids.add(episode["episode_id"])
    missing = sorted(expected_cells - cells.keys())
    incomplete = sorted(cell for cell, episode in cells.items() if not episode["completed"])
    block_summaries = [
        {
            "block_id": block,
            "policies": {
                policy: _group_summary([episode for episode in rows if episode["block_id"] == block and episode["policy"] == policy], len(shots), control_period_ns)
                for policy in policy_order
            },
        }
        for block in blocks
    ]
    comparators_present = {POLICIES[1], POLICIES[2]}.issubset(policy_order)
    primary: dict[str, Any] = {
        "treatment": POLICIES[2],
        "comparator": POLICIES[1],
        "difference_direction": "two_gate_minus_admission_only",
        "status": "not_requested" if not comparators_present else "incomplete_design" if missing or incomplete else "complete",
        "resampling_unit": "underlying_shot_with_all_blocks_and_policies_retained_together",
        "independent_response_trials": False,
        "bootstrap_samples": bootstrap_samples,
        "bootstrap_seed": bootstrap_seed,
        "confidence_level": 0.95,
        "interval_method": "percentile_paired_shot_cluster_bootstrap_conditional_on_observed_provider_queues",
        "interpretation": "Descriptive paired comparison conditional on these shared provider queues and selected shots. The bootstrap does not estimate between-queue variation or the outcome of rescheduling a resampled queue. It is not an equivalence test.",
    }
    if comparators_present and not missing and not incomplete:
        treatment = [cells[block, POLICIES[2], shot] for shot in shots for block in blocks]
        comparator = [cells[block, POLICIES[1], shot] for shot in shots for block in blocks]
        estimates = _difference(treatment, comparator)
        samples: dict[str, list[float]] = {name: [] for name in estimates}
        shot_totals = {
            (policy, shot): _totals([cells[block, policy, shot] for block in blocks])
            for policy in policy_order for shot in shots
        }
        random_source = random.Random(bootstrap_seed)
        for _ in range(bootstrap_samples):
            selected = random_source.choices(shots, k=len(shots))
            differences = _difference_totals(
                _pool_totals([shot_totals[POLICIES[2], shot] for shot in selected]),
                _pool_totals([shot_totals[POLICIES[1], shot] for shot in selected]),
            )
            for name, difference in differences.items():
                if difference is not None:
                    samples[name].append(difference)
        primary["paired_shot_clusters"] = len(shots)
        primary["paired_episode_cells"] = len(shots) * len(blocks)
        primary["effects"] = {
            name: {
                "estimate": estimate,
                "ci_low": _quantile(samples[name], 0.025),
                "ci_high": _quantile(samples[name], 0.975),
                "defined_bootstrap_samples": len(samples[name]),
            }
            for name, estimate in estimates.items()
        }
        block_differences = [
            {
                "block_id": block,
                **_difference(
                    [cells[block, POLICIES[2], shot] for shot in shots],
                    [cells[block, POLICIES[1], shot] for shot in shots],
                ),
            }
            for block in blocks
        ]
        primary["blockwise_effects"] = block_differences
        primary["between_block_variation"] = {
            name: {
                "minimum": min(values, default=None),
                "maximum": max(values, default=None),
                "block_count": len(values),
            }
            for name in estimates
            for values in [[row[name] for row in block_differences if row[name] is not None]]
        }
    return {
        "schema_version": "airhockey.wp12.analysis.v1",
        "design": {
            "expected_episodes": len(expected_cells),
            "recorded_episodes": len(rows),
            "underlying_shots": len(shots),
            "blocks": list(blocks),
            "policies": list(policy_order),
            "missing_cells": [list(cell) for cell in missing],
            "incomplete_cells": [list(cell) for cell in incomplete],
            "complete": not missing and not incomplete,
        },
        "policies": {
            policy: _group_summary([episode for episode in rows if episode["policy"] == policy], len(shots) * len(blocks), control_period_ns)
            for policy in policy_order
        },
        "blocks": block_summaries,
        "primary_comparison": primary,
        "metric_definitions": {
            "obsolete_submissions": "Actual local model-command submission attempts whose request no longer satisfies the full authority contract at submission; admission/dispatch rejections without a host call are excluded.",
            "context_obsolete_submissions": "Subset of obsolete submissions whose captured context revision differs from the latest host-published revision. Obsolete submissions with current context are reported separately; deadline/source-age loss is not labelled context loss.",
            "accepted_model_commands": "Host-accepted model submissions, at most one per request identity, counted separately from simulator intervals in which the model action took effect.",
            "accepted_model_commands_per_request": "Accepted model commands divided by all issued requests, including errors, incomplete requests and replies after episode termination.",
            "accepted_model_commands_per_sim_second": "Accepted model commands divided by summed completed simulator interval durations across the selected episodes.",
            "recovery_occupancy": "Duration of actual recovery control divided by total completed simulator control duration; disjoint model, recovery and hold durations exhaust the denominator.",
            "cycle_work_duration": "Wall-clock work within one control cycle; over-budget fraction uses recorded work durations as its denominator.",
            "control_boundary_interval": "Wall-clock distance between successive cycle-start boundaries; sample count excludes a first boundary without a predecessor. Its over-budget fraction has its own denominator.",
            "schedule_lateness": "Non-negative cycle-start lateness relative to the wall-clock schedule, with zero meaning on time; positive-lateness fraction has recorded cycles as its denominator.",
            "cycle_completion_lateness": "Non-negative cycle work completion lateness relative to the scheduled start of the next cycle. Positive-lateness fraction is the scheduled-cycle-overrun rate; its denominator is all recorded completed cycles, including the terminal cycle.",
            "provider_latency": "End-to-end runs from request creation to response receipt, queue from server receipt to inference start, inference from server start to finish; each reports the number of measured requests, including drained late replies when available.",
        },
    }
