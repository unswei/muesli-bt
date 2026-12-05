# air-hockey numerical and statistical reporting revision

## what this is

This is the 6 September 2026 reporting revision for the sealed WP8--WP11
air-hockey campaigns. It reconciles output dispositions and timing samples,
uses underlying shots as the resampling unit, and distinguishes agreement
with a chosen context rule from observed task outcomes. Capture code,
behaviour-tree semantics, protocols and sealed raw records are unchanged.
No behavioural evidence needs to be rerun for these reporting changes.

The original summaries remain historical records. Their scenario-level
binomial intervals and unclustered WP8 bootstrap intervals are superseded by
the versioned reanalyses. Do not combine an old interval with a revised
denominator. The independent [WP12 live comparison](air-hockey-live-closed-loop.md)
already preserves whole-shot pairing across its three captured blocks.

## when to use it

Use this revision when quoting WP8 recovery results, WP9 context sensitivity,
WP10 post-admission results or WP11 shadow incidence. A scenario is a shot
under a particular provider/delay or disturbance; it is not necessarily an
independent shot. A policy replay is not an additional physical episode.

## how it works

### units and uncertainty

| Campaign | Recorded design | Statistical treatment |
|---|---|---|
| WP8 | 72 shots × three deterministic delays = 216 scenarios, plus 12 learned cases reusing selected shots; three policies per scenario | Resample whole shots with all associated delay, provider and policy rows. Report deterministic, learned and pooled subsets separately. |
| WP9 | 24 shots × three delays = 72 cases per context rule; three rules | Resample 24 whole shots, preserving delay and policy pairing. |
| WP10 | 24 shots × three disturbances × two policies = 144 runs | Each disturbance has 24 distinct paired shots. Its existing motion bootstrap uses the correct unit. Pooling disturbances would still have only 24 shot clusters. |
| WP11 | 24 concurrent episodes, one captured shared provider queue, three shadow replays of 896 outputs | Exhaustive descriptive counts. Neither outputs nor replays are independent task-performance trials. |

Paired percentile bootstrap intervals use 10,000 reproducible resamples and
retain the full record group for each sampled shot. A pooled WP8 estimate
weights scenarios equally: the 12 shots with a learned case contribute four
rows each and the other 60 contribute three. Resampling recomputes the ratio
with the sampled number of rows; it does not average unequal-size cluster
means. The deterministic subset gives each of the 72 shots equal weight.

These intervals describe sensitivity to the selected shot mix, conditional on
the fixed delays, provider outputs and captured workload. They do not account
for unseen model variation or shared-queue repetitions. A zero-width empirical
interval can arise when every observed cluster has the same outcome; it is
not an upper bound on population risk.

Binomial interval formulae do not repair dependence. In particular, treating
228 WP8 scenarios or 72 WP9 cases as independent Bernoulli trials understates
the design's repeated measurements. The revised reports keep integrity
counts descriptive. WP10 has one distinct shot per cell, but its fixed
catalogue does not establish independent sampling from a wider population;
its historical Clopper--Pearson intervals are not retained as population
claims either. No zero observed count is described as zero probability.

### task outcomes and the sensitivity reference

The pooled WP8 counts remain deadline-only 207/228 saves, hold 3/228 and
current-context recovery 150/228. Recovery loses 57 saves, exactly 25
percentage points, against deadline-only. Removing an obsolete command does
not establish that the command would have been useless.

| Provider subset | Deadline-only saves | Hold saves | Recovery saves | Recovery minus deadline-only, percentage points (95% shot-cluster interval) |
|---|---:|---:|---:|---:|
| Deterministic: 72 shots × three delays | 207/216 | 3/216 | 141/216 | −30.56 [−43.06, −18.06] |
| Learned: 12 reused shots at 80 ms | 0/12 | 0/12 | 9/12 | +75.00 [50.00, 100.00] |
| Pooled, equal scenario weight | 207/228 | 3/228 | 150/228 | −25.00 [−37.05, −13.04] |

The revised pooled recovery-minus-deadline projected-motion difference is
−0.366901 normalised units, with a 95% shot-cluster interval
[−0.410906, −0.320944]. The historical row-bootstrap interval was
[−0.3951, −0.3380]. The deterministic subset gives −0.377234
[−0.423776, −0.327842]. These use 10,000 resamples, seed 6303. Subgroup
reporting clarifies the existing outcomes; it does not create new independent
learned-model shots or a new predeclared hypothesis.


WP9's 0.10 displacement threshold supplies the reference labels themselves.
Agreement with that reference is therefore not independent classification
accuracy. Distance is Euclidean in public target coordinates 16--17, scaled
to `[-1,1]`; a 0.10 shift along one axis is 5% of its full span, not 0.10 m.

| Context rule | Invalidations | Above-reference dispatches | At/below-reference rejections | Observed saves |
|---|---:|---:|---:|---:|
| Always invalidate | 72/72 | 0/72 | 45/72 | 51/72 |
| Invalidate above 0.10 | 27/72 | 0/72 | 0/72 | 60/72 |
| Invalidate above 0.20 | 0/72 | 27/72 | 0/72 | 60/72 |

Observed saves are scored task outcomes. Equal saves under the two thresholds
do not label the usefulness of individual proposals or establish equivalent
performance beyond these cases. WP10 separately has **24 valid controls per
policy**; across its two disturbance arms, obsolete submissions are 48 for
admission-only and zero for two-gate, with matching save totals. In the
context arm, one shot saves only under admission-only and a different shot
saves only under two-gate; the other 22 paired outcomes agree. All owner and
control outcomes agree. Equal aggregate totals must not be reported as
identical paired outcomes or as a zero-width context-arm interval. The
context-arm paired save difference is 0 percentage points [−12.5, 12.5];
pooling disturbances gives 0 [−4.17, 4.17], still resampling only 24 shots.
Both use 10,000 replicates, seed 6311.

| WP10 disturbance | Both save | Neither saves | Admission-only saves | Two-gate only saves |
|---|---:|---:|---:|---:|
| Context change | 17 | 5 | 1 | 1 |
| Owner pre-emption | 17 | 7 | 0 | 0 |
| No change | 17 | 7 | 0 | 0 |

The historical motion interval is unchanged: 0.009391301
[0.005584645, 0.013735782], reproducing the original within-arm shot ordering
and seed 6311. The corrected report separately audits an alternative canonical
hash order; its Monte Carlo difference does not invalidate the historical
24-shot interval.

### exhaustive wp11 accounting

Context history and the final gate reason are separate fields. A proposal can
lose context authority and also fail another gate first.

| Context history | Outputs | Two-gate final disposition |
|---|---:|---|
| Change before admission | 690 | 680 context rejections; eight inactive owners at admission; two source-age rejections |
| Change after admission | 72 | 68 dispatch-context rejections; four inactive owners at dispatch |
| Unchanged context | 104 | 101 shadow submissions; three inactive owners at dispatch |
| No active admission opportunity | 30 | 30 inactive owners at admission |
| Total | 896 | 896 accounted for |

The previously missing 33 outputs are precisely identified in the derived
request ledger. Twenty-four arrived after their episode's terminal boundary,
one per episode. Six arrived earlier but first became eligible for admission
at that inactive boundary. The remaining three were unchanged-context
controls admitted while active whose next dispatch boundary was terminal.

There are 762/896 context-authority losses (85.04%). Deadline-only replay
submits 674 early and 68 late losses; admission-only submits 68 late losses;
two-gate submits none. Every replay policy submits the same 101 unchanged
controls. Thus two-gate shadow utilisation is 101/896 (11.27%), not a measured
accepted-model-command frequency or counterfactual recovery occupancy. The
actual capture applied recovery throughout.

### wp11 timing denominators

| Quantity | Samples or denominator | Result |
|---|---:|---:|
| Initial start / post-step to next post-step interval | 2,155 | p95 24.0655214 ms |
| Those intervals strictly above 20 ms | 2,155 | 1,029 (47.7494%) |
| Post-step to post-step interval, excluding 24 startup intervals | 2,131 | p95 23.9921125 ms |
| Those post-step intervals strictly above 20 ms | 2,131 | 1,018 (47.7710%) |
| Scheduled-cycle completion at or after the next scheduled start | 2,155 | 35 (1.6241%) |

The original interval summary includes the start-to-first interval from every
episode and every final terminal step. No sleep or response-drain interval
after termination is included. Completion-to-completion intervals can exceed
20 ms without a scheduled-cycle overrun, because successive cycles can finish
at different offsets from their scheduled starts.

The raw boundary times independently imply the same 35 scheduled overruns as
the retained counter. Individual later scheduler-check timestamps and raw
work-duration samples were not retained; the revision does not invent them.

## api / syntax

The versioned reporting CLIs are `reanalyse_wp8.py`, `reanalyse_wp9_wp10.py`
and `reanalyse_wp11.py` in `examples/air_hockey_model_mediated_defence/`.
Their `--help` documents input and output paths. They operate on retrieved
copies, validate the required identities and pairings, and write new derived
outputs. The old capture runners remain available to reproduce their sealed
historical output schemas; use these reanalyses for revised reporting.

## example

Run the independent WP11 audit against a complete copy of the sealed campaign,
with its external `wp11-seal.json` alongside it in the input directory. The
audit verifies all nine original checksum entries, including the marker,
provider logs, readiness and warmup records; copying only the four analysis
JSON files is insufficient:

```bash
python3 examples/air_hockey_model_mediated_defence/reanalyse_wp11.py \
  --input /path/to/wp11-input-copy \
  --output /path/to/new-reporting-output/wp11
```

The resulting `ledger.csv` has one row per provider output and replay policy
(2,688 rows), with context category, final reason and record/decision hashes.
`missing-33.csv` exposes all 33 previously omitted requests under each policy
(99 rows). `ledger.json` keeps 896 request entries and exact timing numerators
and denominators. The complete audit source is
[`reanalyse_wp11.py`](https://github.com/unswei/muesli-bt/blob/main/examples/air_hockey_model_mediated_defence/reanalyse_wp11.py).

For WP8, retrieve the sealed run manifests, trial summaries, campaign summary,
protocol, paper shot manifest and checksum manifest. Supplying the original WP7
analysis and its checksum manifest also verifies the legacy interval audit:

```bash
python3 examples/air_hockey_model_mediated_defence/reanalyse_wp8.py \
  --input /path/to/wp8-input-copy \
  --wp7-input /path/to/wp7-analysis-copy \
  --output /path/to/new-reporting-output/wp8 \
  --bootstrap-samples 10000 --bootstrap-seed 6303
```

WP9/WP10 additionally read manifest-bound case results and public trajectories.
The existing analysis module requires `jsonschema`:

```bash
uv run --with 'jsonschema>=4.20,<5' \
  python examples/air_hockey_model_mediated_defence/reanalyse_wp9_wp10.py \
  --wp9 /path/to/wp9-input-copy --wp10 /path/to/wp10-input-copy \
  --output /path/to/new-reporting-output/wp9-wp10
```

The complete sources are [`reanalyse_wp8.py`](https://github.com/unswei/muesli-bt/blob/main/examples/air_hockey_model_mediated_defence/reanalyse_wp8.py),
[`reanalyse_wp9_wp10.py`](https://github.com/unswei/muesli-bt/blob/main/examples/air_hockey_model_mediated_defence/reanalyse_wp9_wp10.py)
and the [shot-cluster helper](https://github.com/unswei/muesli-bt/blob/main/examples/air_hockey_model_mediated_defence/analysis/clustered_reporting.py).

## gotchas

- Preserve source hashes and historical summary files. A reporting revision
  must have a separate output identity.
- Cluster identifiers come from shot provenance, not the scenario ID or
  policy run ID. Pairing must be complete before a contrast is computed.
- Shared shots across provider subsets do not constitute new replication.
- A shadow replay capability call is a hypothetical submission, not an
  accepted physical command.
- Changing capture or dispatch behaviour would require affected evidence to
  be rerun; this revision changes postprocessing and presentation only.

## see also

- [air-hockey model-mediated defence](air-hockey-model-mediated-defence.md)
- [live closed-loop comparison](air-hockey-live-closed-loop.md)
- [invocation-scoped authority](../bt/invocation-scoped-authority.md)
