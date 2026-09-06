"""Accounting, terminal-boundary and timing checks for the derived WP11 audit."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXAMPLE_ROOT))

from reanalyse_wp11 import (
    POLICIES, ReportingError, analyse_timing, audit, interval_summary,
    semantic_sha256, write_outputs,
)


def fixture():
    """Explicit expected decisions, independent of the production replay runner."""
    timeline = [
        {"session_id": "episode", "observation_step": step,
         "monotonic_ns": timestamp * 1_000_000, "context_id": context,
         "episode_active": step < 5}
        for step, (timestamp, context) in enumerate(
            ((0, "A"), (5, "A"), (31, "B"), (45, "B"), (65, "B"), (85, "B")))
    ]
    records, decisions = [], {policy: [] for policy in POLICIES}
    specifications = [
        # identity, delivery ms, captured, source step, admission/dispatch context,
        # age, policy admissions, calls, reasons
        ("early", 6, "A", 0, "B", "B", 2, (1, 0, 0), (1, 0, 0),
         ("dispatched", "context_changed_at_admission", "context_changed_at_admission")),
        ("late", 2, "A", 0, "A", "B", 1, (1, 1, 1), (1, 1, 0),
         ("dispatched", "dispatched", "context_changed_at_dispatch")),
        ("control", 32, "B", 2, "B", "B", 1, (1, 1, 1), (1, 1, 1),
         ("dispatched",) * 3),
        ("terminal_dispatch", 46, "B", 3, "B", "B", 1, (1, 1, 1), (0, 0, 0),
         ("owner_inactive_at_dispatch",) * 3),
        ("terminal_admission", 66, "B", 4, "B", None, 1, (0, 0, 0), (0, 0, 0),
         ("owner_inactive",) * 3),
        ("after_terminal", 86, "B", 4, None, None, 7, (0, 0, 0), (0, 0, 0),
         ("owner_inactive",) * 3),
        ("early_terminal", 66, "A", 0, "B", None, 5, (0, 0, 0), (0, 0, 0),
         ("owner_inactive",) * 3),
    ]
    for identity, delivery, captured, source, ac, dc, age, admitted, called, reasons in specifications:
        response = {"ok": True, "request_id": identity, "session_id": "episode", "action": [0.2, 0.1],
                    "client_sent_monotonic_ns": 1, "server_received_monotonic_ns": 2,
                    "server_started_monotonic_ns": 3, "server_finished_monotonic_ns": 4,
                    "client_received_monotonic_ns": delivery * 1_000_000}
        record = {"request_id": identity, "session_id": "episode", "captured_context_id": captured,
                  "source_observation_step": source, "request_created_monotonic_ns": 0, "response": response,
                  "response_sha256": semantic_sha256({"action": response["action"], "request_id": identity})}
        record["record_sha256"] = semantic_sha256(record)
        records.append(record)
        for index, policy in enumerate(POLICIES):
            row = {"policy": policy, "request_id": identity, "provider_record_sha256": record["record_sha256"],
                   "captured_context_id": captured, "admission_context_id": ac, "dispatch_context_id": dc,
                   "timely": True, "source_age_steps": age, "admitted": bool(admitted[index]),
                   "capability_call": bool(called[index]), "reason": reasons[index],
                   "obsolete_admission": bool(admitted[index] and captured != ac),
                   "obsolete_dispatch": bool(called[index] and captured != dc)}
            row["decision_sha256"] = semantic_sha256(row)
            decisions[policy].append(row)
    capture = {"provider_records": records, "context_timeline": timeline,
               "episodes": [{"session_id": "episode"}], "workload": {
                   "control_period_ms": 20, "total_cycles": 5, "cycle_overruns": 0,
                   "control_boundary_interval": interval_summary([5_000_000, 26_000_000, 14_000_000, 20_000_000, 20_000_000], 20_000_000)}}
    replay = {"decisions": decisions, "policies": {},
              "provider": {"responses": len(records), "errors": 0, "invalid_outputs": 0},
              "natural_authority_loss": {"before_admission": 2, "after_admission": 1}}
    for policy, rows in decisions.items():
        controls = [row for row in rows if row["captured_context_id"] == row["admission_context_id"] == row["dispatch_context_id"]]
        control_calls = sum(row["capability_call"] for row in controls)
        replay["policies"][policy] = {
            "records": len(rows), "admissions": sum(row["admitted"] for row in rows),
            "capability_calls": sum(row["capability_call"] for row in rows),
            "obsolete_admissions": sum(row["obsolete_admission"] for row in rows),
            "obsolete_dispatches": sum(row["obsolete_dispatch"] for row in rows),
            "valid_no_change_controls": len(controls), "valid_no_change_dispatches": control_calls,
            "valid_no_change_dispatch_rate": control_calls / len(controls)}
    report = {"measurements": {"provider_responses": len(records), "cycle_overrun_rate": 0}}
    documents = (capture, replay, report, {"authority": {"deadline_ms": 120, "source_age_limit_steps": 6}})
    reseal(documents)
    return documents


def reseal(documents):
    """Refresh outer digests so contradiction tests exercise semantic checks."""
    capture, replay, report, _ = documents
    replay["capture_sha256"] = semantic_sha256(capture)
    for policy, rows in replay["decisions"].items():
        for row in rows:
            row["decision_sha256"] = semantic_sha256({key: value for key, value in row.items() if key != "decision_sha256"})
        replay["policies"][policy]["decision_set_sha256"] = semantic_sha256(rows)
    report["policies"] = copy.deepcopy(replay["policies"])
    report["provider"] = copy.deepcopy(replay["provider"])
    report["natural_authority_loss"] = copy.deepcopy(replay["natural_authority_loss"])
    report["capture_file_sha256"] = semantic_sha256(capture)
    report["replay_file_sha256"] = semantic_sha256(replay)


class WP11ReportingTest(unittest.TestCase):
    def test_partition_and_terminal_subreasons_are_exhaustive(self):
        result = audit(*fixture())
        self.assertEqual(result["provider_outputs"], 7)
        self.assertEqual(result["context_categories"], {
            "context_changed_before_admission": 2, "context_changed_after_admission": 1,
            "unchanged_context_control": 2, "outside_reported_context_categories": 2})
        self.assertEqual(result["previously_unaccounted_outputs"]["exact_owner_reasons"], {
            "delivery_after_terminal_boundary": 1, "admission_at_terminal_boundary": 1,
            "next_dispatch_boundary_terminal": 1})
        self.assertEqual(result["context_category_by_policy_final_reason"]["context_changed_before_admission"][POLICIES[2]],
                         {"context_changed_at_admission": 1, "owner_inactive": 1})

    def test_boundary_intervals_and_schedule_overruns_have_distinct_denominators(self):
        timing = analyse_timing(fixture()[0])
        full = timing["all_initial_start_and_post_step_intervals"]
        self.assertEqual(full["samples"], 5)
        self.assertEqual(full["intervals_exceeding_period"], 1)  # Exactly 20 ms is excluded.
        self.assertGreater(full["p95_ms"], 20)
        self.assertEqual(timing["scheduled_cycle_overruns"]["reported_count"], 0)
        self.assertEqual(timing["post_step_to_post_step_intervals_excluding_initial"]["samples"], 4)
        self.assertEqual(timing["final_terminal_intervals"]["median_ms"], 20)

    def test_missing_policy_record_is_rejected(self):
        documents = fixture()
        documents[1]["decisions"][POLICIES[0]].pop()
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "missing or extra policy decision"):
            audit(*documents)

    def test_duplicate_policy_record_is_rejected(self):
        documents = fixture()
        rows = documents[1]["decisions"][POLICIES[0]]
        rows.append(copy.deepcopy(rows[0]))
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "duplicate policy request"):
            audit(*documents)

    def test_duplicate_provider_record_is_rejected(self):
        documents = fixture()
        rows = documents[0]["provider_records"]
        rows.append(copy.deepcopy(rows[0]))
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "duplicate provider request"):
            audit(*documents)

    def test_incorrect_rejection_reason_is_reconstructed_and_rejected(self):
        documents = fixture()
        documents[1]["decisions"][POLICIES[2]][0]["reason"] = "owner_inactive"
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "reconstructed decision mismatch"):
            audit(*documents)

    def test_record_digest_corruption_is_rejected(self):
        documents = fixture()
        documents[0]["provider_records"][0]["source_observation_step"] += 1
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "record_sha256 mismatch"):
            audit(*documents)

    def test_context_summary_contradiction_is_rejected(self):
        documents = fixture()
        documents[1]["natural_authority_loss"]["before_admission"] += 1
        reseal(documents)
        with self.assertRaisesRegex(ReportingError, "early context total mismatch"):
            audit(*documents)

    def test_clock_units_cannot_silently_change_to_milliseconds(self):
        capture = fixture()[0]
        for boundary in capture["context_timeline"]:
            boundary["monotonic_ns"] //= 1_000_000
        with self.assertRaisesRegex(ReportingError, "recorded boundary summary mismatch"):
            analyse_timing(capture)

    def test_missing_terminal_boundary_is_rejected(self):
        capture = fixture()[0]
        capture["context_timeline"].pop()
        with self.assertRaisesRegex(ReportingError, "missing terminal boundary"):
            analyse_timing(capture)

    def test_missing_intermediate_boundary_is_rejected(self):
        capture = fixture()[0]
        capture["context_timeline"].pop(2)
        with self.assertRaisesRegex(ReportingError, "missing or repeated observation step"):
            analyse_timing(capture)

    def test_impossible_scheduled_overrun_counter_is_rejected(self):
        capture = fixture()[0]
        capture["workload"]["cycle_overruns"] = 6
        with self.assertRaisesRegex(ReportingError, "impossible scheduled overrun count"):
            analyse_timing(capture)

    def test_csv_retains_all_policies_and_provider_identities(self):
        result = audit(*fixture())
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            write_outputs(output, result)
            self.assertEqual(len((output / "ledger.csv").read_text().splitlines()), 1 + 7 * 3)
            self.assertEqual(len((output / "missing-33.csv").read_text().splitlines()), 1 + 3 * 3)
            self.assertIn("provider_record_sha256", (output / "ledger.csv").read_text())
            self.assertIn("not accepted physical commands", (output / "report.md").read_text())


if __name__ == "__main__":
    unittest.main()
