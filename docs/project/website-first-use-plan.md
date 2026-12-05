# website plan: the first five minutes and the advanced path

## what this is

Make the documentation useful on the first visit. A robotics developer should be able to start on the homepage, run a real behaviour tree (BT), change one observation, rerun it and explain the robot's new command within five minutes. Someone already using ROS or C++ should be able to go straight to their integration problem. This plan proposes the website and release work needed to deliver those outcomes. Five minutes is a target pending cold-start validation.

## where the current journey loses time

| Step inspected on the published site, 6 December 2026 | What works | Change |
| --- | --- | --- |
| Homepage | The architecture diagram explains the division between the runtime and host. Search and reference navigation are visible. | The first desktop screen spends its central area defining the runtime. The first runnable path follows several explanatory sections. Give the exercise that space and move the diagram to “How it works”. |
| First 10 Minutes | The guide shows a real command, expected output and a verifiable log. | Its first screen asks for CMake, Ninja, a compiler and Python. Building and schema validation serve different goals. Keep a source-build route and make installation verification an optional follow-up. |
| Choose Your Path | Useful material already exists for writing a tree, connecting hardware and inspecting a run. | The advanced path sends planning, model integration and generated fragments through one reading sequence. Give each task a direct entry, prerequisites and a recognisable finish. |

The official v0.8.0 generic macOS and Ubuntu archives contain the C++ SDK and omit the standalone `muslisp` executable and example files. The Ubuntu Humble package includes a ROS-specific executable. A tagged core-only source build ran the example on Apple Silicon. Downloading a current generic archive will not complete the proposed local journey. [Published homepage](https://unswei.github.io/muesli-bt/) · [Current quickstart](../getting-started-10min.md) · [v0.8.0 assets](https://github.com/unswei/muesli-bt/releases/tag/v0.8.0)

## the first-use story

**“The path was clear. Now the clearance observation is missing. What command will your robot issue?”** The reader runs the tree with a clear path, predicts the next command, edits one line and observes the fallback. This is a local, simulated command with no hardware, model account, ROS environment or network service. It demonstrates the difference between a tree completing successfully and the command the tree selected.

Use a single editable file, proposed name `drive-or-hold.lisp`. The following exercise ran with the current checkout. The implementation should ship the tested file and include it verbatim in the tutorial. It derives from the existing [minimal real BT](../examples/minimal-real-bt.md).

```lisp
(defbt drive-or-hold
  (sel
    (seq (cond bb-has obstacle-clear)
         (act bb-put-int command 1))
    (act bb-put-int command 0)))

(define robot (bt.new-instance drive-or-hold))
(define observed '((obstacle-clear #t)))
(bt.tick robot observed)
(print (list 'command (bt.blackboard.get robot 'command -1)))
```

| Elapsed budget | Reader action | Visible proof and recovery |
| --- | --- | --- |
| 0:00–0:20 | From the homepage choose **Run your first tree**. | Show the two possible outcomes, supported platforms, and what will be saved on the reader's machine. Keep **Advanced guides** beside the primary action. |
| 0:20–1:40 | Select an explicitly tested release for the OS and CPU, download and unpack it into a writable folder. | Show the executable and editable example by name. Offer separate platform instructions and a copyable command with the actual tagged asset path. Keep SDK and ROS downloads on their own routes. |
| 1:40–2:30 | In the unpacked folder run `./bin/muslisp drive-or-hold.lisp` (proposed bundle layout). | Highlight the actual output line `(command 1)`, labelled “move”. Show how to check the working directory or archive if the shell cannot find the executable. |
| 2:30–4:00 | Open the file, replace `'((obstacle-clear #t))` with `'()`, save and rerun the same command. | Show `(command 0)`, labelled “hold”. The guard tests presence of the key. Changing its value to `#f` keeps the key present. Put that explanation adjacent to the edit. |
| 4:00–5:00 | Answer “What changed?” and choose a next task. | Both runs can print `success`. The command changed because removing the observation selected the fallback. The reader keeps a working executable and editable file. Offer **Inspect this decision in a trace** and **Use this in my application**. |

Ship the exercise and CLI together in a tagged release and verify commands **against the downloaded archive** before advertising this route. Include checksums, archive contents, tested OS versions and the usual OS-specific launch instructions. Handle blocked launches with documented platform guidance. If a package is unavailable, make that clear at selection and offer the pinned [source-build route](../getting-started.md). A build on a prepared workstation is a separate timing claim.

For an earlier docs-only slice, the tagged source route already works with the prerequisites installed:

```sh
git clone --depth 1 --branch v0.8.0 https://github.com/unswei/muesli-bt.git
cd muesli-bt
cmake --preset core-only
cmake --build --preset core-only --target muslisp --parallel
./build/core-only/muslisp examples/bt/minimal_real_bt.lisp
```

A browser preview can explain the exercise to mobile and unsupported-platform visitors. If it displays captured output, label it **Recorded example**. An eventual in-browser runner earns a **Run** button once it executes edited source with the real runtime and matches the CLI on both branches. Measure browser completion separately from obtaining the working local tool.

## visual direction and page design

Use a **robotics field guide** as the recommended visual direction. An overhead view of a wheeled robot and its path gives context to the decision the reader is about to program. Leave the first-run action in the initial viewport. Use a warm off-white canvas, ink-coloured text, teal for actions and a restrained ochre for the changed observation. Pair a serif display face with the site's legible body font and use system monospace for code. Verify actual colour contrast in light and dark themes. Carry the palette, focus styles and type hierarchy through the guides using MkDocs Material overrides.

| Surface | Composition and interaction |
| --- | --- |
| Homepage | Compact masthead with Quickstart, Advanced guides, Reference and Search. On desktop put the task, one-sentence benefit and two route links beside the robot illustration or annotated run. Let the next section show both possible commands. On small screens place actions ahead of artwork. |
| Quickstart | One reading column, approximately 65 characters wide. Pair each command with its expected output and one line of interpretation. Provide separate copy controls for commands and source. Show the old and new observation as selectable text. Keep error recovery beside the step where it occurs. |
| Advanced guides | Use a compact task index with prerequisites, support level and tangible result on each row. Keep related API reference one click away. On wider screens a local contents column can hold section links while the centre stays readable. |
| Examples and traces | Link source, selected branch and emitted event by the same node or request identity. Show a one-line human interpretation first and expandable raw evidence beneath. Render move and hold with words and shapes as well as colour. |
| Reference | Keep stable URLs, section anchors, signatures, version applicability, minimal example and related guide. Give search results enough context to distinguish a tutorial, API entry, experiment or release note. |

Design alternatives for review are a **decision workbench**, which gives code and the selected trace event equal prominence, and a **route map**, which makes the two learning paths the dominant visual. In all three, retain the same actions and evidence so visual preference cannot obscure the task.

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
| 2. First-run and visual pilot | A designer and docs maintainer implement the homepage, one quickstart and platform selector in MkDocs. Link the README directly to the same flow. Move detailed build and validation steps to their dedicated pages. | First-time users can reach the exercise in one action. Test narrow and wide screens, keyboard-only use and a screen reader. Every displayed command and output is generated or exercised against the tagged bundle. |
| 3. Advanced guides and retrieval | Integration owners convert Choose Your Path into the task index, promote the external CMake consumer, and add support levels, prerequisites and verification to each path. Preserve deep links and old heading anchors during the move. | From a deep link or search, an engineer can identify a supported path and its finish condition. Test representative queries including “embed C++”, “cancel goal”, “stale result” and “replay log”. |
| 4. Launch and upkeep | Release owner checks links, headings, snippets, downloadable assets and version labels from a clean checkout. Use a staging build, then smoke-test the deployed URLs. Recheck the cold-start flow for each release and after navigation or packaging changes. | Publish the five-minute claim only for cohorts that pass the test below. Maintain a short issue list ordered by observed abandonment or incorrect outcomes. |

**Five-minute acceptance test.** Recruit at least five first-time users per advertised platform for the launch pilot. Start the clock on the homepage in a fresh session with an empty download folder. Include download, unpacking, OS prompts, reading, editing and rerunning. Stop when the person shows both commands from their own runs and explains the change without prompting. Record each elapsed time, wrong turn, assistance and failure; count unfinished attempts. Proposed launch gate: at least four of five on each platform finish unaided within 300 seconds, with no systematic installation or accessibility blocker. Publish the platform and sample size alongside any timing claim. Retest misses with fresh participants. Page visits and button clicks cannot establish success.

**Advanced acceptance test.** Give an independent ROS or C++ developer a task such as “determine whether B reached the action server” or “build an external consumer without a source checkout”. Time the search separately from execution. Proposed findability gate: four of five locate the correct guide and identify prerequisites and evidence tier within 60 seconds. Verify the end artefact on the declared environment and collect failed searches and stale examples. An integration task can reasonably take longer than the first-use exercise.

## field guide implementation

The Field Guide preview pairs the editable tree with the interpreter on macOS Apple Silicon and Ubuntu 24.04 x86-64. Packaging runs the original and edited files from a freshly unpacked archive. The Pages workflow stages the CLI and matching checksums from its own checkout. The first-run guide includes the packaged source verbatim and the advanced guides link directly to each task. [Run your first tree](../getting-started-10min.md) · [Advanced guides](../getting-oriented/choose-your-path.md)

Remaining launch checks include the first-time user trials above, testing browser-downloaded binaries under normal macOS Gatekeeper settings, and checking the deployed site and its archives after publication.
