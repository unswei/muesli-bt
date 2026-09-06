"""Closed-loop worker checks using deterministic provider and simulator doubles.

The real TCP transport is covered by ``test_wp11``. Here completed Futures remove
OS scheduling from gate tests while exercising the actual WP12 episode worker,
canonical trace writer and policy/physics replay.
"""

from __future__ import annotations

import json
import queue
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXAMPLE_ROOT))

import wp12_episode
from wp12_controller import POLICIES


class _ImmediateExecutor:
    """Resolve each real worker submission before the next owner boundary."""

    def __init__(self, **kwargs):
        self.outstanding = False

    def submit(self, function, request):
        if self.outstanding:
            raise AssertionError("provider requests overlapped within an episode")
        self.outstanding = True
        future = Future()
        try:
            future.set_result(function(request))
        except Exception as exc:
            future.set_exception(exc)
        finally:
            self.outstanding = False
        return future

    def shutdown(self, **kwargs):
        pass


class _ObservationProviderClient:
    """Compatible transport returning a bounded function of its own observation."""

    def __init__(self, *args, **kwargs):
        self.session_id = None

    def reset(self, session_id, request_id):
        self.session_id = session_id
        return {"ok": True, "request_id": request_id}

    def call(self, request):
        if request["session_id"] != self.session_id:
            raise AssertionError("provider received another episode's state")
        stamp = time.monotonic_ns()
        observation = request["observation"]
        return {"ok": True, "request_id": request["request_id"],
                "action": [0.7 + 0.1 * observation[14], -0.6],
                "server_received_monotonic_ns": stamp,
                "server_started_monotonic_ns": stamp,
                "server_finished_monotonic_ns": stamp,
                "client_received_monotonic_ns": stamp}

    def close(self):
        pass


class _PublicDynamics:
    """Simple deterministic dynamics, including the real initial-lock convention."""

    def __init__(self, protocol):
        self.lock_steps = protocol["workload"]["action_lock_steps"]
        self.timeout = protocol["workload"]["timeout_steps"]
        self.step_index = 0
        self.mallet = [0.0, 0.0]

    def _observation(self):
        # An observed scene change falls between the first admission and dispatch.
        puck = [0.0, 0.0] if self.step_index < 2 else [0.25, 0.0]
        return [0.0] * 14 + self.mallet + puck + [1.0]

    def _info(self):
        return {"observation_step": self.step_index,
                "action_locked": self.step_index < self.lock_steps,
                "outcome": "returned" if self.step_index == self.timeout else "pending"}

    def reset(self, **kwargs):
        self.step_index = 0
        self.mallet = [0.0, 0.0]
        return self._observation(), self._info()

    def step(self, action):
        if self.step_index >= self.timeout:
            raise AssertionError("the worker actuated after episode termination")
        if self.step_index >= self.lock_steps:
            self.mallet = [float(x) for x in action]
        self.step_index += 1
        return self._observation(), 0.0, self.step_index == self.timeout, False, self._info()

    def close(self):
        pass


def _protocol(*, lock_steps=0, timeout_steps=12):
    return {"authority": {"deadline_ms": 120, "source_age_limit_steps": 6},
            "workload": {"control_period_ms": 20, "action_lock_steps": lock_steps,
                         "timeout_steps": timeout_steps},
            "context_policy": {"displacement_threshold": 0.1},
            "episode_seed": 6303, "frozen_protocol_sha256": "test-protocol",
            "analysis": {"known_outcomes": ["returned"]}}


class WP12EpisodeTest(unittest.TestCase):
    def _run(self, directory, policy, *, protocol=None):
        protocol = _protocol() if protocol is None else protocol
        event = threading.Event()
        event.set()
        shot = SimpleNamespace(shot=SimpleNamespace(shot_id="test-shot"))
        with patch.object(wp12_episode, "environment_for", _PublicDynamics), \
             patch.object(wp12_episode, "LiveProviderClient", _ObservationProviderClient), \
             patch.object(wp12_episode, "ThreadPoolExecutor", _ImmediateExecutor):
            result = wp12_episode.run_episode(
                1, shot, protocol, {"host": "localhost", "port": 1}, 1, policy,
                str(directory), queue.Queue(), event,
                SimpleNamespace(value=time.monotonic_ns()),
            )
            self.assertEqual(result["errors"], [])
            self.assertTrue(result["completed"])
            episode_dir = directory / result["episode_id"]
            replay = wp12_episode.replay_episode(episode_dir, shot, protocol)
        events = [json.loads(line) for line in (episode_dir / "events.jsonl").read_text().splitlines()]
        self.assertEqual(replay["status"], "passed")
        self.assertEqual(replay["maximum_public_observation_error"], 0.0)
        self.assertEqual(replay["control_intervals"], protocol["workload"]["timeout_steps"])
        return result, events

    def test_every_policy_queries_its_own_resulting_observations_and_replays_exactly(self):
        results = {}
        traces = {}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for policy in POLICIES:
                results[policy], traces[policy] = self._run(root, policy)
        for policy, result in results.items():
            controls = {row["tick"]: row["data"] for row in traces[policy]
                        if row["data"]["phase"] == "control_interval"}
            self.assertTrue(result["save"])
            for request in result["requests"]:
                step = request["source_observation_step"]
                public = request["provider_request"]["observation"]
                self.assertEqual(public, controls[step]["observation_before"])
                if step > 0:
                    self.assertEqual(public, controls[step - 1]["observation_after"])
                expected_action = [0.7 + 0.1 * public[14], -0.6]
                self.assertEqual(request["response"]["action"], expected_action)
                self.assertTrue(request["terminal"])
            model_steps = [step for step, row in controls.items() if row["selected_source"] == "model"]
            self.assertGreater(len(model_steps), 0)
            for step in model_steps:
                self.assertEqual(controls[step]["observation_after"][14:16], controls[step]["action"])
                if step + 1 in controls:
                    self.assertEqual(controls[step + 1]["selected_source"], "recovery")
        admission = results[POLICIES[1]]
        two_gate = results[POLICIES[2]]
        first_admission = admission["requests"][0]
        first_two_gate = two_gate["requests"][0]
        self.assertEqual(first_admission["admission_decision"], "accepted")
        self.assertEqual(first_two_gate["admission_decision"], "accepted")
        self.assertEqual(first_admission["dispatch_decision"], "accepted")
        self.assertEqual(first_two_gate["dispatch_reason"], "context_changed")
        self.assertTrue(first_admission["submission_attempts"][0]["context_obsolete"])
        self.assertEqual(first_two_gate["submission_attempts"], [])
        self.assertNotEqual(admission["requests"][1]["provider_request"]["observation"],
                            two_gate["requests"][1]["provider_request"]["observation"])
        self.assertNotEqual(admission["requests"][1]["response"]["action"],
                            two_gate["requests"][1]["response"]["action"])

    def test_initial_five_step_lock_has_no_off_by_one_and_no_persistent_model_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            result, events = self._run(Path(temporary), POLICIES[1], protocol=_protocol(lock_steps=5))
        controls = [row["data"] for row in events if row["data"]["phase"] == "control_interval"]
        self.assertEqual([row["applied_source"] for row in controls[:5]], ["hold"] * 5)
        self.assertNotEqual(controls[5]["applied_source"], "hold")
        self.assertTrue(all(row["observation_after"][14:16] == [0.0, 0.0] for row in controls[:5]))
        initial_model = controls[2]
        self.assertEqual(initial_model["selected_source"], "model")
        self.assertEqual(initial_model["applied_source"], "hold")
        self.assertEqual(controls[3]["selected_source"], "recovery")
        self.assertTrue(result["requests"][0]["submission_attempts"][0]["accepted"])
        self.assertTrue(result["requests"][0]["submission_attempts"][0]["action_locked"])
        for earlier, later in zip(controls, controls[1:]):
            if earlier["selected_source"] == "model":
                self.assertEqual(later["selected_source"], "recovery")

    def test_terminal_drain_keeps_last_response_and_never_steps_after_termination(self):
        with tempfile.TemporaryDirectory() as temporary:
            result, events = self._run(Path(temporary), POLICIES[2], protocol=_protocol(timeout_steps=12))
        self.assertEqual(len(result["control_intervals"]), 12)
        self.assertTrue(result["requests"][-1]["response_after_episode"])
        self.assertEqual(result["requests"][-1]["admission_reason"], "owner_inactive")
        self.assertEqual(sum(len(row["submission_attempts"]) for row in result["requests"]),
                         sum(interval["selected_source"] == "model" for interval in result["control_intervals"]))
        self.assertTrue(all(row["terminal"] for row in result["requests"]))
        for row in events:
            if row["data"]["phase"] == "boundary" and not row["data"]["arguments"]["episode_active"]:
                self.assertIsNone(row["data"]["decision"]["action"])


    def test_step_failures_retain_pending_outputs_and_ambiguous_submissions(self):
        for failure_step in (0, 2):
            with self.subTest(failure_step=failure_step), tempfile.TemporaryDirectory() as temporary:
                class FailingDynamics(_PublicDynamics):
                    def step(self, action):
                        if self.step_index == failure_step:
                            raise RuntimeError("injected simulator failure")
                        return super().step(action)

                protocol = _protocol()
                event = threading.Event()
                event.set()
                shot = SimpleNamespace(shot=SimpleNamespace(shot_id="test-shot"))
                with patch.object(wp12_episode, "environment_for", FailingDynamics), \
                     patch.object(wp12_episode, "LiveProviderClient", _ObservationProviderClient), \
                     patch.object(wp12_episode, "ThreadPoolExecutor", _ImmediateExecutor):
                    result = wp12_episode.run_episode(
                        1, shot, protocol, {"host": "localhost", "port": 1}, 1, POLICIES[1],
                        temporary, queue.Queue(), event,
                        SimpleNamespace(value=time.monotonic_ns()),
                    )
                self.assertFalse(result["completed"])
                self.assertIsNone(result["save"])
                self.assertEqual(len(result["control_intervals"]), failure_step)
                self.assertTrue(result["errors"])
                self.assertEqual(len(result["requests"]), 1)
                record = result["requests"][0]
                self.assertIn("provider_request", record)
                self.assertIn("response", record)
                self.assertTrue(record["terminal"])
                self.assertEqual(record["accepted_model_commands"], 0)
                if failure_step == 0:
                    self.assertTrue(record["response_after_episode"])
                    self.assertEqual(record["admission_reason"], "owner_inactive")
                else:
                    self.assertEqual(record["dispatch_decision"], "ambiguous")
                    self.assertTrue(record["submission_attempts"][0]["ambiguous"])
                    self.assertFalse(record["submission_attempts"][0]["accepted"])


if __name__ == "__main__":
    unittest.main()
