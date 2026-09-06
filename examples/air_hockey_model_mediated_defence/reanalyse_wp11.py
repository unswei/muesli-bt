"""Audit the sealed WP11 capture without changing its replay or runtime semantics.

This is a derived numerical ledger, not a new runtime event format. It requires
the original process-isolated campaign and retains each original record hash.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

POLICIES = (
    "deadline_only",
    "invocation_scoped_admission_only",
    "invocation_scoped_two_gate",
)
EXPECTED_INPUT_SHA256 = {
    "capture.json": "656ec912e9457769686cb94e47cdfd1483f716c4c61ed01985a4f5af488fd4aa",
    "authority-replay.json": "7a994ed4131cbd223cbbd4ae93535e8fbf8ce267fd683cafc24b127ddf62fcf5",
    "wp11-report.json": "be50ce38b35b14e8bf6c4b6f6b265fca591a103654e6a34fdc5c1bd8275007af",
    "wp11-protocol.json": "633d395895ddbe0faeaacc4df5a5dcca74dd0d5e3b2af59c4e85d854e76ff4bc",
}


class ReportingError(ValueError):
    """Raw evidence contradicts its identities, decisions or totals."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReportingError(message)


def semantic_sha256(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quantile(values: list[float], probability: float) -> float:
    require(bool(values), "cannot summarise an empty timing sample")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def interval_summary(values_ns: list[int], period_ns: int) -> dict[str, Any]:
    milliseconds = [value / 1_000_000 for value in values_ns]
    count = sum(value > period_ns for value in values_ns)
    return {
        "samples": len(values_ns),
        "minimum_ms": min(milliseconds),
        "median_ms": quantile(milliseconds, 0.5),
        "p95_ms": quantile(milliseconds, 0.95),
        "maximum_ms": max(milliseconds),
        "intervals_exceeding_period": count,
        "fraction_exceeding_period": count / len(values_ns),
    }


def index_unique(rows: list[dict[str, Any]], key: str, label: str) -> dict[str, Any]:
    result = {}
    for row in rows:
        identity = row[key]
        require(identity not in result, f"duplicate {label}: {identity}")
        result[identity] = row
    return result


def check_hash(row: dict[str, Any], field: str) -> None:
    require(
        row[field] == semantic_sha256({key: value for key, value in row.items() if key != field}),
        f"{field} mismatch",
    )


def analyse_timing(capture: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct initial-start/post-step intervals from host monotonic ns.

    The final terminal step is included. The subsequent sleep and response drain
    have no recorded boundary and cannot contribute an interval. The original
    scheduler samples its comparison clock just after the stored boundary; its
    per-cycle comparison timestamps and work durations were not retained.
    """
    workload = capture["workload"]
    period_ns = int(workload["control_period_ms"]) * 1_000_000
    timelines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for boundary in capture["context_timeline"]:
        require(type(boundary["monotonic_ns"]) is int, "boundary clock must be integer nanoseconds")
        timelines[boundary["session_id"]].append(boundary)
    episodes = index_unique(capture["episodes"], "session_id", "episode")
    require(set(timelines) == set(episodes), "episode/timeline coverage mismatch")
    all_values, steady_values, first_values, final_values = [], [], [], []
    scheduled_boundary_late = 0
    per_episode = []
    for session, timeline in sorted(timelines.items()):
        timeline.sort(key=lambda item: item["monotonic_ns"])
        require(len(timeline) >= 3, "episode needs initial, intermediate and terminal boundaries")
        require(timeline[0]["observation_step"] == 0, "missing initial boundary")
        require(not timeline[-1]["episode_active"], "missing terminal boundary")
        require(all(value["episode_active"] for value in timeline[:-1]), "inactive non-terminal boundary")
        intervals = []
        late = 0
        for step, (before, after) in enumerate(zip(timeline, timeline[1:]), start=1):
            require(after["observation_step"] == step, "missing or repeated observation step")
            difference = after["monotonic_ns"] - before["monotonic_ns"]
            require(difference > 0, "non-increasing boundary clock")
            intervals.append(difference)
            late += after["monotonic_ns"] >= timeline[0]["monotonic_ns"] + step * period_ns
        all_values.extend(intervals)
        steady_values.extend(intervals[1:])
        first_values.append(intervals[0])
        final_values.append(intervals[-1])
        scheduled_boundary_late += late
        per_episode.append({"session_id": session, "cycles": len(intervals),
                            "post_step_boundaries_at_or_after_next_scheduled_start": late,
                            "intervals_exceeding_period": sum(value > period_ns for value in intervals)})
    summary = interval_summary(all_values, period_ns)
    require(summary["samples"] == workload["total_cycles"], "cycle/interval denominator mismatch")
    for key in ("minimum_ms", "median_ms", "p95_ms", "maximum_ms"):
        require(math.isclose(summary[key], workload["control_boundary_interval"][key], abs_tol=1e-9),
                f"recorded boundary summary mismatch: {key}")
    reported = workload["cycle_overruns"]
    require(scheduled_boundary_late <= reported <= len(all_values), "impossible scheduled overrun count")
    return {
        "clock": "host monotonic nanoseconds; 1 ms = 1,000,000 ns",
        "period_ms": period_ns / 1_000_000,
        "threshold": "strictly greater than the period for boundary intervals",
        "all_initial_start_and_post_step_intervals": summary,
        "post_step_to_post_step_intervals_excluding_initial": interval_summary(steady_values, period_ns),
        "initial_start_to_first_post_step_intervals": interval_summary(first_values, period_ns),
        "final_terminal_intervals": interval_summary(final_values, period_ns),
        "scheduled_cycle_overruns": {
            "reported_count": reported, "cycles": len(all_values),
            "reported_fraction": reported / len(all_values),
            "boundaries_at_or_after_next_scheduled_start": scheduled_boundary_late,
            "count_reconciled_from_boundary_lower_bound": scheduled_boundary_late == reported,
            "definition": "scheduler clock >= episode start + cycle number * period, sampled after post-step boundary",
            "limitation": "individual scheduler-check clocks and raw cycle work durations were not retained; the stored boundary gives a lower bound on the scheduled overrun count",
        },
        "initial_intervals": len(first_values),
        "boundary_treatment": "includes one initial-start interval per episode and every final terminal step; excludes terminal sleep and pending-response drain",
        "episodes": per_episode,
    }


def audit(capture: dict[str, Any], replay: dict[str, Any], report: dict[str, Any],
          protocol: dict[str, Any]) -> dict[str, Any]:
    """Independently reconstruct every sealed policy decision and disposition."""
    require(replay["capture_sha256"] == semantic_sha256(capture), "capture semantic hash mismatch")
    require(report["capture_file_sha256"] == semantic_sha256(capture), "report capture hash mismatch")
    require(report["replay_file_sha256"] == semantic_sha256(replay), "report replay hash mismatch")
    records = index_unique(capture["provider_records"], "request_id", "provider request")
    require(set(replay["decisions"]) == set(POLICIES), "missing or extra policy")
    decisions = {}
    for policy in POLICIES:
        rows = replay["decisions"][policy]
        decisions[policy] = index_unique(rows, "request_id", "policy request")
        require(set(decisions[policy]) == set(records), "missing or extra policy decision")
        require(replay["policies"][policy]["decision_set_sha256"] == semantic_sha256(rows), "decision set hash mismatch")
    timelines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for boundary in capture["context_timeline"]:
        timelines[boundary["session_id"]].append(boundary)
    for timeline in timelines.values():
        timeline.sort(key=lambda item: item["monotonic_ns"])
    categories, missing_reasons = Counter(), Counter()
    cross_tab: dict[str, Any] = defaultdict(lambda: defaultdict(Counter))
    ledger, missing = [], []
    deadline_ns = int(protocol["authority"]["deadline_ms"]) * 1_000_000
    age_limit = int(protocol["authority"]["source_age_limit_steps"])
    for request_id, record in sorted(records.items()):
        check_hash(record, "record_sha256")
        response = record["response"]
        require(response["ok"] is True, "provider error needs a separately versioned disposition")
        require(response["request_id"] == request_id and response["session_id"] == record["session_id"], "provider identity mismatch")
        action = response["action"]
        require(len(action) == 2 and all(type(value) in (int, float) and math.isfinite(value) and -1 <= value <= 1 for value in action), "invalid provider output")
        require(record["response_sha256"] == semantic_sha256({"action": action, "request_id": request_id}), "response hash mismatch")
        clocks = [record["request_created_monotonic_ns"]] + [response[key] for key in (
            "client_sent_monotonic_ns", "server_received_monotonic_ns", "server_started_monotonic_ns",
            "server_finished_monotonic_ns", "client_received_monotonic_ns")]
        require(all(type(value) is int for value in clocks), "provider clock must be integer nanoseconds")
        require(clocks == sorted(clocks), "provider clock ordering mismatch")
        timeline = timelines[record["session_id"]]
        delivery = response["client_received_monotonic_ns"]
        position = bisect.bisect_left([item["monotonic_ns"] for item in timeline], delivery)
        admission = timeline[position] if position < len(timeline) else None
        dispatch = timeline[position + 1] if position + 1 < len(timeline) else None
        captured = record["captured_context_id"]
        admission_context = admission["context_id"] if admission else None
        dispatch_context = dispatch["context_id"] if dispatch else None
        if admission is not None and admission_context != captured:
            category = "context_changed_before_admission"
        elif admission_context == captured and dispatch is not None and dispatch_context != captured:
            category = "context_changed_after_admission"
        elif captured == admission_context == dispatch_context:
            category = "unchanged_context_control"
        else:
            category = "outside_reported_context_categories"
        categories[category] += 1
        owner_reason = (
            "delivery_after_terminal_boundary" if admission is None else
            "admission_at_terminal_boundary" if not admission["episode_active"] else
            "no_next_dispatch_boundary" if dispatch is None else
            "next_dispatch_boundary_terminal" if not dispatch["episode_active"] else "owner_live"
        )
        timely = delivery - record["request_created_monotonic_ns"] <= deadline_ns
        source_age = admission["observation_step"] - record["source_observation_step"] if admission else age_limit + 1
        common = admission is not None and admission["episode_active"] and timely and source_age <= age_limit
        current_admission, current_dispatch = captured == admission_context, captured == dispatch_context
        live_dispatch = dispatch is not None and dispatch["episode_active"]
        policy_outcomes = {}
        for policy in POLICIES:
            row = decisions[policy][request_id]
            check_hash(row, "decision_sha256")
            admitted = bool(common and (policy == POLICIES[0] or current_admission))
            called = bool(admitted and live_dispatch and (policy != POLICIES[2] or current_dispatch))
            reason = (
                "owner_inactive" if admission is None or not admission["episode_active"] else
                "deadline_exceeded" if not timely else
                "source_too_old" if source_age > age_limit else
                "context_changed_at_admission" if policy != POLICIES[0] and not current_admission else
                "owner_inactive_at_dispatch" if not live_dispatch else
                "context_changed_at_dispatch" if policy == POLICIES[2] and not current_dispatch else "dispatched"
            )
            expected = {
                "policy": policy, "request_id": request_id, "provider_record_sha256": record["record_sha256"],
                "captured_context_id": captured, "admission_context_id": admission_context,
                "dispatch_context_id": dispatch_context, "timely": timely, "source_age_steps": source_age,
                "admitted": admitted, "capability_call": called, "obsolete_admission": admitted and not current_admission,
                "obsolete_dispatch": called and not current_dispatch, "reason": reason,
            }
            require(all(row[key] == value for key, value in expected.items()), f"reconstructed decision mismatch: {request_id}/{policy}")
            cross_tab[category][policy][reason] += 1
            policy_outcomes[policy] = {**expected, "decision_sha256": row["decision_sha256"]}
        entry = {
            "request_id": request_id, "session_id": record["session_id"],
            "provider_record_sha256": record["record_sha256"],
            "context_category": category, "owner_boundary_reason": owner_reason,
            "delivery_monotonic_ns": delivery,
            "admission_monotonic_ns": admission["monotonic_ns"] if admission else None,
            "dispatch_monotonic_ns": dispatch["monotonic_ns"] if dispatch else None,
            "terminal_monotonic_ns": timeline[-1]["monotonic_ns"], "policies": policy_outcomes,
        }
        ledger.append(entry)
        if category == "outside_reported_context_categories" or (category == "unchanged_context_control" and not policy_outcomes[POLICIES[2]]["capability_call"]):
            missing.append(entry)
            missing_reasons[owner_reason] += 1
    require(sum(categories.values()) == len(records), "non-exhaustive context partition")
    require(categories["context_changed_before_admission"] == replay["natural_authority_loss"]["before_admission"], "early context total mismatch")
    require(categories["context_changed_after_admission"] == replay["natural_authority_loss"]["after_admission"], "late context total mismatch")
    for policy in POLICIES:
        rows = list(decisions[policy].values())
        controls = [row for row in rows if row["captured_context_id"] == row["admission_context_id"] == row["dispatch_context_id"]]
        control_calls = sum(row["capability_call"] for row in controls)
        counts = {"records": len(rows), "admissions": sum(row["admitted"] for row in rows),
                  "capability_calls": sum(row["capability_call"] for row in rows),
                  "obsolete_admissions": sum(row["obsolete_admission"] for row in rows),
                  "obsolete_dispatches": sum(row["obsolete_dispatch"] for row in rows),
                  "valid_no_change_controls": len(controls),
                  "valid_no_change_dispatches": control_calls,
                  "valid_no_change_dispatch_rate": control_calls / len(controls) if controls else 0.0}
        for key, value in counts.items():
            require(replay["policies"][policy][key] == value, f"policy total mismatch: {key}")
        require(report["policies"][policy] == replay["policies"][policy], "report policy summary mismatch")
    require(report["provider"] == replay["provider"], "report provider summary mismatch")
    require(report["natural_authority_loss"] == replay["natural_authority_loss"], "report context summary mismatch")
    require(replay["provider"]["responses"] == report["measurements"]["provider_responses"] == len(records), "response total mismatch")
    require(replay["provider"]["errors"] == replay["provider"]["invalid_outputs"] == 0, "provider summary mismatch")
    context_loss = categories["context_changed_before_admission"] + categories["context_changed_after_admission"]
    timing = analyse_timing(capture)
    require(math.isclose(report["measurements"]["cycle_overrun_rate"], timing["scheduled_cycle_overruns"]["reported_fraction"]), "reported overrun rate mismatch")
    return {
        "schema_version": "airhockey.wp11.reporting_audit.v2", "status": "passed",
        "runtime_or_frozen_evidence_changed": False, "provider_outputs": len(records),
        "context_categories": dict(categories),
        "context_loss_availability": {"outputs_losing_context_before_replayed_use": context_loss,
                                      "outputs": len(records), "fraction": context_loss / len(records),
                                      "qualification": "context classification includes terminal-owner exclusions; this is incidence in one recovery-driven shadow capture, not measured model control occupancy"},
        "policies": replay["policies"], "context_category_by_policy_final_reason": cross_tab,
        "previously_unaccounted_outputs": {"count": len(missing), "exact_owner_reasons": dict(missing_reasons), "records": missing},
        "timing": timing, "ledger": ledger,
        "interpretation": "capability calls are hypothetical replay submissions, not accepted physical commands; capture applied only recovery, so model-command frequency and recovery occupancy by counterfactual policy are not observed here",
    }


def render_markdown(result: dict[str, Any]) -> str:
    timing = result["timing"]
    all_intervals = timing["all_initial_start_and_post_step_intervals"]
    steady = timing["post_step_to_post_step_intervals_excluding_initial"]
    scheduled = timing["scheduled_cycle_overruns"]
    missing = result["previously_unaccounted_outputs"]
    lines = ["# wp11 numerical and timing audit", "", f"All {result['provider_outputs']} provider outputs and all three policy replays reconcile with the unchanged sealed capture.", "",
             "| Context category | Outputs |", "| --- | ---: |"]
    lines.extend(f"| {category} | {count} |" for category, count in sorted(result["context_categories"].items()))
    lines += ["", f"The previously missing {missing['count']} outputs have these exact reasons:", ""]
    lines.extend(f"- {reason}: {count}." for reason, count in sorted(missing["exact_owner_reasons"].items()))
    loss = result["context_loss_availability"]
    lines += ["", f"Context authority differs before replayed use for {loss['outputs_losing_context_before_replayed_use']}/{loss['outputs']} outputs ({100 * loss['fraction']:.2f}%). Context classification is independent of final rejection precedence; terminal-owner exclusions occur inside both context-loss groups.", "",
              "## exhaustive context and policy disposition", "", "| Context category | Policy | Final reason | Outputs |", "| --- | --- | --- | ---: |"]
    for category, policies in sorted(result["context_category_by_policy_final_reason"].items()):
        for policy, reasons in sorted(policies.items()):
            lines.extend(f"| {category} | {policy} | {reason} | {count} |" for reason, count in sorted(reasons.items()))
    lines += ["", "## timing denominators", "",
              f"The original p95 is {all_intervals['p95_ms']:.8f} ms over {all_intervals['samples']} intervals from the initial start and subsequent post-step boundaries. Exactly {all_intervals['intervals_exceeding_period']}/{all_intervals['samples']} ({100 * all_intervals['fraction_exceeding_period']:.4f}%) exceed 20 ms.", "",
              f"Excluding the {timing['initial_intervals']} initial-start-to-first-step intervals leaves {steady['samples']} post-step-to-post-step intervals: p95 {steady['p95_ms']:.8f} ms; {steady['intervals_exceeding_period']}/{steady['samples']} ({100 * steady['fraction_exceeding_period']:.4f}%) exceed 20 ms. Every terminal step is included; terminal sleep and response drain are excluded.", "",
              f"The scheduled-cycle overrun count is {scheduled['reported_count']}/{scheduled['cycles']} ({100 * scheduled['reported_fraction']:.4f}%): the scheduler checks whether work completed at or after the next absolute scheduled start. This differs from the duration between consecutive completion boundaries. The raw boundaries independently imply {scheduled['boundaries_at_or_after_next_scheduled_start']} such overruns, matching the retained counter. Individual later scheduler-check clocks and raw work durations were not retained.", "",
              "## interpretation and provenance", "", result["interpretation"], "", "`ledger.json` and `ledger.csv` retain every request identity, provider-record hash and policy-decision hash. `missing-33.csv` enumerates the omitted outputs. Input files retain their original hashes and seals; this is a derived reporting audit, with no runtime change.", ""]
    if "provenance" in result:
        lines += ["| Input file | SHA-256 |", "| --- | --- |"]
        lines.extend(f"| {name} | `{digest}` |" for name, digest in result["provenance"]["input_file_sha256"].items())
    return "\n".join(lines) + "\n"


def write_outputs(output: Path, result: dict[str, Any]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "ledger.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "report.md").write_text(render_markdown(result), encoding="utf-8")
    for name, entries in (("ledger.csv", result["ledger"]),
                          ("missing-33.csv", result["previously_unaccounted_outputs"]["records"])):
        flat_rows = []
        for entry in entries:
            for policy, decision in entry["policies"].items():
                flat_rows.append({**{key: value for key, value in entry.items() if key != "policies"},
                                  "policy": policy, "final_reason": decision["reason"],
                                  "admitted": decision["admitted"], "capability_call": decision["capability_call"],
                                  "decision_sha256": decision["decision_sha256"]})
        with (output / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(flat_rows[0]) if flat_rows else ["request_id"])
            writer.writeheader()
            writer.writerows(flat_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(args.input.resolve() != args.output.resolve() and args.input.resolve() not in args.output.resolve().parents,
            "derived output must be outside the original input directory")
    manifest = dict(line.split("  ", 1)[::-1] for line in (args.input / "sha256sums.txt").read_text().splitlines())
    seal = json.loads((args.input / "wp11-seal.json").read_text())
    require(file_sha256(args.input / "sha256sums.txt") == seal["checksum_manifest_sha256"], "original checksum manifest mismatch")
    for name, expected in manifest.items():
        require(Path(name).name == name, "unexpected path in original checksum manifest")
        require(file_sha256(args.input / name) == expected, f"original manifest entry mismatch: {name}")
    documents = {}
    for name, expected in EXPECTED_INPUT_SHA256.items():
        require(file_sha256(args.input / name) == manifest[name] == expected, f"pinned input hash mismatch: {name}")
        documents[name] = json.loads((args.input / name).read_text())
    result = audit(documents["capture.json"], documents["authority-replay.json"],
                   documents["wp11-report.json"], documents["wp11-protocol.json"])
    result["provenance"] = {
        "input_file_sha256": {**manifest, "sha256sums.txt": file_sha256(args.input / "sha256sums.txt"),
                              "wp11-seal.json": file_sha256(args.input / "wp11-seal.json")},
        "verified_original_manifest_entries": len(manifest),
        "original_checksum_manifest_sha256": seal["checksum_manifest_sha256"],
        "original_seal_file_sha256": file_sha256(args.input / "wp11-seal.json"),
        "capture_source_revision": documents["capture.json"]["muesli_bt_revision"],
        "analysis_source_sha256": file_sha256(Path(__file__)),
        "original_seal_and_campaign_modified": False,
    }
    write_outputs(args.output, result)
    print(json.dumps({"status": result["status"], "outputs": result["provider_outputs"],
                      "missing_outputs": result["previously_unaccounted_outputs"]["exact_owner_reasons"],
                      "timing": result["timing"]}, indent=2))


if __name__ == "__main__":
    main()
