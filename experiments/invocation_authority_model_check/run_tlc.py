#!/usr/bin/env python3
"""Run the finite TLC models and check their expected outcomes."""

from __future__ import annotations

import argparse
import dataclasses
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


MODEL_DIR = pathlib.Path(__file__).resolve().parent


@dataclasses.dataclass(frozen=True)
class Expectation:
    outcome: str
    trace: tuple[str, ...] = ()
    trace_markers: tuple[str, ...] = ()
    invariant: str = "Safety"


CONFIG_EXPECTATIONS = {
    "full.cfg": Expectation("pass"),
    "deadline_only.cfg": Expectation(
        "counterexample", ("Start", "BranchExit", "Complete", "AdmitAccepted")
    ),
    "missing_entry_epoch.cfg": Expectation(
        "counterexample",
        ("Start", "BranchExit", "Reenter", "Complete", "AdmitAccepted"),
    ),
    "missing_generation.cfg": Expectation(
        "counterexample",
        ("Start", "Supersede", "Complete", "AdmitAccepted"),
        (
            '/\\ currentGeneration = 1',
            '/\\ capturedGeneration = 0',
            '/\\ requestState = "admitted"',
            '/\\ badAdmission = TRUE',
        ),
    ),
    "missing_context.cfg": Expectation(
        "counterexample", ("Start", "Complete", "ContextChange", "AdmitAccepted")
    ),
    "missing_dispatch_revalidation.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "AdmitAccepted", "BranchExit", "Dispatch"),
    ),
    "reused_context_token.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "ContextChange", "ContextReturn", "AdmitAccepted"),
        (
            '/\\ currentContext = 0',
            '/\\ capturedContext = 0',
            '/\\ currentContextRevision = 2',
            '/\\ capturedContextRevision = 0',
            '/\\ badAdmission = TRUE',
        ),
    ),
    "reused_context_token_post_admission.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "AdmitAccepted", "ContextChange", "ContextReturn", "Dispatch"),
        (
            '/\\ currentContext = 0',
            '/\\ capturedContext = 0',
            '/\\ currentContextRevision = 2',
            '/\\ capturedContextRevision = 0',
            '/\\ badAdmission = FALSE',
            '/\\ badDispatch = TRUE',
            '/\\ acceptedCommands = 1',
        ),
    ),
    "missing_consume_latch.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "AdmitAccepted", "Dispatch", "Dispatch"),
        ('/\\ acceptedCommands = 2',),
    ),
    "host_rejection_retry_witness.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "AdmitAccepted", "SubmitRejected", "Dispatch"),
        (
            '/\\ rejectedSubmissions = 1',
            '/\\ acceptedCommands = 1',
            '/\\ consumed = TRUE',
            '/\\ badAdmission = FALSE',
            '/\\ badDispatch = FALSE',
        ),
        invariant="NoAcceptedRetry",
    ),
    "indeterminate_submission_witness.cfg": Expectation(
        "counterexample",
        ("Start", "Complete", "AdmitAccepted", "SubmitIndeterminate"),
        (
            '/\\ requestState = "indeterminate"',
            '/\\ indeterminateSubmissions = 1',
            '/\\ acceptedCommands = 0',
        ),
        invariant="NoIndeterminateOutcome",
    ),
    "missing_terminal_latch.cfg": Expectation(
        "counterexample", ("Start", "Complete", "DuplicateComplete")
    ),
}

FULL_GENERATED_STATES = 1040
FULL_REACHABLE_STATES = 413
FULL_GRAPH_DEPTH = 13

TRACE_ACTION_RE = re.compile(r"State \d+: <([A-Za-z][A-Za-z0-9_]*) line")
STATS_RE = re.compile(
    r"(\d+) states generated, (\d+) distinct states found, "
    r"(\d+) states left on queue\."
)
DEPTH_RE = re.compile(r"The depth of the complete state graph search is (\d+)\.")


def run_configuration(
    jar: pathlib.Path, config: str, java: str = "java"
) -> tuple[bool, str, str]:
    expected = CONFIG_EXPECTATIONS[config]
    with tempfile.TemporaryDirectory(prefix="muesli-tlc-") as temporary_dir:
        work_dir = pathlib.Path(temporary_dir)
        shutil.copyfile(MODEL_DIR / "InvocationAuthority.tla", work_dir / "InvocationAuthority.tla")
        shutil.copyfile(MODEL_DIR / config, work_dir / config)
        completed = subprocess.run(
            [
                java,
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-deadlock",
                "-nowarning",
                "-workers",
                "1",
                "-metadir",
                str(work_dir / "states"),
                "-config",
                config,
                "InvocationAuthority",
            ],
            cwd=work_dir,
            check=False,
            text=True,
            capture_output=True,
        )
    output = completed.stdout + completed.stderr
    trace = tuple(TRACE_ACTION_RE.findall(output))
    stats_match = STATS_RE.search(output)
    depth_match = DEPTH_RE.search(output)
    stats = (
        tuple(int(value) for value in stats_match.groups())
        if stats_match is not None
        else None
    )
    depth = int(depth_match.group(1)) if depth_match is not None else None
    outcome_matches = (
        (
            expected.outcome == "pass"
            and completed.returncode == 0
            and "Model checking completed. No error has been found." in output
        )
        or (
            expected.outcome == "counterexample"
            and completed.returncode != 0
            and f"Invariant {expected.invariant} is violated." in output
        )
    )
    final_state = re.split(r"State \d+: ", output)[-1]
    trace_matches = all(
        trace_marker in final_state for trace_marker in expected.trace_markers
    )
    if expected.outcome == "pass":
        fixed_point_matches = stats == (
            FULL_GENERATED_STATES,
            FULL_REACHABLE_STATES,
            0,
        ) and depth == FULL_GRAPH_DEPTH
        detail = (
            f"fixed point; {stats[1]} reachable ({stats[0]} generated), "
            f"depth {depth}"
            if stats is not None
            else "missing state-space statistics"
        )
    else:
        fixed_point_matches = trace == expected.trace
        witness = {
            "NoAcceptedRetry": "retry witness",
            "NoIndeterminateOutcome": "indeterminate-outcome witness",
        }.get(expected.invariant, "counterexample")
        detail = (
            f"shortest {witness} {len(trace)} transitions "
            f"({' -> '.join(trace)})"
        )
    passed = outcome_matches and trace_matches and fixed_point_matches
    return passed, output, detail


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=pathlib.Path, required=True)
    parser.add_argument("--java", default="java", help="Java executable (default: java)")
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"TLA+ tools jar not found: {args.jar}", file=sys.stderr)
        return 2

    failed = False
    for config in CONFIG_EXPECTATIONS:
        passed, output, detail = run_configuration(args.jar.resolve(), config, args.java)
        label = "PASS" if passed else "FAIL"
        print(f"[{label}] {config}: {detail}")
        if not passed:
            failed = True
            print(output)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
