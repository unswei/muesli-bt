"""Conformance checks for reporting units, reference labels and raw pairing."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXAMPLE_ROOT))

from reanalyse_wp9_wp10 import (ReportingError, WP10_DISTURBANCES, WP10_TREATMENTS,
                               _load_campaign, analyse_wp9, analyse_wp10, trajectory_effect)


def wp9_fixture() -> tuple[list[dict], dict]:
    protocol = {
        "paper_split": {"selected_shots": 2},
        "paired_trial": {"completion_delay_ms": [50, 80, 110]},
        "context_observation": {"reference_usefulness_max_displacement": 0.1},
        "policies": [
            {"id": "reacquisition_identity", "kind": "always_new_context_on_reacquisition", "displacement_threshold": None},
            {"id": "public_displacement_0_10", "kind": "new_context_above_public_displacement", "displacement_threshold": 0.1},
            {"id": "public_displacement_0_20", "kind": "new_context_above_public_displacement", "displacement_threshold": 0.2},
        ],
    }
    rows = []
    for shot, displacement in (("shot-a", 0.1), ("shot-b", 0.15)):
        for delay in (50, 80, 110):
            for policy in protocol["policies"]:
                invalidates = (policy["id"] == "reacquisition_identity"
                               or displacement > policy["displacement_threshold"])
                above = displacement > 0.1
                # Deliberately separate observed saves from reference equivalence.
                saved = shot == "shot-b"
                rows.append({"shot_id": shot, "case_id": f"{shot}/{delay}", "delay_ms": delay,
                    "policy_id": policy["id"], "public_reacquisition_displacement": displacement,
                    "context_invalidations": int(invalidates),
                    "terminal_decision": "rejected" if invalidates else "accepted",
                    "reference_useful": not above, "obsolete_dispatch": above and not invalidates,
                    "reference_useful_rejection": not above and invalidates,
                    "saved": saved, "task_outcome": "save" if saved else "goal"})
    return rows, protocol


def wp10_fixture() -> tuple[list[dict], dict]:
    rows = []
    for shot, separation in (("shot-a", 0.2), ("shot-b", 0.4)):
        for disturbance in WP10_DISTURBANCES:
            for treatment in WP10_TREATMENTS:
                accepted = treatment == "admission_only" or disturbance == "no_change"
                obsolete = int(accepted and disturbance != "no_change")
                rows.append({"shot_id": shot, "shot_key": shot, "disturbance": disturbance,
                    "treatment": treatment, "saved": True, "task_outcome": "save",
                    "obsolete_dispatches": obsolete, "dispatch_accepted": accepted,
                    "valid_handle_rejected": False,
                    "motion_towards_no_longer_authorised_target": {
                        "authority_loss_observation_step": 1, "no_longer_authorised_target": [1.0, 0.0]},
                    "trajectory": [{"observation_step": 1, "mallet_position": [0.0, 0.0]},
                        {"observation_step": 2, "mallet_position": [separation if treatment == "admission_only" else 0.0, 0.0]}]})
    return rows, {"campaign": {"matched_shots": 2}}


class SensitivityReportingTest(unittest.TestCase):
    def test_uses_shot_clusters_and_keeps_reference_separate_from_saves(self) -> None:
        rows, protocol = wp9_fixture()
        result = analyse_wp9(rows, protocol, samples=100)
        self.assertEqual(result["underlying_shots"], 2)
        self.assertEqual(result["cases_per_policy"], 6)
        for policy in result["policies"].values():
            interval = policy["save_rate_shot_cluster_bootstrap"]
            self.assertEqual(interval["cluster_count"], 2)
            self.assertEqual(interval["row_count"], 6)
            self.assertEqual(set(interval["rows_per_cluster"].values()), {3})
            self.assertEqual(policy["saves"]["count"], 3)
            self.assertNotIn("lower", policy["saves"])
        self.assertIn("not an independently validated", result["reference_context_rule"]["interpretation"])
        self.assertEqual(result["binomial_interval_audit"]["status"], "withdrawn from inference")

    def test_exact_reference_boundary_is_equivalent_even_when_task_is_not_saved(self) -> None:
        rows, protocol = wp9_fixture()
        result = analyse_wp9(rows, protocol, samples=100)
        reference = result["policies"]["public_displacement_0_10"]
        self.assertEqual(reference["context_invalidations"]["count"], 3)
        self.assertEqual(reference["above_reference_dispatches"]["count"], 0)
        self.assertEqual(reference["at_or_below_reference_rejections"]["count"], 0)
        loose = result["policies"]["public_displacement_0_20"]
        self.assertEqual(loose["above_reference_dispatches"]["count"], 3)
        self.assertEqual(loose["saves"]["count"], 3)

    def test_missing_or_duplicate_policy_cells_are_rejected(self) -> None:
        rows, protocol = wp9_fixture()
        for changed in (rows[:-1], rows + [copy.deepcopy(rows[0])]):
            with self.assertRaises(ReportingError):
                analyse_wp9(changed, protocol, samples=100)

    def test_old_usefulness_flag_must_match_recorded_threshold_not_outcome(self) -> None:
        rows, protocol = wp9_fixture()
        rows[0]["reference_useful"] = False
        with self.assertRaisesRegex(ReportingError, "raw labels"):
            analyse_wp9(rows, protocol, samples=100)

    def test_cross_policy_reference_observations_must_match(self) -> None:
        rows, protocol = wp9_fixture()
        rows[0]["public_reacquisition_displacement"] = 0.099
        with self.assertRaisesRegex(ReportingError, "reference observation"):
            analyse_wp9(rows, protocol, samples=100)

    def test_shot_count_cannot_be_replaced_by_case_count(self) -> None:
        rows, protocol = wp9_fixture()
        protocol["paper_split"]["selected_shots"] = 6
        with self.assertRaisesRegex(ReportingError, "underlying-shot"):
            analyse_wp9(rows, protocol, samples=100)


class PostAdmissionReportingTest(unittest.TestCase):
    def test_control_denominators_are_per_policy_and_pooled_effect_keeps_disturbances(self) -> None:
        rows, protocol = wp10_fixture()
        result = analyse_wp10(rows, protocol, samples=100)
        for control in result["valid_controls_per_policy"].values():
            self.assertEqual(control["count"], 2)
            self.assertEqual(control["denominator"], 2)
        pooled = result["paired_save_rate_difference_all_disturbances"]
        self.assertEqual(pooled["cluster_count"], 2)
        self.assertEqual(pooled["pair_count"], 6)
        self.assertEqual(set(pooled["rows_per_cluster"].values()), {3})
        self.assertIn("establishes equivalent", result["interpretation"])

    def test_equal_save_totals_preserve_balanced_discordance_and_nonzero_interval(self) -> None:
        rows, protocol = wp10_fixture()
        for row in rows:
            if row["disturbance"] == "context_change":
                saved = ((row["shot_id"] == "shot-a" and row["treatment"] == "admission_only")
                         or (row["shot_id"] == "shot-b" and row["treatment"] == "two_gate"))
                row["saved"] = saved
                row["task_outcome"] = "save" if saved else "goal"
        result = analyse_wp10(rows, protocol, samples=100)
        context = result["paired_save_outcomes_by_disturbance"]["context_change"]
        self.assertTrue(context["equal_save_totals"])
        self.assertFalse(context["identical_paired_outcomes"])
        self.assertEqual(context["discordant_pairs"], 2)
        self.assertEqual(context["admission_only_saved"], 1)
        self.assertEqual(context["two_gate_only_saved"], 1)
        interval = context["paired_save_rate_difference"]
        self.assertEqual(interval["estimate"], 0)
        self.assertLess(interval["lower"], 0)
        self.assertGreater(interval["upper"], 0)
        pooled = result["paired_save_rate_difference_all_disturbances"]
        self.assertEqual(pooled["estimate"], 0)
        self.assertLess(pooled["lower"], 0)
        self.assertGreater(pooled["upper"], 0)
        control = result["paired_save_outcomes_by_disturbance"]["no_change"]
        self.assertTrue(control["identical_paired_outcomes"])
        self.assertTrue(control["paired_save_rate_difference"]["degenerate_empirical_interval"])

    def test_context_only_trajectory_bootstrap_has_one_row_per_shot(self) -> None:
        rows, protocol = wp10_fixture()
        effect = analyse_wp10(rows, protocol, samples=100)["paired_context_trajectory_effect"]
        self.assertEqual(effect["pairs"], 2)
        self.assertAlmostEqual(effect["historical_bootstrap_reproduction"]["estimate"], 0.3)
        self.assertEqual(effect["shot_cluster_bootstrap"]["row_count"], 2)
        self.assertEqual(effect["positive_separation_pairs"], 2)
        self.assertIn("does not supersede", effect["reported_interval"])

    def test_missing_and_duplicate_treatment_cells_are_rejected(self) -> None:
        rows, protocol = wp10_fixture()
        for changed in (rows[:-1], rows + [copy.deepcopy(rows[0])]):
            with self.assertRaises(ReportingError):
                analyse_wp10(changed, protocol, samples=100)

    def test_trajectory_pair_requires_same_authority_loss_origin(self) -> None:
        rows, _ = wp10_fixture()
        admission, two_gate = rows[:2]
        two_gate["trajectory"][0]["mallet_position"] = [0.1, 0.0]
        with self.assertRaisesRegex(ReportingError, "before authority loss"):
            trajectory_effect(admission, two_gate)

    def test_trajectory_duplicate_steps_are_rejected(self) -> None:
        rows, _ = wp10_fixture()
        admission, two_gate = rows[:2]
        admission["trajectory"].append(copy.deepcopy(admission["trajectory"][0]))
        with self.assertRaisesRegex(ReportingError, "duplicate"):
            trajectory_effect(admission, two_gate)

    def test_non_binary_opportunity_is_rejected_before_binomial_audit(self) -> None:
        rows, protocol = wp10_fixture()
        rows[0]["obsolete_dispatches"] = 2
        with self.assertRaisesRegex(ReportingError, "single binary"):
            analyse_wp10(rows, protocol, samples=100)

    def test_short_shot_keys_must_not_merge_distinct_manifest_shots(self) -> None:
        rows, protocol = wp10_fixture()
        for row in rows:
            row["shot_key"] = "collision"
        with self.assertRaisesRegex(ReportingError, "one-to-one"):
            analyse_wp10(rows, protocol, samples=100)

    def test_changed_original_checksum_manifest_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "checksums.sha256").write_text("0" * 64 + "  fake.json\n")
            with self.assertRaisesRegex(ReportingError, "sealed campaign"):
                _load_campaign(root, "wp10")


if __name__ == "__main__":
    unittest.main()
