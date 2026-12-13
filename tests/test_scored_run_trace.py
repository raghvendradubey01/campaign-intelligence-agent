"""Tests for scored-run output and source-linked per-case trace generation."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CODE_DIR = Path(__file__).resolve().parents[1] / "code"
sys.path.insert(0, str(CODE_DIR))

import main as agent_main


class FakeStore:
    def __init__(self):
        self._requests = [
            {"case_id": f"case_{i}", "campaign_id": "campaign_1",
             "as_of": "2026-12-01", "budget_usd": "10"}
            for i in range(500)
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def requests(self):
        return self._requests

    def case_evidence(self, request):
        return {
            "scopes": [{"scope_id": "scope_1"}],
            "deliveries": [{"delivery_id": "delivery_1"}],
            "ads": [{"ad_id": "ad_1"}],
            "outcomes": [{"report_id": "outcome_1"}],
            "secondary_reports": [{"report_id": "secondary_1"}],
            "limits": [{"limit_id": "limit_1"}],
            "ab_tests": [{"comparison_id": "comparison_1"}],
            "video_segments": [{"segment_report_id": "segment_1"}],
        }


class FakeDecision:
    def __init__(self, evidence, request):
        self.evidence = evidence
        self.request = request

    def recommend(self):
        return {
            "allocations": [],
            "unallocated_budget_usd": 10.0,
            "decision_metrics": [],
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [],
            "rationale": "No confirmed eligible candidates in fake test.",
        }


class ScoredRunTraceTests(unittest.TestCase):
    def test_trace_record_preserves_source_ids_and_decision_steps(self):
        request = {"case_id": "case_1", "campaign_id": "campaign_1", "as_of": "2026-12-01"}
        evidence = {"scopes": [{"scope_id": "scope_1"}], "deliveries": [{"delivery_id": "delivery_1"}]}
        plan = {
            "decision_metrics": [], "comparisons": [], "creative_recommendations": [],
            "allocations": [], "unallocated_budget_usd": 10.0, "evidence_refs": [],
            "rationale": "No confirmed candidate.",
        }
        trace = agent_main._trace_record(request, evidence, plan)
        self.assertEqual(trace["steps"][0]["source_ids"]["scopes"], ["scope_1"])
        self.assertEqual(trace["steps"][0]["source_ids"]["deliveries"], ["delivery_1"])
        self.assertEqual(trace["steps"][-1]["step"], "explain_decision")

    def test_full_scored_run_writes_500_rows_and_500_trace_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output.csv"
            trace = Path(tmp) / "traces" / "scored_run.jsonl"
            with patch.object(agent_main, "CampaignData", FakeStore):
                with patch.object(agent_main, "DecisionEngine", FakeDecision):
                    result = agent_main.run_scored(output, trace)
            self.assertEqual(result, 0)
            self.assertEqual(sum(1 for _ in trace.open(encoding="utf-8")), 500)
            with output.open(encoding="utf-8", newline="") as handle:
                rows = list(__import__("csv").DictReader(handle))
            self.assertEqual(len(rows), 500)
            self.assertEqual(rows[0]["case_id"], "case_0")
            first_trace = json.loads(trace.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(first_trace["case_id"], "case_0")


if __name__ == "__main__":
    unittest.main()
