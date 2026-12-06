# website plan: the first five minutes and the advanced path

## what this is

The Field Guide serves two audiences. A newcomer can download the interpreter, run a behaviour tree (BT), edit one observation and explain the changed command. A developer with a ROS or C++ application can go directly to an integration guide. Five minutes is the target for a first-time user. The timing trial below is still open.

## field guide implementation

The published quickstart offers starter archives for macOS 15 or newer on Apple Silicon and Ubuntu 24.04 on x86-64. The Pages workflow builds both from the documentation revision and runs the original and edited examples from each unpacked archive. At the first deployment, both public downloads matched the tested build artefacts. [Run your first tree](../getting-started-10min.md) · [Advanced guides](../getting-oriented/choose-your-path.md) · [First deployment](https://github.com/unswei/muesli-bt/actions/runs/47528699400)

The usability checks still to run are the first-time user trials below, an assistive-technology walkthrough and a browser download under normal macOS Gatekeeper settings.

## baseline before the field guide

| Page reviewed before publication | What readers encountered | Change in the Field Guide |
| --- | --- | --- |
| Homepage | The architecture diagram preceded the first runnable example. | The first screen leads to the exercise and advanced guides. The diagram is under [how execution works](../getting-oriented/how-execution-works.md). |
| First 10 Minutes | The first run required CMake, Ninja, a compiler and Python for log validation. | A prebuilt starter runs both branches. Source builds and trace validation have their own routes. |
| Choose Your Path | Planning, model integration and generated recovery shared a reading sequence. | Each task has a direct entry with its prerequisites and expected result. |

The tagged v0.8.0 generic macOS and Ubuntu archives contain the C++ SDK. The Ubuntu Humble archive adds the ROS-specific executable. For the editable first-run exercise, use the starter linked from the quickstart. [v0.8.0 assets](https://github.com/unswei/muesli-bt/releases/tag/v0.8.0)

## the first-use story

**“The path was clear. Now the clearance observation is missing. What command will your robot issue?”** The reader runs the tree with a clear path, predicts the next command, edits one line and observes the fallback. This is a local, simulated command with no hardware, model account, ROS environment or network service. It demonstrates the difference between a tree completing successfully and the command the tree selected.

The archive ships one editable file, `drive-or-hold.lisp`. The quickstart includes its full source. [First-run exercise](../getting-started-10min.md) · [Minimal real BT](../examples/minimal-real-bt.md)

| Elapsed budget | Reader action | Visible proof and recovery |
| --- | --- | --- |
| 0:00–0:20 | From the homepage choose **Run your first tree**. | Show the two possible outcomes, supported platforms, and what will be saved on the reader's machine. Keep **Advanced guides** beside the primary action. |
| 0:20–1:40 | Choose the starter for the OS and CPU, verify the checksum and unpack it into a writable folder. | Show the executable and editable example by name. Offer separate platform instructions and a copyable command with the published archive name. Keep SDK and ROS downloads on their own routes. |
| 1:40–2:30 | In the unpacked folder run `./bin/muslisp drive-or-hold.lisp`. | Highlight the actual output line `(command 1)`, labelled “move”. Show how to check the working directory or archive if the shell cannot find the executable. |
| 2:30–4:00 | Open the file, replace `'((obstacle-clear #t))` with `'()`, save and rerun the same command. | Show `(command 0)`, labelled “hold”. The guard tests presence of the key. Changing its value to `#f` keeps the key present. Put that explanation adjacent to the edit. |
| 4:00–5:00 | Answer “What changed?” and choose a next task. | Both runs can print `success`. The command changed because removing the observation selected the fallback. The reader keeps a working executable and editable file. Offer **Inspect this decision in a trace** and **Use this in my application**. |

On other platforms or when macOS blocks a downloaded binary, the [source-build instructions](../getting-started-10min.md#build-from-source) use the same editable file. Allow extra time for the build.

A browser preview can explain the exercise to mobile and unsupported-platform visitors. If it displays captured output, label it **Recorded example**. An eventual in-browser runner earns a **Run** button once it executes edited source with the real runtime and matches the CLI on both branches. Measure browser completion separately from obtaining the working local tool.

## visual direction and page design

The selected **Field Guide** design uses the lab’s paper, charcoal and yellow palette, with pine green for the integration guides. The wheeled robot illustration places the command in context. The first-run action sits above the illustration on narrow screens. The MkDocs theme uses serif headings, a system body font and monospace code.

| Surface | Composition and interaction |
| --- | --- |
| Homepage | Compact masthead with Quickstart, Advanced guides, Reference and Search. On desktop put the task, one-sentence benefit and two route links beside the robot illustration or annotated run. Let the next section show both possible commands. On small screens place actions ahead of artwork. |
| Quickstart | One reading column, approximately 65 characters wide. Pair each command with its expected output and one line of interpretation. Provide separate copy controls for commands and source. Show the old and new observation as selectable text. Keep error recovery beside the step where it occurs. |
| Advanced guides | Use a compact task index with prerequisites, support level and tangible result on each row. Keep related API reference one click away. On wider screens a local contents column can hold section links while the centre stays readable. |
| Examples and traces | Link source, selected branch and emitted event by the same node or request identity. Show a one-line human interpretation first and expandable raw evidence beneath. Render move and hold with words and shapes as well as colour. |
| Reference | Keep stable URLs, section anchors, signatures, version applicability, minimal example and related guide. Give search results enough context to distinguish a tutorial, API entry, experiment or release note. |

At 360 px, 200% zoom and desktop width, check text reflow, copy controls, keyboard focus, search, target size and readable code overflow. Use text alternatives for the illustration and decision trace. Respect reduced motion; all evidence must remain available with animation off. Load the first action and instructions before optional imagery, custom fonts or demo assets. Keep the basic guide usable without JavaScript.

## the advanced route

Make **Advanced guides** reachable in one action from the homepage, global navigation and quickstart completion. Organise it by the work the reader came to do. Each guide opens with the supported version, dependencies and expected artefact. Each ends with a command or observation the reader can use to verify their own result.

| Reader's task | Start here | Finish with |
| --- | --- | --- |
| Embed a tree in a C++ application | [Consume the CMake package](../getting-started-consume.md) → [embed a robot loop](../tutorials/embedding-minimal-robot-loop.md) | An external application builds, ticks the tree with its own observation, and records its selected action. |
| Connect ROS 2 or evaluate Nav2 | [ROS 2 tutorial](../integration/ros2-tutorial.md) → [Nav2 inspection roadmap](nav2-inspection-roadmap.md) | Choose portable, ROS fake server or live stack. In the fake-server exercise, identify which goal reached the server and why a separate camera observation completed B's inspection. Label pending live evidence at entry. |
| Use a planner or delayed model | [Choose a planner or capability](../integration/choosing-planner-capabilities.md) → [authority for delayed results](../bt/invocation-scoped-authority.md) or [model-service bridge](../integration/model-service-bridge.md) | Pick the applicable interface and explain one accepted or rejected result from a trace. |
| Diagnose an execution failure | [Runtime contract in practice](../tutorials/runtime-contract-in-practice.md) → [trace inspection in Studio](../contracts/muesli-studio-integration.md) | Locate the first decision that diverged and identify the relevant tick, node or request. Provide a downloadable small known-failing trace. |
| Let an agent propose recovery logic | [Proposal interface](../integration/agent-proposed-task-logic.md) → [generated recovery tutorial](../tutorials/generated-guarded-recovery.md) | Exercise an accepted and rejected change, read the rejection reason, and verify rollback in the fixture. |

## delivery and acceptance

| Slice | Deliverable and owner | How to accept it |
| --- | --- | --- |
| 1. Baseline and first usable release | A docs maintainer observes first-time users on the current site. A release maintainer adds the CLI and editable exercise to the standalone archives and tests extracted assets on clean supported systems. | Keep baseline times and blockers. Both branches run from the unpacked folder without a compiler or Python setup. A wrong package or path has a tested recovery instruction. |
| 2. First-run and visual pilot | A designer and docs maintainer implement the homepage, one quickstart and platform selector in MkDocs. Link the README directly to the same flow. Move detailed build and validation steps to their dedicated pages. | First-time users can reach the exercise in one action. Test narrow and wide screens, keyboard-only use and a screen reader. Every displayed command and output is generated or exercised against the published starter. |
| 3. Advanced guides and retrieval | Integration owners convert Choose Your Path into the task index, promote the external CMake consumer, and add support levels, prerequisites and verification to each path. Preserve deep links and old heading anchors during the move. | From a deep link or search, an engineer can identify a supported path and its finish condition. Test representative queries including “embed C++”, “cancel goal”, “stale result” and “replay log”. |
| 4. Launch and upkeep | Release owner checks links, headings, snippets, downloadable assets and version labels from a clean checkout. Use a staging build, then smoke-test the deployed URLs. Recheck the cold-start flow for each release and after navigation or packaging changes. | Publish the five-minute claim only for cohorts that pass the test below. Maintain a short issue list ordered by observed abandonment or incorrect outcomes. |

**Five-minute acceptance test.** Recruit at least five first-time users per advertised platform for the launch pilot. Start the clock on the homepage in a fresh session with an empty download folder. Include download, unpacking, OS prompts, reading, editing and rerunning. Stop when the person shows both commands from their own runs and explains the change without prompting. Record each elapsed time, wrong turn, assistance and failure; count unfinished attempts. Proposed launch gate: at least four of five on each platform finish unaided within 300 seconds, with no systematic installation or accessibility blocker. Publish the platform and sample size alongside any timing claim. Retest misses with fresh participants. Page visits and button clicks cannot establish success.

**Advanced acceptance test.** Give an independent ROS or C++ developer a task such as “determine whether B reached the action server” or “build an external consumer without a source checkout”. Time the search separately from execution. Proposed findability gate: four of five locate the correct guide and identify prerequisites and evidence tier within 60 seconds. Verify the end artefact on the declared environment and collect failed searches and stale examples. An integration task can reasonably take longer than the first-use exercise.
