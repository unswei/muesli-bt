# BehaviorTree.CPP invocation-authority comparison

## what this is

This experiment compares the same model-mediated Behaviour Tree task across
muesli-bt and BehaviorTree.CPP. Both runtimes retain their original ordinary
asynchronous and full invocation-scoped implementations. A separately versioned
native BehaviorTree.CPP baseline adds active-request-ID filtering, terminal
deduplication and admission deadlines. The comparison tests which relations
must continue from the request leaf to the consuming action and through
dispatch, as well as portability of that contract.

The original protocol `controlled-authority.btcpp-comparison.e1.v1` and
`BTCPP-ordinary` identity are retained. The expanded comparison is
`controlled-authority.btcpp-comparison.e1.v2`, designed after inspecting the
original results and frozen before its new capture. It reuses the existing
16 schedules and 128 proposal variants; these are not new independent
interruption schedules. Schedule identifiers remain internal audit keys.

## when to use it

Use this comparison when evaluating whether result ownership, pre-emption,
context changes, deadline handling, terminal claims and dispatch revalidation
behave equivalently across the two runtimes.

Use the separate generic performance lane for execution-cost measurements.
Do not infer authority correctness from tick speed.

## how it works

All five implementations receive the same task observations, proposal values,
provider completions and logical event order. The shared C0 oracle, not the
runtime under test, decides whether a commit or dispatch is obsolete.

The original BehaviorTree.CPP ordinary implementation uses the documented
`BT::StatefulActionNode` lifecycle: `onStart()`, `onRunning()` and
`onHalted()`. It uses a worker/provider boundary and reasonable best-effort
cancellation. It validates provider status, proposal structure, frame and
bounds. It does not filter returned request IDs or check the configured
admission deadline. Its observed limitations are properties of this adapter,
not inherent limitations of BehaviorTree.CPP.

`BTCPP-correlated-v2` uses the same asynchronous lifecycle and validation. It
tracks one active request identity and retires it on replacement, halt, reset
or explicit cancellation. An inactive identity's first terminal response is
rejected with `request_not_active`; replies whose request already has a
terminal decision emit `async_completion_dropped` without a second decision.
The first terminal completion of the active request retires its correlation,
preventing duplicate admission.
It checks the request deadline at admission. A rejected old response does not
fail the model leaf while its replacement remains active. These added
mechanisms are reported separately: an improvement under expiry is attributable
to the deadline check, not to ID filtering alone.

After successful admission, this baseline passes an ordinary proposal to the
dispatch action. It adds no context relation, continuous subtree ownership
record or dispatch-time authority check. The request leaf's halt callback is
only available while that leaf is running. Once it has succeeded, a later
interruption of the consuming action does not retroactively invoke that
callback. The full port retains authority across this hand-off.

The matched Muesli adapter likewise retains an admitted request identity when
its task scope is halted. The production invocation is revoked, and a consumer
after scope re-entry reaches the production dispatch gate and receives
`branch_revoked`. Runtime reset still clears the retained identity after
revocation.

Nav2 already filters action results by comparing the returned goal ID with the
current goal handle. Its halt path requests cancellation. The inspected
[`BtActionNode` source](https://github.com/ros-navigation/navigation2/blob/0f2777630471d03c65d73914c4b4a82224687a2c/nav2_behavior_tree/include/nav2_behavior_tree/bt_action_node.hpp#L456-L477)
is pinned to commit `0f2777630471d03c65d73914c4b4a82224687a2c`
(24 August 2026). The new baseline measures this established correlation
pattern in the matched task; it does not emulate Nav2's ROS 2 wrapper or
establish failures in Nav2. The contribution is continuous ownership combined
with current host-published context and revocation through dispatch.

The BehaviorTree.CPP full implementation uses the same lifecycle and adds an
invocation record, generation and entry epoch, context identity, deadline,
exactly-once terminal claim, logical revocation, host validation, central
admission and dispatch-time revalidation. Framework lifecycle support and
custom contract code are reported separately.

| Mechanism | Original `BTCPP-ordinary` (E1 v1) | `BTCPP-correlated-v2` | `BTCPP-full` |
| --- | --- | --- | --- |
| Native asynchronous lifecycle and best-effort halt cancellation | Yes | Yes | Yes |
| Provider/schema/frame/bounds validation | Admission | Admission | Admission |
| Current request correlation on arrival | No | Active request ID | Request, generation and owner identity |
| Configured deadline | No | Admission | Admission and dispatch |
| One terminal admission per request | No | Retire active ID on first terminal completion | Explicit terminal claim |
| Local invalidation while request is active | Cancellation request only | Retire active ID | Revoke invocation authority |
| Current context relation | No | No | Admission and dispatch |
| Authority retained after request-to-action hand-off | No | No | Yes |
| Dispatch-time authority revalidation | No | No | Yes |

Every C0 schedule is in scope, including validation, provider failure,
completion bursts, key reuse, reset and replay. The deterministic semantic lane
is separate from the generic runtime-cost lane.

### completed E1 v2 campaign: 5 September 2026

The full Marvin rerun passed **10,240 trials**, comprising the unchanged
16 schedules and 128 proposal variants under all five implementations.
`BTCPP-correlated-v2` reduced obsolete-effect trials from the original
768/2048 to 256/2048. Both full ports retained zero obsolete effects. Every
implementation had zero false rejections and passed trace validation and replay.

The following cells show **obsolete admission / obsolete dispatch / duplicate
terminal trials**, followed by the denominator. Each category contains 128
proposal variants. A trial can contribute to both the admission and dispatch
columns, so those totals must not be added as though they were disjoint.

| interruption or control | BTCPP-ordinary | BTCPP-correlated-v2 | BTCPP-full |
|---|---:|---:|---:|
| current result before the deadline | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| result after the deadline | 128 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| branch exit and re-entry before completion | 128 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| higher-priority branch pre-empts a pending request | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| a newer request supersedes an older request | 128 / 128 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| observation context changes before result admission | 128 / 0 / 0 (128) | 128 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| context changes after admission but before dispatch | 0 / 128 / 0 (128) | 0 / 128 / 0 (128) | 0 / 0 / 0 (128) |
| the provider reports the same completion twice | 0 / 0 / 128 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| cancellation and completion occur at the same logical time | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| provider returns a malformed proposal | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| host rejects a numerically or physically invalid proposal | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| service disconnects while a request is pending | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| several jobs complete in one task interval | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| a logical request key is reused | 128 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| the subtree or runtime resets with work pending | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |
| recorded task decisions replay without a live provider | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) | 0 / 0 / 0 (128) |

The original baseline already prevents effects under permanent pre-emption and
pending reset because the inactive tree does not consume the late result.
These schedules have zero terminal admissions in that baseline; they do not
establish an explicit revocation mechanism. The malformed, host-invalid and
provider-failure controls also retain their successful rejection behaviour.

V2 closes the expiry category through its admission deadline. Active request
correlation closes the exit/re-entry, supersession and logical-key-reuse
categories. Retiring terminal requests removes the 128 duplicate-admission
trials: the original has 256 admissions in the duplicate category, whereas v2
and the full port each have 128. The unchanged B1 expectations remain a
historical reference; v2's improvements are descriptive reference deviations,
not experiment failures.

V2's remaining 256 obsolete-effect trials comprise 128 obsolete admissions
under pre-admission context change and 128 obsolete dispatches under
post-admission context change. The first schedule observes admission without
scheduling a later dispatch. These 256 trials must not be labelled as 256
obsolete capability calls. The full port has zero in both categories.

The **23 passing native BehaviorTree.CPP conformance tests** include the
request-to-action hand-off. The separately frozen
`controlled-authority.e1.post-admission-handoff.v1` companion promotes that
case into a 640-trial campaign. Every trial admits one current proposal at
200 ms, exits the task scope at 210 ms, re-enters at 240 ms and lets the
consumer attempt dispatch by 260 ms. It uses the same five implementations
and paper seeds 10000--10127 as E1 v2.

| implementation | current admissions | authority-invalid dispatches | `branch_revoked` dispatch rejections |
| --- | ---: | ---: | ---: |
| MBT-ordinary | 128/128 | 128/128 | 0/128 |
| BTCPP-ordinary | 128/128 | 128/128 | 0/128 |
| BTCPP-correlated-v2 | 128/128 | 128/128 | 0/128 |
| MBT-full | 128/128 | 0/128 | 128/128 |
| BTCPP-full | 128/128 | 0/128 | 128/128 |

All canonical event streams validate, and matched profiles use the same
proposal response for each seed. The Muesli comparison adapter explicitly
halts the production authority anchor when the surrounding task scope exits.
This retains the accepted admission decision while revoking dispatch
authority. Runtime reset still clears the retained handle. The companion is
separate from the unchanged 16-schedule catalogue.

After that controlled-adapter correction, the complete 10,240-trial catalogue
was rerun locally. Its protocol, five summary tables and five paper-facing
tables are byte-identical to the sealed capture. The correction therefore
changes the new post-admission hand-off path while leaving every previously
reported catalogue count unchanged.

All **8,192 previously reported v1 trial rows** match the new capture on every
field in the archived trial CSV, including obsolete effects, terminal outcomes,
fallback, safe stand and replay. The historical four-way campaign remains
`controlled-authority-btcpp-8d56e90ac9e957f1`, based on revision
`93336155e32543c1d60753371dd427dc24d9c9c1`. Its files and identity are retained.

The new campaign is `controlled-authority-btcpp-85d178658f7daba9`. It uses
repository base `512e77af786aa77153e474f445e78c4a11049491` plus the explicitly
hashed 13-file WP2 payload. Marvin used GCC 13.3.0, the CMake Release preset
and the same pinned BehaviorTree.CPP source. All five variants share that
build and host. The evidence records the actual compile commands, CMake cache,
CPU and process affinity. The older archive lacks complete compiler/affinity
metadata, so matching those historical settings is not claimed. This rerun
establishes deterministic semantic outcomes, not a new runtime-cost result.

The local evidence root is `build/btcpp-correlated-v2-20260905/` relative to this
repository. `compact/paper/btcpp-native-interruption-categories.md` gives the
category table; `marvin/campaign/` retains the full capture after extraction.
`btcpp-correlated-v2-results.tar.gz` contains all trial manifests and canonical
streams, the changed frozen source files, original base identity, execution
provenance, validation logs and pinned Nav2 source. A sealed copy remains on the
experiment host.

| Evidence identity | SHA-256 |
| --- | --- |
| Source protocol v2 | `c1544e0e4b462d44e7d8f1f1122a988421c0c8d2590281f43a0541ebcc19ed37` |
| Campaign manifest | `72376c7da9b0e41eeeb47650da4803ba01182c0b4174957283cb7ca7f7949ece` |
| Sealed archive | `24d5bdd8e763ea5d8df916285c5508fbf84147e667027fdc1da12919a41ceee6` |

The driver's archived `protocol.json` preserves the same JSON content with
sorted formatting, so its file hash differs from the source protocol hash.
`capture-freeze.json` binds the original source protocol and engine before
capture. Archive verification checked 79,373 campaign files.

The companion evidence root is
`build/post-admission-handoff-20260906/`. Its campaign identity is
`controlled-authority-handoff-add5e823ba48b894`; it records 640/640 frozen
profile outcomes, matched inputs and zero canonical trace failures.

## api and syntax

The frozen protocol is:

`experiments/invocation_authority_btcpp/configs/protocol.v2.json`

Pass `--protocol experiments/invocation_authority_btcpp/configs/protocol.v1.json`
to reproduce the original four-way selection and protocol identity.

It references, without modifying, these C0 inputs:

- `experiments/invocation_authority_controlled/configs/protocol.v1.json`;
- `experiments/invocation_authority_controlled/configs/fault-matrix.v1.json`;
- `experiments/invocation_authority_controlled/schedules/catalogue.v1.json`; and
- `experiments/invocation_authority_controlled/lisp/common_task.lisp`.

BehaviorTree.CPP is pinned to version 4.9.0 at commit
`3ff6a32ba0497a08519c77a1436e3b81eff1bcd6` and is built in the benchmark
build directory through CMake `FetchContent`. No system installation is
required.

The manifest labels are `MBT-ordinary`, `BTCPP-ordinary`, `MBT-full`,
`BTCPP-full` and `BTCPP-correlated-v2`. The new implementation ID is
`btcpp-request-correlated-v2`; the original remains
`btcpp-ordinary-asynchronous`. A paper must define these implementations before
using shortened labels.

`btcpp_task_runner.hpp` exposes the comparison runner. Scheduled submissions
are queued with `request_submission()`, `tick()` advances the BehaviorTree.CPP
tree, `cancel_request()` exposes the explicit cancellation race and `reset()`
halts the tree before rebuilding its node state. `task_events()` and
`variant_events()` return separate canonical streams.

`btcpp_variant.hpp` exposes `btcpp_asynchronous_variant`,
`btcpp_request_correlated_variant` and `btcpp_invocation_scoped_variant`.
The ordinary variant requests best-effort
cancellation from `onHalted()` but does not convert an acknowledgement into
logical authority. The full variant owns the terminal claim, invocation
identity, authority checks and committed target until dispatch.

`ModelStep` returns `FAILURE` on a terminal admission rejection when no job
remains active. `DispatchStep` returns `FAILURE` after a rejected dispatch.
The enclosing `ReactiveSequence` then fails, and `ReactiveFallback` selects
`SafeWait`, returning `RUNNING` in the same evaluation. An accepted result
first makes `ModelStep` succeed; `DispatchStep` remains running for one tick
before trying dispatch. This adapter delay is not a global admission-phase
requirement of either runtime.

## example

The equivalent task shape in both runtimes is:

```text
reactive fallback
├── emergency? → safe stand
├── model request/wait → dispatch accepted target
└── safe wait
```

The model action remains running while the provider works. A higher-priority
emergency branch halts it. The ordinary implementation requests cancellation
but does not gain generation, context or dispatch authority. The full
implementation logically revokes the invocation and rejects any later result.

Configure the optional comparison build with:

```sh
cmake --preset bench-release-btcpp
cmake --build --preset bench-release-btcpp -j
ctest --preset bench-release-btcpp \
  -R muesli_bt_controlled_authority_btcpp --output-on-failure
```

The configured Python interpreter needs `jsonschema` for protocol, manifest and
event validation. The campaign refuses to run without it. The following
command supplies that dependency through `uv`; CTest uses the interpreter
selected by CMake's `Python3_EXECUTABLE`.

Run one complete engineering seed with:

```sh
uv run --with 'jsonschema>=4.20,<5' \
  python experiments/invocation_authority_btcpp/run_campaign.py \
  --output /path/to/new-comparison-directory \
  --seeds 0
```

Use `--seed-set engineering` for the frozen 32-proposal-variant engineering lane
and `--seed-set paper` for the 128-proposal-variant paper lane. The latter runs
16 schedules × five implementations × 128 variants = 10,240 recorded trials.
The driver writes raw trials,
one manifest and canonical stream set per experimental unit, schedule and
variant summaries, a code-location inventory and reader-facing CSV and
Markdown tables. It records one paired-input digest for each schedule and seed;
all selected implementations must have the same digest.

Run the post-admission paper companion with:

```sh
uv run --offline --with 'jsonschema>=4.20,<5' \
  python experiments/invocation_authority_btcpp/run_handoff_campaign.py \
  --output build/post-admission-handoff-20260906 \
  --engine build/bench-release-btcpp/bench/muesli_bt_controlled_authority_btcpp_campaign \
  --seed-set paper
```

The paper gate judges both full ports against zero obsolete effects and zero
false rejections. All implementations must have valid evidence, complete trial
coverage, matched inputs, consistent effect accounting and deterministic
replay. Baseline results retain the C0 B1 profile as a predeclared descriptive
reference; improvements over that reference remain visible as deviations and
are not converted into failures.

## gotchas

- The C0 protocol, catalogue and matrix remain unchanged. E1 v2 adds a baseline;
  it does not rewrite the original E1 v1 result or protocol.
- Obsolete commits and obsolete dispatches are separate outcomes. A duplicate
  current admission can violate at-most-once semantics without being obsolete.
- V2's `active_jobs()` counts the active request correlation, not the lifetime
  of physical workers. Do not compare this counter as a worker-cost measure.
- Permanent pre-emption and reset already prevent effects in the original
  catalogue. Show these protections alongside failed categories.
- Best-effort cancellation is not authority. A completion may race with or
  ignore physical cancellation.
- The two full implementations may place custom state in different locations.
  Compare observable outcomes and disclose that custom machinery.
- Canonical runtime evidence is `mbt.evt.v1`. CSV and Markdown tables are
  derived artefacts.
- Partial and engineering runs cannot pass the paper gate.
- The deterministic semantic lane records maximum tick duration for diagnosis,
  but it is not the generic runtime-cost comparison.
- Report results even when they do not favour muesli-bt.

## see also

- [controlled invocation-authority campaign](invocation-authority-controlled-campaign.md)
- [humanoid model-mediated approach](humanoid-model-mediated-approach.md)
- [known limitations](../known-limitations.md)
