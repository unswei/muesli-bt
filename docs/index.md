---
title: muesli-bt field guide
template: field-guide.html
hide:
  - navigation
  - toc
---

## how muesli-bt works

A behaviour tree chooses what a robot should do on each tick. You write the tree in Lisp. Your host application supplies observations and carries out the selected actions. When an action takes several ticks, the runtime can track it and record the outcome in an event log. [How execution works](getting-oriented/how-execution-works.md) · [Run the editable example](getting-started-10min.md) · [Advanced guides](getting-oriented/choose-your-path.md)

## current maturity

| Area | Status | Where to start |
| --- | --- | --- |
| Core Lisp runtime | released | [language syntax](language/syntax.md) |
| Behaviour Trees | released | [BT introduction](bt/intro.md) |
| Bounded planning | released | [planning overview](planning/overview.md) |
| Canonical event logs | released | [event log](observability/event-log.md) |
| Conformance L0/L1/L2 | released and CI-backed where applicable | [conformance levels](contracts/conformance.md) |
| PyBullet/Webots examples | released examples | [examples overview](examples/index.md) |
| ROS2 thin transport | released baseline, Humble-focused | [ROS2 tutorial](integration/ros2-tutorial.md) |
| Host capability bundles | contract-only / emerging | [host capability bundles](integration/host-capability-bundles.md) |
| VLA/model service bridge | experimental in v0.8, optional and disabled by default | [muesli-model-service bridge](integration/model-service-bridge.md) |
| Model-service stateless `cap.call` paths | experimental in v0.8 | [muesli-model-service bridge](integration/model-service-bridge.md) |
| VLA lifecycle hooks and deterministic stubs | released | [VLA integration](bt/vla-integration.md) |
| Model-service VLA sessions | experimental in v0.8 | [muesli-model-service bridge](integration/model-service-bridge.md) |
| MiniVLA smoke/evidence path | gated experimental evidence | [MiniVLA smoke evidence](evidence/minivla-smoke-evidence.md) |
| Generated guarded recovery subtree | experimental evidence slice | [Lisp DSL generated subtree evidence](evidence/lisp-dsl-generated-subtree.md) |
| Agent-proposed task logic | experimental pre-1.0 proposal path | [agent-proposed task logic](integration/agent-proposed-task-logic.md) |
| Production VLA providers | planned unless listed in release notes | [roadmap to 1.0](roadmap-to-1.0.md) |
| Nav2/MoveIt adapters | Nav2 fake-server adapter evidence is experimental; MoveIt remains planned | [Nav2 capability fake-server evidence](evidence/nav2-capability-fake-server.md) |

## evidence and conformance

- [runtime contract v1](contracts/runtime-contract-v1.md)
- [canonical event log](observability/event-log.md)
- [conformance levels](contracts/conformance.md)
- [evidence index](evidence/index.md)
- [runtime performance](internals/runtime-performance.md)
- [benchmark harness](https://github.com/unswei/muesli-bt/blob/main/bench/README.md)

## roadmap

- [v1.0 direction](project/v1-direction.md)
- [known limitations](known-limitations.md)
- [roadmap to 1.0](roadmap-to-1.0.md)
- [v0.8 release notes](releases/v0.8.0.md)
- [release notes](releases/index.md)
