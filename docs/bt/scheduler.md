# scheduler and execution model

This page describes how `bt.tick` and background scheduler work together in the current runtime.

## what this is

- [host](../terminology.md#host) code owns tick cadence and calls `(bt.tick inst)`
- async work can run on the background `thread_pool_scheduler`
- async outcomes are reconciled on later ticks
- scheduler activity is observable through stats and canonical event stream

## when to use it

- host-driven ticking via `bt.tick`
- background scheduler with worker threads
- scheduler job lifecycle tracking (`queued`, `running`, `done`, `failed`, `cancelled`)
- scheduler counters/timings via `bt.scheduler.stats`
- reference async leaf pattern via `async-sleep-ms`
- VLA async jobs (`vla.submit` / `vla.poll` / `vla.cancel`) and BT VLA nodes

## how it works

The scheduler interface exposes:

- `submit(job_request)`
- `get_info(job_id)`
- `try_get_result(job_id, out)`
- `cancel(job_id)`
- `stats_snapshot()`

Typical leaf pattern:

1. submit work once and store `job_id` in node memory
2. return `running`
3. poll `get_info` on later ticks
4. read result with `try_get_result` when `done`
5. return `success`/`failure`

### owning host thread

Lisp evaluation and each BT instance have one owning host thread. That owner
serialises context publication, tick, halt, cancellation, reset and dispatch.
Instance state includes node memory, blackboard values, authority records,
trace and per-node statistics. Scheduler workers return results or queue
updates for the owner; workers must not mutate instance state directly.

Concurrent or re-entrant access to these operations on the same instance is
not supported. The API does not add a lock or re-entry guard. Host validators,
dispatchers and event sinks must not re-enter instance-state mutation.

A dispatch operation runs its final checks, synchronous host submission and
accepted-command latch without an intervening owner update. An attempt
linearises at the final successful check immediately before synchronous host
hand-off; the owner reserves that request until the outcome is recorded.
Deadline and context checks cover local submission, not later controller
receipt or execution. An update queued by a worker becomes current only when
the owner publishes it. Revocation processed before dispatch prevents
submission; a later revocation cannot retract an accepted command.

The generic `vla-wait` leaf polls and admits a result during its tick. A host or
experiment may instead schedule an explicit post-tick admission phase. That
phase order is not a guarantee of the generic runtime. Both arrangements must
preserve the same serial authority checks at result write and command use.

## api / syntax

| Surface | Purpose | Notes |
| --- | --- | --- |
| `(bt.scheduler.stats)` | View scheduler counters/timings | Global scheduler stats from runtime host |
| `(act async-sleep-ms <ms>)` | Demo async action pattern | Returns `running` until job completes |
| `(vla.submit req)` + `(vla.poll id)` | Capability-backed async policy calls | Non-blocking, scheduler-owned lifecycle |
| `(bt.tick inst)` | Advance async leaves | Polling/reconciliation happens on tick |
| `(events.dump [n])` | See scheduler events | Includes `sched_submit/start/finish/cancel` events |

### scheduler event types

In canonical event stream, scheduler activity appears as:

- `scheduler_submit`
- `scheduler_start`
- `scheduler_finish`
- `scheduler_cancel`

## example

The built-in asynchronous delay leaf is authored as:

```lisp
(act async-sleep-ms 25)
```

1. first tick submits scheduler job and returns `running`
2. follow-up ticks observe queued/running status and keep returning `running`
3. completion tick consumes job result and returns `success`
4. failures/cancellations return `failure`

### reset, cancellation and halt

- Service-aware reset halts the tree before clearing instance state.
- VLA-owner halt revokes pending authority and invalidates accepted handles.
- Backend cancellation is best-effort and cannot restore revoked authority.
- A dispatch rejection returns a decision to the host action. That action and
  the authored tree select the BT status and recovery path.

## gotchas

- keep tick-thread leaf work short
- offload blocking I/O or long compute to scheduler jobs
- merge async outcomes in deterministic tick logic
- use canonical events plus scheduler stats when diagnosing latency

## see also

- [BT semantics](semantics.md)
- [invocation-scoped authority](invocation-scoped-authority.md)
- [approach pose host validation](approach-pose-validation.md)
- [Profiling](../observability/profiling.md)
- [Roadmap](../limitations-roadmap.md)
