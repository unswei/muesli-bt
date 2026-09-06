#!/usr/bin/env python3
"""Versioned, report-only WP8 reanalysis with paired shot-cluster resampling."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from analysis.clustered_reporting import LIMITATIONS, cluster_bootstrap_mean, paired_cluster_bootstrap


POLICIES = ("deadline_only", "invocation_scoped_hold", "invocation_scoped_current_context_recovery")
REPORT_SHA256 = "4c1d52bc18c837ca3488cb3885f548fb15ee1483cf1ac20795e93849f496c673"
WP8_CHECKSUMS_SHA256 = "149c0b71906c6675217e2a97e50b3d54059a68d4bc812ad6364c3179b1a0aa73"
WP7_CHECKSUMS_SHA256 = "80af405a8c05cf035525af27c27b532b29f82d0e33cd90e4cfe6b6262f0031f1"


class WP8ReportingError(ValueError):
    """An input does not match the sealed, paired WP8 catalogue."""


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _semantic(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def verify_inputs(root: Path, *, checksum_sha256: str) -> list[dict[str, Any]]:
    """Verify every copied input against the pinned original checksum ledger."""
    checksum_path = root / "checksums.sha256"
    if _sha(checksum_path) != checksum_sha256:
        raise WP8ReportingError("sealed checksum-manifest digest mismatch")
    expected = {}
    for line in checksum_path.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.lstrip(" *")
        if name in expected:
            raise WP8ReportingError(f"duplicate checksum path: {name}")
        expected[name] = digest
    ledger = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        digest = _sha(path)
        pinned = checksum_sha256 if relative == "checksums.sha256" else expected.get(relative)
        if pinned != digest:
            raise WP8ReportingError(f"copied input missing from or inconsistent with sealed ledger: {relative}")
        ledger.append({"path": relative, "sha256": digest, "verified_against_sealed_checksum_manifest": True})
    return ledger


def load_rows(root: Path) -> list[dict[str, Any]]:
    paper_manifest = _read(root / "paper-manifest.json")
    shots = paper_manifest["shots"]
    if _semantic(shots) != paper_manifest["manifest_sha256"]:
        raise WP8ReportingError("paper shot-manifest semantic digest mismatch")
    shot_ids = {_semantic(shot): shot["shot"]["shot_id"] for shot in shots}
    if len(shot_ids) != len(shots) or len(set(shot_ids.values())) != len(shots):
        raise WP8ReportingError("duplicate shot identity in paper manifest")
    rows = []
    for path in sorted((root / "runs").glob("*/manifest.json")):
        manifest = _read(path)
        summary = _read(path.with_name("trial-summary.json"))
        if not manifest.get("paper_eligible") or manifest.get("capture_status") != "paper_complete":
            raise WP8ReportingError(f"non-paper bundle: {path.parent.name}")
        for key in ("run_id", "pair_id", "acceptance_policy"):
            if manifest[key] != summary[key]:
                raise WP8ReportingError(f"manifest/summary {key} mismatch")
        if manifest["run_id"] != path.parent.name:
            raise WP8ReportingError("run directory identity mismatch")
        matching = [policy for policy in POLICIES if manifest["run_id"] == manifest["pair_id"] + "-" + policy.replace("_", "-")]
        if len(matching) != 1:
            raise WP8ReportingError("unknown or ambiguous treatment suffix")
        policy = matching[0]
        expected_acceptance = "deadline_only" if policy == "deadline_only" else "invocation_scoped"
        if manifest["acceptance_policy"] != expected_acceptance:
            raise WP8ReportingError("treatment and admission policy mismatch")
        if manifest["shot"]["manifest_sha256"] != "sha256:" + paper_manifest["manifest_sha256"]:
            raise WP8ReportingError("run uses a different shot manifest")
        entry = manifest["shot"]["manifest_entry_sha256"].removeprefix("sha256:")
        if entry not in shot_ids:
            raise WP8ReportingError("run shot-entry digest not in paper manifest")
        kind = manifest["provider"]["kind"]
        if kind not in ("deterministic", "acra_frozen"):
            raise WP8ReportingError("unexpected provider kind")
        pairing = manifest["pairing"]
        if pairing["delay_schedule_sha256"] != manifest["delay_schedule"]["sha256"]:
            raise WP8ReportingError("delay pairing digest mismatch")
        if pairing["seed"] != manifest["seed"]:
            raise WP8ReportingError("pairing seed mismatch")
        obsolete = summary["integrity"]["obsolete_action_chunks_dispatched"]
        if isinstance(obsolete, bool) or not isinstance(obsolete, int) or obsolete < 0:
            raise WP8ReportingError("invalid obsolete-dispatch count")
        rows.append({
            "run_id": manifest["run_id"], "pair_id": manifest["pair_id"], "policy": policy,
            "shot_id": shot_ids[entry], "shot_entry_sha256": entry,
            "provider_kind": kind, "delay_ms": manifest["delay_schedule"]["delay_ms"],
            "pairing": pairing, "obsolete_dispatches": obsolete,
            "save": int(summary["task_outcome"] == "save"), "outcome": summary["task_outcome"],
            "projected_motion": summary["obsolete_target_motion"]["projected_motion_towards_obsolete_target"],
            "manifest_path": path.relative_to(root).as_posix(),
            "summary_path": path.with_name("trial-summary.json").relative_to(root).as_posix(),
        })
    return rows


def validate_catalogue(
    rows: list[dict[str, Any]], *, expected_shots: int = 72,
    expected_learned: int = 12, delays: tuple[int, ...] = (50, 80, 110),
) -> dict[str, Any]:
    groups: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in rows:
        if row["policy"] in groups[row["pair_id"]]:
            raise WP8ReportingError("duplicate treatment within pair")
        groups[row["pair_id"]][row["policy"]] = row
    for pair, group in groups.items():
        if set(group) != set(POLICIES):
            raise WP8ReportingError(f"incomplete treatment set: {pair}")
        reference = group[POLICIES[0]]
        for candidate in group.values():
            for key in ("shot_id", "shot_entry_sha256", "provider_kind", "delay_ms", "pairing"):
                if candidate[key] != reference[key]:
                    raise WP8ReportingError(f"paired {key} mismatch: {pair}")
    representatives = [group[POLICIES[0]] for group in groups.values()]
    deterministic = [row for row in representatives if row["provider_kind"] == "deterministic"]
    learned = [row for row in representatives if row["provider_kind"] == "acra_frozen"]
    by_shot: dict[str, list[int]] = defaultdict(list)
    for row in deterministic:
        by_shot[row["shot_id"]].append(row["delay_ms"])
    if len(by_shot) != expected_shots or any(sorted(value) != sorted(delays) for value in by_shot.values()):
        raise WP8ReportingError("deterministic catalogue is not one complete delay set per shot")
    learned_shots = {row["shot_id"] for row in learned}
    if len(learned) != expected_learned or len(learned_shots) != expected_learned:
        raise WP8ReportingError("learned cases must be one each on the expected distinct subset")
    if not learned_shots <= set(by_shot):
        raise WP8ReportingError("learned cases introduce shots outside the deterministic catalogue")
    if any(row["delay_ms"] not in delays for row in learned):
        raise WP8ReportingError("unexpected learned delay")
    return {
        "underlying_shots": len(by_shot), "deterministic_scenarios": len(deterministic),
        "learned_scenarios": len(learned), "learned_reused_shots": len(learned_shots),
        "scenario_count": len(groups), "run_count": len(rows), "delay_ms": list(delays),
        "learned_delay_counts": dict(sorted(Counter(row["delay_ms"] for row in learned).items())),
        "learned_shot_ids": sorted(learned_shots),
        "pooled_scenarios_per_shot": dict(sorted(Counter(row["shot_id"] for row in representatives).items())),
        "identity_proof": "Canonical SHA-256 of each paper-manifest shot entry matches every run manifest; paired treatment identities, provider-response hashes, delay hashes and seeds agree.",
    }


def cohort_summary(rows: list[dict[str, Any]], *, samples: int, seed: int) -> dict[str, Any]:
    treatments = {}
    for policy in POLICIES:
        selected = [row for row in rows if row["policy"] == policy]
        treatment = {
            "scenario_count": len(selected), "shot_count": len({row["shot_id"] for row in selected}),
            "save_count": sum(row["save"] for row in selected),
            "save_rate": cluster_bootstrap_mean(selected, value_key="save", samples=samples, seed=seed),
            "obsolete_dispatch_scenarios": sum(row["obsolete_dispatches"] > 0 for row in selected),
            "obsolete_dispatches": sum(row["obsolete_dispatches"] for row in selected),
            "obsolete_dispatch_interval": None,
            "projected_motion": cluster_bootstrap_mean(selected, value_key="projected_motion", samples=samples, seed=seed),
        }
        treatments[policy] = treatment
    contrasts = {}
    for reference, comparison in ((POLICIES[0], POLICIES[1]), (POLICIES[0], POLICIES[2]), (POLICIES[1], POLICIES[2])):
        name = comparison + "_minus_" + reference
        contrasts[name] = {
            metric: paired_cluster_bootstrap(rows, reference_policy=reference, comparison_policy=comparison,
                                            value_key=metric, samples=samples, seed=seed)
            for metric in ("save", "projected_motion")
        }
    return {"treatments": treatments, "contrasts": contrasts}


def audit_legacy_wp7(summary: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    lookup = {(row["pair_id"], row["policy"]): row for row in rows}
    seen = set()
    for pair in summary["pairs"]:
        key = "p8-" + pair["pair_id"].removeprefix("p7-")
        if key in seen:
            raise WP8ReportingError("duplicate historical WP7 pair")
        seen.add(key)
        for prefix, policy in (("baseline", POLICIES[0]), ("full", POLICIES[1])):
            if (key, policy) not in lookup:
                raise WP8ReportingError("historical WP7 pair absent from WP8")
            row = lookup[(key, policy)]
            for historical, current in (("obsolete_dispatches", "obsolete_dispatches"), ("projected_motion", "projected_motion"), ("save", "save")):
                if pair[f"{prefix}_{historical}"] != row[current]:
                    raise WP8ReportingError(f"historical WP7/WP8 outcome mismatch: {key}/{historical}")
    if seen != {row["pair_id"] for row in rows}:
        raise WP8ReportingError("historical WP7 catalogue incomplete")
    return {
        "matched_scenarios": len(seen), "matched_treatment_runs": len(seen) * 2,
        "obsolete_integrity_intervals": summary["integrity_intervals"],
        "obsolete_paired_intervals": summary["paired_intervals"],
        "decision": "The historical CP intervals treat 228 repeated scenarios as independent Bernoulli trials and are withdrawn. Historical row bootstrap intervals are superseded by the paired shot-cluster intervals in this report. Counts and point estimates remain valid for this fixed catalogue.",
    }


def analyse(root: Path, *, wp7_root: Path | None = None, samples: int = 10000, seed: int = 6303) -> dict[str, Any]:
    ledger = {"wp8": verify_inputs(root, checksum_sha256=WP8_CHECKSUMS_SHA256)}
    if _sha(root / "wp8-report.json") != REPORT_SHA256:
        raise WP8ReportingError("sealed WP8 report digest mismatch")
    rows = load_rows(root)
    catalogue = validate_catalogue(rows)
    old = _read(root / "campaign-summary.json")
    if old["pair_count"] != catalogue["scenario_count"] or old["run_count"] != catalogue["run_count"]:
        raise WP8ReportingError("historical WP8 scenario accounting mismatch")
    cohorts = {
        "deterministic_primary": cohort_summary([row for row in rows if row["provider_kind"] == "deterministic"], samples=samples, seed=seed),
        "learned_reused_subset": cohort_summary([row for row in rows if row["provider_kind"] == "acra_frozen"], samples=samples, seed=seed),
        "pooled_descriptive": cohort_summary(rows, samples=samples, seed=seed),
    }
    for policy in POLICIES:
        treatment = cohorts["pooled_descriptive"]["treatments"][policy]
        for field in ("save_count", "obsolete_dispatches"):
            if treatment[field] != old["treatments"][policy][field]:
                raise WP8ReportingError(f"historical WP8 {field} mismatch")
    audit = {"wp8_original_row_motion_intervals": {key: value["paired_motion_vs_deadline_only"] for key, value in old["treatments"].items()}}
    if wp7_root is not None:
        ledger["wp7"] = verify_inputs(wp7_root, checksum_sha256=WP7_CHECKSUMS_SHA256)
        audit["wp7"] = audit_legacy_wp7(_read(wp7_root / "analysis/campaign-summary.json"), rows)
    return {
        "schema_version": "airhockey.wp8.shot_cluster_reporting.v2",
        "analysis_only": True, "historical_source_report_sha256": REPORT_SHA256,
        "catalogue": catalogue, "cohorts": cohorts, "legacy_interval_audit": audit,
        "inference": {
            "bootstrap_samples": samples, "bootstrap_seed": seed, "confidence": 0.95,
            "primary_estimand": "Equal-shot, equal-delay mean over 72 selected shots and three deterministic delay settings (216 scenarios).",
            "learned_estimand": "Mean over 12 learned-provider cases using 12 of those same shots; a subset illustration, not 12 additional independent shots.",
            "pooled_estimand": "Scenario-weighted descriptive mean over 228 scenarios. The 12 reused shots each contribute four scenarios and the other 60 each contribute three. Bootstrap draws sample 72 shots and recompute the scenario sum/count ratio, so replicate denominators vary.",
            "integrity_intervals": "Suppressed: this fixed repeated catalogue does not justify scenario-level independent-binomial intervals. Integrity counts are descriptive; no shot-level CP interval with a different estimand is substituted.",
            "limitations": LIMITATIONS,
        },
        "input_hash_ledger": ledger,
        "analysis_source_sha256": {"reanalyse_wp8.py": _sha(Path(__file__)), "analysis/clustered_reporting.py": _sha(Path(__file__).parent / "analysis/clustered_reporting.py")},
        "paired_rows": rows,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# WP8 statistical reporting revision", "", "This report supersedes the historical uncertainty estimates without changing any experiment, outcome or sealed input.", "", "The catalogue contains 72 underlying shots: 216 deterministic scenarios (50, 80 and 110 ms on every shot), plus 12 learned cases that reuse 12 of those shots. Each scenario has all three treatments.", "", "| Cohort | Treatment | Saves | Save rate | Shot-cluster 95% interval |", "| --- | --- | ---: | ---: | ---: |"]
    for cohort, data in report["cohorts"].items():
        for policy, treatment in data["treatments"].items():
            interval = treatment["save_rate"]
            lines.append(f"| {cohort} | {policy} | {treatment['save_count']}/{treatment['scenario_count']} | {interval['estimate']:.4%} | [{interval['lower']:.4%}, {interval['upper']:.4%}] |")
    lines += ["", "| Cohort | Paired contrast | Save difference (percentage points) | Projected motion difference |", "| --- | --- | ---: | ---: |"]
    for cohort, data in report["cohorts"].items():
        for name, metrics in data["contrasts"].items():
            save, motion = metrics["save"], metrics["projected_motion"]
            lines.append(f"| {cohort} | {name} | {save['estimate'] * 100:.4f} [{save['lower'] * 100:.4f}, {save['upper'] * 100:.4f}] | {motion['estimate']:.6f} [{motion['lower']:.6f}, {motion['upper']:.6f}] |")
    lines += ["", f"Resampling uses {report['inference']['bootstrap_samples']:,} percentile replicates, seed {report['inference']['bootstrap_seed']}, and complete shot clusters, preserving all delays, provider cases and paired treatments.", "", report["inference"]["pooled_estimand"], "", report["inference"]["integrity_intervals"], "", LIMITATIONS, "", "The historical WP7 integrity CP intervals and WP7/WP8 row-bootstrap intervals remain in the immutable evidence only for provenance. They are not the current uncertainty estimates. The JSON contains the old intervals, source hashes, paired rows and checks against the original outcomes.", ""]
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "wp8-statistical-report-v2.json").write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    (output / "wp8-statistical-report-v2.md").write_text(render_markdown(report))
    with (output / "wp8-statistical-table-v2.csv").open("w", newline="") as handle:
        fields = ("cohort", "policy", "scenario_count", "shot_count", "save_count", "save_rate", "save_lower", "save_upper", "obsolete_dispatch_scenarios", "obsolete_dispatches")
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for cohort, data in report["cohorts"].items():
            for policy, treatment in data["treatments"].items():
                row = {key: treatment[key] for key in fields if key in treatment and key != "save_rate"}
                row.update(cohort=cohort, policy=policy, save_rate=treatment["save_rate"]["estimate"], save_lower=treatment["save_rate"]["lower"], save_upper=treatment["save_rate"]["upper"])
                writer.writerow(row)
    (output / "wp8-input-hashes-v2.json").write_text(json.dumps(report["input_hash_ledger"], indent=2, sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--wp7-input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-samples", type=int, default=10000)
    parser.add_argument("--bootstrap-seed", type=int, default=6303)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.input.resolve()):
        raise WP8ReportingError("output must be outside sealed input directory")
    if args.wp7_input and args.output.resolve().is_relative_to(args.wp7_input.resolve()):
        raise WP8ReportingError("output must be outside historical WP7 input directory")
    report = analyse(args.input, wp7_root=args.wp7_input, samples=args.bootstrap_samples, seed=args.bootstrap_seed)
    write_outputs(report, args.output)
    print(json.dumps({"schema_version": report["schema_version"], "output": str(args.output), "catalogue": {key: report["catalogue"][key] for key in ("underlying_shots", "scenario_count", "run_count", "learned_reused_shots")}}, indent=2))


if __name__ == "__main__":
    main()
