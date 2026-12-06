# known limitations

This page states the current project boundaries directly. Use it alongside the [current maturity table](index.md#current-maturity), [release notes](releases/index.md), and [roadmap to 1.0](roadmap-to-1.0.md).

## not a hard real-time controller

`muesli-bt` is intended for task-level control. Servo loops and safety-critical low-level control should remain in appropriate real-time systems.

## VLA production backends

The runtime has async/model-call lifecycle support and an optional `muesli-model-service` bridge in `v0.8.0`.

The current model-backed evidence path is gated and experimental. It covers descriptor checks, frame refs, request/response hashes, replay-cache hits, validation status, deterministic fault injection, MiniVLA smoke evidence, release-safe summaries, and a mock-host handoff. It does not make any VLA provider a production support surface.

Production VLA provider integration is released only when a concrete backend is documented, tested, and listed in release notes.

## ROS2 support

ROS2 support is a thin host integration layer. It does not redefine core BT semantics.

## Nav2 and MoveIt

The experimental Nav2 adapter sends `NavigateToPose` goals through `cap.navigation.v1`. A fake action server exercises the transport. The checked-in live-stack manifest still records `pending_real_stack_capture`. The inspection roadmap tracks the native ROS comparison and the evidence needed for deployment. [Fake-server evidence](evidence/nav2-capability-fake-server.md) · [Live-stack capture status](evidence/wheeled-flagship-nav2-real-stack.md) · [Inspection roadmap](project/nav2-inspection-roadmap.md)

MoveIt integration remains planned. [Roadmap to 1.0](roadmap-to-1.0.md)

## Lisp authoring

The Lisp layer makes runtime task logic inspectable and compact, but it has a learning curve. The repository includes Lisp basics and BT examples to reduce that cost.

## GC and allocation

GC and allocation behaviour are measured and controlled at the task-runtime level. This does not make the runtime a hard real-time collector.

## benchmarks

Benchmark results depend on workload, hardware, compiler, and build flags. Use curated evidence bundles for external comparison.

## host-side safety

Host capabilities own robot IO, external service calls, and safety-critical execution. Lisp BT logic should orchestrate task-level decisions under the runtime contract, not bypass host-side validation.

The current mock-host dispatch evidence proves a validated handoff boundary and report shape. It is not physical robot dispatch evidence.
