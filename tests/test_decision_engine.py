"""Tests for conservative baseline candidate ranking."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from decision_engine import DecisionEngine


class DecisionEngineTests(unittest.TestCase):
    def test_only_confirmed_secondary_passes_can_be_funded(self):
        request = {
            "case_id": "case_decision",
            "as_of": "2026-12-10",
            "budget_usd": "60",
            "objective": "cost_per_outcome",
            "success_event": "purchase",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        evidence = {
            "scopes": [
                {"scope_id": "scope_a", "eligible": 1, "max_spend_usd": 30},
                {"scope_id": "scope_b", "eligible": 1, "max_spend_usd": 60},
            ],
            "ads": [{"ad_id": "ad_a"}, {"ad_id": "ad_b"}],
            "deliveries": [
                {"delivery_id": "d_a", "scope_id": "scope_a", "ad_id": "ad_a",
                 "delivery_date": "2026-12-01", "spend_usd": 50},
                {"delivery_id": "d_b", "scope_id": "scope_b", "ad_id": "ad_b",
                 "delivery_date": "2026-12-01", "spend_usd": 50},
            ],
            "outcomes": [
                {"report_id": "out_a", "delivery_id": "d_a", "event": "purchase",
                 "stage": "outcome", "count": 10, "reported_on": "2026-12-08",
                 "settles_on": "2026-12-09"},
                {"report_id": "out_b", "delivery_id": "d_b", "event": "purchase",
                 "stage": "outcome", "count": 5, "reported_on": "2026-12-08",
                 "settles_on": "2026-12-09"},
            ],
            "secondary_reports": [
                {"report_id": "sec_a", "delivery_id": "d_a", "metric": "return_rate",
                 "numerator": 1, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-12-08", "settles_on": "2026-12-09"},
                {"report_id": "sec_b", "delivery_id": "d_b", "metric": "return_rate",
                 "numerator": 3, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-12-08", "settles_on": "2026-12-09"},
            ],
            "limits": [],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual(plan["allocations"], [{
            "ad_variant_id": "ad_a",
            "scope": {"scope_id": "scope_a"},
            "allocation_usd": 30.0,
        }])
        self.assertEqual(plan["unallocated_budget_usd"], 30.0)
        self.assertEqual(plan["diagnostics"]["ranked_candidate_count"], 1)

    def test_net_value_prefers_higher_net_contribution_per_spend(self):
        request = {
            "case_id": "case_net",
            "as_of": "2026-12-10",
            "budget_usd": "125",
            "objective": "net_value",
            "outcome_value_usd": "26",
            "incentive_cost_usd": "",
            "success_event": "retained_order",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "13",
        }
        evidence = {
            "scopes": [
                {"scope_id": "midwest", "eligible": 1, "max_spend_usd": 75},
                {"scope_id": "northeast", "eligible": 1, "max_spend_usd": 89},
            ],
            "ads": [{"ad_id": "ad_midwest"}, {"ad_id": "ad_northeast"}],
            "deliveries": [
                {"delivery_id": "d_midwest", "scope_id": "midwest", "ad_id": "ad_midwest",
                 "delivery_date": "2026-12-04", "spend_usd": 61},
                {"delivery_id": "d_northeast", "scope_id": "northeast", "ad_id": "ad_northeast",
                 "delivery_date": "2026-12-03", "spend_usd": 73},
            ],
            "outcomes": [
                {"report_id": "out_midwest", "delivery_id": "d_midwest", "event": "retained_order",
                 "stage": "outcome", "count": 15, "reported_on": "2026-12-15",
                 "settles_on": "2026-12-15"},
                {"report_id": "out_northeast", "delivery_id": "d_northeast", "event": "retained_order",
                 "stage": "outcome", "count": 16, "reported_on": "2026-12-15",
                 "settles_on": "2026-12-15"},
            ],
            "secondary_reports": [
                {"report_id": "sec_midwest", "delivery_id": "d_midwest", "metric": "return_rate",
                 "numerator": 1, "denominator": 16, "window_days": 3,
                 "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
                {"report_id": "sec_northeast", "delivery_id": "d_northeast", "metric": "return_rate",
                 "numerator": 1, "denominator": 17, "window_days": 3,
                 "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
            ],
            "limits": [],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual(plan["allocations"], [
            {"ad_variant_id": "ad_midwest", "scope": {"scope_id": "midwest"}, "allocation_usd": 75.0},
            {"ad_variant_id": "ad_northeast", "scope": {"scope_id": "northeast"}, "allocation_usd": 50.0},
        ])
        self.assertEqual(plan["unallocated_budget_usd"], 0.0)


if __name__ == "__main__":
    unittest.main()
