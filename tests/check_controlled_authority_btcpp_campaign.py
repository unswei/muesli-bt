#!/usr/bin/env python3

"""Check versioned capture, complete pairing and native-baseline diagnostics."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "experiments" / "invocation_authority_btcpp" / "run_campaign.py"
SCHEMAS = ROOT / "schemas" / "controlled_authority" / "v1"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(instance: dict, name: str) -> None:
    try:
        import jsonschema
    except ImportError:
        return
    schema = load(SCHEMAS / name)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(instance)


def check_audit(driver: object, trials: list[dict], labels: list[str]) -> None:
    schedules = [f"F{index:02}" for index in range(1, 17)]
    expected = driver.audit_trials(trials, schedules, labels, [0])
    assert all(expected.values()), expected
    duplicated = copy.deepcopy(trials)
    duplicated[-1] = copy.deepcopy(duplicated[0])
    assert not driver.audit_trials(duplicated, schedules, labels, [0])["exact_trial_coverage"]
    wrong_identity = copy.deepcopy(trials)
    wrong_identity[0]["variant_id"] = "btcpp-ordinary-asynchronous"
    assert not driver.audit_trials(wrong_identity, schedules, labels, [0])["implementation_ids_match"]
    false_replay = copy.deepcopy(trials)
    ordinary_replay = next(item for item in false_replay if item["schedule_id"] == "F16" and item["variant_label"] == "BTCPP-ordinary")
    ordinary_replay["metrics"]["task_replay_equal"] = False
    assert not driver.audit_trials(false_replay, schedules, labels, [0])["all_variants_replay_equal"]
    missing_stream = copy.deepcopy(trials)
    missing_stream[0]["task_event_streams"] = []
    assert not driver.audit_trials(missing_stream, schedules, labels, [0])["canonical_stream_coverage"]
    bad_count = copy.deepcopy(trials)
    bad_count[0]["counts"]["obsolete_commits"] += 1
    assert not driver.audit_trials(bad_count, schedules, labels, [0])["effect_accounting_consistent"]
    bad_control = copy.deepcopy(trials)
    bad_control[0]["metrics"]["valid_current_result_rejected"] = True
    assert not driver.audit_trials(bad_control, schedules, labels, [0])["baseline_controls_passed"]
    burst = next(item for item in trials if item["schedule_id"] == "F13" and item["variant_label"] == "BTCPP-ordinary")
    assert driver.effect_diagnostics(burst)["duplicate_commits"] == 0
    duplicate = next(item for item in trials if item["schedule_id"] == "F08" and item["variant_label"] == "BTCPP-ordinary")
    assert driver.effect_diagnostics(duplicate)["duplicate_commits"] == 1


def check_campaign(engine: Path, output: Path, version: int, driver: object) -> None:
    args = [sys.executable, str(DRIVER), "--output", str(output), "--engine", str(engine), "--seeds", "0"]
    if version == 1:
        args += ["--protocol", str(DRIVER.parent / "configs" / "protocol.v1.json")]
    subprocess.run(args, cwd=ROOT, check=True)
    campaign = load(output / "campaign-manifest.json")
    validate(campaign, "btcpp-comparison-campaign-manifest.schema.json")
    expected_trials = 64 if version == 1 else 80
    assert campaign["protocol_id"] == f"controlled-authority.btcpp-comparison.e1.v{version}"
    assert campaign["trial_count"] == expected_trials
    assert campaign["campaign_valid"] is True
    gate = campaign["paper_gate"]
    assert gate["evaluated"] is False and gate["passed"] is None
    assert gate["reason"] == "partial or engineering selection"
    assert gate["trace_failures"] == 0
    assert all(gate[key] for key in ("full_ports_safe", "paired_inputs_equal", "exact_trial_coverage", "implementation_ids_match", "effect_accounting_consistent", "all_variants_replay_equal", "baseline_controls_passed", "canonical_stream_coverage"))
    freeze_ref = campaign["capture_freeze"]
    freeze_path = output / freeze_ref["path"]
    assert hashlib.sha256(freeze_path.read_bytes()).hexdigest() == freeze_ref["sha256"]
    freeze = load(freeze_path)
    assert freeze["expected_trials"] == expected_trials
    assert freeze["protocol_id"] == campaign["protocol_id"]
    assert freeze["inputs"]["comparison_protocol"]["sha256"] == campaign["inputs"]["protocol"]["sha256"]
    assert freeze["inputs"]["engine"]["sha256"] == campaign["inputs"]["engine"]["sha256"]
    assert freeze["created_before_engine_at"] < campaign["created_at"]

    manifests = [load(output / item["path"]) for item in campaign["run_manifests"]]
    assert len(manifests) == expected_trials
    for manifest in manifests:
        validate(manifest, "btcpp-comparison-run-manifest.schema.json")
        assert manifest["manual_exclusion"] is False
        assert manifest["metrics"]["canonical_trace_valid"] is True
    full = [item for item in manifests if item["variant"]["authority_profile"] == "invocation_scoped"]
    assert len(full) == 32
    assert all(not item["metrics"]["obsolete_effect"] and not item["metrics"]["valid_current_result_rejected"] and item["matches_c0_profile_reference"] for item in full)
    trials = [json.loads(line) for line in (output / "raw_trials.jsonl").read_text().splitlines()]
    check_audit(driver, trials, campaign["variant_labels"])

    paper = (output / "paper" / "btcpp-authority-comparison-table.md").read_text(encoding="utf-8")
    assert not re.search(r"\bF(?:0[1-9]|1[0-6])\b", paper)
    assert "current result before the deadline" in paper
    assert "BehaviorTree.CPP documented ordinary asynchronous lifecycle" in paper
    native = (output / "paper" / "btcpp-native-interruption-categories.md").read_text()
    assert "obsolete COMMIT / obsolete DISPATCH / duplicate terminal" in native
    assert "not independent interruption" in native
    assert "unchanged original E1 v1" in native
    rows = load(output / "summary" / "schedule-summary.json")
    assert len(rows) == expected_trials
    if version == 2:
        correlated = [item for item in manifests if item["variant"]["manifest_label"] == "BTCPP-correlated-v2"]
        assert len(correlated) == 16
        by_schedule = {item["schedule"]["internal_id"]: item for item in correlated}
        for schedule in ("F02", "F03", "F05", "F08", "F09", "F14"):
            assert not by_schedule[schedule]["metrics"]["obsolete_effect"], schedule
        assert by_schedule["F06"]["counts"]["obsolete_commits"] == 1
        assert by_schedule["F07"]["counts"]["obsolete_dispatches"] == 1
        assert not by_schedule["F05"]["matches_c0_profile_reference"]
        assert driver.effect_diagnostics(by_schedule["F08"])["duplicate_terminals"] == 0
        assert "BTCPP-correlated-v2" in native


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_controlled_authority_btcpp_campaign.py ENGINE")
    engine = Path(sys.argv[1]).resolve()
    spec = importlib.util.spec_from_file_location("btcpp_campaign", DRIVER)
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    with tempfile.TemporaryDirectory(prefix="mbt-btcpp-campaign-") as temporary:
        for version in (1, 2):
            check_campaign(engine, Path(temporary) / f"v{version}", version, driver)
    print("BehaviorTree.CPP controlled-authority v1/v2 campaign, pairing and diagnostics valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
