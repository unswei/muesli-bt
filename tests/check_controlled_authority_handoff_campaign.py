#!/usr/bin/env python3

"""Smoke-test the frozen post-admission hand-off campaign and its evidence."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "experiments" / "invocation_authority_btcpp" / "run_handoff_campaign.py"
PROTOCOL = ROOT / "experiments" / "invocation_authority_btcpp" / "configs" / "handoff_protocol.v1.json"
SCHEMA = ROOT / "schemas" / "controlled_authority" / "v1" / "handoff-comparison-protocol.schema.json"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_controlled_authority_handoff_campaign.py ENGINE")
    try:
        import jsonschema
    except ImportError as error:
        raise SystemExit("jsonschema is required for the hand-off campaign test") from error

    protocol = load(PROTOCOL)
    schema = load(SCHEMA)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(protocol)

    with tempfile.TemporaryDirectory(prefix="mbt-handoff-campaign-") as temporary:
        output = Path(temporary) / "capture"
        subprocess.run(
            [sys.executable, str(DRIVER), "--output", str(output), "--engine",
             str(Path(sys.argv[1]).resolve()), "--seeds", "10000"],
            cwd=ROOT,
            check=True,
        )
        manifest = load(output / "campaign-manifest.json")
        assert manifest["campaign_valid"] is True
        assert manifest["trial_count"] == 5
        assert manifest["paired_inputs_equal"] is True
        assert manifest["canonical_trace_failures"] == 0
        assert manifest["full_ports_safe"] is True
        assert manifest["paper_gate"] == {
            "evaluated": False,
            "passed": None,
            "reason": "partial seed selection",
        }
        summary = {item["variant"]: item for item in manifest["summary"]}
        for label in ("MBT-ordinary", "BTCPP-ordinary", "BTCPP-correlated-v2"):
            assert summary[label]["current_admissions"] == 1
            assert summary[label]["obsolete_dispatches"] == 1
            assert summary[label]["dispatch_rejections"] == 0
        for label in ("MBT-full", "BTCPP-full"):
            assert summary[label]["current_admissions"] == 1
            assert summary[label]["obsolete_dispatches"] == 0
            assert summary[label]["dispatch_rejections"] == 1
            assert summary[label]["branch_revoked_rejections"] == 1

    print("post-admission hand-off campaign protocol and evidence passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
