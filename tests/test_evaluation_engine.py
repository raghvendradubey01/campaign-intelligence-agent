"""Regression tests for independent mechanical output evaluation."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1] / "code"
sys.path.insert(0, str(CODE_DIR))

from evaluation.main import _audit_case


class FakeStore:
    def __init__(self, evidence):
        self.evidence = evidence

    def case_evidence(self, request):
        return self.evidence


class EvaluationEngineTests(unittest.TestCase):
    def _case(self, first_amount, second_amount, unallocated):
        request = {
            "case_id": "case_shared",
            "as_of": "2026-10-06",
            "budget_usd": "120",
            "question": (
                "The shared cap covers ad_135 and ad_136 together. "
                "The shared cap published and effective on 2026-10-05 is $100."
            ),
        }
        evidence = {
            "scopes": [
                {"scope_id": "scope_a", "eligible": 1, "max_spend_usd": 100},
                {"scope_id": "scope_b", "eligible": 1, "max_spend_usd": 100},
            ],
            "limits": [], "ads": [], "deliveries": [], "outcomes": [], "secondary_reports": [],
        }
        metrics = [
            {"ad_variant_id": ad_id, "scope": {"scope_id": scope_id},
             "primary": {"status": "confirmed"},
             "secondary": {"status": "confirmed", "meets_limit": True}}
            for ad_id, scope_id in (("ad_135", "scope_a"), ("ad_136", "scope_b"))
        ]
        row = {
            "unallocated_budget_usd": str(unallocated),
            "allocations_json": json.dumps([
                {"ad_variant_id": "ad_135", "scope": {"scope_id": "scope_a"}, "allocation_usd": first_amount},
                {"ad_variant_id": "ad_136", "scope": {"scope_id": "scope_b"}, "allocation_usd": second_amount},
            ]),
            "decision_metrics_json": json.dumps(metrics),
        }
        return _audit_case(request, row, FakeStore(evidence))

    def test_cross_ad_shared_cap_is_checked_across_allocations(self):
        errors = self._case(60, 60, 0)
        self.assertTrue(any("cross-ad shared cap" in error for error in errors), errors)

    def test_cross_ad_shared_cap_accepts_allocation_within_ceiling(self):
        errors = self._case(60, 40, 20)
        self.assertFalse(any("cross-ad shared cap" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
