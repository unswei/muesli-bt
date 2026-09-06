"""Render recorded WP12 analysis without adding statistical claims or results."""

from __future__ import annotations

from typing import Any

POLICY_NAMES = {
    "deadline_only": "Deadline-only",
    "invocation_scoped_admission_only": "Admission-only",
    "invocation_scoped_two_gate": "Two-gate",
}
EFFECT_NAMES = {
    "save_rate_difference_pp": "Save rate (percentage points)",
    "obsolete_submissions_difference_per_episode": "Obsolete submissions per episode",
    "context_obsolete_submissions_difference_per_episode": "Context-obsolete submissions per episode",
    "accepted_model_commands_difference_per_sim_second": "Accepted model commands per simulated second",
    "accepted_model_commands_difference_per_request": "Accepted model commands per request",
    "recovery_occupancy_difference_pp": "Recovery occupancy (percentage points)",
}


def _number(value: int | float | None, decimals: int = 3) -> str:
    if value is None:
        return "unavailable"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{decimals}f}"


def _percent(value: float | None) -> str:
    return "unavailable" if value is None else f"{100 * value:.1f}%"


def _fraction(numerator: int, denominator: int) -> str:
    return f"{numerator}/{denominator}"


def _overruns(timing: dict[str, Any]) -> str:
    return (
        f"{timing['over_budget_count']}/{timing['over_budget_denominator']} "
        f"({_percent(timing['over_budget_rate'])})"
    )


def _save_cell(value: dict[str, Any]) -> str:
    if value["save_rate"] is None:
        return f"{value['saves']} known; {value['completed_episodes']}/{value['scheduled_episodes']} completed"
    return f"{value['saves']}/{value['save_rate_denominator']} ({_percent(value['save_rate'])})"


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


def render_markdown(report: dict[str, Any]) -> str:
    """Return a standalone report from a run_wp12 campaign-report wrapper."""
    summary = report["summary"]
    design = summary["design"]
    primary = summary["primary_comparison"]
    policy_items = list(summary["policies"].items())
    block_count = len(design["blocks"])
    lines = [
        "# wp12 live closed-loop comparison",
        "",
        f"Recorded **{design['recorded_episodes']}/{design['expected_episodes']} episodes** "
        f"from {design['underlying_shots']} initial conditions reused across "
        f"{block_count} replicate block(s) and {len(design['policies'])} policies. "
        f"Report status: **{report.get('status', 'not supplied')}**. "
        f"Study type: {'engineering pilot' if report.get('pilot', False) else 'main campaign'}.",
        "",
        "Each policy applies its own commands and queries its resulting public observations. "
        "A cohort shares one FIFO provider queue; provider, context rule, recovery and "
        "command-duration semantics are held fixed by the frozen protocol. "
        "Repeated initial conditions and replies from a shared queue are not independent trials.",
        "",
        "## policy outcomes and availability",
        "",
    ]
    lines += _table(
        ["Policy", "Saves", "Obsolete submissions: any / context", "Accepted model commands", "Accepted / simulated s", "Accepted / request", "Episodes with accepted command", "Recovery occupancy"],
        [
            [
                POLICY_NAMES.get(policy, policy),
                _save_cell(value),
                f"{value['submissions']['obsolete']} / {value['submissions']['context_obsolete']}",
                str(value["submissions"]["accepted_model_commands"]),
                _number(value["submissions"]["accepted_model_commands_per_sim_second"]),
                _number(value["submissions"]["accepted_model_commands_per_request"]),
                _fraction(value["submissions"]["episodes_with_accepted_model_command"], value["submissions"]["episodes_with_accepted_model_command_denominator"]),
                _percent(value["control"]["source_occupancy"]["recovery"]),
            ]
            for policy, value in policy_items
        ],
    )
    lines += [
        "Obsolete submissions count actual local model-command attempts after any authority "
        "loss. Context-obsolete submissions are the subset with a superseded host context "
        "revision; deadline/source-age expiry with a current context is counted only in “any”. "
        "Gate rejections without a host submission are excluded. Accepted commands count "
        "known host acceptances, separately from action intervals affected by the simulator's "
        "initial action lock. No pending result is treated as an accepted command.",
        "",
    ]
    lines += _table(
        ["Policy", "Simulated seconds", "Model occupancy", "Recovery occupancy", "Hold occupancy", "Control intervals"],
        [
            [POLICY_NAMES.get(policy, policy), _number(value["control"]["sim_seconds"]),
             *(_percent(value["control"]["source_occupancy"][source]) for source in ("model", "recovery", "hold")),
             str(value["control"]["interval_count"])]
            for policy, value in policy_items
        ],
    )
    lines += [
        "Occupancy uses actual applied control durations. Model, recovery and hold are "
        "disjoint and exhaust the simulated-time denominator; the initial action lock "
        "counts as hold. Accepted commands per request use every issued request, including "
        "errors, incomplete requests and replies drained after an episode. Accepted commands "
        "per second use summed simulated control time, not wall-clock campaign duration.",
        "",
        "## results by replicate block",
        "",
    ]
    lines += _table(
        ["Block", "Policy", "Saves", "Obsolete: any / context", "Accepted commands", "Accepted / simulated s", "Recovery occupancy"],
        [
            [str(block["block_id"]), POLICY_NAMES.get(policy, policy), _save_cell(value),
             f"{value['submissions']['obsolete']} / {value['submissions']['context_obsolete']}",
             str(value["submissions"]["accepted_model_commands"]),
             _number(value["submissions"]["accepted_model_commands_per_sim_second"]),
             _percent(value["control"]["source_occupancy"]["recovery"])]
            for block in summary["blocks"] for policy, value in block["policies"].items()
        ],
    )
    lines += ["## primary comparison", "", "All differences are **two-gate minus admission-context-only**.", ""]
    if "effects" in primary:
        lines += _table(
            ["Outcome", "Difference", "Conditional 95% interval", "Defined bootstrap draws"],
            [
                [EFFECT_NAMES.get(name, name), _number(effect["estimate"]),
                 f"[{_number(effect['ci_low'])}, {_number(effect['ci_high'])}]",
                 f"{effect['defined_bootstrap_samples']}/{primary['bootstrap_samples']}"]
                for name, effect in primary["effects"].items()
            ],
        )
        lines += _table(
            ["Block", "Save difference (pp)", "Obsolete difference / episode", "Context-obsolete difference / episode", "Accepted difference / simulated s", "Accepted difference / request", "Recovery difference (pp)"],
            [
                [str(block["block_id"]), *(_number(block[name]) for name in EFFECT_NAMES)]
                for block in primary["blockwise_effects"]
            ],
        )
        lines += [
            f"Intervals use {primary['bootstrap_samples']} percentile-bootstrap draws "
            f"(seed {primary['bootstrap_seed']}) over {primary['paired_shot_clusters']} "
            "underlying shots. Each sampled shot retains every block and policy together. "
            "The intervals condition on the observed provider queues; resampling does not "
            "reconstruct counterfactual queue interactions or estimate between-queue variation. "
            f"Only {block_count} replicate block(s) are available, so the blockwise differences "
            "are reported descriptively. Neither a small difference nor an interval spanning "
            "zero proves equivalent task performance; this is not an equivalence test.",
            "",
        ]
    else:
        lines += [f"Primary comparison unavailable: `{primary['status']}`. No paired interval is reported.", ""]
    lines += ["## completeness and request accounting", ""]
    lines += _table(
        ["Policy", "Completed / scheduled", "Missing", "Incomplete", "Episode errors", "Requests", "Valid responses", "Provider errors", "Invalid outputs", "Transport errors", "Incomplete requests", "Replies after episode"],
        [
            [POLICY_NAMES.get(policy, policy), _fraction(value["completed_episodes"], value["scheduled_episodes"]),
             str(value["missing_episodes"]), str(value["incomplete_episodes"]), str(value["episode_error_count"]),
             str(value["requests"]["total"]),
             *(str(value["requests"]["by_status"][status]) for status in ("response", "provider_error", "invalid_output", "transport_error", "incomplete")),
             str(value["requests"]["response_after_episode"])]
            for policy, value in policy_items
        ],
    )
    lines += _table(
        ["Policy", "Submission attempts", "Known accepted", "Known rejected", "Ambiguous", "Unacknowledged"],
        [
            [POLICY_NAMES.get(policy, policy), *(str(value["submissions"][key]) for key in
              ("attempts", "accepted_model_commands", "rejected_attempts", "ambiguous_attempts", "unacknowledged_attempts"))]
            for policy, value in policy_items
        ],
    )
    lines += [
        "Request-status columns are disjoint and sum to all issued requests. “Replies after "
        "episode” is an overlapping timing category. Missing or incomplete episodes remain "
        "visible and suppress the pooled paired comparison; unknown outcomes are not silently "
        "included as observed losses.",
        "",
        "## timing and denominators",
        "",
    ]
    lines += _table(
        ["Policy", "Work p95 (ms)", "Work above budget", "Boundary p95 (ms)", "Boundary above budget", "Late starts", "Scheduled cycle overruns"],
        [
            [POLICY_NAMES.get(policy, policy), _number(value["timing"]["cycle_work_duration"]["p95_ms"]),
             _overruns(value["timing"]["cycle_work_duration"]),
             _number(value["timing"]["control_boundary_interval"]["p95_ms"]),
             _overruns(value["timing"]["control_boundary_interval"]),
             _overruns(value["timing"]["schedule_lateness"]),
             _overruns(value["timing"]["cycle_completion_lateness"])]
            for policy, value in policy_items
        ],
    )
    lines += [
        "Recorded work budgets: " + ", ".join(
            f"{POLICY_NAMES.get(policy, policy)} {_number(value['timing']['cycle_work_duration']['budget_ms'])} ms"
            for policy, value in policy_items
        ) + ". Recorded boundary budgets: " + ", ".join(
            f"{POLICY_NAMES.get(policy, policy)} {_number(value['timing']['control_boundary_interval']['budget_ms'])} ms"
            for policy, value in policy_items
        ) + ".",
        "",
        "Work duration covers measured work within a cycle; its over-budget denominator is "
        "recorded completed cycles. Boundary intervals run from one cycle start to the next "
        "and exclude the first start in each episode. Start lateness compares the actual "
        "cycle start with its scheduled start. Scheduled cycle overruns count work completion "
        "after the next scheduled start, including the terminal cycle; their denominator is "
        "all recorded completed cycles. Threshold comparisons are strict: equality is within "
        "budget. These quantities have separate numerators and denominators.",
        "",
    ]
    lines += _table(
        ["Policy", "Provider quantity", "Measured requests", "Median (ms)", "p95 (ms)", "Maximum (ms)"],
        [
            [POLICY_NAMES.get(policy, policy), name.replace("_", " "), str(value["sample_count"]),
             _number(value["median_ms"]), _number(value["p95_ms"]), _number(value["maximum_ms"])]
            for policy, group in policy_items for name, value in group["timing"]["provider_latency"].items()
        ],
    )
    lines += [
        "Provider end-to-end latency runs from request creation to client receipt; queue "
        "latency runs from server receipt to inference start; inference latency runs from "
        "server start to finish. Each quantity reports its own number of measured requests, "
        "including late drained replies when available. Unavailable measurements remain "
        "unavailable and are not replaced with zero.",
        "",
    ]
    if report.get("failures"):
        lines += ["## recorded quality failures", "", *(f"- {failure}" for failure in report["failures"]), ""]
    if report.get("protocol_sha256"):
        lines += [f"Frozen protocol SHA-256: `{report['protocol_sha256']}`.", ""]
    return "\n".join(lines)
