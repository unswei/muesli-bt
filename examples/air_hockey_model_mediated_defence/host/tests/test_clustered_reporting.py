"""Statistical checks for repeated-shot resampling and paired contrasts."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from analysis.clustered_reporting import ClusteredReportingError, cluster_bootstrap_mean, paired_cluster_bootstrap


class ClusteredReportingTests(unittest.TestCase):
    def test_repeated_rows_travel_together_in_the_sampled_shot(self) -> None:
        rows = [{"shot_id": shot, "value": value} for shot, value in (("a", 0), ("b", 1)) for _ in range(3)]
        result = cluster_bootstrap_mean(rows, samples=1000, seed=4)
        # With two whole-shot draws the only possible means are 0, .5 and 1.
        # Independent resampling of six rows would give a narrower interval.
        self.assertEqual((result["estimate"], result["lower"], result["upper"]), (0.5, 0.0, 1.0))
        self.assertEqual(result["cluster_count"], 2)
        self.assertEqual(result["row_count"], 6)

    def test_unequal_clusters_use_scenario_ratio_and_are_order_invariant(self) -> None:
        rows = [{"shot_id": "a", "value": 1}] * 3 + [{"shot_id": "b", "value": 0}]
        result = cluster_bootstrap_mean(rows, samples=1000, seed=6)
        self.assertEqual(result["estimate"], 0.75)
        self.assertEqual(result["rows_per_cluster"], {"a": 3, "b": 1})
        self.assertEqual(result, cluster_bootstrap_mean(list(reversed(rows)), samples=1000, seed=6))

    def test_paired_contrast_keeps_covariation_and_has_explicit_direction(self) -> None:
        rows = [{"shot_id": shot, "pair_id": f"{shot}/{delay}", "policy": policy, "value": base + offset}
                for shot, base in (("a", 100), ("b", -100)) for delay in (50, 80, 110)
                for policy, offset in (("baseline", 0), ("candidate", 2), ("unused", 999))]
        result = paired_cluster_bootstrap(rows, reference_policy="baseline", comparison_policy="candidate", samples=1000)
        self.assertEqual((result["estimate"], result["lower"], result["upper"]), (2, 2, 2))
        self.assertEqual(result["pair_count"], 6)
        self.assertTrue(result["degenerate_empirical_interval"])
        self.assertIn("does not establish zero failure probability", result["limitations"])

    def test_incomplete_duplicate_and_cross_shot_pairs_fail(self) -> None:
        rows = [{"shot_id": shot, "pair_id": shot, "policy": policy, "value": 1}
                for shot in ("a", "b") for policy in ("baseline", "candidate")]
        bad_shot = copy.deepcopy(rows)
        bad_shot[1]["shot_id"] = "different"
        for case in (rows[:-1], rows + [rows[0]], bad_shot):
            with self.subTest(case=case), self.assertRaises(ClusteredReportingError):
                paired_cluster_bootstrap(case, reference_policy="baseline", comparison_policy="candidate", samples=100)

    def test_invalid_values_and_resampling_arguments_fail(self) -> None:
        valid = [{"shot_id": "a", "value": 1}, {"shot_id": "b", "value": 2}]
        for value in (float("nan"), float("inf"), "2", None):
            with self.subTest(value=value), self.assertRaises(ClusteredReportingError):
                cluster_bootstrap_mean([valid[0], {"shot_id": "b", "value": value}], samples=100)
        for kwargs in ({"samples": 99}, {"samples": True}, {"seed": 1.2}, {"confidence": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ClusteredReportingError):
                cluster_bootstrap_mean(valid, **kwargs)
        for rows in ([], [valid[0]], [{"shot_id": "", "value": 2}, valid[1]]):
            with self.assertRaises(ClusteredReportingError):
                cluster_bootstrap_mean(rows, samples=100)


if __name__ == "__main__":
    unittest.main()
