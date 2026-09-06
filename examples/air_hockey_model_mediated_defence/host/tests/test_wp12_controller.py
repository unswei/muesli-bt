"""Deterministic conformance checks for the closed-loop policy controller."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXAMPLE_ROOT))

from wp12_controller import POLICIES, SerialPolicyController

MS = 1_000_000


def observation(x: float = 0.0, y: float = 0.0, *, visible: bool = True) -> list[float]:
    return [0.0] * 14 + [-0.3, 0.2, x, y, float(visible)]


def start(controller: SerialPolicyController, *, request_id: str = "episode/request-1",
          generation: int = 1, created_ns: int = 0, step: int = 0,
          context: str = "episode/context-1") -> None:
    controller.start_request(request_id=request_id, generation=generation,
                             created_ns=created_ns, source_observation_step=step,
                             captured_context_id=context)


def boundary(controller: SerialPolicyController, step: int, *, milliseconds: int | None = None,
             context: str = "episode/context-1", delivery: dict | None = None,
             active: bool = True, locked: bool = False, public: list | None = None):
    return controller.boundary(observation_step=step,
                               monotonic_ns=(step * 20 if milliseconds is None else milliseconds) * MS,
                               current_context_id=context,
                               public_observation=observation() if public is None else public,
                               delivery=delivery, episode_active=active, action_locked=locked)


def response(request_id: str = "episode/request-1", *, milliseconds: int = 5,
             action: object = None, **kwargs) -> dict:
    return {"request_id": request_id, "ok": True,
            "client_received_monotonic_ns": milliseconds * MS,
            "action": [0.8, -0.6] if action is None else action, **kwargs}


class WP12ControllerTest(unittest.TestCase):
    def test_admission_waits_for_the_next_boundary_and_acknowledged_handoff(self) -> None:
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        admitted = boundary(controller, 1, delivery=response())
        self.assertEqual(admitted.selected_source, "recovery")
        self.assertTrue(controller.has_active_request)
        self.assertEqual(controller.request_records[0]["accepted_model_commands"], 0)
        dispatched = boundary(controller, 2)
        self.assertEqual(dispatched.action, [0.8, -0.6])
        self.assertEqual(dispatched.applied_source, "model")
        self.assertFalse(controller.request_records[0]["submission_attempts"][0]["accepted"])
        with self.assertRaisesRegex(RuntimeError, "acknowledge"):
            boundary(controller, 3)
        controller.record_submission(accepted=True, monotonic_ns=41 * MS)
        self.assertFalse(controller.has_active_request)
        self.assertEqual(controller.request_records[0]["accepted_model_commands"], 1)
        with self.assertRaises(RuntimeError):
            controller.record_submission(accepted=True, monotonic_ns=42 * MS)
        recovery = boundary(controller, 3, public=observation(0.2, -0.1))
        self.assertEqual(recovery.action, [0.2, -0.1])
        self.assertEqual(recovery.selected_source, "recovery")

    def test_primary_comparison_isolates_loss_after_admission(self) -> None:
        decisions = {}
        for policy in POLICIES:
            controller = SerialPolicyController(policy)
            start(controller)
            boundary(controller, 1, delivery=response())
            result = boundary(controller, 2, context="episode/context-2")
            decisions[policy] = result.selected_source
            record = controller.request_records[0]
            self.assertTrue(record["context_obsolete_at_dispatch"])
            if policy == POLICIES[2]:
                self.assertEqual(record["dispatch_reason"], "context_changed")
                self.assertEqual(record["submission_attempts"], [])
            else:
                self.assertTrue(record["submission_attempts"][0]["obsolete"])
                self.assertTrue(record["submission_attempts"][0]["context_obsolete"])
                controller.record_submission(accepted=True, monotonic_ns=40 * MS)
        self.assertEqual(decisions, {POLICIES[0]: "model", POLICIES[1]: "model",
                                     POLICIES[2]: "recovery"})

    def test_context_loss_before_admission_is_accepted_only_by_deadline_control(self) -> None:
        for policy in POLICIES:
            with self.subTest(policy=policy):
                controller = SerialPolicyController(policy)
                start(controller)
                boundary(controller, 1, delivery=response(), context="episode/context-2")
                self.assertEqual(controller.request_records[0]["admission_decision"],
                                 "accepted" if policy == POLICIES[0] else "rejected")

    def test_context_return_uses_new_revision_and_cannot_restore_old_handle(self) -> None:
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        boundary(controller, 1, public=observation(0.3, 0.0), context="episode/context-2")
        boundary(controller, 2, public=observation(0.0, 0.0), context="episode/context-3",
                 delivery=response(milliseconds=30))
        self.assertEqual(controller.request_records[0]["admission_reason"], "context_changed")
        self.assertFalse(controller.has_active_request)

    def test_admission_uses_owner_time_not_earlier_provider_delivery(self) -> None:
        for policy in POLICIES:
            with self.subTest(policy=policy):
                controller = SerialPolicyController(policy)
                start(controller)
                boundary(controller, 6, milliseconds=121, delivery=response(milliseconds=119))
                self.assertEqual(controller.request_records[0]["admission_reason"], "deadline_expired")

    def test_only_two_gate_rechecks_deadline_and_source_age_at_dispatch(self) -> None:
        for policy in POLICIES:
            with self.subTest(policy=policy):
                controller = SerialPolicyController(policy)
                start(controller)
                boundary(controller, 6, milliseconds=120, delivery=response(milliseconds=119))
                self.assertEqual(controller.request_records[0]["admission_decision"], "accepted")
                result = boundary(controller, 7, milliseconds=140)
                record = controller.request_records[0]
                self.assertTrue(record["dispatch_authority"]["deadline_expired"])
                self.assertTrue(record["dispatch_authority"]["source_too_old"])
                self.assertFalse(record["dispatch_authority"]["context_obsolete"])
                if policy == POLICIES[2]:
                    self.assertEqual(result.selected_source, "recovery")
                    self.assertEqual(record["submission_attempts"], [])
                else:
                    self.assertEqual(result.selected_source, "model")
                    self.assertTrue(record["submission_attempts"][0]["obsolete_any"])
                    self.assertFalse(record["submission_attempts"][0]["context_obsolete"])

    def test_exact_deadline_and_source_age_are_valid_at_final_check(self) -> None:
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        boundary(controller, 5, milliseconds=100, delivery=response(milliseconds=99))
        dispatched = boundary(controller, 6, milliseconds=120)
        self.assertEqual(dispatched.selected_source, "model")
        # The synchronous host call may finish after the validity boundary.
        controller.record_submission(accepted=True, monotonic_ns=150 * MS)
        attempt = controller.request_records[0]["submission_attempts"][0]
        self.assertTrue(attempt["accepted"])
        self.assertFalse(attempt["obsolete"])

    def test_source_age_rejects_independently_of_wall_clock_deadline(self) -> None:
        for policy in POLICIES:
            controller = SerialPolicyController(policy)
            start(controller)
            boundary(controller, 7, milliseconds=100, delivery=response(milliseconds=90))
            self.assertEqual(controller.request_records[0]["admission_reason"], "source_too_old")

    def test_invalid_actions_are_never_admitted_under_any_policy(self) -> None:
        invalid = ([0.0], [0.0, 0.0, 0.0], [float("nan"), 0.0],
                   [float("inf"), 0.0], [1.01, 0.0], [True, 0.0], "0,0")
        for policy in POLICIES:
            for action in invalid:
                with self.subTest(policy=policy, action=action):
                    controller = SerialPolicyController(policy)
                    start(controller)
                    boundary(controller, 1, delivery=response(action=action))
                    record = controller.request_records[0]
                    self.assertEqual(record["status"], "invalid_output")
                    self.assertEqual(record["admission_decision"], "rejected")
                    self.assertEqual(record["submission_attempts"], [])
        for invalid_field in ({"action_frame": "wrong"}, {"action_type": "discrete"}):
            controller = SerialPolicyController(POLICIES[2])
            start(controller)
            boundary(controller, 1, delivery=response(**invalid_field))
            self.assertEqual(controller.request_records[0]["status"], "invalid_output")

    def test_terminal_drain_accounts_for_reply_without_actuation(self) -> None:
        controller = SerialPolicyController(POLICIES[0])
        start(controller)
        first = boundary(controller, 1, active=False)
        self.assertIsNone(first.action)
        self.assertTrue(controller.has_active_request)
        drained = boundary(controller, 1, milliseconds=30, active=False,
                           delivery=response(milliseconds=25))
        self.assertIsNone(drained.action)
        record = controller.request_records[0]
        self.assertEqual(record["status"], "response")
        self.assertTrue(record["response_after_episode"])
        self.assertEqual(record["admission_reason"], "owner_inactive")
        self.assertTrue(record["terminal"])
        self.assertEqual(record["submission_attempts"], [])
        with self.assertRaises(RuntimeError):
            start(controller, request_id="episode/request-2", generation=2, created_ns=30 * MS)
        with self.assertRaises(RuntimeError):
            boundary(controller, 2, active=True)

    def test_termination_between_admission_and_dispatch_rejects_every_policy(self) -> None:
        for policy in POLICIES:
            controller = SerialPolicyController(policy)
            start(controller)
            boundary(controller, 1, delivery=response())
            result = boundary(controller, 2, active=False)
            self.assertIsNone(result.action)
            record = controller.request_records[0]
            self.assertEqual(record["dispatch_reason"], "owner_inactive")
            self.assertFalse(record["response_after_episode"])
            self.assertEqual(record["submission_attempts"], [])

    def test_initial_lock_separates_host_acceptance_from_effective_model_occupancy(self) -> None:
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        admitted = boundary(controller, 1, delivery=response(), locked=True)
        self.assertEqual(admitted.selected_source, "recovery")
        self.assertEqual(admitted.applied_source, "hold")
        dispatched = boundary(controller, 2, locked=True)
        self.assertEqual(dispatched.selected_source, "model")
        self.assertEqual(dispatched.applied_source, "hold")
        controller.record_submission(accepted=True, monotonic_ns=40 * MS)
        record = controller.request_records[0]
        self.assertEqual(record["accepted_model_commands"], 1)
        self.assertTrue(record["submission_attempts"][0]["action_locked"])
        recovery = boundary(controller, 3, public=observation(0.1, 0.2), locked=True)
        self.assertEqual(recovery.selected_source, "recovery")
        self.assertEqual(recovery.applied_source, "hold")

    def test_missing_visible_puck_uses_current_mallet_recovery(self) -> None:
        result = boundary(SerialPolicyController(POLICIES[2]), 0,
                          public=observation(0.8, -0.7, visible=False))
        self.assertEqual(result.action, [-0.3, 0.2])
        self.assertEqual(result.applied_source, "recovery")

    def test_each_request_has_one_terminal_outcome_and_unique_identity(self) -> None:
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        boundary(controller, 1, delivery=response())
        with self.assertRaises(RuntimeError):
            start(controller, request_id="episode/request-2", generation=2, created_ns=20 * MS)
        boundary(controller, 2)
        controller.record_submission(accepted=True, monotonic_ns=40 * MS)
        with self.assertRaises(ValueError):
            start(controller, generation=2, created_ns=40 * MS)
        start(controller, request_id="episode/request-2", generation=2,
              created_ns=40 * MS, step=2)
        boundary(controller, 3, delivery=response("episode/request-2", milliseconds=50))
        boundary(controller, 4)
        controller.record_submission(accepted=True, monotonic_ns=80 * MS)
        records = controller.request_records
        self.assertEqual([row["accepted_model_commands"] for row in records], [1, 1])
        self.assertTrue(all(row["terminal"] for row in records))
        self.assertTrue(all(len(row["submission_attempts"]) == 1 for row in records))
        records[0]["accepted_model_commands"] = 100
        self.assertEqual(controller.request_records[0]["accepted_model_commands"], 1)

    def test_provider_transport_and_ambiguous_submission_failures_remain_accounted(self) -> None:
        for delivery, status in ((response(ok=False), "provider_error"),
                                 ({"request_id": "episode/request-1", "transport_error": "disconnected"},
                                  "transport_error")):
            controller = SerialPolicyController(POLICIES[2])
            start(controller)
            boundary(controller, 1, delivery=delivery)
            self.assertEqual(controller.request_records[0]["status"], status)
            self.assertTrue(controller.request_records[0]["terminal"])
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        boundary(controller, 1, delivery=response())
        boundary(controller, 2)
        controller.record_submission(accepted=False, ambiguous=True, monotonic_ns=41 * MS)
        record = controller.request_records[0]
        self.assertEqual(record["dispatch_decision"], "ambiguous")
        self.assertEqual(record["accepted_model_commands"], 0)
        self.assertTrue(record["submission_attempts"][0]["ambiguous"])

    def test_response_cannot_move_to_another_request_or_a_future_boundary(self) -> None:
        for delivered in (response("wrong-request"), response(milliseconds=21)):
            controller = SerialPolicyController(POLICIES[2])
            start(controller)
            with self.assertRaises(ValueError):
                boundary(controller, 1, delivery=delivered)
        controller = SerialPolicyController(POLICIES[2])
        start(controller)
        boundary(controller, 1, delivery=response())
        with self.assertRaises(ValueError):
            boundary(controller, 1, milliseconds=21)


if __name__ == "__main__":
    unittest.main()
