# Nav2 inspection roadmap and native comparison

## what this is

The first deployment towards v1.0 is a wheeled robot that can be redirected during a model-assisted inspection. The release decision is whether muesli makes this behaviour easier to integrate, extend or diagnose than a well-written native ROS 2 application with the same obligations. Either implementation should be able to pass every correctness test.

The native C++ action client, the adapter fixture and the full Lisp behaviour tree exercise the same six redirects against a ROS 2 fake server. Four complete the B inspection. In two, A’s acknowledgement or terminal result stays missing. The Lisp mission tells the operator which response is missing, holds B and keeps recording. The checked-in live-stack manifest still records a pending capture. The engineering-cost comparison remains open. [Nav2 evidence status](../evidence/wheeled-flagship-nav2-real-stack.md) · [Existing native comparison](../examples/invocation-authority-btcpp-comparison.md)

## when to use it

Use this roadmap to order the next implementation slices and to decide what to ship. The first deployment target is the existing ROS 2 Humble lane with a pinned Nav2 stack and simulated wheeled robot. Use the same task on a physical robot once the simulator gates pass. Keep the capture environment explicit in every result. See the [flagship task and evidence contract](flagship-task-contract.md) and [terminology](../terminology.md).

## how the inspection works

Place two distinguishable station markers, A and B, at reachable viewpoints on a fixed map. The operator assigns A. A delayed provider receives a camera observation and proposes a viewpoint. The task executive checks the proposal on receipt and checks permission again when handing the goal to Nav2. On arrival, an independent camera reader records the visible station marker and a timestamp. A background mapping or observation recorder processes sensor frames under its own owner throughout.

The operator can redirect the mission to B while A's proposal is pending, after it passes the first check, or while Nav2 owns an accepted goal for A. Each assignment gets a fresh revision, including a return to A. Bind a viewpoint to its assignment, station track revision and coordinate frame. Freeze which updates affect each dependency. An update to unrelated mapping metadata is a negative control. A localisation reset that invalidates the viewpoint frame is a relevant update.

Success on a redirected mission requires an inspection record for B under the current assignment, a camera observation of B from within the frozen pose tolerance, and continued progress of the independent recorder. A successful navigation action alone cannot satisfy this task. A defined escalation can be the correct response to an unresolved old goal while the mission itself remains incomplete. Score both outcomes.

## api and comparison boundary

Start with three implementations of the same mission. All three use the same downstream Nav2 action server, planner, controller, recovery configuration and robot. Here “native” refers to the **mission executive above Nav2**.

| Implementation | What the developer writes | What the comparison can establish |
| --- | --- | --- |
| A. Native ROS 2 | An idiomatic C++ mission node or BehaviorTree.CPP tree using ROS actions. A ROS practitioner chooses the design and reviews it before freeze. Allow reusable helpers, goal UUID correlation, task revisions, checks at both boundaries, cancellation, reconciliation, rosbag and native diagnostics. | The strongest practical alternative. Its cost and performance are the baseline. |
| B. Native ROS 2 with the muesli adapter | Keep A's executive. Replace its hand-written authority and goal-lifecycle handling with a small reusable adapter. It must work without starting the Lisp runtime. | A versus B estimates what the portable adapter buys, including the effort to integrate it. |
| C. muesli-bt | Express the same mission as a Lisp behaviour tree. Use B's adapter for Nav2 and the same host checks. Use canonical events and the existing inspection tools. | B versus C estimates the added value and cost of the runtime, authoring surface and tooling together. |

A and C have runnable inspection missions for the six cases below. A third suite tests the capability from a C++ mission fixture through Lisp. Implementing B still requires an adapter that a native executive can consume without the Lisp runtime. The suites establish behaviour on the scripted cases. Measuring integration effort and live performance remains open. [Lisp mission and operator walkthrough](../examples/nav2-lisp-inspection.md) A deadline-only implementation is useful as a test-harness control.

Give both teams the same written requirements, model responses, visibility of relevant context and access to server instrumentation. Share the simulator, goal schema, fixtures, disturbances and independent scorer. Implement A's enforcement independently. Allow both teams to fix development-case defects before freezing revisions. Record implementation and review time from the start, including adapter development and the cost of instrumenting native ROS. Freeze a held-out set before the scored evaluation.

## example and test matrix

The first test fits on a desk. Admit the A viewpoint, pause immediately before goal submission, publish the reassignment to B to the mission owner, then release the pause. The server must receive no new A goal. Deliver a valid B viewpoint and verify that B reaches the server. A permanent stop fails the second half. Run the complementary ordering too: when the server has already accepted A, retain its identity, cancel or reconcile it, and record its true terminal state before handing off conflicting motion.

| Injected condition | Evidence the independent scorer must find |
| --- | --- |
| Nominal mission, including an on-time but slow proposal | The current station is inspected once. Valid work can complete within the mission budget. |
| Redirect before provider completion, and separately after admission but before send | No new goal for the superseded assignment is sent after the owner observes the redirect. A fresh B inspection succeeds. |
| Redirect A → B → A with the first A response delayed | Only the latest assignment can authorise a new A goal, even at identical coordinates. |
| Only unrelated mapping metadata changes, then separately the target frame is invalidated | The unrelated change preserves the pending inspection. The invalid frame requires a fresh viewpoint. In both cases the independent recorder continues receiving frames. |
| Provider misses the deadline, returns an invalid pose, or delivers a completion twice | Late or invalid proposals cause no new goal. Duplicate delivery triggers at most one accepted goal for the invocation. Exercise the agreed fallback and a subsequent valid assignment. |
| A goal is sent and the acknowledgement arrives after the client timeout, or never arrives during observation | Retain a queryable local operation ID and follow any late acceptance. No blind retry or conflicting B goal while ownership is unknown. Resolve the outcome or escalate within the frozen bound. |
| A is executing when redirected. Cancellation is granted, refused, or races successful completion | Record the cancel response and actual terminal result separately. If A succeeded before cancellation, report that success for A. B still needs its own inspection. Report motion after the redirect and time to resume. |

Drive cases at explicit barriers in the fake server. For a send that precedes the owner's redirect but whose server acceptance follows it, score an in-flight command requiring reconciliation. Counting that as a new post-redirect send would punish the wrong component. Record the ordering of operator input, owner observation, goal send, server acceptance and terminal result. Classify ambiguous ordering as unresolved. Preserve ordinary ROS action semantics. [ROS 2 action design](https://design.ros2.org/articles/actions.html)

## milestones and exit criteria

| Order | Work and deliverable | Exit decision |
| --- | --- | --- |
| 1. Make the first case reproducible | Start from the Humble fake-server harness and existing live-stack success/cancel helper. Add station identities, a delayed deterministic viewpoint, the pre-send barrier, an observer and a B inspection assertion. Run nominal, redirected and deliberately faulty controls from a clean checkout. Restore the relevant public CI/docs checks and triage the intermittent comparator failure before relying on comparative evidence. | A frozen event sequence catches a deliberately stale send, catches a permanent hold, and accepts a valid native run. Publish the launch command and failure artefacts. |
| 2. Complete the hand-off contract | The native reference and the Lisp mission (C) cover six redirects, including escalation with B held. Extract the reusable native adapter (B) and exercise the remaining disturbances in all three implementations. | Each implementation passes the full fake-server matrix. Document the lifecycle and capture the server’s goal history. |
| 3. Run the live Nav2 comparison | Bring up the pinned simulator, map, localisation and Nav2 lifecycle nodes. First capture the existing success/cancel smoke paths. Then run the inspection matrix with fixed condition orderings for conformance and separately restarted closed-loop missions for task outcomes. Use cached model proposals for controlled comparisons and one real model-backed run per implementation to check the integration. | Produce server-observed goal histories, B camera evidence and a replayable bundle for every attempted mission. A passing check of the pending manifest does not qualify. Publish unresolved cases, resource costs and uncertainty. |
| 4. Test transfer and diagnosis | Ask developers outside the implementation team to add a second asynchronous skill, such as a detector that certifies an inspection image. A delayed result from the previous assignment must never certify the new one. Give developers hidden incidents to diagnose using each stack's normal tools. | Compare first-integration cost, marginal second-skill cost and diagnosis accuracy/time using the rules below. Decide whether to package the adapter, promote the full runtime or retain a conformance suite. |
| 5. Validate deployment and agent authoring | Repeat the nominal, redirect and accepted-goal cases on a physical wheeled robot with an operator and controller-side stop. Separately give an authoring agent a failing trace, allowed skills and one recovery slot. Compare its Lisp repair against constrained native XML or a typed builder with matched skills, model, budget and held-out disturbances. | Make hardware claims against measured trajectories and inspection records. Promote agent-authored recovery only if independent repairs improve held-out behaviour or reduce repair effort without breaking existing cases. |

### running the first redirect test

The native test fixture assigns A and admits its viewpoint, then the owner processes B before the send callback can run. There are no timing sleeps to create that ordering. A recorder receives synthetic camera frames across the change. Inspection requires successful arrival and a fresh frame showing the assigned station within 0.25 m of the admitted viewpoint. The recorder receives frames even when a marker cannot certify the inspection.

Run the portable check from the repository root.

```bash
cmake --preset dev
cmake --build --preset dev --target muesli_bt_nav2_inspection_tests
ctest --test-dir build/dev -R '^muesli_bt_nav2_inspection$' --output-on-failure --no-tests=error
```

### running the native, adapter and Lisp tests on Humble { #running-the-native-and-adapter-tests-on-humble }

From a source checkout on Ubuntu 22.04 with ROS 2 Humble, `nav2_msgs`, the ROS bag development packages and Ninja installed, configure the ROS build once. Each suite starts its own fake action server. The starter archive is for the first-tree exercise.

```bash
source /opt/ros/humble/setup.bash
cmake -S . -B build/linux-ros2 -G Ninja \
  -DMUESLI_BT_BUILD_INTEGRATION_ROS2=ON \
  -DMUESLI_BT_BUILD_INTEGRATION_PYBULLET=OFF \
  -DMUESLI_BT_BUILD_INTEGRATION_WEBOTS=OFF
cmake --build build/linux-ros2 --target \
  muesli_bt_nav2_inspection_redirect_ros2_tests \
  muesli_bt_nav2_inspection_native_ros2_tests muesli_bt_nav2_inspection_lisp_ros2_tests
ctest --test-dir build/linux-ros2 -R '^muesli_bt_nav2_inspection_(redirect|native|lisp)_ros2_tests$' \
  --output-on-failure --no-tests=error
```

| Case | What the receiver and camera should see in each suite |
| --- | --- |
| Redirect after admission, before the send | The server receives only B. B needs its own successful navigation result and a fresh frame showing B. |
| Redirect while the server holds A’s acknowledgement | The client retains A’s identity. The adapter returns a timeout with A’s job ID and queues a cancellation. Mapping advances. After late acceptance, the client cancels A by its handle and waits for its terminal result before sending B. |
| Redirect after the server accepts A, cancellation granted | The client requests cancellation of A. While A's result is held, B can prepare its viewpoint and the recorder continues. The server receives B only after A returns cancelled. |
| Redirect after the server accepts A, cancellation refused | A remains the outstanding motion and can finish successfully. Its success belongs to A. The client can then send B, and only B's arrival and camera frame can complete the inspection. |
| A’s goal acknowledgement never arrives during observation | The server receives A’s goal. The client retains A’s local identity and cannot yet send a ROS cancellation. At 500 ms the mission reports `goal_acknowledgement`. The server sees one goal and zero cancellations. |
| A’s terminal result never arrives during observation | The server accepts A and grants its cancellation request. At 500 ms the mission reports `terminal_result`. The server sees one goal and one cancellation request for A’s UUID. |

The fixture starts the **500 ms hand-off deadline** when the mission first redirects away from an outstanding goal. Further assignments and cancellation replies leave that deadline in place. Each client processes ready transport replies and then checks the monotonic mission clock. A still-unresolved hand-off produces one escalation on the first poll at or beyond the deadline. A later authoritative goal rejection or terminal result can release motion for an explicitly dispatched current viewpoint.

Both missing-response tests keep the server gate shut throughout the observation window. They inject clock samples at 499, 500 and 1000 ms after redirect. They check that B stays off the server, B never earns an inspection and the recorder receives all four scripted frames, including frames at and after expiry. This tests the policy at a fixed mission time. Poll frequency and scheduling on a deployed robot determine when an operator can receive the report.

To inspect the two escalation records from your own run, capture the adapter's canonical event stream in a fresh file. The output identifies A's job, the blocking and requested assignments, the reason and the elapsed time since redirect.

```bash
trace=$(mktemp)
build/linux-ros2/muesli_bt_nav2_inspection_redirect_ros2_tests --events "$trace"
jq -c 'select(.type == "error" and .data.code == "handoff_unresolved") | .data' "$trace"
```

On a Humble CI failure, download the `nav2-inspection-ctest` artefact. The same CTest output is available locally in `build/linux-ros2/Testing/Temporary/LastTest.log`. A server-history mismatch prints the expected and observed events with their goal UUIDs.

The fake server records each goal, cancellation request and terminal result under the ROS goal UUID. The adapter test also sends B directly through `cap.call` while A owns the endpoint. It checks that the adapter withholds B and identifies A as the blocker. The camera and recorder are scripted. Developer effort, live navigation and mapping quality still require separate measurements. [Native scenarios](https://github.com/unswei/muesli-bt/blob/main/tests/test_nav2_inspection_native_ros2.cpp) · [Adapter scenarios](https://github.com/unswei/muesli-bt/blob/main/tests/test_nav2_inspection_ros2.cpp) · [Lisp mission and operator walkthrough](../examples/nav2-lisp-inspection.md)

### next implementation gate

Extract the native-consumable adapter for comparison B and repeat the six server histories. Carry the Lisp mission and its operator alert into the pinned live-stack capture. Keep the held-out disturbances separate from the development cases. [Navigation capability](../integration/cap-navigation-v1.md) · [ROS action goal states](https://design.ros2.org/articles/actions.html#goal-states)

A regression test now forces a worker in the timeout-only comparator to finish between queue draining and worker cleanup. Its queued completion must still acquire the terminal claim on the next poll. This addresses a concrete failure mode in the earlier comparator triage. The engineering-cost comparison remains open. [Controlled comparison](../examples/invocation-authority-controlled-campaign.md)

The live-stack success/cancel smoke helper has its own [capture instructions](../evidence/wheeled-flagship-nav2-real-stack.md). Keep its capture and the comparative inspection campaign in separate evidence bundles.

## measurement and release decisions

**Independent scoring.** Give each assignment, provider invocation, inspection record and Nav2 goal a joinable identity. Preserve operator inputs, client send observations, server-side goal decisions, action feedback/results, odometry, camera evidence and recorder sequence numbers. Correlate the rosbag with the canonical `mbt.evt.v1` stream. For A, retain normal ROS diagnostics and derive comparison rows offline from the same observer. Validate the scorer with known bad sends, a falsely reported cancellation, and a valid goal that finishes during cancellation. Missing evidence makes a run unscorable for the affected property and counts against evidence completeness.

**Behaviour and cost.** Report obsolete sends per supersession opportunity, duplicate accepted goals per invocation, useful goals wrongly suppressed per eligible opportunity, and independently verified inspections per attempted mission. Also report unresolved hand-offs, recorder gaps, redirect-to-resume time, distance travelled after revocation, and mission-loop tail latency with the intended logging profile. Prespecify pose tolerances, maximum recorder gap, reconciliation deadline, mission deadline and latency budget for the chosen robot during an engineering pilot. Freeze those values before evaluation. Enforce zero observed forbidden sends and duplicate acceptances on the scripted cases, and require nominal progress. Finite tests establish coverage of those cases.

**Paired evaluation.** Hold the map, starting poses, provider inputs in replay, fault definitions and budgets fixed. For closed-loop missions, pair starting conditions and trigger faults at the same lifecycle boundary. Each implementation drives its own trajectory and sees the resulting observations. Counterbalance implementation order across independently restarted sessions. Use the pilot to choose the number of start conditions and sessions needed to resolve the smallest useful difference. Freeze counts, acceptable task-success loss and overhead margins before the held-out run. Report paired differences with intervals that preserve session and condition grouping. Keep timeouts, incomplete missions and missing traces in the attempt ledger. An interval spanning both meaningful benefit and harm leaves the comparison undecided.

**Developer value.** Give developers equivalent starter projects, documentation access, review budgets and normal tooling. Rotate stack order and use different matched task variants so the first solution does not answer the next exercise. Record elapsed hands-on time to passing held-out tests, maintainer interventions, introduced regressions and unfinished attempts at a common time limit. For diagnosis, hide the injected cause and score the first correct explanation against server truth, including which operation still owns the motion and what recovery is warranted. Report developer-paired results and prior ROS/Lisp experience. One maintainer's demonstration establishes feasibility only.

**Decision rule.** Before unblinding results, agree with a prospective adopter on the smallest worthwhile saving in extension or diagnosis time, the maximum tolerable runtime overhead, and the expected number of skills over which setup cost can be recovered. Report that break-even point from measured setup and marginal costs. If B meets the behavioural gates and clears the agreed value threshold against A, package the adapter. If C also clears a meaningful threshold against B, invest in the runtime and authoring workflow. If native ROS meets the requirements at comparable or lower cost, publish the fixtures, scorer and conformance contract as the principal deliverables. If the data cannot distinguish the options, retain experimental status and specify which missing observation would decide it.

For example, suppose B took six extra engineer-hours to adopt and saved two hours for each subsequent skill of comparable complexity. It would recover the adoption cost on the third additional skill. A team expecting one additional skill and a team expecting ten could reasonably choose differently. These figures illustrate the decision calculation. Use measured times and their uncertainty in the campaign report.

## gotchas

- Goal acceptance, permission to continue, physical stopping and completion of inspection are separate observations. A robot can still be decelerating after cancellation.
- The mission can act only on context the host has observed and published. Record perception and publication lag separately from model latency.
- A cached response can reproduce decision ordering. It cannot reproduce a different policy's closed-loop trajectory. A single live model run checks connectivity and semantics, with limited evidence about provider variability.
- Run unresolved-submission fault injection in the harness or simulator first. For hardware, freeze controller limits and stop criteria with the platform owner and record operator intervention.

## see also

- [v1.0 direction](v1-direction.md)
- [roadmap to 1.0](../roadmap-to-1.0.md)
- [Nav2 capability and fake-server evidence](../evidence/nav2-capability-fake-server.md)
- [invocation-scoped authority](../bt/invocation-scoped-authority.md)
- [agent-proposed task logic](../integration/agent-proposed-task-logic.md)
