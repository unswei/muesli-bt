"""Frozen runner gates reject missing evidence without confusing timing samples."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import run_wp12
from wp12_analysis import POLICIES, summarise_campaign
from test_wp12_analysis import _episode


class WP12RunnerTest(unittest.TestCase):
    def setUp(self):
        self.protocol = json.loads(run_wp12.PROTOCOL.read_text())
        self.rows = [_episode(1, POLICIES[2], f'shot-{index}') for index in range(24)]
        self.shots = [row['shot_id'] for row in self.rows]

    def summary(self):
        return summarise_campaign(self.rows, policies=(POLICIES[2],), expected_shot_ids=self.shots, expected_blocks=(1,), bootstrap_samples=10)

    def test_single_cohort_gate_checks_its_own_complete_cells(self):
        self.assertEqual(run_wp12.gate(self.summary(), self.rows, self.protocol), [])

    def test_completion_overrun_rate_is_distinct_from_start_lateness(self):
        for row in self.rows:
            row['control_intervals'][0]['schedule_lateness_ns'] = 1
        self.assertEqual(run_wp12.gate(self.summary(), self.rows, self.protocol), [])
        for row in self.rows:
            row['control_intervals'][0]['cycle_completion_lateness_ns'] = 1
        self.assertIn(POLICIES[2] + ': scheduled-cycle overrun limit', run_wp12.gate(self.summary(), self.rows, self.protocol))

    def test_missing_timings_and_ambiguous_handoffs_fail_cleanly(self):
        summary = self.summary()
        timing = summary['policies'][POLICIES[2]]['timing']
        timing['cycle_completion_lateness']['over_budget_rate'] = None
        timing['control_boundary_interval']['p95_ms'] = None
        summary['policies'][POLICIES[2]]['submissions']['ambiguous_attempts'] = 1
        failures = run_wp12.gate(summary, self.rows, self.protocol)
        self.assertEqual(len(failures), 3)

    def test_protocol_rejects_changed_provider_and_balancing(self):
        old = json.loads(run_wp12.wp11.PROTOCOL_PATH.read_text())
        value = copy.deepcopy(self.protocol)
        value['provider']['workers'] = 2
        with patch.object(run_wp12.PROTOCOL.__class__, 'read_text', return_value=json.dumps(value)), patch.object(run_wp12.wp11, 'load_protocol', return_value=old), patch.object(run_wp12, 'sha', return_value=value['parent_wp11_protocol_sha256']):
            with self.assertRaises(AssertionError):
                run_wp12.load_protocol()


if __name__ == '__main__':
    unittest.main()
