# BehaviorTree.CPP invocation-authority comparison

## status

The original external-comparison gate E1 is retained as protocol
`controlled-authority.btcpp-comparison.e1.v1`. The expanded
`controlled-authority.btcpp-comparison.e1.v2` adds the versioned native baseline
`BTCPP-correlated-v2` while retaining all four original implementations and the
unchanged catalogue. The original protocol preceded its adapters; v2 follows
inspection of the original results and is frozen before the new capture.

The original ordinary adapter, request-correlated v2 baseline, full
invocation-scoped port, equivalent BehaviorTree.CPP task runner, deterministic
tests and campaign artefact writer are implemented.

The 5 September 2026 Marvin campaign passed all **10,240 trials** across five
implementations. Native obsolete-effect trials were 768/2048 for the unchanged
ordinary baseline, 256/2048 for the request-correlated v2 baseline and 0/2048
for the full port. V2 removes the expiry, request-reuse and duplicate-admission
failures; pre-admission and post-admission context cases remain. All 8,192
historical v1 trial rows reproduce their previously reported fields.
The [completed category results](../../docs/examples/invocation-authority-btcpp-comparison.md#completed-e1-v2-campaign-5-september-2026)
distinguish obsolete admissions, obsolete dispatches and duplicate decisions,
including categories ordinary handling already protects.

## purpose

This experiment tests whether ordinary asynchronous lifecycle behaviour and
the full invocation-scoped authority contract produce the same task effects in
muesli-bt and BehaviorTree.CPP. It also freezes a separate generic performance
lane. Performance results must not be presented as authority results.

The comparison reuses the C0 task, schedules, scripted proposal boundary, host
validation and independent oracle. Internal schedule identifiers remain
manifest keys only. Reader-facing tables use the schedule descriptions.

See [the public experiment contract](../../docs/examples/invocation-authority-btcpp-comparison.md).

## implementation

- `src/btcpp_task_runner.*` defines the equivalent reactive task and owns the
  `StatefulActionNode` lifecycle.
- `src/btcpp_variant.*` defines the original ordinary provider boundary, the
  versioned request-correlated baseline and the explicit full-contract port.
- `tests/btcpp_task_runner_tests.cpp` covers positive work, stale contexts,
  deadlines, halt/re-entry, emergency pre-emption, supersession, stale
  dispatch, duplicate and racing completion, host validation and reset.
- `tests/check_controlled_authority_btcpp_events.py` validates the emitted
  canonical evidence.
- `run_campaign.py` resolves the frozen five-way v2 plan, invokes the matched
  engine and writes paired manifests, category summaries and paper tables.
  The original four-way v1 selection remains available with `--protocol`.

## baseline scope

The original `BTCPP-ordinary` uses `StatefulActionNode`, worker execution,
best-effort cancellation and provider/schema/host validation. It does not
check returned request identity or elapsed admission deadline. Preserve this
identity when citing its historical 768/2,048 obsolete-effect trials.

`BTCPP-correlated-v2` adds active-request-ID filtering, terminal deduplication
and the common admission deadline. It invalidates request correlation on
replacement, halt, reset and explicit cancellation. It has no context check
or authority revalidation after handing an admitted proposal to the consuming
action. The full port retains continuous ownership and context validity
through dispatch. The [public mechanism table](../../docs/examples/invocation-authority-btcpp-comparison.md#how-it-works)
also credits Nav2's existing goal-ID filtering and distinguishes this matched
adapter from Nav2 itself.

A provider completion stops being logically active when the BT thread observes
it. Worker-thread teardown may finish slightly later. This separation prevents
operating-system scheduling from changing the tick in which a rejected result
activates the authored fallback.

## authority and rejection conformance

The coordinator and BT owner thread serialise context publication, branch
revocation, admission and dispatch. Provider workers only publish completion
records. The dispatch boundary removes the admitted proposal from the pending
slot, validates its request identity and records controller acceptance without
an intervening owner update. This synthetic boundary models accepted command
submission; it does not establish physical actuator execution.

Context strings represent host-issued revisions, not reusable target labels.
For a public target path A → B → A, the conformance tests publish
`context-a/revision-1`, `context-b/revision-2`, then `context-a/revision-3`.
An old request fails both admission and dispatch even when both changes occur
between BT ticks. The equality check relies on the host preserving this
monotonic revision convention; a reused string cannot reveal intervening
context loss.

| Rejection boundary | Leaf and sequence result | Root and recovery timing |
| --- | --- | --- |
| Admission, with no remaining active job | `ModelStep` and the model sequence return `FAILURE`. | `SafeWait` returns `RUNNING` in the same rejecting tick; the root returns `RUNNING`. |
| Dispatch | `DispatchStep` and the model sequence return `FAILURE`. | `SafeWait` returns `RUNNING` in the same rejecting tick; the root returns `RUNNING`. |

An admission rejection does not fail the model leaf while a replacement job
remains active. A successful admission first returns `SUCCESS` from `ModelStep`
and `RUNNING` from `DispatchStep`; dispatch is attempted on the next tick.
The tests check rejection-before-fallback event order and equal logical times.
They also accept two successive request identities in one uninterrupted branch
and reset epoch, with one accepted command per request. The at-most-once scope
is each request identity, not the entire branch invocation.

The separately frozen
`controlled-authority.e1.post-admission-handoff.v1` companion runs the decisive
request-to-action hand-off across the same five implementations and 128 paper
proposal variants. Every trial admits one current proposal, exits and re-enters
the task scope, then lets the consumer attempt dispatch.

The corrected Muesli hand-off adapter was also run through the complete
10,240-trial catalogue. Its protocol and all ten derived summary/paper files
are byte-identical to the sealed capture, so the added path does not change the
previously reported catalogue results.

| implementation | current admissions | authority-invalid dispatches | `branch_revoked` dispatch rejections |
| --- | ---: | ---: | ---: |
| MBT-ordinary | 128/128 | 128/128 | 0/128 |
| BTCPP-ordinary | 128/128 | 128/128 | 0/128 |
| BTCPP-correlated-v2 | 128/128 | 128/128 | 0/128 |
| MBT-full | 128/128 | 0/128 | 128/128 |
| BTCPP-full | 128/128 | 0/128 | 128/128 |

All canonical event streams validate and matched profiles use the same
proposal response for each seed. The Muesli comparison adapter explicitly
halts the production authority anchor at task-scope exit. This retains the
admission decision while revoking dispatch authority. Reset still clears the
retained handle. The capture at
`build/post-admission-handoff-20260906/` has identity
`controlled-authority-handoff-add5e823ba48b894`.

## run

Run one complete engineering seed with:

```sh
uv run --with 'jsonschema>=4.20,<5' \
  python experiments/invocation_authority_btcpp/run_campaign.py \
  --output /path/to/new-comparison-directory \
  --seeds 0
```

Use `--seed-set engineering` for 32 proposal variants or `--seed-set paper` for
the frozen 16 schedules × 128 proposal variants per implementation. E1 v2 has
10,240 recorded trials across five implementations. Use
`--protocol experiments/invocation_authority_btcpp/configs/protocol.v1.json`
for the original four-way campaign. A replay run requires all preceding schedules. The
driver refuses to mix results into a non-empty output directory.
Schema validation is required; the driver fails if `jsonschema` is absent.

Run the 640-trial hand-off companion with:

```sh
uv run --offline --with 'jsonschema>=4.20,<5' \
  python experiments/invocation_authority_btcpp/run_handoff_campaign.py \
  --output build/post-admission-handoff-20260906 \
  --engine build/bench-release-btcpp/bench/muesli_bt_controlled_authority_btcpp_campaign \
  --seed-set paper
```
