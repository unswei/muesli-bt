# air-hockey live closed-loop comparison

## what this is

WP12 compares deadline-only, admission-context-only and two-gate authority policies in
independent live air-hockey episodes. Each policy applies its own commands and
queries the observations produced by those commands. The controller is a Python
experiment adapter implementing the reconciled contract. Native C++ conformance
tests provide separate implementation evidence.

The design contains three balanced replicate blocks. Each block runs three
separate cohorts of 24 episodes, giving 216 evaluation episodes. The 24 initial
conditions are the same conditions previously used by WP11. Their previous use
is disclosed; they are not a new untouched evaluation set.

## when to use it

Use WP12 to measure the task outcomes and model availability associated with
admission-context-only versus two-gate handling. Two-gate minus admission-context-only is the
primary contrast; deadline-only is a diagnostic comparator. WP11 remains a
shadow-workload incidence study with its original sealed evidence.

## how it works

Each cohort starts a fresh frozen DreamerV3 provider process, performs four
identical engineering warmup requests and resets one unique recurrent session
for every episode. Twenty-four isolated simulator processes synchronise after
initialisation, then start on a common monotonic-clock boundary. One FIFO
inference worker serves the cohort. FIFO refers to queue insertion order;
simultaneous TCP handlers need not enqueue in receive-timestamp order.

The policy order is deadline/admission/two-gate in block one,
admission/two-gate/deadline in block two, and two-gate/deadline/admission in
block three. Cohorts run separately. Policy-induced changes in request workload
are part of the observed closed-loop effect.

The provider checkpoint, public 19-value observation, monotonic 0.10 puck-target
displacement rule, current-context recovery, 120 ms deadline, six-step source
age limit, 50 Hz cadence and command duration are fixed across policies.

| boundary | deadline-only | admission-context-only | two-gate |
| --- | --- | --- | --- |
| Admission | Check deadline, source age and output validity | Also check current context revision | Same as admission-context-only |
| Following control boundary | Require live owner, current request identity, unchanged payload and unconsumed request | Same dispatch conditions | Also recheck deadline, source age and context revision |

Admission uses the actual owner boundary clock. The WP11 shadow analysis used
provider delivery time for its deadline classification; WP12 states this
boundary explicitly and does not revise WP11's historical results. The owner
serialises publication, admission and local submission. Clock advancement
during a synchronous simulator call does not retroactively revoke acceptance.

A model command lasts one 20 ms control interval. Recovery is recomputed on the
next boundary unless another command becomes eligible. The simulator's
five-step action lock applies only at episode start. Its effective source is
reported as **hold**, including when the host accepts a model request during
that lock. Accepted-command counts and model-controlled time are separate
quantities.

Only one request is outstanding or awaiting dispatch per episode. A dispatching
boundary does not issue another request from its pre-command observation. A
later request therefore observes the resulting policy-specific state.
Termination prevents further actuation; pending responses are drained and
included in request accounting. Ambiguous simulator submissions are retained
and fail the experiment gate without automatic retry.

### measurements and uncertainty

The report includes saves, all terminal outcomes and incomplete episodes;
actual obsolete submissions; accepted model commands per simulated second and
per issued request; episodes with model acceptance; and disjoint model,
recovery and hold occupancy. Full-authority obsolescence and context
obsolescence are reported separately. Rejections before a host hand-off are not
counted as submissions.

Cycle work duration, cycle-start intervals, cycle-start lateness and completion
past the next scheduled boundary have separate sample counts. The latter is
the scheduled-cycle-overrun measure. The first start-to-start interval is
undefined and excluded from that quantity's denominator.

The paired bootstrap resamples underlying shot identities while retaining all
blocks and policies for each selected shot. Its intervals are conditional on
the captured provider queues. Every block's result is also shown. Three blocks
give limited evidence about variation between provider cohorts. Neither zero
obsolete submissions nor similar save counts establishes equivalent task
performance.

### trace and replay checks

The runtime record uses canonical `mbt.evt.v1` JSONL events. Public requests,
owner boundaries, admission decisions, submission acknowledgements and applied
control intervals are linked by request identity. Episode and campaign JSON
reports are derived analysis artefacts. Outcome labels remain outside the
runtime trace and provider requests.

Every episode replays its own recorded delivery order and owner timestamps to
check policy decisions. Its requested actions are also replayed through a fresh
MuJoCo environment. Replay checks commands against decisions, actual source
accounting, public observations, rewards and termination. Replay validates the
captured run; it cannot generate another policy's live counterfactual queue.

### completed campaign: 5 September 2026

All **216 evaluation episodes** completed and passed the frozen gates, after a
separate passing 72-episode engineering pilot. No evaluation cohort was
selectively excluded or repeated. The primary comparison favoured two-gate on
these conditions, while increasing the fraction of time spent in recovery.

| Policy | Saves | Obsolete submissions / all attempts | Accepted model commands | Accepted / simulated second | Recovery occupancy |
| --- | --- | --- | --- | --- | --- |
| Deadline-only | 37/72 (51.4%) | 615/980 (62.8%) | 980 | 15.766 | 59.2% |
| Admission-context-only | 53/72 (73.6%) | 465/1190 (39.1%) | 1190 | 14.190 | 63.9% |
| Two-gate | 62/72 (86.1%) | 0/1042 (0%) | 1042 | 10.818 | 71.1% |

Every obsolete submission in this campaign had a superseded context revision.
All submission attempts received known host acceptance; there were no rejected,
ambiguous or unacknowledged attempts. Gate rejections before submission are
excluded from the attempts column. All 72 episodes per policy accepted at
least one model command.

Two-gate minus admission-context-only increased the observed save rate by **12.5
percentage points**, with a conditional 95% shot-cluster bootstrap interval of
**[2.8, 23.6] percentage points**. The bootstrap used 10,000 draws and seed
6312. The corresponding differences were -3.372 accepted commands per simulated
second (conditional interval [-3.787, -2.960]) and +7.225 percentage points of
recovery occupancy ([5.560, 9.127]). These intervals describe the selected shots
under the captured provider queues. They do not estimate the outcome of
rescheduling a queue or establish performance equivalence.

Of the 72 paired episodes, 52 saved under both primary policies, nine failed
under both, ten saved only under two-gate and one saved only under
admission-context-only. The pooled improvement does not mean every episode benefited.

| Block | Deadline-only saves | Admission-context-only saves | Two-gate saves | Primary save difference |
| --- | --- | --- | --- | --- |
| 1 | 13/24 | 18/24 | 20/24 | +8.3 percentage points |
| 2 | 12/24 | 18/24 | 21/24 | +12.5 percentage points |
| 3 | 12/24 | 17/24 | 21/24 | +16.7 percentage points |

The predeclared save definition includes returned, arrested, safe-deflection
and timeout-after-contact outcomes. The observed outcome counts were:

| Policy | Returned | Arrested | Timeout after contact | Goal conceded |
| --- | --- | --- | --- | --- |
| Deadline-only | 36 | 0 | 1 | 35 |
| Admission-context-only | 44 | 0 | 9 | 19 |
| Two-gate | 46 | 4 | 12 | 10 |

The 1021, 1569 and 1868 issued requests respectively all received valid
responses, including 20, 25 and 29 replies drained after episode termination.
Accepted commands therefore represented 96.0%, 75.8% and 55.8% of all issued
requests. These are response-use measures, not independent Bernoulli trials.

Simulated control time totalled 62.16, 83.86 and 96.32 seconds respectively.
Effective model occupancy was 29.2%, 27.5% and 21.4%; hold occupancy was 11.6%,
8.6% and 7.5%. Each policy had exactly 360 initial hold intervals, or 7.2
seconds. The changing percentages reflect different episode durations. There
were 72, 36 and 11 accepted commands during that initial lock, explaining why
accepted-command counts exceed effective model intervals. Two-gate still
relied on recovery for most control time. No recovery-only cohort was included,
so these results do not isolate the benefit of model use over recovery alone.
Of the obsolete submissions, 58 deadline-only and 26 admission-context-only attempts
occurred during the initial lock. Submission counts must therefore not be
labelled as counts of obsolete physical motions.

Validation passed all 38 WP12 tests locally and on the experiment host. Every
evaluation episode passed its own policy and physics replay, with zero maximum
public-observation error. An independent recount checked all 216 unique
block/policy/shot cells, 716 campaign artefact hashes, complete request and
control-source accounting, and that the freeze preceded every evaluation
trace. Public trajectories differed in 71 of the 72 paired two-gate and
admission-context-only episodes.

The experiment host used an Intel Core Ultra 9 285 (24 logical CPUs) and an
NVIDIA GeForce RTX 5090 on Linux 6.17.0-1032-oem. The retained cohort
records do not identify the driver version; an earlier documentation claim
of 595.84 was not supported by contemporaneous evidence and is withdrawn. Other GPU
services remained present; exclusive GPU use is not claimed. Across the three
policies, cycle-start interval p95 was 20.443, 20.429 and 20.417 ms. Scheduled
cycle overruns were 20/3108 (0.6%), 59/4193 (1.4%) and 67/4816 (1.4%). The full
report retains separate work, start-to-start interval and lateness measures.

The sealed local evidence root, relative to this repository, is
`build/air-hockey-wp12-closed-loop-20260905/`. Its
`marvin/campaign/report.md` and `campaign-report.json` contain full blockwise
results, uncertainty, request accounting and timing. `verified-summary.json`
is the independent recount. The retained `wp12-results.tar.gz` includes the
pilot, campaign, frozen source, protocols, traces, replay reports and exact
launch commands. These working artefacts contain the complete sealed campaign;
the compact evidence package contains the files required to verify the reported
results.
The service still returned that initial snapshot after the update; the user
confirms that refreshes occur once per hour. Verification of the refreshed
anonymous download is pending. The
[synchronisation audit](../../build/icra-anonymous-review-20260906/publication-sync-audit.json)
records the new commit and PDF hash. The review README uses a direct PDF
download because the in-app preview previously omitted some graphics.

The evidence files and evidence ZIP are unchanged by the URL update. The
repository contains a preceding documentation revision of the review package;
the older ZIP identity below remains historical provenance. The abandoned
hosting route remains owner-only, as recorded in the
[initial failed-access audit](../../build/icra-anonymous-review-20260906/public-availability-audit.json).

The review package includes the 216-row episode table, block and policy
summaries, primary comparison, protocols, initial conditions, contemporary
hardware evidence and independent verification record. It also contains the
authority model, native category results and repaired earlier reporting.
Its offline verifier reproduces principal reporting checks. Local download,
archive integrity, anonymisation and reporting-reproduction checks passed.
The ZIP SHA-256 is
`29b7fb1a03e473d2d470bdc53d60c00ca018bcc3fede138b2c93c8113d3c605a`.

Author-identifying paths and project details are removed from review copies.
Their new checksums establish the review package identity; original source
hashes remain provenance. The package does not include the model checkpoint,
simulator assets, full runtime source tree or complete live raw campaign.
It supports evidence inspection and reporting reproduction, not an independent
rerun of live inference or simulation. The original sealed archive and its
access limits remain unchanged. See the
[manuscript integration record](../project/icra-2027-manuscript-integration.md).

### original evidence identities

| Evidence identity | SHA-256 |
| --- | --- |
| Frozen protocol | `62c25cc2d56c80373bf938671bc95c279f0921ff2fc84bcfd6c0dd2e66731a76` |
| Campaign report JSON | `2797033af5b15bf0ad24176fa434a25e6d8ccd1afb3e671982e650e7cb669857` |
| Sealed archive | `6f1de5dd662de3dbe642ca8228ab1911801875d3e8a44cf1b8a1728e3aedce20` |

The source snapshot is based on revision
`512e77af786aa77153e474f445e78c4a11049491` plus the WP12 files individually
hashed in `freeze.json`. The pinned container image is
`sha256:997045fed9fa1ea487b26043ae67ba8b39531d7ef42593585d386cedf13826f8`.
The frozen protocol records the checkpoint, simulator configuration and
initial-condition manifest hashes.

## api / syntax

The runner is
[`run_wp12.py`](../../examples/air_hockey_model_mediated_defence/run_wp12.py).
The serial controller, episode worker and analysis are separate modules:

- [`wp12_controller.py`](../../examples/air_hockey_model_mediated_defence/wp12_controller.py)
- [`wp12_episode.py`](../../examples/air_hockey_model_mediated_defence/wp12_episode.py)
- [`wp12_analysis.py`](../../examples/air_hockey_model_mediated_defence/wp12_analysis.py)

Commands are `check-protocol`, `pilot`, `freeze` and `run`. A fresh output
directory is required. The engineering pilot uses 24 engineering conditions
under all three policies. After validation, only the protocol status changes
to `frozen_after_engineering_validation`. `freeze` verifies that the scientific
protocol and controller source match the passing pilot, then records hashes
before any evaluation episode begins.

## example

Validate local conformance and protocol shape:

```sh
uv run --with 'jsonschema>=4.20,<5' --with 'numpy>=1.26,<2' \
  python -m unittest discover \
  -s examples/air_hockey_model_mediated_defence/host/tests \
  -p 'test_wp12*.py'
uv run --with 'jsonschema>=4.20,<5' \
  python examples/air_hockey_model_mediated_defence/run_wp12.py check-protocol
```

The actual controller call in the worker is:

```python
decision = controller.boundary(**arguments)
```

The worker subsequently passes `decision.action` to `env.step`, acknowledges a
successful model hand-off, publishes the resulting observation and creates
later requests from that published state. The linked full source includes the
terminal-drain and failed-submission paths.

On the pinned simulator host, `pilot` and `run` take `--acra-root`,
`--experiment-root` and `--output`. `run` also requires `--freeze`. The
container uses the pinned environment image and read-only source/checkpoint
mounts, one GPU and thread-limited numerical libraries. GPU telemetry is
recorded for each cohort; exclusive use is not assumed.

## gotchas

- Keep the initial hold distinct from recovery occupancy.
- Do not infer task usefulness merely from agreement with the context rule.
- Include late terminal outputs and provider failures in request denominators.
- Preserve partial evidence when a gate fails. The fixed design prohibits
  outcome-based exclusions or selective reruns.
- A controller or scientific-protocol change after the pilot requires renewed
  engineering validation before a new freeze.
- WP12 does not modify general BT/Lisp semantics or replace sealed WP11 data.

## see also

- [air-hockey demonstration](air-hockey-model-mediated-defence.md)
- [invocation-authority contract](../bt/invocation-scoped-authority.md)
- [contract reconciliation](../project/invocation-authority-contract-reconciliation.md)
- [ICRA revision plan](../project/icra-2027-revision-plan.md)
