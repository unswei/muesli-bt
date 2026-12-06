# advanced guides

Choose the task that matches your robot or application. If you want to try a [behaviour tree (BT)](../bt/intro.md) first, the [five-minute quickstart](../getting-started-10min.md) includes the interpreter and an editable example.

## choose a task

| I want to… | Start with |
| --- | --- |
| Embed a tree in my C++ application | [Build a downstream consumer and tick a tree](#connect-a-robot-or-simulator) |
| Evaluate muesli alongside my ROS 2 or Nav2 stack | [Choose an inspection test that fits my setup](#evaluate-nav2-inspection) |
| Diagnose a decision from a recorded run | [Validate and compare traces](#inspect-logs-and-replay-evidence) |
| Give a planner a budget on each tick | [Run the one-dimensional planning loop](#run-a-bounded-planner) |
| Handle a late model response | [Run a delayed provider and inspect its result](#handle-a-delayed-model-result) |
| Let an agent propose a recovery branch | [Validate an edit and check rollback](#validate-a-generated-recovery) |

## write and run a small BT

Run the packaged example, remove its clearance observation and check that the command changes from Move to Hold. To explore the tree's shared memory, try the [blackboard](../terminology.md#blackboard) example next. [Run your first tree](../getting-started-10min.md) · [Minimal real BT](../examples/minimal-real-bt.md)

## connect a robot or simulator

For a downstream C++ project, install the core package, link the exported `muesli_bt::runtime` target and register a condition and an action. The minimal robot loop exercises both branches and emits canonical events. Use the package guide for the external build and the example for the callback code. [Consume the CMake package](../getting-started-consume.md) · [Embed a minimal robot loop](../tutorials/embedding-minimal-robot-loop.md)

If you own the sensor or driver interface, follow the backend guide to implement observation and action. For the released ROS 2 Humble transport, the tutorial connects odometry input to velocity commands. [Write a backend](../integration/writing-a-backend.md) · [ROS 2 tutorial](../integration/ros2-tutorial.md)

### evaluate Nav2 inspection

A robot receives an inspection assignment for station A. The operator reassigns it to B after a viewpoint for A has been admitted. Choose the level you can run from the source checkout.

| Setup | What to run and check |
| --- | --- |
| C++20, CMake and Ninja | Run the [portable redirect test](../project/nav2-inspection-roadmap.md#running-the-first-redirect-test). The receiver sees only B. A fresh simulated camera frame at B completes the inspection, and the independent recorder continues receiving frames. |
| Ubuntu with ROS 2 Humble, Nav2 action messages and the ROS integration build | Run the Lisp inspection tree and read the operator alert at 500 ms. Follow the goal and camera histories through the same six cases as the native client. [Lisp mission and operator demo](../examples/nav2-lisp-inspection.md) · [All three suites](../project/nav2-inspection-roadmap.md#running-the-native-and-adapter-tests-on-humble) |
| A configured live Nav2 stack with map, localisation, controller and simulator | Follow the [navigation smoke capture](../evidence/wheeled-flagship-nav2-real-stack.md) to collect success and cancellation traces. The checked-in manifest records `pending_real_stack_capture`. The [inspection roadmap](../project/nav2-inspection-roadmap.md) describes the planned live inspection comparison. |

## inspect logs and replay evidence

Start with a source checkout, Python 3.11 or newer and the checked-in `fixtures/determinism-replay-case`. Run the tutorial's trace check and locate its two completed ticks. With a reference and a candidate run, use `tools/validate_trace.py compare` to find the first divergent event. For a model call, follow its job identity through the VLA events. [Inspect the recorded fixture](../tutorials/runtime-contract-in-practice.md#compare-a-replay-fixture) · [VLA logging](../observability/vla-logging.md) · [Studio integration and trace contract](../contracts/muesli-studio-integration.md)

## use advanced planner, VLA, or generated-fragment features

A bounded planner computes an action during a tick. An asynchronous provider returns a proposal later. A generated subtree changes task logic. [Choosing planners and host capabilities](../integration/choosing-planner-capabilities.md)

### run a bounded planner

With a local `dev` build, run the one-dimensional planning example. Watch the state approach its goal and inspect the chosen action and `plan-meta` on successive ticks. Planning is part of the released core. [Runnable planning loop](../examples/planner-bt-1d.md) · [Budget and work limits](../planning/overview.md)

### handle a delayed model result

Start with a local `dev` build and the deterministic vision-language-action (VLA) provider. The tree returns `running` while waiting and writes the action when the job completes. For a task whose target can change, inspect how the host publishes a context revision and how invocation-scoped checks reject a superseded result. Use the optional experimental model-service bridge when connecting an external provider. [Run the stub](../examples/vla-stub-bt.md) · [Check invocation authority](../bt/invocation-scoped-authority.md) · [Connect a model service](../integration/model-service-bridge.md)

### validate a generated recovery

The experimental recovery fixtures run from a source checkout with Python. Validate an accepted proposal and one missing its fallback. Inspect the rejection reason, then check the rollback evidence for the accepted proposal against the original subtree hash. The fixture uses a deterministic generator. [Generated recovery tutorial](../tutorials/generated-guarded-recovery.md) · [Proposal interface](../integration/agent-proposed-task-logic.md) · [Rollback evidence](../evidence/flagship-generated-recovery.md)

## understand project limits

Check whether your dependency is released, experimental or planned against the version you intend to deploy. [Current maturity](../index.md#current-maturity) · [Release notes](../releases/index.md) · [Known limitations](../known-limitations.md) · [Roadmap to 1.0](../roadmap-to-1.0.md)
