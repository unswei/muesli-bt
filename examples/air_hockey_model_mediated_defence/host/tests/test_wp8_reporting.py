"""Catalogue, provenance and historical-outcome checks for WP8 reanalysis."""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from reanalyse_wp8 import POLICIES, WP8ReportingError, _semantic, audit_legacy_wp7, cohort_summary, load_rows, validate_catalogue, verify_inputs


def _rows() -> list[dict]:
    rows = []
    for shot in ("shot-a", "shot-b"):
        for kind, delays in (("deterministic", (50, 80, 110)), ("acra_frozen", (80,))):
            for delay in delays:
                pair = f"p8-{shot}-{kind}-{delay}"
                for policy in POLICIES:
                    rows.append({
                        "shot_id": shot, "shot_entry_sha256": shot + "-digest", "pair_id": pair,
                        "policy": policy, "provider_kind": kind, "delay_ms": delay,
                        "pairing": {"provider_response_sha256": f"{shot}-{kind}"},
                        "save": int(policy == POLICIES[0]),
                        "obsolete_dispatches": int(policy == POLICIES[0]),
                        "projected_motion": float(policy == POLICIES[0]),
                    })
    return rows


class WP8ReportingTests(unittest.TestCase):
    def test_catalogue_proves_learned_shot_reuse_and_all_three_delays(self) -> None:
        result = validate_catalogue(_rows(), expected_shots=2, expected_learned=2)
        self.assertEqual((result["scenario_count"], result["run_count"]), (8, 24))
        self.assertEqual(result["learned_reused_shots"], 2)
        self.assertEqual(result["pooled_scenarios_per_shot"], {"shot-a": 4, "shot-b": 4})

    def test_catalogue_rejects_missing_or_duplicate_treatments_and_pairing_mismatch(self) -> None:
        rows = _rows()
        wrong_provider = copy.deepcopy(rows)
        wrong_provider[1]["pairing"]["provider_response_sha256"] = "another-output"
        for case in (rows[:-1], rows + [rows[0]], wrong_provider):
            with self.subTest(case=case), self.assertRaises(WP8ReportingError):
                validate_catalogue(case, expected_shots=2, expected_learned=2)

    def test_catalogue_rejects_duplicate_delay_and_new_learned_shot(self) -> None:
        wrong_delay = copy.deepcopy(_rows())
        for row in wrong_delay:
            if row["provider_kind"] == "deterministic" and row["delay_ms"] == 110:
                row["delay_ms"] = 80
        new_shot = copy.deepcopy(_rows())
        for row in new_shot:
            if row["provider_kind"] == "acra_frozen" and row["shot_id"] == "shot-a":
                row["shot_id"] = "shot-c"
        for case in (wrong_delay, new_shot):
            with self.subTest(case=case), self.assertRaises(WP8ReportingError):
                validate_catalogue(case, expected_shots=2, expected_learned=2)

    def test_historical_wp7_audit_requires_exact_outcomes_and_complete_catalogue(self) -> None:
        rows = _rows()
        pairs = []
        for row in rows:
            if row["policy"] != POLICIES[0]:
                continue
            pair = {"pair_id": row["pair_id"].replace("p8-", "p7-", 1)}
            for prefix, policy in (("baseline", POLICIES[0]), ("full", POLICIES[1])):
                selected = next(candidate for candidate in rows if candidate["pair_id"] == row["pair_id"] and candidate["policy"] == policy)
                for metric in ("obsolete_dispatches", "projected_motion", "save"):
                    pair[f"{prefix}_{metric}"] = selected[metric]
            pairs.append(pair)
        summary = {"pairs": pairs, "integrity_intervals": {"obsolete": True}, "paired_intervals": {"obsolete": True}}
        audit = audit_legacy_wp7(summary, rows)
        self.assertEqual(audit["matched_treatment_runs"], 16)
        self.assertIn("withdrawn", audit["decision"])
        bad = copy.deepcopy(summary)
        bad["pairs"][0]["full_save"] = 1
        for case in (bad, {**summary, "pairs": pairs[:-1]}):
            with self.assertRaises(WP8ReportingError):
                audit_legacy_wp7(case, rows)

    def test_fixed_catalogue_integrity_intervals_are_suppressed(self) -> None:
        report = cohort_summary(_rows(), samples=100, seed=6303)
        for policy in POLICIES:
            self.assertIsNone(report["treatments"][policy]["obsolete_dispatch_interval"])
        contrast = report["contrasts"][POLICIES[2] + "_minus_" + POLICIES[0]]["save"]
        self.assertEqual(contrast["estimate"], -1.0)
        self.assertEqual(contrast["cluster_count"], 2)
        self.assertEqual(contrast["row_count"], 8)

    def test_input_ledger_rejects_changed_and_unlisted_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.json"
            source.write_text("{}\n")
            checksum = root / "checksums.sha256"
            checksum.write_text(hashlib.sha256(source.read_bytes()).hexdigest() + "  input.json\n")
            pin = hashlib.sha256(checksum.read_bytes()).hexdigest()
            self.assertEqual(len(verify_inputs(root, checksum_sha256=pin)), 2)
            source.write_text("changed\n")
            with self.assertRaises(WP8ReportingError):
                verify_inputs(root, checksum_sha256=pin)
            source.write_text("{}\n")
            (root / "unlisted.json").write_text("{}\n")
            with self.assertRaises(WP8ReportingError):
                verify_inputs(root, checksum_sha256=pin)

    def test_manifest_shot_mapping_and_summary_identity_are_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shot = {"shot": {"shot_id": "shot-a"}, "position": [0, 1]}
            paper = {"shots": [shot], "manifest_sha256": _semantic([shot])}
            (root / "paper-manifest.json").write_text(json.dumps(paper))
            run_id = "p8-example-deadline-only"
            run = root / "runs" / run_id
            run.mkdir(parents=True)
            manifest = {
                "run_id": run_id, "pair_id": "p8-example", "acceptance_policy": "deadline_only",
                "paper_eligible": True, "capture_status": "paper_complete",
                "shot": {"manifest_sha256": "sha256:" + paper["manifest_sha256"], "manifest_entry_sha256": "sha256:" + _semantic(shot)},
                "provider": {"kind": "deterministic"}, "delay_schedule": {"delay_ms": 50, "sha256": "delay"},
                "pairing": {"delay_schedule_sha256": "delay", "seed": 1}, "seed": 1,
            }
            summary = {"run_id": run_id, "pair_id": "p8-example", "acceptance_policy": "deadline_only",
                       "integrity": {"obsolete_action_chunks_dispatched": 1}, "task_outcome": "save",
                       "obsolete_target_motion": {"projected_motion_towards_obsolete_target": 0.5}}
            (run / "manifest.json").write_text(json.dumps(manifest))
            (run / "trial-summary.json").write_text(json.dumps(summary))
            self.assertEqual(load_rows(root)[0]["shot_id"], "shot-a")
            summary["pair_id"] = "different"
            (run / "trial-summary.json").write_text(json.dumps(summary))
            with self.assertRaises(WP8ReportingError):
                load_rows(root)
            (root / "paper-manifest.json").write_text(json.dumps({**paper, "manifest_sha256": "different"}))
            with self.assertRaises(WP8ReportingError):
                load_rows(root)


if __name__ == "__main__":
    unittest.main()
