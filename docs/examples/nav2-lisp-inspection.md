# Nav2 inspection in Lisp

## what this is

A wheeled robot receives an inspection assignment for station A, then an operator redirects it to B. The Lisp behaviour tree decides which viewpoint may reach Nav2, when to cancel A and which camera frame can certify B. Mapping receives camera frames throughout. The example uses the ROS 2 Humble `NavigateToPose` action through the navigation capability. [Terminology](../terminology.md) · [Navigation capability](../integration/cap-navigation-v1.md)

## when to use it

Run the missing-result case to see what the operator receives when Nav2 grants cancellation but never returns A's terminal result. From the repository root on a Humble machine with `nav2_msgs` and the project's ROS dependencies installed, run the following commands. The case starts its own fake action server.

```bash
source /opt/ros/humble/setup.bash
cmake -S . -B build/linux-ros2 -G Ninja -DMUESLI_BT_BUILD_INTEGRATION_ROS2=ON \
  -DMUESLI_BT_BUILD_INTEGRATION_PYBULLET=OFF -DMUESLI_BT_BUILD_INTEGRATION_WEBOTS=OFF
cmake --build build/linux-ros2 --target muslisp_ros2 muesli_bt_nav2_inspection_lisp_ros2_tests
trace=$(mktemp)
build/linux-ros2/muesli_bt_nav2_inspection_lisp_ros2_tests --case missing-result --events "$trace"
```

At 500 ms the operator sees a line such as the following. The job ID identifies the goal still holding motion on the endpoint.

```text
Nav2 inspection: B blocked by A (job …). Waiting for terminal result at 500 ms since redirect (deadline 500 ms). Mapping continues.
```

Run the executable without `--case` for all six cases, or select `before-send`, `late-ack`, `granted`, `refused`, `missing-ack` or `missing-result`. The native reference and the C++ adapter fixture have matching server-side checks. [Run all three suites](../project/nav2-inspection-roadmap.md#running-the-native-and-adapter-tests-on-humble)

## how it works

Each tick first processes the newest assignment and forwards its camera frame to the independent recorder. Admission records a viewpoint for a particular station and revision. The earliest dispatch is the next tick, after another opportunity to observe a redirect. If A already owns a job, the tree polls that ID and requests cancellation once. B can be admitted while A still owns motion.

The hand-off deadline starts with the first redirect away from an outstanding job. The tree reconciles a ready terminal result before checking the deadline. If A is still unresolved, the first poll at or after 500 ms publishes one alert and leaves the tree running. Later ticks keep polling and mapping. A true result can subsequently release B. A successful B navigation still needs a newer camera sequence with marker B within 0.25 m of its admitted viewpoint.

## api / syntax

Load `examples/nav2_real_stack/inspection.lisp` in `muslisp_ros2`. Create a mission with `(inspection.new action-name timeout-ms)` and pass each input map to `(inspection.tick mission inputs)`. Use symbol keys. Each mission has its own BT instance and state. A tick returns `running` during navigation, inspection or a blocked hand-off, `success` after camera confirmation, or `failure` after an unsuccessful current goal.

| Optional tick input | Fields and meaning |
| --- | --- |
| `assignment` | `station` is the symbol `A` or `B`. Supply an increasing positive integer `revision` on each reassignment. |
| `proposal` | Matching `station` and `revision`, and finite numeric `x`, `y` coordinates in the map frame. |
| `frame` | Integer `sequence`, `marker` (station symbol or `nil`), and numeric `x`, `y` for the observed pose. Deliver each frame once. |
| `now_ms` | Optional monotonic mission time in integer milliseconds for deterministic replay. Ordinary ticks use the steady clock. |

`(inspection.field mission 'state)` returns the mission state. Read `phase`, `job_id`, `inspection_revision`, `inspection_sequence` or `operator_alert` from it. The active alert clears when A resolves. The instance blackboard retains `last_inspection_operator_notice` and `mapping_frame_sequence`. In the ROS Lisp console, `inspection.last-mapped-frame` holds the full frame most recently delivered to its recorder.

An embedding host installs the example with its own output stream and frame callback using `install_inspection_host`. The bridge invokes the tree's Lisp actions and conditions, delivers frames to this callback, and writes the operator notice immediately. The canonical `error` event carries `code="handoff_unresolved"`, the missing reply, job ID, stations, revisions and timing. The `bb_write` records for `mapping_frame_sequence` show delivery before and after the alert. [Canonical event stream](../observability/event-log.md#navigation-job-identity) · [Host source](https://github.com/unswei/muesli-bt/blob/main/examples/nav2_real_stack/inspection_host.cpp)

## example

Try a first tick from the checkout with `build/linux-ros2/muslisp_ros2 examples/nav2_real_stack/inspection_first_tick.lisp`. It admits A's viewpoint and forwards frame 17. Its last output line is `(running admitted 17 17)`.

```lisp
--8<-- "examples/nav2_real_stack/inspection_first_tick.lisp"
```

??? example "Full inspection tree and Lisp leaves"
    ```lisp
    --8<-- "examples/nav2_real_stack/inspection.lisp"
    ```

## gotchas

The initial action submission can wait for discovery and acknowledgement up to its configured timeouts. The **500 ms** bound runs from the tick that processes the redirect. The tests inject that clock and check 499, 500 and 1000 ms. Poll scheduling determines when the operator receives the notice on a deployed system. Camera poses, station markers and the recorder are scripted in these tests. The live Nav2 capture is a separate milestone.

## see also

- [Inspection roadmap and native comparison](../project/nav2-inspection-roadmap.md)
- [Humble integration and evidence scope](../evidence/nav2-capability-fake-server.md)
