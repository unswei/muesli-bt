#!/usr/bin/env python3
"""Reanalyse sealed WP9/WP10 evidence without changing either frozen runner.

This reporting-only revision treats the underlying shot as the resampling unit.
WP9 reference labels describe agreement with a chosen context rule; only the
recorded save outcome measures task performance. Historical inputs are read-only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from analysis.clustered_reporting import cluster_bootstrap_mean, paired_cluster_bootstrap
from analysis.evidence import clopper_pearson, paired_bootstrap

PINNED = {
    "wp9": {
        "report": "cd637f6016417584bd13ded308e0b8f4367b7badb3b1b53755d9c6effec34a72",
        "checksums": "e9f0a5401bbb6fe780a10ba1e1220748e3e7293b019bf391bc3a19398fcb650a",
    },
    "wp10": {
        "report": "ae49e7fb17e9570c577fae976b0047248e6a0714ad1b49b32fcc48d7c1bfccc8",
        "checksums": "026c764689ca07085fe159ee5e06e8664d4620bf8aabbd4704d669bb32dba492",
    },
}
WP9_METRICS = ("context_invalidations", "above_reference_dispatches",
               "at_or_below_reference_rejections", "saves")
WP10_TREATMENTS = ("admission_only", "two_gate")
WP10_DISTURBANCES = ("context_change", "owner_revocation", "no_change")


class ReportingError(ValueError):
    """The sealed evidence does not support the proposed reporting calculation."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _count(count: int, total: int) -> dict[str, Any]:
    if not 0 <= count <= total or total == 0:
        raise ReportingError("invalid fixed-catalogue count")
    return {"count": count, "denominator": total, "rate": count / total,
            "interpretation": "observed fixed-catalogue proportion; no binomial interval"}


def _index_unique(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> dict:
    indexed = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if key in indexed:
            raise ReportingError(f"duplicate evidence identity: {key}")
        indexed[key] = row
    return indexed


def _load_campaign(root: Path, campaign: str) -> tuple[list[dict], dict, dict, list[dict]]:
    """Verify every consumed file against the pinned original checksum manifest."""
    manifest_path = root / "checksums.sha256"
    if _sha256(manifest_path) != PINNED[campaign]["checksums"]:
        raise ReportingError(f"{campaign}: checksum manifest differs from the sealed campaign")
    checksums = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.lstrip("*")
        if name in checksums or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ReportingError("duplicate or unsafe checksum path")
        checksums[name] = digest
    ledger = [{"path": "checksums.sha256", "sha256": _sha256(manifest_path),
               "verification": "pinned original checksum-manifest digest"}]

    def verified(name: str, *, jsonl: bool = False) -> Any:
        path = root / name
        digest = _sha256(path)
        if checksums.get(name) != digest:
            raise ReportingError(f"{campaign}: original checksum mismatch: {name}")
        ledger.append({"path": name, "sha256": digest,
                       "verification": "original sealed checksum manifest"})
        return _read_jsonl(path) if jsonl else _read_json(path)

    report_name = f"{campaign}-report.json"
    report = verified(report_name)
    if _sha256(root / report_name) != PINNED[campaign]["report"] or report["status"] != "passed":
        raise ReportingError(f"{campaign}: original campaign report differs")
    protocol = verified(f"{campaign}-protocol.json")
    is_wp9 = campaign == "wp9"
    result_name = "case-result.json" if is_wp9 else "cell-result.json"
    aggregate_name = "case-results.jsonl" if is_wp9 else "cell-results.jsonl"
    summary_name = "context-sensitivity-summary.json" if is_wp9 else "post-admission-summary.json"
    historical = verified(summary_name)
    aggregate = verified(aggregate_name, jsonl=True)
    aggregate_index = _index_unique(aggregate, ("run_id",))
    rows = []
    for run_dir in sorted((root / "runs").iterdir()):
        manifest = verified(f"runs/{run_dir.name}/manifest.json")
        row = verified(f"runs/{run_dir.name}/{result_name}")
        if row != aggregate_index.get((run_dir.name,)) or manifest["run_id"] != row["run_id"]:
            raise ReportingError("individual and aggregate result records differ")
        if manifest["protocol_sha256"] != _sha256(root / f"{campaign}-protocol.json"):
            raise ReportingError("run protocol differs from the sealed campaign")
        if manifest["raw_artefacts"][result_name]["sha256"].removeprefix("sha256:") != _sha256(run_dir / result_name):
            raise ReportingError("run manifest result digest differs")
        row = {**row, "shot_id": manifest["shot_manifest_entry_sha256"]}
        if is_wp9:
            if manifest["case_id"] != row["case_id"] or manifest["policy"]["id"] != row["policy_id"]:
                raise ReportingError("WP9 manifest/result identities differ")
        else:
            for field in ("shot_key", "disturbance", "treatment"):
                if manifest[field] != row[field]:
                    raise ReportingError("WP10 manifest/result identities differ")
            if row["disturbance"] == "context_change":
                trajectory_name = f"runs/{run_dir.name}/public-trajectory.jsonl"
                row["trajectory"] = verified(trajectory_name, jsonl=True)
                if manifest["raw_artefacts"]["public-trajectory.jsonl"]["sha256"].removeprefix("sha256:") != _sha256(root / trajectory_name):
                    raise ReportingError("run manifest trajectory digest differs")
        rows.append(row)
    if len(rows) != len(aggregate):
        raise ReportingError("raw run and aggregate cardinalities differ")
    return rows, protocol, historical, ledger


def analyse_wp9(rows: list[dict], protocol: dict, *, samples: int = 10000,
                seed: int = 6310) -> dict[str, Any]:
    policies = {row["id"]: row for row in protocol["policies"]}
    delays = protocol["paired_trial"]["completion_delay_ms"]
    shot_ids = sorted({row["shot_id"] for row in rows})
    if len(shot_ids) != protocol["paper_split"]["selected_shots"]:
        raise ReportingError("WP9 underlying-shot cardinality differs")
    indexed = _index_unique(rows, ("shot_id", "delay_ms", "policy_id"))
    expected = {(shot, delay, policy) for shot in shot_ids for delay in delays for policy in policies}
    if set(indexed) != expected:
        raise ReportingError("WP9 has missing or unexpected shot/delay/policy cells")
    reference = float(protocol["context_observation"]["reference_usefulness_max_displacement"])
    normalised = []
    for row in rows:
        displacement = float(row["public_reacquisition_displacement"])
        if not math.isfinite(displacement) or displacement < 0:
            raise ReportingError("invalid public displacement")
        policy = policies[row["policy_id"]]
        invalidates = (policy["kind"] == "always_new_context_on_reacquisition"
                       or displacement > float(policy["displacement_threshold"]))
        above = displacement > reference
        if (row["context_invalidations"] != int(invalidates)
                or row["terminal_decision"] != ("rejected" if invalidates else "accepted")
                or row["reference_useful"] != (not above)
                or row["obsolete_dispatch"] != (above and not invalidates)
                or row["reference_useful_rejection"] != (not above and invalidates)
                or row["saved"] != (row["task_outcome"] == "save")):
            raise ReportingError("WP9 raw labels/decisions disagree with the recorded context rule")
        normalised.append({"shot_id": row["shot_id"], "pair_id": row["case_id"],
                           "policy": row["policy_id"], "delay_ms": row["delay_ms"],
                           "context_invalidations": int(invalidates),
                           "above_reference_dispatches": int(above and not invalidates),
                           "at_or_below_reference_rejections": int(not above and invalidates),
                           "saves": int(row["saved"]), "value": int(row["saved"])})
    for shot in shot_ids:
        for delay in delays:
            paired = [indexed[(shot, delay, policy)] for policy in policies]
            if len({row["case_id"] for row in paired}) != 1 or len({row["public_reacquisition_displacement"] for row in paired}) != 1:
                raise ReportingError("WP9 matched policies differ in case identity or reference observation")
    policy_results = {}
    for policy in policies:
        selected = [row for row in normalised if row["policy"] == policy]
        policy_results[policy] = {metric: _count(sum(row[metric] for row in selected), len(selected))
                                  for metric in WP9_METRICS}
        policy_results[policy]["save_rate_shot_cluster_bootstrap"] = cluster_bootstrap_mean(
            selected, samples=samples, seed=seed)
    primary = "public_displacement_0_10"
    comparisons = {policy: paired_cluster_bootstrap(
        [row for row in normalised if row["policy"] in (primary, policy)],
        reference_policy=primary, comparison_policy=policy, samples=samples, seed=seed)
        for policy in policies if policy != primary}
    return {"schema_version": "airhockey.wp9.reporting.v2", "reporting_only": True,
            "underlying_shots": len(shot_ids), "delays_ms": delays,
            "cases_per_policy": len(shot_ids) * len(delays), "policy_runs": len(rows),
            "reference_context_rule": {"maximum_equivalent_displacement": reference,
                "units": "Euclidean distance in normalised public target coordinates [-1,1]",
                "boundary": "at or below the threshold is equivalent",
                "interpretation": "chosen context-policy reference, not an independently validated task-usefulness oracle"},
            "policies": policy_results, "paired_save_rate_difference_vs_reference": comparisons,
            "binomial_interval_audit": {"historical_unit": "72 scenario rows per policy",
                "status": "withdrawn from inference",
                "reason": "three delay scenarios reuse each of 24 shots; scenario rows are not independent Bernoulli trials",
                "replacement": "fixed-catalogue counts and proportions; exploratory paired shot-cluster bootstrap for saves"},
            "interpretation": "Save outcomes are independently observed task outcomes. Equal observed saves do not establish equivalent task performance; bootstrap intervals are conditional on this selected catalogue and frozen policies.",
            "rows": normalised}


def trajectory_effect(admission: dict, two_gate: dict) -> dict[str, Any]:
    """Reproduce the frozen context-only paired trajectory estimand."""
    a_motion = admission["motion_towards_no_longer_authorised_target"]
    b_motion = two_gate["motion_towards_no_longer_authorised_target"]
    fields = ("authority_loss_observation_step", "no_longer_authorised_target")
    if any(a_motion[field] != b_motion[field] for field in fields):
        raise ReportingError("paired physical-effect reference states differ")
    a_rows = _index_unique(admission["trajectory"], ("observation_step",))
    b_rows = _index_unique(two_gate["trajectory"], ("observation_step",))
    loss = int(a_motion["authority_loss_observation_step"])
    if (loss,) not in a_rows or (loss,) not in b_rows:
        raise ReportingError("authority-loss state is absent from a paired trajectory")
    origin = a_rows[(loss,)]["mallet_position"]
    if math.dist(origin, b_rows[(loss,)]["mallet_position"]) > 1e-12:
        raise ReportingError("paired trajectories differ before authority loss")
    direction = [target - position for target, position in zip(a_motion["no_longer_authorised_target"], origin)]
    norm = math.hypot(*direction)
    if norm <= 1e-12:
        raise ReportingError("no-longer-authorised target equals the authority-loss origin")
    projections, distances = [], []
    for key in sorted(set(a_rows) & set(b_rows)):
        if key[0] <= loss:
            continue
        delta = [a - b for a, b in zip(a_rows[key]["mallet_position"], b_rows[key]["mallet_position"])]
        projections.append(sum(d * axis / norm for d, axis in zip(delta, direction)))
        distances.append(math.hypot(*delta))
    if not projections:
        raise ReportingError("paired trajectories have no post-loss overlap")
    return {"shot_id": admission["shot_id"], "shot_key": admission["shot_key"],
            "value": max(0.0, max(projections)), "maximum_euclidean_separation": max(distances),
            "matched_post_loss_steps": len(projections)}


def analyse_wp10(rows: list[dict], protocol: dict, *, samples: int = 10000,
                 seed: int = 6311) -> dict[str, Any]:
    shot_ids = sorted({row["shot_id"] for row in rows})
    if len(shot_ids) != protocol["campaign"]["matched_shots"]:
        raise ReportingError("WP10 underlying-shot cardinality differs")
    indexed = _index_unique(rows, ("shot_id", "disturbance", "treatment"))
    expected = {(shot, disturbance, treatment) for shot in shot_ids
                for disturbance in WP10_DISTURBANCES for treatment in WP10_TREATMENTS}
    if set(indexed) != expected:
        raise ReportingError("WP10 has missing or unexpected shot/disturbance/treatment cells")
    for row in rows:
        if row["saved"] != (row["task_outcome"] == "save"):
            raise ReportingError("WP10 saved flag disagrees with observed task outcome")
        if row["obsolete_dispatches"] not in (0, 1):
            raise ReportingError("WP10 cell is not a single binary submission opportunity")
        if row["valid_handle_rejected"] != (row["disturbance"] == "no_change" and not row["dispatch_accepted"]):
            raise ReportingError("WP10 valid-control rejection flag disagrees with dispatch")
    shot_keys = {shot: {row["shot_key"] for row in rows if row["shot_id"] == shot}
                 for shot in shot_ids}
    if any(len(keys) != 1 for keys in shot_keys.values()) or len({next(iter(keys)) for keys in shot_keys.values()}) != len(shot_ids):
        raise ReportingError("WP10 short shot keys and full manifest identities are not one-to-one")
    cells = {}
    for disturbance in WP10_DISTURBANCES:
        for treatment in WP10_TREATMENTS:
            selected = [indexed[(shot, disturbance, treatment)] for shot in shot_ids]
            cells[f"{disturbance}/{treatment}"] = {
                "underlying_shots": len(shot_ids), "runs": len(selected),
                "obsolete_submissions": _count(sum(row["obsolete_dispatches"] for row in selected), len(selected)),
                "saves": _count(sum(row["saved"] for row in selected), len(selected)),
                "accepted_dispatches": _count(sum(row["dispatch_accepted"] for row in selected), len(selected)),
                "valid_control_rejections": sum(row["valid_handle_rejected"] for row in selected)}
    normalised = [{"shot_id": row["shot_id"], "pair_id": f"{row['shot_id']}/{row['disturbance']}",
                   "policy": row["treatment"], "value": int(row["saved"])} for row in rows]
    pooled_save_effect = paired_cluster_bootstrap(normalised, reference_policy="admission_only",
        comparison_policy="two_gate", samples=samples, seed=seed)
    paired_saves = {}
    for disturbance in WP10_DISTURBANCES:
        counts = {"both_saved": 0, "neither_saved": 0,
                  "admission_only_saved": 0, "two_gate_only_saved": 0}
        discordant = []
        for shot in shot_ids:
            admission = indexed[(shot, disturbance, "admission_only")]
            two_gate = indexed[(shot, disturbance, "two_gate")]
            a_saved, b_saved = bool(admission["saved"]), bool(two_gate["saved"])
            category = ("both_saved" if a_saved and b_saved else "neither_saved"
                        if not a_saved and not b_saved else "admission_only_saved"
                        if a_saved else "two_gate_only_saved")
            counts[category] += 1
            if a_saved != b_saved:
                discordant.append({"shot_id": shot, "shot_key": admission["shot_key"],
                                   "admission_only_saved": a_saved, "two_gate_saved": b_saved})
        pair_ids = {f"{shot}/{disturbance}" for shot in shot_ids}
        interval = paired_cluster_bootstrap(
            [row for row in normalised if row["pair_id"] in pair_ids],
            reference_policy="admission_only", comparison_policy="two_gate",
            samples=samples, seed=seed)
        paired_saves[disturbance] = {
            "pairs": len(shot_ids), **counts,
            "concordant_pairs": counts["both_saved"] + counts["neither_saved"],
            "discordant_pairs": len(discordant), "discordant_shots": discordant,
            "equal_save_totals": counts["admission_only_saved"] == counts["two_gate_only_saved"],
            "identical_paired_outcomes": not discordant,
            "paired_save_rate_difference": interval}
    effects = [trajectory_effect(indexed[(shot, "context_change", "admission_only")],
                                 indexed[(shot, "context_change", "two_gate")]) for shot in shot_ids]
    # Preserve the frozen short-shot-key order and RNG for exact historical reproduction.
    historical = paired_bootstrap([row["value"] for row in sorted(effects, key=lambda row: row["shot_key"])],
                                  samples=samples, seed=seed)
    return {"schema_version": "airhockey.wp10.reporting.v2", "reporting_only": True,
            "underlying_shots": len(shot_ids), "treatment_runs": len(rows), "cells": cells,
            "valid_controls_per_policy": {policy: cells[f"no_change/{policy}"]["accepted_dispatches"] for policy in WP10_TREATMENTS},
            "paired_save_outcomes_by_disturbance": paired_saves,
            "paired_save_rate_difference_all_disturbances": pooled_save_effect,
            "paired_context_trajectory_effect": {"pairs": len(effects),
                "positive_separation_pairs": sum(row["value"] > 1e-12 for row in effects),
                "historical_bootstrap_reproduction": historical,
                "shot_cluster_bootstrap": cluster_bootstrap_mean(effects, samples=samples, seed=seed),
                "reported_interval": "historical_bootstrap_reproduction; the canonical-order calculation is an audit and does not supersede the valid historical interval",
                "unit_audit": "Each context-change pair uses one distinct shot; the historical 24-pair bootstrap already resampled the correct unit. Numerical changes under a reordered RNG draw mapping are Monte Carlo variation.",
                "per_shot_effects": effects},
            "binomial_interval_audit": {"historical_unit": "24 distinct shots within each disturbance/policy cell",
                "status": "no repeated-shot inflation within a cell; conditional iid-binomial assumptions remain unestablished for the selected fixed catalogue",
                "replacement": "report fixed-catalogue counts and proportions; do not interpret intervals as population coverage or pool 72 disturbance rows as independent trials"},
            "interpretation": "The same 24 shots recur across three disturbances. Pooled paired effects retain all disturbances within each resampled shot. Equal save totals can conceal discordant paired outcomes; use the explicit concordance counts and paired intervals. Neither equal totals nor a degenerate empirical interval in an arm establishes equivalent task performance."}


def audit_historical_intervals(wp9: dict, wp10: dict, historical9: dict, historical10: dict) -> dict:
    """Check old arithmetic separately from the appropriateness of its sampling unit."""
    checks = []
    labels = {"context_invalidations": "context_invalidations", "above_reference_dispatches": "obsolete_dispatches",
              "at_or_below_reference_rejections": "reference_useful_rejections", "saves": "saves"}
    for policy, metrics in wp9["policies"].items():
        for new, old in labels.items():
            value = metrics[new]
            computed = clopper_pearson(value["count"], value["denominator"])
            if computed != historical9["policies"][policy][old]:
                raise ReportingError(f"WP9 historical binomial arithmetic differs: {policy}/{old}")
            checks.append({"campaign": "wp9", "cell": policy, "metric": new,
                           "historical_interval": computed, "arithmetic_reproduced": True,
                           "inference_status": "withdrawn: repeated delay rows"})
    for cell, metrics in wp10["cells"].items():
        for new, old in (("obsolete_submissions", "obsolete_dispatches"), ("saves", "saves")):
            value = metrics[new]
            computed = clopper_pearson(value["count"], value["denominator"])
            if computed != historical10["cells"][cell][old]:
                raise ReportingError(f"WP10 historical binomial arithmetic differs: {cell}/{old}")
            checks.append({"campaign": "wp10", "cell": cell, "metric": new,
                           "historical_interval": computed, "arithmetic_reproduced": True,
                           "inference_status": "24 unique shots per cell; fixed-catalogue rates reported descriptively"})
    before = historical10["paired_physical_effect"]["context_change"]["maximum_projected_separation_bootstrap"]
    after = wp10["paired_context_trajectory_effect"]["historical_bootstrap_reproduction"]
    # Re-evaluation from the public trajectories can differ by round-off only.
    for key in ("estimate", "lower", "upper"):
        if not math.isclose(before[key], after[key], rel_tol=0, abs_tol=1e-14):
            raise ReportingError(f"WP10 historical paired-bootstrap {key} differs")
    return {"binomial_intervals_checked": len(checks), "binomial_checks": checks,
            "wp10_context_bootstrap_reproduced": True, "historical_wp10_context_bootstrap": before}


def write_reports(wp9_root: Path, wp10_root: Path, output: Path) -> dict:
    rows9, protocol9, old9, ledger9 = _load_campaign(wp9_root, "wp9")
    rows10, protocol10, old10, ledger10 = _load_campaign(wp10_root, "wp10")
    wp9 = analyse_wp9(rows9, protocol9)
    wp10 = analyse_wp10(rows10, protocol10)
    audit = audit_historical_intervals(wp9, wp10, old9, old10)
    if {row["shot_id"] for row in rows9} != {row["shot_id"] for row in rows10}:
        raise ReportingError("WP9 and WP10 do not reuse the same selected 24 shots")
    for source in (wp9_root.resolve(), wp10_root.resolve()):
        if output.resolve() == source or source in output.resolve().parents:
            raise ReportingError("report output must be outside the immutable evidence roots")
    if output.exists() and any(output.iterdir()):
        raise ReportingError("refuse to replace non-empty reporting output")
    output.mkdir(parents=True, exist_ok=True)
    provenance = {"schema_version": "airhockey.wp9_wp10.reporting_sources.v2", "reporting_only": True,
                  "wp9": ledger9, "wp10": ledger10,
                  "reporting_source_sha256": {str(path.relative_to(Path(__file__).parent)): _sha256(path)
                      for path in (Path(__file__), Path(__file__).parent / "analysis/clustered_reporting.py",
                                   Path(__file__).parent / "analysis/evidence.py")},
                  "same_selected_shots_in_wp9_and_wp10": True,
                  "unfetched_original_files": "Only consumed records, manifests and context-arm trajectories were copied and verified; original complete campaign seals remain the authority for other files."}
    for name, value in (("wp9-reporting-v2.json", wp9), ("wp10-reporting-v2.json", wp10),
                        ("interval-audit.json", audit), ("source-hashes.json", provenance)):
        (output / name).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (output / "wp9-result-table.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["policy", "shots", "cases", *WP9_METRICS, "save_rate", "save_ci_lower", "save_ci_upper"])
        for policy, metrics in wp9["policies"].items():
            interval = metrics["save_rate_shot_cluster_bootstrap"]
            writer.writerow([policy, wp9["underlying_shots"], wp9["cases_per_policy"],
                             *[metrics[key]["count"] for key in WP9_METRICS],
                             interval["estimate"], interval["lower"], interval["upper"]])
    with (output / "wp10-result-table.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["disturbance_policy", "shots", "obsolete_submissions", "saves", "accepted_dispatches"])
        for cell, metrics in wp10["cells"].items():
            writer.writerow([cell, metrics["underlying_shots"], metrics["obsolete_submissions"]["count"],
                             metrics["saves"]["count"], metrics["accepted_dispatches"]["count"]])
    with (output / "wp10-paired-save-table.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["disturbance", "pairs", "both_saved", "neither_saved", "admission_only_saved",
                         "two_gate_only_saved", "paired_difference", "ci_lower", "ci_upper"])
        for disturbance, paired in wp10["paired_save_outcomes_by_disturbance"].items():
            interval = paired["paired_save_rate_difference"]
            writer.writerow([disturbance, paired["pairs"], paired["both_saved"], paired["neither_saved"],
                             paired["admission_only_saved"], paired["two_gate_only_saved"],
                             interval["estimate"], interval["lower"], interval["upper"]])
    ci = wp10["paired_context_trajectory_effect"]["historical_bootstrap_reproduction"]
    lines = ["# WP9/WP10 reporting revision", "", "This revision changes reporting only. The frozen runners, protocols and sealed records are unchanged.", "",
             "## sensitivity reference and task outcomes", "",
             "WP9 has 24 underlying shots, each repeated at 50, 80 and 110 ms: 72 cases per rule. The 0.10 threshold defines the chosen context-policy reference. Agreement with that threshold is not evidence that it classifies task usefulness correctly.", "",
             "| rule | invalidations | above-reference dispatches | at/below-reference rejections | saves |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for policy, metrics in wp9["policies"].items():
        lines.append("| " + policy + " | " + " | ".join(f"{metrics[key]['count']}/72" for key in WP9_METRICS) + " |")
    lines += ["", "Historical binomial calculations reproduce arithmetically, but their 72-trial sampling unit repeats shots. Those intervals are withdrawn. The new save-rate and paired-difference percentile bootstraps resample 24 whole shots, preserving all delays and policies (10,000 draws; seed 6310). Counts and reference-agreement rates describe the fixed catalogue.", "",
              "## post-admission comparison", "",
              "WP10 reuses the same 24 shots in three disturbances and two policies (144 runs). Each policy accepts 24/24 no-change controls. Each disturbance/policy cell has 24 distinct shots; the old within-cell binomial arithmetic is correct, but population coverage requires an iid sampling assumption that the selected fixed catalogue does not establish. We report catalogue counts descriptively.", "",
              f"The context-only physical-effect bootstrap already uses the correct 24-shot unit. Its historical estimate and 95% interval reproduce from raw public trajectories: {ci['estimate']:.9f} [{ci['lower']:.9f}, {ci['upper']:.9f}] normalised coordinate units. The report retains the original short-shot-key ordering and seed 6311 for this reproduction; the shared helper also supplies a canonical full-shot-hash ordering (only Monte Carlo draw mapping changes).", "",
              "Equal save totals do not mean identical paired outcomes. The paired save-outcome counts are:", "",
              "| disturbance | both saved | neither saved | admission-only saved | two-gate only saved | paired difference (95% interval) |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for disturbance, paired in wp10["paired_save_outcomes_by_disturbance"].items():
        interval = paired["paired_save_rate_difference"]
        lines.append(f"| {disturbance} | {paired['both_saved']} | {paired['neither_saved']} | {paired['admission_only_saved']} | {paired['two_gate_only_saved']} | {interval['estimate']:.6f} [{interval['lower']:.6f}, {interval['upper']:.6f}] |")
    pooled = wp10["paired_save_rate_difference_all_disturbances"]
    context = wp10["paired_save_outcomes_by_disturbance"]["context_change"]
    discordant_description = "; ".join(
        f"`{row['shot_key']}` saves only under {'admission-only' if row['admission_only_saved'] else 'two-gate'}"
        for row in context["discordant_shots"])
    lines += ["", f"The context-change arm has {context['concordant_pairs']} concordant and {context['discordant_pairs']} discordant pairs: {discordant_description or 'none'}. The paired interval is computed from individual outcomes, retaining these differences even when the totals match.", "",
              f"Pooled across disturbances, the paired save-rate difference is {pooled['estimate']:.6f} [{pooled['lower']:.6f}, {pooled['upper']:.6f}]. Pooled resampling retains all three disturbances within each of 24 sampled shots. Degenerate intervals in individually concordant arms describe the observed catalogue only. Neither matched totals nor these empirical intervals establish equivalent task performance. All resampling results are conditional on the selected shots and frozen policies.", "",
              "`source-hashes.json` records every consumed sealed file and the reporting code hashes. `interval-audit.json` records all 24 historical binomial calculations and the trajectory bootstrap reproduction.", ""]
    (output / "README.md").write_text("\n".join(lines), encoding="utf-8")
    return {"output": str(output.resolve()), "wp9_shots": wp9["underlying_shots"],
            "wp10_shots": wp10["underlying_shots"], "intervals_audited": audit["binomial_intervals_checked"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wp9", type=Path, required=True)
    parser.add_argument("--wp10", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write_reports(args.wp9, args.wp10, args.output), indent=2))


if __name__ == "__main__":
    main()
