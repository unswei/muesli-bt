# muesli-bt

[![Linux CI](https://github.com/unswei/muesli-bt/actions/workflows/linux-ci.yml/badge.svg)](https://github.com/unswei/muesli-bt/actions/workflows/linux-ci.yml)
[![Docs Pages](https://github.com/unswei/muesli-bt/actions/workflows/docs-pages.yml/badge.svg)](https://github.com/unswei/muesli-bt/actions/workflows/docs-pages.yml)
[![Docs](https://img.shields.io/badge/docs-online-brightgreen)](https://unswei.github.io/muesli-bt/)
[![Latest Release](https://img.shields.io/github/v/release/unswei/muesli-bt?display_name=tag)](https://github.com/unswei/muesli-bt/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

`muesli-bt` is a compact Lisp-authored Behaviour Tree runtime for robotics, with bounded-time planning, cancellable asynchronous jobs, canonical event logs, and a release path centred on dependable model-mediated wheeled robot behaviour.

## what it is

`muesli-bt` combines task-level Behaviour Tree (BT) execution, bounded-time planning, cancellable asynchronous jobs, and canonical event logs in one runtime contract.

It is intended for task-level robot control where decisions must be inspectable, replayable, and robust to planner or model latency. It is not a hard real-time servo controller and does not replace ROS2, Nav2, MoveIt, or robot drivers.

`muslisp` is the executable. `muesli-bt` is the runtime and project.

## why it exists

Robotics task logic often needs more than a plain BT tick:

- planner work must respect tick budgets;
- model or VLA jobs can return late and need cancellation;
- execution traces must be good enough for debugging, conformance, and external evaluation;
- simulator and ROS2 backends should not redefine the BT semantics.

`muesli-bt` keeps these concerns explicit through the Lisp BT DSL, the runtime contract, and the canonical `mbt.evt.v1` event stream. The supported core keeps BT semantics stable while host integrations validate, replay, and inspect task-level robot behaviour.

## what makes it different

- Lisp-authored Behaviour Trees with explicit tick semantics.
- Bounded-time planning inside ticks.
- Cancellable async/VLA jobs.
- Canonical event logs and replay/conformance tooling.

## who this is for

Use `muesli-bt` if you need task-level robot control where:

- Behaviour Tree logic should remain editable and inspectable;
- planners or model calls must respect tick budgets;
- async jobs must be cancellable and replayable;
- execution traces matter for debugging, evaluation, or audit.

Do not use it for:

- hard real-time servo control;
- replacing ROS2, Nav2, MoveIt, or robot drivers;
- hiding arbitrary Python/C++ code behind opaque BT leaves;
- production VLA control without a host-side validation layer.

## current status

Status vocabulary used in this repository:

- `released`: documented, tested, and part of the supported release surface.
- `experimental`: implemented but not yet stable enough for strong external dependence.
- `contract-only`: documented boundary or schema, but not yet a complete executable implementation.
- `planned`: roadmap item, not released functionality.

| Area | Status | Where to start |
| --- | --- | --- |
| Core Lisp runtime | released | [language syntax](docs/language/syntax.md) |
| Behaviour Trees | released | [BT introduction](docs/bt/intro.md) |
| Bounded planning | released | [planning overview](docs/planning/overview.md) |
| Canonical event logs | released | [event log](docs/observability/event-log.md) |
| Conformance L0/L1/L2 | released | [conformance levels](docs/contracts/conformance.md) |
| PyBullet/Webots examples | released | [examples overview](docs/examples/index.md) |
| ROS2 thin transport | released | [ROS2 tutorial](docs/integration/ros2-tutorial.md) |
| Async cancellation lifecycle | released | [event log](docs/observability/event-log.md) |
| Lisp DSL round-trip and hash evidence | experimental | [why Lisp as DSL?](docs/getting-oriented/why-lisp-dsl.md) |
| Generated-fragment rejection fixtures | experimental | [why Lisp as DSL?](docs/getting-oriented/why-lisp-dsl.md) |
| Host capability bundles | contract-only | [host capability bundles](docs/integration/host-capability-bundles.md) |
| `cap.echo.v1` registry smoke path | released | [cap.call](docs/language/reference/builtins/cap/cap-call.md) |
| Navigation, motion, and TAMP mock capabilities | experimental | [choosing planner and capability surfaces](docs/integration/choosing-planner-capabilities.md) |
| `muesli-model-service` bridge | experimental in v0.8, optional and disabled by default | [model-service bridge](docs/integration/model-service-bridge.md) |
| Model-service stateless `cap.call` paths | experimental in v0.8 | [model-service bridge](docs/integration/model-service-bridge.md) |
| VLA lifecycle hooks and deterministic stubs | released | [VLA integration](docs/bt/vla-integration.md) |
| Model-service VLA sessions | experimental in v0.8 | [model-service bridge](docs/integration/model-service-bridge.md) |
| MiniVLA smoke/evidence path | gated experimental evidence | [MiniVLA smoke evidence](docs/evidence/minivla-smoke-evidence.md) |
| Production VLA providers | planned | [roadmap to 1.0](docs/roadmap-to-1.0.md) |
| Nav2/MoveIt real adapters | Nav2 fake-server action-client and opt-in flagship navigation-capability evidence are experimental; the wheeled flagship real-stack Nav2 capture path is pending capture; MoveIt remains planned | [Nav2 capability fake-server evidence](docs/evidence/nav2-capability-fake-server.md) |

## at a glance

![muesli-bt architecture](docs/assets/architecture-at-a-glance.svg)

In the diagram, arrows show the primary runtime data/control flow. Two-headed arrows mean the runtime sends a request and later observes result, state, or acknowledgement.

`muesli-bt` runs task-level BT logic in a compact Lisp runtime. Host backends provide robot or simulator IO. Long-running planners and model calls are submitted, polled, cancelled, and logged through the runtime contract. Each run can emit canonical `mbt.evt.v1` traces for replay and inspection.

Small canonical event-log excerpt:

```json
{"schema":"mbt.evt.v1","type":"tick_begin","tick":1}
{"schema":"mbt.evt.v1","type":"node_exit","tick":1,"data":{"node_id":1,"status":"running"}}
{"schema":"mbt.evt.v1","type":"tick_end","tick":1,"data":{"root_status":"running"}}
```

## quickstart

Try the [Field Guide quickstart](https://unswei.github.io/muesli-bt/getting-started-10min/) to run a small robot behaviour tree. The starter pairs the `muslisp` interpreter with an editable Lisp file. Run it once for `(command 1)` (Move), remove the clearance observation, then rerun it for `(command 0)` (Hold).

From a source checkout, use the [quickstart build instructions](docs/getting-started-10min.md#build-from-source). For C++ embedding, Nav2, or agent-proposed recovery, go straight to the [advanced guides](docs/getting-oriented/choose-your-path.md).

## first examples

- [Hello BT](docs/examples/hello-bt.md): smallest BT with a visible `running` to `success` transition.
- [Runtime contract in practice](docs/tutorials/runtime-contract-in-practice.md): run, log, validate, and inspect canonical events.
- [PyBullet e-puck-style goal seeking](docs/examples/pybullet-epuck-goal.md): first simulator-backed flagship path.

## documentation

- New users: [run your first tree](docs/getting-started-10min.md), [what is muesli-bt](docs/getting-oriented/what-is-muesli-bt.md), [minimal real BT](docs/examples/minimal-real-bt.md).
- BT users: [BT introduction](docs/bt/intro.md), [BT syntax](docs/bt/syntax.md), [why not just BehaviorTree.CPP?](docs/getting-oriented/why-not-btcpp.md).
- Robot and simulator integration: [embedding a minimal robot loop](docs/tutorials/embedding-minimal-robot-loop.md), [integration overview](docs/integration/overview.md), [env API](docs/integration/env-api.md), [ROS2 tutorial](docs/integration/ros2-tutorial.md).
- Tool builders and evaluators: [runtime contract v1](docs/contracts/runtime-contract-v1.md), [conformance levels](docs/contracts/conformance.md), [evidence index](docs/evidence/index.md).
- Limits and roadmap: [v1.0 direction](docs/project/v1-direction.md), [known limitations](docs/known-limitations.md), [roadmap to 1.0](docs/roadmap-to-1.0.md), [v0.8 release notes](docs/releases/v0.8.0.md), [release notes](docs/releases/index.md).

## benchmarks and evidence

Benchmark numbers are reported for curated evidence bundles. The README links to the current harness and interpretation, but ad hoc local runs are not treated as release evidence.

- [benchmark harness](bench/README.md)
- [runtime performance notes](docs/internals/runtime-performance.md)
- [evidence index](docs/evidence/index.md)
- [canonical event log](docs/observability/event-log.md)

## ROS2 and integrations

ROS2 support is a thin host integration layer. The released baseline is Humble-focused and keeps the core transport surface intentionally narrow: `nav_msgs/msg/Odometry` in, `geometry_msgs/msg/Twist` out, canonical logs through `mbt.evt.v1`.

Start with the [ROS2 tutorial](docs/integration/ros2-tutorial.md), then read [ROS2 backend scope](docs/integration/ros2-backend-scope.md) and [host capability bundles](docs/integration/host-capability-bundles.md). The optional Nav2 capability adapter has checked-in [fake-server action-client evidence](docs/evidence/nav2-capability-fake-server.md), and the wheeled flagship has opt-in [navigation-capability evidence](docs/evidence/wheeled-flagship-nav-capability.md). A separate [wheeled flagship Nav2 real-stack evidence](docs/evidence/wheeled-flagship-nav2-real-stack.md) page documents the live-stack capture path and currently records a pending capture marker. MoveIt remains roadmap work unless a release note says otherwise.

## VLA and model-service status

VLA/model support is an experimental `v0.8` surface. It includes submit, poll, cancel, timeout handling, BT node semantics, canonical logging, an optional `muesli-model-service` bridge, `MMSP v0.2` descriptor checks, stateless world-model `cap.call`, model-service VLA sessions, request/response hashes, replay-cache support, validation gates, deterministic fault injection, and a curated MiniVLA smoke/evidence path.

The support boundary is deliberately narrow. `muesli-bt` must run without `muesli-model-service` unless a host configures model capabilities. Model outputs remain untrusted proposals until host-side validation accepts them. The current mock-host handoff proves the dispatch boundary and report shape, not physical robot dispatch. Production VLA providers, Nav2, MoveIt, and physical host dispatch are not part of the released support surface unless a release note says so.

To start the optional external service from the `muslisp` command, use `muslisp --model-service-start --model-service-dir /path/to/muesli-model-service`.
Camera images for remote VLA calls should be staged with the service frame-ingest endpoint and referenced as `frame://camera1/latest` for live calls or immutable `frame://camera1/<timestamp>` refs for evidence, not copied into the model-call JSON.

See [VLA integration](docs/bt/vla-integration.md), [model-service bridge](docs/integration/model-service-bridge.md), [VLA nodes](docs/bt/vla-nodes.md), and [known limitations](docs/known-limitations.md).

## citation

If you use `muesli-bt`, cite the repository version you used. Citation metadata is provided in [CITATION.cff](CITATION.cff).

## contributing

Contributions should keep code, docs, tests, and event-contract evidence aligned. Start with [CONTRIBUTING.md](CONTRIBUTING.md), the [docs style guide](docs/contributing/docs-style-guide.md), and the [support policy](SUPPORT.md).
