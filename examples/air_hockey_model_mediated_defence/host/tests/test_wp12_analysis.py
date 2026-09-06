"""Accounting and paired-resampling checks for the closed-loop WP12 study."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXAMPLE_ROOT))

from wp12_analysis import POLICIES, WP12AnalysisError, summarise_campaign
from wp12_report import render_markdown


def _request(identity: str = "r1", *, accepted: bool = True, obsolete: bool = False, context_obsolete: bool = False) -> dict:
    return {
        "request_id": identity,
        "status": "response",
        "response_after_episode": False,
        "admission_decision": "accepted",
        "dispatch_decision": "accepted" if accepted else "host_rejected",
        "submission_attempts": [{"accepted": accepted, "obsolete": obsolete, "context_obsolete": context_obsolete}],
        "latency_ns": {"end_to_end": 60_000_000, "queue": 40_000_000, "inference": 15_000_000},
    }


def _interval(source: str, duration_ns: int = 20_000_000) -> dict:
    return {
        "sim_duration_ns": duration_ns,
        "applied_source": source,
        "selected_source": "recovery" if source == "hold" else source,
        "work_duration_ns": 10_000_000,
        "boundary_interval_ns": 22_000_000,
        "schedule_lateness_ns": 2_000_000,
        "cycle_completion_lateness_ns": 0,
    }


def _episode(block: int, policy: str, shot: str, *, save: bool = True) -> dict:
    return {
        "block_id": block,
        "policy": policy,
        "shot_id": shot,
        "episode_id": f"block-{block}/{policy}/{shot}",
        "completed": True,
        "save": save,
        "outcome": "returned" if save else "goal",
        "requests": [_request()],
        "control_intervals": [_interval("hold"), _interval("recovery", 40_000_000), _interval("model")],
        "errors": [],
    }


def _campaign(shots: tuple[str, ...] = ("shot-a", "shot-b"), blocks: tuple[int, ...] = (1, 2, 3)) -> list[dict]:
    return [_episode(block, policy, shot) for block in blocks for policy in POLICIES for shot in shots]


def _summarise(rows: list[dict], *, shots: tuple[str, ...] = ("shot-a", "shot-b"), blocks: tuple[int, ...] = (1, 2, 3), samples: int = 1000) -> dict:
    return summarise_campaign(rows, expected_shot_ids=shots, expected_blocks=blocks, bootstrap_samples=samples, bootstrap_seed=17)


class WP12AnalysisTest(unittest.TestCase):
    def test_occupancy_uses_actual_duration_and_exhausts_model_recovery_hold(self) -> None:
        rows = _campaign()
        result = _summarise(rows)
        policy = result["policies"][POLICIES[2]]
        self.assertEqual(policy["control"]["source_occupancy"], {"model": 0.25, "recovery": 0.5, "hold": 0.25})
        self.assertAlmostEqual(sum(policy["control"]["source_seconds"].values()), policy["control"]["sim_seconds"])
        self.assertEqual(policy["submissions"]["accepted_model_commands"], 6)
        self.assertEqual(policy["submissions"]["accepted_model_commands_per_request"], 1.0)
        self.assertEqual(policy["submissions"]["accepted_model_commands_per_sim_second"], 12.5)
        self.assertEqual(policy["submissions"]["episodes_with_accepted_model_command"], 6)
        self.assertEqual(policy["saves"], 6)
        self.assertEqual(result["blocks"][0]["policies"][POLICIES[2]]["saves"], 2)

    def test_requests_include_all_errors_incomplete_and_drained_outputs(self) -> None:
        rows = _campaign(shots=("shot-a",), blocks=(1,))
        episode = rows[2]
        episode["requests"] = []
        statuses = ("response", "provider_error", "invalid_output", "transport_error", "incomplete")
        for index, status in enumerate(statuses):
            request = _request(f"r{index}")
            request["status"] = status
            request["submission_attempts"] = request["submission_attempts"] if status == "response" else []
            request["response_after_episode"] = status == "response"
            if status != "response":
                request.pop("latency_ns")
            episode["requests"].append(request)
        result = _summarise(rows, shots=("shot-a",), blocks=(1,))
        policy = result["policies"][POLICIES[2]]
        self.assertEqual(policy["requests"]["total"], 5)
        self.assertEqual(policy["requests"]["by_status"], dict.fromkeys(statuses, 1))
        self.assertEqual(policy["requests"]["response_after_episode"], 1)
        self.assertEqual(policy["submissions"]["accepted_model_commands_per_request"], 0.2)
        self.assertEqual(policy["timing"]["provider_latency"]["end_to_end"]["sample_count"], 1)

    def test_submissions_distinguish_attempts_acceptance_and_context_loss(self) -> None:
        rows = _campaign(shots=("shot-a",), blocks=(1,))
        request = rows[0]["requests"][0]
        request["submission_attempts"] = [
            {"accepted": False, "obsolete": False, "context_obsolete": False},
            {"accepted": True, "obsolete": True, "context_obsolete": False},
        ]
        rows[0]["requests"].append(_request("r2", accepted=True, obsolete=True, context_obsolete=True))
        result = _summarise(rows, shots=("shot-a",), blocks=(1,))
        submissions = result["policies"][POLICIES[0]]["submissions"]
        self.assertEqual(submissions["attempts"], 3)
        self.assertEqual(submissions["rejected_attempts"], 1)
        self.assertEqual(submissions["accepted_model_commands"], 2)
        self.assertEqual(submissions["obsolete"], 2)
        self.assertEqual(submissions["context_obsolete"], 1)
        self.assertEqual(submissions["obsolete_with_current_context"], 1)

    def test_timing_quantities_have_separate_numerators_and_denominators(self) -> None:
        rows = _campaign(shots=("shot-a",), blocks=(1,))
        intervals = rows[0]["control_intervals"]
        intervals[0]["boundary_interval_ns"] = None
        intervals[0]["schedule_lateness_ns"] = 0
        intervals[1]["work_duration_ns"] = 20_000_000  # Equality is within budget.
        intervals[2]["work_duration_ns"] = 21_000_000
        intervals[2]["cycle_completion_lateness_ns"] = 1_000_000
        result = _summarise(rows, shots=("shot-a",), blocks=(1,))
        timing = result["policies"][POLICIES[0]]["timing"]
        self.assertEqual(timing["cycle_work_duration"]["over_budget_count"], 1)
        self.assertEqual(timing["cycle_work_duration"]["over_budget_denominator"], 3)
        self.assertEqual(timing["control_boundary_interval"]["over_budget_count"], 2)
        self.assertEqual(timing["control_boundary_interval"]["over_budget_denominator"], 2)
        self.assertEqual(timing["schedule_lateness"]["over_budget_count"], 2)
        self.assertEqual(timing["schedule_lateness"]["over_budget_denominator"], 3)
        self.assertEqual(timing["cycle_completion_lateness"]["over_budget_count"], 1)
        self.assertEqual(timing["cycle_completion_lateness"]["over_budget_denominator"], 3)
        self.assertAlmostEqual(timing["cycle_completion_lateness"]["over_budget_rate"], 1 / 3)

    def test_ambiguous_attempts_are_not_misreported_as_rejected_commands(self) -> None:
        rows = _campaign(shots=("shot-a",), blocks=(1,))
        attempt = rows[0]["requests"][0]["submission_attempts"][0]
        attempt.update(accepted=False, acknowledged=True, ambiguous=True)
        result = _summarise(rows, shots=("shot-a",), blocks=(1,))
        submissions = result["policies"][POLICIES[0]]["submissions"]
        self.assertEqual(submissions["attempts"], 1)
        self.assertEqual(submissions["accepted_model_commands"], 0)
        self.assertEqual(submissions["rejected_attempts"], 0)
        self.assertEqual(submissions["ambiguous_attempts"], 1)

    def test_identical_paired_results_have_zero_difference_despite_mixed_shot_outcomes(self) -> None:
        rows = _campaign()
        for episode in rows:
            episode["save"] = episode["shot_id"] == "shot-a"
        result = _summarise(rows)
        primary = result["primary_comparison"]
        self.assertEqual(primary["paired_shot_clusters"], 2)
        self.assertEqual(primary["paired_episode_cells"], 6)
        for effect in primary["effects"].values():
            self.assertEqual((effect["estimate"], effect["ci_low"], effect["ci_high"]), (0, 0, 0))
        self.assertFalse(primary["independent_response_trials"])
        self.assertIn("not an equivalence test", primary["interpretation"])

    def test_block_replicates_of_same_shot_remain_together_in_bootstrap(self) -> None:
        rows = _campaign(shots=("shot-a",))
        for episode in rows:
            episode["save"] = episode["policy"] == POLICIES[2] and episode["block_id"] != 3
        result = _summarise(rows, shots=("shot-a",))
        primary = result["primary_comparison"]
        effect = primary["effects"]["save_rate_difference_pp"]
        self.assertAlmostEqual(effect["estimate"], 200 / 3)
        self.assertEqual(effect["ci_low"], effect["estimate"])
        self.assertEqual(effect["ci_high"], effect["estimate"])
        self.assertEqual([block["save_rate_difference_pp"] for block in primary["blockwise_effects"]], [100.0, 100.0, 0.0])
        self.assertEqual(primary["between_block_variation"]["save_rate_difference_pp"], {"minimum": 0.0, "maximum": 100.0, "block_count": 3})

    def test_missing_and_incomplete_episodes_remain_visible_and_suppress_inference(self) -> None:
        rows = _campaign()
        rows.pop()
        rows[0].update(completed=False, save=None, outcome="worker_error", errors=["simulator stopped"])
        result = _summarise(rows)
        self.assertFalse(result["design"]["complete"])
        self.assertEqual(len(result["design"]["missing_cells"]), 1)
        self.assertEqual(len(result["design"]["incomplete_cells"]), 1)
        self.assertNotIn("effects", result["primary_comparison"])
        self.assertIsNone(result["policies"][POLICIES[0]]["save_rate"])
        self.assertIsNone(result["policies"][POLICIES[2]]["save_rate"])
        self.assertEqual(result["policies"][POLICIES[0]]["episode_error_count"], 1)

    def test_empty_requests_and_intervals_are_not_reported_as_zero_rate_measurements(self) -> None:
        rows = _campaign(shots=("shot-a",), blocks=(1,))
        for episode in rows:
            episode.update(requests=[], control_intervals=[])
        result = _summarise(rows, shots=("shot-a",), blocks=(1,))
        policy = result["policies"][POLICIES[0]]
        self.assertIsNone(policy["submissions"]["accepted_model_commands_per_request"])
        self.assertIsNone(policy["submissions"]["accepted_model_commands_per_sim_second"])
        self.assertIsNone(policy["control"]["source_occupancy"]["recovery"])
        self.assertIsNone(policy["timing"]["provider_latency"]["queue"]["p95_ms"])
        self.assertEqual(result["primary_comparison"]["effects"]["accepted_model_commands_difference_per_request"]["defined_bootstrap_samples"], 0)

    def test_duplicate_cells_and_duplicate_request_acceptance_are_rejected(self) -> None:
        rows = _campaign()
        with self.assertRaisesRegex(WP12AnalysisError, "duplicate block"):
            _summarise(rows + [copy.deepcopy(rows[0])])
        rows[0]["requests"][0]["submission_attempts"] *= 2
        with self.assertRaisesRegex(WP12AnalysisError, "more than one accepted"):
            _summarise(rows)

    def test_non_exhaustive_source_and_inconsistent_obsolescence_are_rejected(self) -> None:
        rows = _campaign()
        rows[0]["control_intervals"][0]["applied_source"] = "unknown"
        with self.assertRaisesRegex(WP12AnalysisError, "unknown applied action source"):
            _summarise(rows)
        rows[0]["control_intervals"][0]["applied_source"] = "hold"
        rows[0]["requests"][0]["submission_attempts"][0]["context_obsolete"] = True
        with self.assertRaisesRegex(WP12AnalysisError, "full authority loss"):
            _summarise(rows)

    def test_single_policy_cohort_has_complete_accounting_without_primary_comparison(self) -> None:
        rows = [_episode(2, POLICIES[0], shot) for shot in ("shot-a", "shot-b")]
        result = summarise_campaign(
            rows,
            expected_shot_ids=("shot-a", "shot-b"),
            expected_blocks=(2,),
            policies=(POLICIES[0],),
            bootstrap_samples=100,
        )
        self.assertTrue(result["design"]["complete"])
        self.assertEqual(result["design"]["expected_episodes"], 2)
        self.assertEqual(result["policies"][POLICIES[0]]["saves"], 2)
        self.assertEqual(result["primary_comparison"]["status"], "not_requested")
        self.assertNotIn("effects", result["primary_comparison"])

    def test_markdown_report_uses_recorded_results_and_qualified_intervals(self) -> None:
        summary = _summarise(_campaign())
        rendered = render_markdown({"summary": summary, "episode_count": 18, "pilot": False, "status": "passed"})
        self.assertIn("Recorded **18/18 episodes**", rendered)
        self.assertIn("| Two-gate | 6/6 (100.0%)", rendered)
        self.assertIn("all differences", rendered.lower())
        self.assertIn("Conditional 95% interval", rendered)
        self.assertIn("not an equivalence test", rendered)
        self.assertIn("Only 3 replicate block(s)", rendered)
        self.assertIn("Deadline-only 20.000 ms", rendered)
        self.assertIn("Scheduled cycle overruns", rendered)
        self.assertIn("Incomplete requests", rendered)

    def test_markdown_incomplete_report_does_not_invent_an_interval(self) -> None:
        rows = _campaign()
        rows.pop()
        rendered = render_markdown({"summary": _summarise(rows), "status": "failed", "failures": ["missing episode"]})
        self.assertIn("Primary comparison unavailable: `incomplete_design`", rendered)
        self.assertNotIn("Conditional 95% interval", rendered)
        self.assertIn("- missing episode", rendered)
        self.assertIn("known; 5/6 completed", rendered)


if __name__ == "__main__":
    unittest.main()
