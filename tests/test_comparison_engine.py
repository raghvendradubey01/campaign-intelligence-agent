"""Tests for cutoff-aware completed A/B comparison analysis."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from comparison_engine import ComparisonEngine


class ComparisonEngineTests(unittest.TestCase):
    def test_completed_comparison_pools_arms_and_avoids_single_factor_claim(self):
        request = {
            "as_of": "2026-07-12",
            "objective": "cost_per_outcome",
            "success_event": "fulfilled_pickup",
            "secondary_metric": "cancellation_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        evidence = {
            "deliveries": [
                {"delivery_id": "d1", "ad_id": "ad_102", "delivery_date": "2026-07-02", "spend_usd": 36},
                {"delivery_id": "d2", "ad_id": "ad_101", "delivery_date": "2026-07-02", "spend_usd": 36},
            ],
            "ab_tests": [
                {"comparison_id": "ab-test_32", "arm_id": "arm_01", "delivery_id": "d1",
                 "assignment_method": "randomized", "changed_element": "flavor; composition",
                 "held_fixed": "audience, placement, caption, spend", "reported_on": "2026-07-03"},
                {"comparison_id": "ab-test_32", "arm_id": "arm_02", "delivery_id": "d2",
                 "assignment_method": "randomized", "changed_element": "flavor; composition",
                 "held_fixed": "audience, placement, caption, spend", "reported_on": "2026-07-03"},
            ],
            "outcomes": [
                {"report_id": "out1", "delivery_id": "d1", "event": "fulfilled_pickup",
                 "stage": "outcome", "count": 18, "reported_on": "2026-07-10", "settles_on": "2026-07-11"},
                {"report_id": "out2", "delivery_id": "d2", "event": "fulfilled_pickup",
                 "stage": "outcome", "count": 12, "reported_on": "2026-07-10", "settles_on": "2026-07-11"},
            ],
            "secondary_reports": [
                {"report_id": "sec1", "delivery_id": "d1", "metric": "cancellation_rate",
                 "numerator": 2, "denominator": 100, "window_days": 3,
                 "reported_on": "2026-07-10", "settles_on": "2026-07-11"},
                {"report_id": "sec2", "delivery_id": "d2", "metric": "cancellation_rate",
                 "numerator": 3, "denominator": 100, "window_days": 3,
                 "reported_on": "2026-07-10", "settles_on": "2026-07-11"},
            ],
        }
        result = ComparisonEngine(evidence, request).analyze()
        self.assertEqual(len(result["comparisons"]), 1)
        comparison = result["comparisons"][0]
        self.assertEqual(comparison["arms"], ["arm_01", "arm_02"])
        self.assertEqual(comparison["varied"], ["composition", "flavor"])
        self.assertIn("Multiple elements varied", comparison["finding"])
        self.assertIn("cost_per_outcome=2.00 USD", comparison["finding"])
        self.assertIn("cost_per_outcome=3.00 USD", comparison["finding"])
        self.assertEqual(len(result["evidence_refs"]), 7)


    def test_null_settlement_dates_are_usable_in_completed_comparison(self):
        request = {
            "as_of": "2026-07-12",
            "objective": "cost_per_outcome",
            "success_event": "purchase",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
        }
        evidence = {
            "deliveries": [
                {"delivery_id": "d1", "ad_id": "a1", "delivery_date": "2026-07-01", "spend_usd": 60},
                {"delivery_id": "d2", "ad_id": "a2", "delivery_date": "2026-07-01", "spend_usd": 60},
            ],
            "ab_tests": [
                {"comparison_id": "test", "arm_id": "arm1", "delivery_id": "d1",
                 "changed_element": "format", "held_fixed": "audience", "reported_on": "2026-07-02"},
                {"comparison_id": "test", "arm_id": "arm2", "delivery_id": "d2",
                 "changed_element": "format", "held_fixed": "audience", "reported_on": "2026-07-02"},
            ],
            "outcomes": [
                {"report_id": "o1", "delivery_id": "d1", "event": "purchase",
                 "stage": "outcome", "count": 10, "reported_on": "2026-07-03", "settles_on": None},
                {"report_id": "o2", "delivery_id": "d2", "event": "purchase",
                 "stage": "outcome", "count": 5, "reported_on": "2026-07-03", "settles_on": None},
            ],
            "secondary_reports": [
                {"report_id": "s1", "delivery_id": "d1", "metric": "return_rate",
                 "numerator": 1, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-07-03", "settles_on": None},
                {"report_id": "s2", "delivery_id": "d2", "metric": "return_rate",
                 "numerator": 3, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-07-03", "settles_on": None},
            ],
        }
        result = ComparisonEngine(evidence, request).analyze()
        finding = result["comparisons"][0]["finding"]
        self.assertIn("cost_per_outcome=6.00 USD", finding)
        self.assertIn("cost_per_outcome=12.00 USD", finding)
        self.assertIn("return_rate=5.00% (confirmed)", finding)
        self.assertIn("return_rate=15.00% (confirmed)", finding)

    def test_comparison_published_after_cutoff_is_ignored(self):
        request = {
            "as_of": "2026-07-12",
            "objective": "cost_per_outcome",
            "success_event": "purchase",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
        }
        evidence = {
            "deliveries": [
                {"delivery_id": "d1", "ad_id": "a1", "delivery_date": "2026-07-01", "spend_usd": 10},
                {"delivery_id": "d2", "ad_id": "a2", "delivery_date": "2026-07-01", "spend_usd": 10},
            ],
            "ab_tests": [
                {"comparison_id": "future-test", "arm_id": "arm1", "delivery_id": "d1",
                 "changed_element": "copy", "held_fixed": "audience", "reported_on": "2026-07-13"},
                {"comparison_id": "future-test", "arm_id": "arm2", "delivery_id": "d2",
                 "changed_element": "copy", "held_fixed": "audience", "reported_on": "2026-07-13"},
            ],
            "outcomes": [],
            "secondary_reports": [],
        }
        self.assertEqual(ComparisonEngine(evidence, request).analyze()["comparisons"], [])


if __name__ == "__main__":
    unittest.main()
