# finite invocation-authority model

## what this is

This directory contains a small TLA+ model of one asynchronous request identity
`j`. The model explores the complete reachable state graph of a finite
abstraction involving branch exit and re-entry, generation supersession,
host-published context changes, timeout, cancellation, completion, admission,
host submission rejection, indeterminate acknowledgement, and accepted
dispatch.

## when to use it

Use the model to check the safety structure of the invocation-authority
contract and to obtain concrete counterexamples when a guard is removed. The
model also checks that a rejected host submission can be followed by an accepted
retry and that an indeterminate submission is terminal. The model does not
establish task performance or prove the C++
implementation correct for all thread interleavings.

## how it works

### finite domains

The model follows one captured request identity `j` and one result. A continuous
subtree invocation may contain successive request generations; the completion
and accepted-command limits apply to each request identity, not to the entire
subtree invocation. Issuing those later requests is outside this abstraction.

The explicit finite domains are:

- six request lifecycle states: `idle`, `issued`, `admitted`, `rejected`,
  `dispatched`, and `indeterminate`;
- Boolean owner, deadline, cancellation, readiness, admission, consumption,
  and safety-marker variables;
- two values, `{0, 1}`, for each current and captured entry epoch and generation;
- semantic context values `{0, 1}`, representing A and B, with separate current
  and captured context revisions `{0, 1, 2}`;
- completion-claim and accepted-command counts `{0, 1, 2}`, bounded at two
  because two is the first unsafe value; and
- rejected and indeterminate host-submission counts `{0, 1}`.

Entry epoch and generation can each diverge once from their captured values.
Context changes follow A → B → A while revisions advance 0 → 1 → 2. The full
contract compares revisions, so the original request remains invalid when the
semantic context returns to A. The reused-token mutants compare semantic
values instead. They expose revival before admission and after admission.
`AllowEarlyContextChange = FALSE` isolates the latter witness by permitting
context publication only after admission.

The finite domains do not approximate production counters with wraparound.
Production revisions must not be reused while an older request or handle can
still be presented. “Current” means the latest host-published context. Physical
changes that the host has not observed and published are outside the guarantee.

### serial dispatch and accepted commands

A submission attempt is one serial owner operation. The model combines the
final authority check and reservation, synchronous host outcome, and local
outcome latch into one atomic transition. Context publication, revocation and
another dispatch cannot interleave with that operation or re-enter it through
the callback. This is a failure-free abstraction and an integration
precondition, not a distributed transaction or a result established by the
model.

`Dispatch` represents an authorised submission and a host-accepted outcome.
The local dispatch attempt linearises at the successful final authority check
at the start of the synchronous handoff. The serial operation implicitly
reserves `j` until the callback returns; an accepted return commits the consume
latch. The accepted-command count and latch change together in the abstraction.
External receipt and clock advancement during the callback are outside this
atomic step: the deadline is checked at handoff, not again at remote receipt.
Process crash or restart between downstream acceptance and durable local
recording is not a model action. Cross-restart at-most-once handling requires
durable downstream deduplication keyed by request identity, or an equivalent
transactional protocol.
`SubmitRejected` represents a
retryable host rejection with no accepted command; the
request remains unconsumed, and every retry revalidates authority. The model
permits one such rejection before an
accepted retry. That bound keeps the model finite; it is not a runtime retry
limit. `SubmitIndeterminate` represents a lost or uncertain acknowledgement.
It moves the request to a terminal state without asserting whether the host
accepted a command, so no second submission is possible. `SubmissionAttempts`
is the sum of rejected, indeterminate and accepted submissions. Authority
rejection before the host callback is not a host submission.

Timeout and cancellation can occur before or after admission. Validation and
host policy may reject a result through `AdmitRejected`; admission safety does
not require every authorised result to be accepted.

## api / syntax

`Safety` is the conjunction

```tla
/\ ~badAdmission
/\ ~badDispatch
/\ completionClaims <= 1
/\ acceptedCommands <= 1
/\ indeterminateSubmissions <= 1
/\ acceptedCommands + indeterminateSubmissions <= 1
/\ consumed = (acceptedCommands > 0)
/\ (indeterminateSubmissions = 1 => requestState = "indeterminate")
/\ (IF UseConsumeLatch THEN consumed => requestState = "dispatched" ELSE TRUE)
```

`badAdmission` records acceptance without the full owner, cancellation,
deadline, epoch, generation, and monotonic-context authority relation.
`badDispatch` records an accepted command without that relation. The accepted
command count detects repeated consumption separately from duplicate
completion. `TypeOK` checks every finite domain.

`full.cfg` checks the complete contract. Nine weakened configurations must
produce a `Safety` counterexample. `host_rejection_retry_witness.cfg` retains
all full-contract checks and adds the deliberately false invariant
`NoAcceptedRetry`; its violation demonstrates that a rejected host attempt can
be followed by one accepted command without violating the contract.
`indeterminate_submission_witness.cfg` adds the deliberately false invariant
`NoIndeterminateOutcome`; its violation demonstrates that the distinct
terminal outcome is reachable.

## example

Obtain `tla2tools.jar` from the [official TLA+ releases](https://github.com/tlaplus/tlaplus/releases),
then run from this directory:

```sh
python3 run_tlc.py --jar /path/to/tla2tools.jar
```

Use `--java /path/to/bin/java` if the Java runtime is not on `PATH`.

The revised model was checked with Java 21.0.11 and TLC reporting
`TLC2 Version 2026.09.04.170753 (rev: b123b22)`. The jar SHA-256 was
`b658b4e504fdf0b721caf7066320f6b6fe5805f4dd2f717d0e47baba4097205e`.
The full contract generated **1,040 states**, found **413 distinct reachable
states**, and left zero states on the queue. The complete state graph had
**depth 13**. TLC reported no `TypeOK` or `Safety` violation. The reported
fingerprint-collision probability estimate was $1.4\times10^{-14}$.
These counts replace the previous, smaller abstraction's 436 generated and
186 reachable states at depth 11.

TLC uses breadth-first search, so these are shortest witnesses. Length counts
transitions from the initial state:

| Configuration | Transitions | Shortest witness |
|---|---:|---|
| `deadline_only.cfg` | 4 | `Start`, `BranchExit`, `Complete`, `AdmitAccepted` |
| `missing_entry_epoch.cfg` | 5 | `Start`, `BranchExit`, `Reenter`, `Complete`, `AdmitAccepted` |
| `missing_generation.cfg` | 4 | `Start`, `Supersede`, `Complete`, `AdmitAccepted` |
| `missing_context.cfg` | 4 | `Start`, `Complete`, `ContextChange`, `AdmitAccepted` |
| `missing_dispatch_revalidation.cfg` | 5 | `Start`, `Complete`, `AdmitAccepted`, `BranchExit`, `Dispatch` |
| `reused_context_token.cfg` | 5 | `Start`, `Complete`, `ContextChange`, `ContextReturn`, `AdmitAccepted` |
| `reused_context_token_post_admission.cfg` | 6 | `Start`, `Complete`, `AdmitAccepted`, `ContextChange`, `ContextReturn`, `Dispatch` |
| `missing_terminal_latch.cfg` | 3 | `Start`, `Complete`, `DuplicateComplete` |
| `missing_consume_latch.cfg` | 5 | `Start`, `Complete`, `AdmitAccepted`, `Dispatch`, `Dispatch` |
| `host_rejection_retry_witness.cfg` | 5 | `Start`, `Complete`, `AdmitAccepted`, `SubmitRejected`, `Dispatch` |
| `indeterminate_submission_witness.cfg` | 4 | `Start`, `Complete`, `AdmitAccepted`, `SubmitIndeterminate` |

The runner asserts the fixed-point counts, every action sequence, and the
expected violated invariant. It checks final-state values for the generation,
context-return, repeated-command, successful-retry and indeterminate witnesses, so an
unrelated violation cannot satisfy those checks. The last row is a positive
reachability witness, not a safety failure.

For an individual TLC run:

```sh
java -cp /path/to/tla2tools.jar tlc2.TLC -deadlock -config full.cfg InvocationAuthority
```

## gotchas

The `-deadlock` option disables deadlock reporting because rejected and
successfully dispatched request states can be terminal. TLC still explores
those states. No fairness or eventual progress property is claimed.

The model assumes owner serialisation and a failure-free owner process during
each submission transition. An ordinary rejection must establish that no
command was accepted. An uncertain acknowledgement that returns control uses
the terminal indeterminate outcome. The model does not establish an
appropriate host context-update rule, BT rejection statuses, fallback tick
timing, sensor freshness, or actuator completion. Those require implementation
conformance tests and task experiments.

## see also

- [the complete TLA+ source](InvocationAuthority.tla)
- [the scenario runner and its assertions](run_tlc.py)
- [the invocation-authority design](../../docs/bt/invocation-scoped-authority.md)
