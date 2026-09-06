"""Serial authority controller for the WP12 closed-loop experiment.

This experiment adapter mirrors the native policy gates. It has no clocks,
threads, provider transport or simulator calls. The owner supplies each published
observation and acknowledges local submission after ``environment.step`` returns.
A model target lasts one control step; recovery is recomputed at the next step.
The environment's initial action lock is accounted for separately.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from provider.adapters import ACTION_FRAME, ProviderError, validate_action, validate_observation

POLICIES = (
    "deadline_only",
    "invocation_scoped_admission_only",
    "invocation_scoped_two_gate",
)


@dataclass(frozen=True)
class BoundaryDecision:
    """One requested target and its expected effective source for this step."""

    action: list[float] | None
    selected_source: str
    applied_source: str
    request_id: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)


class SerialPolicyController:
    """Own one request through admission and its next-boundary dispatch.

    All policies check the 120 ms deadline and six-step source age at the actual
    admission boundary. Only two-gate repeats deadline, source-age and context
    validation at dispatch, as in the native adapter. Deadline-only omits context
    at admission. Every policy requires a live episode and unchanged payload.

    ``record_submission`` must follow a model decision before another boundary.
    An ambiguous hand-off is recorded and must abort the enclosing campaign; this
    adapter never retries. Request identities and generations cannot be reused.
    """

    def __init__(
        self,
        policy: str,
        *,
        deadline_ms: int = 120,
        source_age_limit_steps: int = 6,
    ) -> None:
        if policy not in POLICIES:
            raise ValueError(f"unknown authority policy: {policy}")
        if deadline_ms <= 0 or source_age_limit_steps < 0:
            raise ValueError("deadline and source-age limits are invalid")
        self.policy = policy
        self.deadline_ns = deadline_ms * 1_000_000
        self.source_age_limit_steps = source_age_limit_steps
        self._records: list[dict[str, Any]] = []
        self._request: dict[str, Any] | None = None
        self._generation = 0
        self._seen_ids: set[str] = set()
        self._admitted_action: list[float] | None = None
        self._submission_pending = False
        self._episode_active = True
        self._last_step = -1
        self._last_ns = -1

    @property
    def has_active_request(self) -> bool:
        """An admitted handle remains active until dispatch or rejection."""

        return self._request is not None

    @property
    def request_records(self) -> list[dict[str, Any]]:
        """Return an isolated accounting snapshot, including undelivered requests."""

        return copy.deepcopy(self._records)

    def start_request(
        self,
        *,
        request_id: str,
        generation: int,
        created_ns: int,
        source_observation_step: int,
        captured_context_id: str,
    ) -> None:
        if not self._episode_active or self.has_active_request:
            raise RuntimeError("a request requires a live, idle owner")
        if not request_id or request_id in self._seen_ids:
            raise ValueError("request identity must be new and non-empty")
        if generation <= self._generation or created_ns < self._last_ns:
            raise ValueError("request generation or creation clock regressed")
        if source_observation_step < 0 or not captured_context_id:
            raise ValueError("request source step and context are required")
        self._generation = generation
        self._seen_ids.add(request_id)
        self._request = {
            "request_id": request_id,
            "generation": generation,
            "request_created_monotonic_ns": created_ns,
            "source_observation_step": source_observation_step,
            "captured_context_id": captured_context_id,
            "policy": self.policy,
            "status": "incomplete",
            "admission_decision": "pending",
            "admission_reason": None,
            "dispatch_decision": "not_admitted",
            "dispatch_reason": None,
            "response_after_episode": False,
            "submission_attempts": [],
            "accepted_model_commands": 0,
            "terminal": False,
        }
        self._records.append(self._request)

    def _finish(self) -> None:
        assert self._request is not None
        self._request["terminal"] = True
        self._request = None
        self._admitted_action = None
        self._submission_pending = False

    def _full_authority(
        self, observation_step: int, monotonic_ns: int, current_context_id: str
    ) -> dict[str, bool]:
        assert self._request is not None
        age = observation_step - self._request["source_observation_step"]
        return {
            "owner_inactive": not self._episode_active,
            "generation_obsolete": self._request["generation"] != self._generation,
            "deadline_expired": monotonic_ns
            > self._request["request_created_monotonic_ns"] + self.deadline_ns,
            "source_too_old": age < 0 or age > self.source_age_limit_steps,
            "context_obsolete": not current_context_id
            or current_context_id != self._request["captured_context_id"],
        }

    @staticmethod
    def _reason(flags: dict[str, bool], *, include_context: bool = True) -> str | None:
        for key in ("owner_inactive", "generation_obsolete", "deadline_expired", "source_too_old"):
            if flags[key]:
                return key
        if include_context and flags["context_obsolete"]:
            return "context_changed"
        return None

    @staticmethod
    def _delivery_status(delivery: dict[str, Any]) -> tuple[str, list[float] | None]:
        if delivery.get("transport_error") is not None:
            return "transport_error", None
        if delivery.get("ok") is not True:
            return "provider_error", None
        if delivery.get("action_type", "continuous") != "continuous":
            return "invalid_output", None
        if delivery.get("action_frame", ACTION_FRAME) != ACTION_FRAME:
            return "invalid_output", None
        try:
            return "response", validate_action(delivery.get("action"))
        except (ProviderError, TypeError, ValueError):
            return "invalid_output", None

    def boundary(
        self,
        *,
        observation_step: int,
        monotonic_ns: int,
        current_context_id: str,
        public_observation: list[float],
        delivery: dict[str, Any] | None = None,
        episode_active: bool = True,
        action_locked: bool = False,
    ) -> BoundaryDecision:
        """Publish a boundary, then dispatch an older admission or admit delivery.

        A reply delivered on this boundary can only dispatch on a later control
        boundary. Repeated terminal boundaries may drain an outstanding reply;
        no target is selected after termination. Delivery cannot be replayed.
        """

        public = validate_observation(public_observation)
        if self._submission_pending:
            raise RuntimeError("acknowledge the reserved submission before another boundary")
        if monotonic_ns < self._last_ns or observation_step < self._last_step:
            raise ValueError("published boundary regressed")
        if episode_active and observation_step == self._last_step:
            raise ValueError("a live control boundary must advance the observation step")
        if episode_active and not self._episode_active:
            raise RuntimeError("an ended episode cannot regain authority")
        self._last_ns = monotonic_ns
        self._last_step = observation_step
        self._episode_active = episode_active
        events: list[dict[str, Any]] = []
        if delivery is not None:
            if self._request is None or self._admitted_action is not None:
                raise RuntimeError("delivery does not belong to a waiting request")
            if delivery.get("request_id") != self._request["request_id"]:
                raise ValueError("provider response request identity mismatch")
            delivered_ns = delivery.get("client_received_monotonic_ns")
            if delivered_ns is not None and (
                int(delivered_ns) > monotonic_ns
                or int(delivered_ns) < self._request["request_created_monotonic_ns"]
            ):
                raise ValueError("provider delivery is outside the owner boundary")

        if self._request is not None and self._admitted_action is not None:
            record = self._request
            flags = self._full_authority(observation_step, monotonic_ns, current_context_id)
            record.update(
                dispatch_observation_step=observation_step,
                dispatch_monotonic_ns=monotonic_ns,
                dispatch_context_id=current_context_id,
                dispatch_source_age_steps=observation_step - record["source_observation_step"],
                dispatch_authority=flags,
                context_obsolete_at_dispatch=flags["context_obsolete"],
                obsolete_any_at_dispatch=any(flags.values()),
            )
            reason = self._reason(flags) if self.policy == POLICIES[2] else (
                "owner_inactive" if flags["owner_inactive"] else
                "generation_obsolete" if flags["generation_obsolete"] else None
            )
            try:
                action = validate_action(self._admitted_action)
            except ProviderError:
                reason = "invalid_output"
                action = []
            if reason is not None:
                record.update(dispatch_decision="rejected", dispatch_reason=reason)
                events.append({"phase": "dispatch", "decision": "rejected", "reason": reason,
                               "request_id": record["request_id"]})
                self._finish()
            else:
                attempt = {
                    "submission_monotonic_ns": monotonic_ns,
                    "observation_step": observation_step,
                    "accepted": False,
                    "acknowledged": False,
                    "ambiguous": False,
                    "obsolete": any(flags.values()),
                    "obsolete_any": any(flags.values()),
                    "context_obsolete": flags["context_obsolete"],
                    "authority_failures": [name for name, failed in flags.items() if failed],
                    "action_locked": action_locked,
                    "action": list(action),
                }
                record["submission_attempts"].append(attempt)
                record.update(dispatch_decision="submission_pending", dispatch_reason=None)
                self._submission_pending = True
                events.append({"phase": "dispatch", "decision": "submission_pending",
                               "request_id": record["request_id"], **attempt})
                return BoundaryDecision(
                    list(action), "model", "hold" if action_locked else "model",
                    record["request_id"], events,
                )

        if delivery is not None:
            assert self._request is not None
            record = self._request
            status, action = self._delivery_status(delivery)
            flags = self._full_authority(observation_step, monotonic_ns, current_context_id)
            record.update(
                status=status,
                response_after_episode=not episode_active,
                admission_observation_step=observation_step,
                admission_monotonic_ns=monotonic_ns,
                admission_context_id=current_context_id,
                admission_source_age_steps=observation_step - record["source_observation_step"],
                admission_authority=flags,
                context_obsolete_at_admission=flags["context_obsolete"],
                obsolete_any_at_admission=any(flags.values()),
            )
            reason = self._reason(flags, include_context=self.policy != POLICIES[0])
            if status != "response":
                reason = status
            if reason is not None:
                record.update(admission_decision="rejected", admission_reason=reason)
                events.append({"phase": "admission", "decision": "rejected", "reason": reason,
                               "request_id": record["request_id"]})
                self._finish()
            else:
                assert action is not None
                self._admitted_action = list(action)
                record.update(admission_decision="accepted", admission_reason=None,
                              dispatch_decision="pending", admitted_action=list(action))
                events.append({"phase": "admission", "decision": "accepted",
                               "request_id": record["request_id"]})

        if not episode_active:
            return BoundaryDecision(None, "terminal_hold", "hold", events=events)
        indices = (16, 17) if public[18] >= 0.5 else (14, 15)
        recovery = [public[index] for index in indices]
        return BoundaryDecision(recovery, "recovery", "hold" if action_locked else "recovery",
                                events=events)

    def record_submission(
        self,
        *,
        accepted: bool,
        monotonic_ns: int,
        ambiguous: bool = False,
    ) -> None:
        """Record the synchronous host's acknowledgement, exactly once.

        Clock advancement during the host call does not retroactively invalidate
        the attempt: authority is measured at its local submission boundary.
        An unacknowledged exception must be marked ambiguous and abort the run.
        """

        if not self._submission_pending or self._request is None:
            raise RuntimeError("there is no reserved model submission")
        if accepted and ambiguous:
            raise ValueError("an accepted acknowledgement cannot be ambiguous")
        attempt = self._request["submission_attempts"][-1]
        if monotonic_ns < attempt["submission_monotonic_ns"]:
            raise ValueError("submission acknowledgement clock regressed")
        attempt.update(accepted=accepted, acknowledged=True, ambiguous=ambiguous,
                       acknowledged_monotonic_ns=monotonic_ns)
        self._request.update(
            dispatch_decision="accepted" if accepted else "ambiguous" if ambiguous else "rejected",
            dispatch_reason=None if accepted else "ambiguous_submission" if ambiguous else "host_rejected",
            accepted_model_commands=int(accepted),
        )
        self._last_ns = monotonic_ns
        self._finish()
