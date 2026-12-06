# Canonical Event Log (`mbt.evt.v1`)

`muesli-bt` emits one canonical event stream. Each line is JSON (`.jsonl`) with envelope:

```json
{
  "schema": "mbt.evt.v1",
  "contract_version": "1.0.0",
  "type": "tick_begin",
  "run_id": "run-1735689600000",
  "unix_ms": 1735689600123,
  "seq": 42,
  "tick": 7,
  "data": {}
}
```

## Envelope fields

- `schema`: always `"mbt.evt.v1"`
- `contract_version`: runtime contract version (`"1.0.0"` in runtime-contract v1)
- `type`: event type
- `run_id`: run identifier
- `unix_ms`: UTC milliseconds
- `seq`: strictly increasing per run
- `tick`: optional tick index
- `data`: type-specific payload

## Event types

- `run_start`
- `run_end`
- `episode_begin`
- `episode_end`
- `bt_def`
- `tick_begin`
- `tick_end`
- `tick_audit` (opt-in `v0.7.0` audit-mode event)
- `tick_ok`, `tick_deadline_missed`
- `gc_begin`, `gc_end`
- `node_enter`
- `node_exit`
- `node_status`
- `budget_warning`
- `deadline_exceeded`
- `bb_write`
- `bb_delete`
- `bb_snapshot`
- `sched_submit`, `sched_start`, `sched_finish`, `sched_cancel`
- `planner_call_start`, `planner_call_end`
- `cap_call_start`, `cap_call_end`
- `planner_v1`
- `planner_timeout`, `vla_timeout`
- `host_action_invalid`, `fallback_used`, `fallback_failed`
- `late_result_dropped`, `cancel_acknowledged`, `cancel_late`
- `vla_submit`, `vla_poll`, `vla_cancel`, `vla_result`, `walking_target_dispatch`
- `async_cancel_requested`, `async_cancel_acknowledged`, `async_completion_dropped`, `async_authority_revoked`
- `dsl_fragment_generated`, `dsl_fragment_normalised`, `dsl_fragment_validation_ok`, `dsl_fragment_validation_failed`
- `dsl_fragment_compiled`, `subtree_install_requested`, `subtree_installed`, `subtree_install_rejected`, `subtree_replay_loaded`
- `subtree_rollback_requested`, `subtree_rolled_back`, `subtree_rollback_rejected`
- `error`

## BT definition identity

The `bt_def` event identifies the compiled tree that a run used.

For DSL-backed definitions created through `bt.compile` or `bt.load-dsl`, the payload includes:

- `source_hash`: FNV-1a 64-bit hash of the loaded or generated source DSL text;
- `canonical_dsl_hash`: FNV-1a 64-bit hash of the canonical DSL returned by `bt.to-dsl`;
- `tree_hash`: the canonical DSL hash when available, otherwise a structural fallback hash;
- `dsl`: the canonical DSL string when available.

Binary-loaded or host-created definitions may not have source DSL text. Those definitions still emit `tree_hash`, node metadata, and edge metadata.

Use these fields to connect runtime evidence back to the BT source:

- link a generated fragment proposal to the canonical event stream;
- distinguish source-format changes from canonical tree changes;
- identify which normalised BT definition was replayed;
- compare evidence artefacts without relying on file names or prose labels.

The hashes are not a security boundary. Generated fragments still need parser, normaliser, validator, capability, budget, fallback, and replay checks before execution.

## navigation job identity

For registered capabilities, `cap_call_end` records the `job_id`, `phase`, `cancel_state` and `blocking_job_id` fields when the adapter supplies them. In a Nav2 redirect, use A's job ID to join its timeout, status and cancellation observations. A locally blocked B call names A in `blocking_job_id` and records `host_reached=false`. The event data represents keyword values as strings such as `"pending_ack"`. [Navigation capability](../integration/cap-navigation-v1.md#redirecting-an-in-flight-nav2-goal)

The inspection mission emits one `error` event with `component="nav2_inspection"` and `code="handoff_unresolved"` when its hand-off is still pending at the deadline. The `reason` is `goal_acknowledgement` or `terminal_result`. The payload identifies the blocking job, both stations and their assignment revisions. `deadline_ms` and `elapsed_ms` are measured from the first redirect away from the unresolved goal. Look up subsequent `cap_call_end` records by job ID to see whether A later resolved. The Lisp host also displays the alert during the tick. Its blackboard writes to `last_inspection_operator_notice` and `mapping_frame_sequence` show the operator notice and continued frame delivery. [Inspect the Lisp mission](../examples/nav2-lisp-inspection.md) [Capture a hand-off trace](../project/nav2-inspection-roadmap.md#running-the-native-and-adapter-tests-on-humble)

## generated fragment lifecycle events

Generated subtree evidence uses these lifecycle events before any generated fragment is allowed to run:

- `dsl_fragment_generated`: a deterministic generator, template, planner, or model proposed Lisp BT data.
- `dsl_fragment_normalised`: the fragment was parsed and written as canonical DSL with a `canonical_dsl_hash`.
- `dsl_fragment_validation_ok`: grammar, host callback/capability, budget, and fallback checks accepted the fragment.
- `dsl_fragment_validation_failed`: validation rejected the fragment with a deterministic reason.
- `dsl_fragment_compiled`: an accepted canonical fragment compiled to a tree artefact.
- `subtree_install_requested`: the runtime or fixture requested installation at a documented safe point.
- `subtree_installed`: the accepted subtree was installed at the recorded tick boundary.
- `subtree_install_rejected`: installation was rejected and the previous tree remained active.
- `subtree_replay_loaded`: replay loaded the canonical generated DSL artefact by hash.
- `subtree_rollback_requested`: rollback requested restoration of a previous subtree hash.
- `subtree_rolled_back`: rollback restored the previous subtree at the recorded tick boundary.
- `subtree_rollback_rejected`: rollback was rejected and the current tree remained active.

These events are identity and evidence records. They do not make generated fragments safe by themselves. The validator and host policy still decide whether a fragment can reach execution.

## Lisp controls

- `(events.enable #t/#f)`
- `(events.enable-tick-audit #t/#f)`
- `(events.set-path "logs/run.jsonl")`
- `(events.set-flush-each-message #t/#f)`
- `(events.set-ring-size n)`
- `(events.dump [n])` -> list of JSON strings
- `(events.snapshot-bb [#t])` -> request snapshot at next tick boundary

## c++ integration hooks

- `bt::event_log::set_line_listener(...)`: consume canonical pre-serialised JSON lines for streaming transports.
- `bt::event_log::set_line_listener_queue_capacity(...)`: bound queued listener
  deliveries. The default capacity is 1024 lines.
- `bt::event_log::line_listener_dropped_count()`: inspect listener deliveries
  dropped because the queue was full or its capacity was reduced. Use
  `clear_line_listener_dropped_count()` to reset the counter.
- `bt::event_log::serialise_event_line(...)`: canonical serialiser for `mbt.evt.v1` envelopes.
- `bt::event_log::set_deterministic_time(...)`: fixed timestamp progression for deterministic fixture/test runs.
- `bt::event_log::set_allocation_whitelist_hooks(...)`: benchmark-only hook pair for marking canonical logging allocation paths during strict allocation tests.
- `bt::runtime_host::enable_deterministic_test_mode(...)`: one-call deterministic mode (fixed planner seed + deterministic event timestamps).

## Notes

- Blackboard `bb_write.preview` is size-limited (4KB JSON).
- `seq` is the authoritative ordering key for replay/monitoring.
- Concurrent emitters, including asynchronous model completions and BT ticks,
  are serialised through sequence allocation and every configured sink. Ring
  and file consumers therefore observe every record in the same `seq` order.
- Listener delivery drains an ordered queue after releasing the emission lock.
  A listener may therefore enqueue another event or wait for another emitting
  thread without blocking that thread behind the callback.
- The listener queue holds at most 1024 lines by default. When the queue is full,
  the newest listener delivery is dropped and
  `line_listener_dropped_count()` increases. Older delivered listener lines
  remain in `seq` order, but a slow listener may observe explicit sequence gaps.
  Ring and file records are unaffected. Streaming transports should hand work
  off without blocking and monitor the drop counter.
- Reducing the configured listener capacity discards the newest excess queued
  deliveries and includes them in the drop counter. A capacity of zero is
  invalid.
- The thread that starts a drain invokes the callbacks. A concurrent or
  re-entrant emitter can return after enqueueing its line but before that line's
  callback runs. Use `seq` for ordering; do not treat `emit()` return as a
  transport acknowledgement.
- `clear_line_listener()` discards queued deliveries and waits for an in-flight
  callback before returning. It is therefore the lifetime barrier to call
  before destroying state referenced by a listener. A callback may clear itself;
  that re-entrant call discards later queued deliveries without waiting on itself.
- Listener exceptions are contained. They do not escape through an unrelated
  emitter or remove the canonical ring/file record. Streaming transports must
  expose and handle their own delivery errors.
- Existing planner/vla metadata is wrapped in canonical events (for example `planner_v1`).
- Compact outcome events use `schema_version: "runtime_outcome.v1"`. They summarise evaluation outcomes such as `tick_ok`, `tick_deadline_missed`, `planner_timeout`, `vla_timeout`, `late_result_dropped`, `cancel_acknowledged`, and `cancel_late` while the detailed lifecycle events remain the source of inspection detail.
- `gc_begin` and `gc_end` are emitted when the Lisp heap collector runs through the default runtime host. Payloads use `schema_version: "gc.lifecycle.v1"`.
- The opt-in `tick_audit` event is defined in [tick audit record](tick-audit.md). The runtime emits it after `tick_end` when tick audit mode is enabled.
- File-backed event output is buffered by default. Enable `(events.set-flush-each-message #t)` when durability after each emitted event matters more than throughput.

## validation

Use two validators together:

- `tools/validate_log.py`: per-record JSON and schema validation
- `tools/validate_trace.py`: cross-event trace validation and replay comparison

Current trace-level checks include:

- `seq` ordering and duplicate detection
- completed tick delimitation with `tick_begin` / `tick_end`
- duplicate terminal `node_exit` detection
- over-budget tick evidence via `deadline_exceeded`
- async cancellation evidence after deadline overrun
- async lifecycle ordering checks such as cancel acknowledgement before request or terminal async events before submit
- first-divergence comparison reports with the divergent event index, tick, event type, field path, and any visible node id, blackboard key, async job id, planner id, or host capability

Examples:

```bash
python3 tools/validate_log.py fixtures/determinism-replay-case
python3 tools/validate_trace.py check fixtures/determinism-replay-case
python3 tools/validate_trace.py compare \
  fixtures/determinism-replay-case/events.jsonl \
  fixtures/determinism-replay-case/events.jsonl \
  --profile deterministic
```

Comparison reports keep the raw divergent events and context windows under
`comparison.first_divergence.event_a`, `event_b`, `context_a`, and `context_b`.
They also expose compact lookup fields when the event payload carries them:

- `tick`, or `tick_a` / `tick_b` when the traces diverge on tick id
- `event_type`, or `event_type_a` / `event_type_b`
- `field_path`, for example `data.status` or `data.preview.source`
- `node_id`
- `blackboard_key`
- `async_job_id`
- `host_capability`
- `planner`

Example normalisation configs live under:

- `tools/trace_validator/deterministic.toml`
- `tools/trace_validator/cross_backend.toml`

## determinism and bounded behaviour

Tooling consumers should separate three classes of guarantee:

- deterministic with fixed inputs:

  - event envelope shape
  - event ordering by `seq`
  - deterministic fixture runs created through deterministic mode
  - planner outcomes when the planner backend and seed are both deterministic

- bounded but not strictly deterministic:

  - `unix_ms`
  - wall-clock run duration
  - ROS observation timing when transport delivery jitter exists
  - best-effort tick budget and deadline behaviour

- environment-dependent:

  - live ROS transport arrival timing
  - host scheduling jitter
  - external simulator pacing
  - any callback that depends on non-deterministic external state

For replay and inspection, treat `seq` as the only strict ordering key.
Treat `tick` as the BT tick index within a run.
Treat `unix_ms` and observation `t_ms` as descriptive timing fields, not as the primary replay ordering mechanism.

## shared artefact path

Simulator-backed runs and ROS-backed runs should be exposed to tooling through the same canonical artefact shape:

- one artefact directory per run or scenario
- canonical event log at `events.jsonl`

Examples:

- `fixtures/determinism-replay-case/events.jsonl`
- `build/linux-ros2-l2/ros2_l2_artifacts/ros2_h1_success/events.jsonl`

This lets a consumer use the same validation and replay entry point for both classes of run:

```bash
python3 tools/validate_log.py fixtures/determinism-replay-case
python3 tools/validate_log.py build/linux-ros2-l2/ros2_l2_artifacts/ros2_h1_success
```

## interpreting replay failures

When replay or validation fails, classify the failure before assuming a runtime bug:

- schema failure:

  - the event line is malformed or does not satisfy `mbt.evt.v1`
  - usually indicates logger or serialisation drift

- ordering failure:

  - `seq` is missing, repeated, or out of order
  - indicates a broken event stream contract

- invariant failure:

  - expected event counts, status transitions, or policy fields do not match
  - usually indicates behavioural drift in the runtime or backend integration

- timing-only difference:

  - `unix_ms` or observation times differ while `seq`, event types, and decision payloads still match
  - usually indicates bounded-but-not-deterministic timing variance, not semantic drift

- transport-context difference:

  - ROS runs may differ in arrival timing or pacing while still remaining conformant
  - if the canonical decisions and event ordering remain valid, treat this as transport variance first

For ROS-backed runs, inspect `run_start.data.capabilities` before drawing conclusions:

- `time_source`
- `use_sim_time`
- `obs_timestamp_source`

Those fields explain whether timestamp differences came from ROS wall time, ROS simulation time, or message-header timestamps.

For long-running multi-episode experiments, prefer the summary anchors in the canonical stream:

- `episode_begin`
- `episode_end`
- `run_end`

These events let consumers compute per-episode and per-run summaries from `events.jsonl` without depending on a separate export format.
