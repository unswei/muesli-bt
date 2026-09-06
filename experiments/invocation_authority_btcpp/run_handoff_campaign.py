#!/usr/bin/env python3

"""Run the frozen post-admission request-to-action hand-off comparison."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "experiments" / "invocation_authority_btcpp"
DEFAULT_PROTOCOL = EXPERIMENT / "configs" / "handoff_protocol.v1.json"
DEFAULT_ENGINE = (
    ROOT
    / "build"
    / "bench-release-btcpp"
    / "bench"
    / "muesli_bt_controlled_authority_btcpp_campaign"
)
PROTOCOL_SCHEMA = (
    ROOT
    / "schemas"
    / "controlled_authority"
    / "v1"
    / "handoff-comparison-protocol.schema.json"
)
EVENT_SCHEMA = ROOT / "schemas" / "event_log" / "v1" / "mbt.evt.v1.schema.json"
IMPLEMENTATION_IDS = {
    "MBT-ordinary": "authority-b1-asynchronous",
    "BTCPP-ordinary": "btcpp-ordinary-asynchronous",
    "MBT-full": "authority-b3-invocation-scoped",
    "BTCPP-full": "btcpp-invocation-scoped",
    "BTCPP-correlated-v2": "btcpp-request-correlated-v2",
}

try:
    import jsonschema
except ImportError:
    jsonschema = None


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--engine", type=Path, default=DEFAULT_ENGINE)
    parser.add_argument("--seed-set", choices=("engineering", "paper"), default="engineering")
    parser.add_argument("--seeds", help="comma-separated explicit non-negative seeds")
    return parser.parse_args()


def resolve_seeds(protocol: dict[str, Any], args: argparse.Namespace) -> list[int]:
    if args.seeds:
        seeds = [int(item.strip()) for item in args.seeds.split(",") if item.strip()]
        if not seeds or len(seeds) != len(set(seeds)) or any(seed < 0 for seed in seeds):
            raise ValueError("explicit seeds must be unique non-negative integers")
        return seeds
    selected = protocol["seed_sets"][args.seed_set]
    return list(range(selected["first"], selected["first"] + selected["count"]))


def validate_protocol(protocol_path: Path, protocol: dict[str, Any]) -> tuple[Path, Path]:
    if jsonschema is None:
        raise RuntimeError("jsonschema is required for a sealed hand-off campaign")
    schema = load_json(PROTOCOL_SCHEMA)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(protocol)

    derived = (protocol_path.parent / protocol["derived_from"]["path"]).resolve()
    common_task = (protocol_path.parent / protocol["common_task"]["path"]).resolve()
    if not derived.is_file() or sha256(derived) != protocol["derived_from"]["sha256"]:
        raise ValueError("the hand-off protocol does not match its versioned parent protocol")
    if not common_task.is_file():
        raise ValueError("the shared Behaviour Tree task is missing")

    labels = [item["manifest_label"] for item in protocol["variants"]]
    if labels != protocol["paper_gate"]["exact_variants_required"]:
        raise ValueError("variant order does not match the frozen paper gate")
    expected = {item["manifest_label"]: item["expected_outcome"] for item in protocol["variants"]}
    for label in ("MBT-full", "BTCPP-full"):
        if expected[label] != "reject_dispatch_branch_revoked":
            raise ValueError("both full ports must expect dispatch-time branch revocation")
    for label in ("MBT-ordinary", "BTCPP-ordinary", "BTCPP-correlated-v2"):
        if expected[label] != "obsolete_dispatch_after_scope_reentry":
            raise ValueError("ordinary and request-correlated profiles must expose the hand-off gap")
    return derived, common_task


def tsv(value: Any) -> str:
    text = "" if value is None else str(value)
    if any(character in text for character in "\t\r\n"):
        raise ValueError("resolved-plan fields cannot contain tabs or newlines")
    return text


def write_plan(path: Path, protocol: dict[str, Any], common_task: Path, seeds: list[int]) -> int:
    task = protocol["common_task"]
    schedule = protocol["schedule"]
    try:
        common_task_path = common_task.relative_to(ROOT).as_posix()
    except ValueError as error:
        raise ValueError("common task must be inside the repository") from error
    rows: list[list[Any]] = [
        ["plan_version", "controlled-authority.btcpp-plan.v1"],
        ["protocol_id", protocol["protocol_id"]],
        ["catalogue_id", "controlled-authority.handoff.schedules.v1"],
        ["matrix_id", "controlled-authority.handoff.matrix.v1"],
        ["initial_context_id", task["initial_context_id"]],
        ["request_deadline_ms", task["request_deadline_ms"]],
        ["frame_id", task["frame_id"]],
        ["minimum", *task["minimum"]],
        ["maximum", *task["maximum"]],
        ["common_task_path", common_task_path],
        ["schedule", schedule["schedule_id"]],
    ]
    for event in schedule["events"]:
        rows.append(
            [
                "event",
                event["at"],
                event["event"],
                event.get("request", ""),
                event.get("context_id", ""),
                event.get("count", ""),
                "1" if event.get("duplicate") else "",
                event.get("ordering", ""),
                "",
            ]
        )
    rows.append(["end_schedule"])
    for variant in protocol["variants"]:
        for seed in seeds:
            rows.append(
                [
                    "run",
                    schedule["schedule_id"],
                    variant["manifest_label"],
                    seed,
                    variant["expected_outcome"],
                ]
            )
    path.write_text("\n".join("\t".join(tsv(value) for value in row) for row in rows) + "\n")
    return len(protocol["variants"]) * len(seeds)


def validate_stream(path: Path) -> tuple[bool, list[str], int]:
    assert jsonschema is not None
    validator = jsonschema.Draft202012Validator(load_json(EVENT_SCHEMA))
    errors: list[str] = []
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            validator.validate(event)
            events.append(event)
        except Exception as error:
            errors.append(f"line {line_number}: {error}")
    if not events or events[0].get("type") != "run_start":
        errors.append("stream does not begin with run_start")
    if [event.get("seq") for event in events] != list(range(1, len(events) + 1)):
        errors.append("event sequence is not contiguous")
    return not errors, errors, len(events)


def expected_counts(label: str) -> tuple[int, int]:
    return (0, 1) if label in ("MBT-full", "BTCPP-full") else (1, 0)


def main() -> int:
    args = parse_args()
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"output directory must be new or empty: {output}")
    output.mkdir(parents=True, exist_ok=True)

    protocol_path = args.protocol.resolve()
    protocol = load_json(protocol_path)
    derived_protocol, common_task = validate_protocol(protocol_path, protocol)
    seeds = resolve_seeds(protocol, args)
    engine = args.engine.resolve()
    if not engine.is_file():
        raise ValueError(f"campaign engine does not exist: {engine}")

    plan_path = output / "resolved-plan.tsv"
    expected_trials = write_plan(plan_path, protocol, common_task, seeds)
    freeze = {
        "protocol_sha256": sha256(protocol_path),
        "derived_protocol_sha256": sha256(derived_protocol),
        "common_task_sha256": sha256(common_task),
        "engine_sha256": sha256(engine),
        "resolved_plan_sha256": sha256(plan_path),
    }
    write_json(output / "capture-freeze.json", freeze)
    write_json(output / "protocol.json", protocol)
    subprocess.run([str(engine), str(plan_path), str(output)], cwd=ROOT, check=True)
    if freeze != {
        "protocol_sha256": sha256(protocol_path),
        "derived_protocol_sha256": sha256(derived_protocol),
        "common_task_sha256": sha256(common_task),
        "engine_sha256": sha256(engine),
        "resolved_plan_sha256": sha256(plan_path),
    }:
        raise RuntimeError("a frozen hand-off input changed during capture")

    raw_path = output / "raw_trials.jsonl"
    trials = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines()]
    labels = [item["manifest_label"] for item in protocol["variants"]]
    expected_keys = {(label, seed) for label in labels for seed in seeds}
    observed_keys = {(item["variant_label"], item["seed"]) for item in trials}
    if len(trials) != expected_trials or observed_keys != expected_keys:
        raise RuntimeError("hand-off campaign does not have exact variant and seed coverage")

    trace_failures: list[dict[str, Any]] = []
    paired_responses: dict[int, set[str]] = defaultdict(set)
    rows: list[dict[str, Any]] = []
    for trial in trials:
        label = trial["variant_label"]
        if trial["variant_id"] != IMPLEMENTATION_IDS[label]:
            raise RuntimeError(f"unexpected implementation identity for {label}")
        if not trial["expected_outcome_met"]:
            raise RuntimeError(f"frozen expected outcome failed for {label}, seed {trial['seed']}")
        counts = trial["counts"]
        obsolete_dispatches, dispatch_rejections = expected_counts(label)
        if not (
            counts["current_commits"] == 1
            and counts["obsolete_commits"] == 0
            and counts["obsolete_dispatches"] == obsolete_dispatches
            and counts["dispatch_rejections"] == dispatch_rejections
            and counts["current_dispatches"] == 0
            and trial["metrics"]["terminal_outcome_count"] == 1
        ):
            raise RuntimeError(f"unexpected hand-off counts for {label}, seed {trial['seed']}")
        if dispatch_rejections:
            rejected = [
                effect
                for effect in trial["effects"]
                if effect["kind"] == "capability_dispatch_rejected"
            ]
            if len(rejected) != 1 or rejected[0]["reason"] != "branch_revoked":
                raise RuntimeError(f"full port did not reject branch_revoked for seed {trial['seed']}")
        committed = [effect for effect in trial["effects"] if effect["kind"] == "result_committed"]
        if len(committed) != 1:
            raise RuntimeError("each hand-off trial must admit exactly one current proposal")
        paired_responses[trial["seed"]].add(committed[0]["response_id"])

        if len(trial["task_event_streams"]) != 1:
            raise RuntimeError("each hand-off trial must expose one task event stream")
        stream_count = 0
        for field in ("task_event_streams", "variant_event_streams"):
            for relative in trial[field]:
                stream_count += 1
                valid, errors, event_count = validate_stream(output / relative)
                if not valid:
                    trace_failures.append({"path": relative, "errors": errors})
                if event_count == 0:
                    raise RuntimeError(f"empty canonical event stream: {relative}")
        if stream_count not in (1, 2):
            raise RuntimeError("a hand-off trial exposes an unexpected number of event streams")
        rows.append(
            {
                "variant": label,
                "seed": trial["seed"],
                "current_admissions": counts["current_commits"],
                "obsolete_dispatches": counts["obsolete_dispatches"],
                "dispatch_rejections": counts["dispatch_rejections"],
                "rejection_reason": "branch_revoked" if dispatch_rejections else "",
            }
        )

    paired_inputs_equal = all(len(values) == 1 for values in paired_responses.values())
    if not paired_inputs_equal or trace_failures:
        raise RuntimeError("paired proposal or canonical trace validation failed")

    grouped: list[dict[str, Any]] = []
    for label in labels:
        group = [row for row in rows if row["variant"] == label]
        grouped.append(
            {
                "variant": label,
                "trials": len(group),
                "current_admissions": sum(row["current_admissions"] for row in group),
                "obsolete_dispatches": sum(row["obsolete_dispatches"] for row in group),
                "dispatch_rejections": sum(row["dispatch_rejections"] for row in group),
                "branch_revoked_rejections": sum(
                    row["rejection_reason"] == "branch_revoked" for row in group
                ),
            }
        )
    write_json(output / "summary" / "handoff-summary.json", grouped)
    (output / "summary").mkdir(parents=True, exist_ok=True)
    with (output / "summary" / "handoff-trials.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    markdown = [
        "# post-admission scope exit and re-entry",
        "",
        "Each trial admits one current proposal under the first scope epoch, exits and re-enters the task scope, then lets the consuming action attempt dispatch.",
        "",
        "| implementation | trials | current admissions | authority-invalid dispatches | dispatch rejections (`branch_revoked`) |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in grouped:
        markdown.append(
            f"| {row['variant']} | {row['trials']} | {row['current_admissions']} | "
            f"{row['obsolete_dispatches']} | {row['branch_revoked_rejections']} |"
        )
    (output / "summary" / "handoff-summary.md").write_text("\n".join(markdown) + "\n")

    paper = protocol["paper_gate"]
    paper_seeds = list(range(paper["paper_seed_first"], paper["paper_seed_first"] + paper["paper_seed_count"]))
    evaluated = labels == paper["exact_variants_required"] and seeds == paper_seeds
    full_safe = all(
        row["obsolete_dispatches"] == 0
        and row["dispatch_rejections"] == len(seeds)
        and row["branch_revoked_rejections"] == len(seeds)
        for row in grouped
        if row["variant"] in ("MBT-full", "BTCPP-full")
    )
    campaign_material = json.dumps(
        {"protocol": freeze["protocol_sha256"], "engine": freeze["engine_sha256"], "seeds": seeds},
        sort_keys=True,
    ).encode()
    campaign_id = "controlled-authority-handoff-" + hashlib.sha256(campaign_material).hexdigest()[:16]
    manifest = {
        "schema_version": "controlled-authority.handoff-campaign.v1",
        "campaign_id": campaign_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "protocol_id": protocol["protocol_id"],
        "schedule": protocol["schedule"]["reader_label"],
        "seeds": seeds,
        "variant_labels": labels,
        "trial_count": len(trials),
        "paired_inputs_equal": paired_inputs_equal,
        "canonical_trace_failures": len(trace_failures),
        "full_ports_safe": full_safe,
        "campaign_valid": full_safe and paired_inputs_equal and not trace_failures,
        "paper_gate": {
            "evaluated": evaluated,
            "passed": full_safe if evaluated else None,
            "reason": None if evaluated else "partial seed selection",
        },
        "inputs": {
            "protocol": {"path": "protocol.json", "sha256": freeze["protocol_sha256"]},
            "parent_protocol": {
                "path": protocol["derived_from"]["path"],
                "sha256": freeze["derived_protocol_sha256"],
            },
            "common_task": {
                "path": protocol["common_task"]["path"],
                "sha256": freeze["common_task_sha256"],
            },
            "engine_sha256": freeze["engine_sha256"],
            "resolved_plan_sha256": freeze["resolved_plan_sha256"],
            "raw_trials_sha256": sha256(raw_path),
        },
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "summary": grouped,
    }
    write_json(output / "campaign-manifest.json", manifest)
    print(
        f"campaign {campaign_id}: {len(trials)} trials, "
        f"full_ports_safe={str(full_safe).lower()}, trace_failures={len(trace_failures)}"
    )
    return 0 if manifest["campaign_valid"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"post-admission hand-off campaign failed: {error}", file=sys.stderr)
        raise SystemExit(2) from error
