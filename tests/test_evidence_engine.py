"""Synthetic unit tests for cutoff and settlement handling."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from evidence_engine import EvidenceEngine


class EvidenceEngineTests(unittest.TestCase):
    def setUp(self):
        self.request = {
            "case_id": "case_test",
            "campaign_id": "campaign_test",
            "as_of": "2026-12-10",
            "objective": "cost_per_outcome",
            "success_event": "qualified_order",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        self.evidence = {
            "scopes": [{"scope_id": "scope_a", "eligible": 1, "max_spend_usd": 500}],
            "ads": [{"ad_id": "ad_a", "ad_copy": "Test", "cta": "Buy"}],
            "deliveries": [
                {"delivery_id": "delivery_1", "scope_id": "scope_a", "ad_id": "ad_a",
                 "delivery_date": "2026-12-01", "spend_usd": 100},
                {"delivery_id": "delivery_2", "scope_id": "scope_a", "ad_id": "ad_a",
                 "delivery_date": "2026-12-05", "spend_usd": 50},
                {"delivery_id": "delivery_future", "scope_id": "scope_a", "ad_id": "ad_a",
                 "delivery_date": "2026-12-11", "spend_usd": 999},
            ],
            "outcomes": [
                {"report_id": "out_1", "delivery_id": "delivery_1", "event": "qualified_order",
                 "stage": "outcome", "count": 10, "reported_on": "2026-12-08",
                 "settles_on": "2026-12-09"},
                {"report_id": "funnel_1", "delivery_id": "delivery_1", "event": "qualified_order",
                 "stage": "funnel", "count": 99, "reported_on": "2026-12-08",
                 "settles_on": "2026-12-09"},
                {"report_id": "out_2", "delivery_id": "delivery_2", "event": "qualified_order",
                 "stage": "outcome", "count": 5, "reported_on": "2026-12-09",
                 "settles_on": "2026-12-12"},
                {"report_id": "future_out", "delivery_id": "delivery_future", "event": "qualified_order",
                 "stage": "outcome", "count": 100, "reported_on": "2026-12-12",
                 "settles_on": "2026-12-13"},
            ],
            "secondary_reports": [
                {"report_id": "sec_1", "delivery_id": "delivery_1", "metric": "return_rate",
                 "numerator": 1, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-12-08", "settles_on": "2026-12-09"},
                {"report_id": "sec_2", "delivery_id": "delivery_2", "metric": "return_rate",
                 "numerator": 2, "denominator": 20, "window_days": 7,
                 "reported_on": "2026-12-09", "settles_on": "2026-12-12"},
            ],
        }

    def test_only_settled_qualifying_outcomes_count(self):
        result = EvidenceEngine(self.evidence, self.request).reconstruct()[0]
        self.assertEqual(result["primary"]["confirmed_outcomes"], 10)
        self.assertEqual(result["primary"]["value"], 10.0)
        self.assertEqual(result["primary"]["status"], "partial_window")
        self.assertEqual(result["spend_observed_usd"], 150.0)
        self.assertEqual(result["evidence"]["delivery_ids"], ["delivery_1", "delivery_2"])

    def test_secondary_metric_uses_settled_cohort_only(self):
        result = EvidenceEngine(self.evidence, self.request).reconstruct()[0]
        self.assertEqual(result["secondary"]["value"], 5.0)
        self.assertEqual(result["secondary"]["status"], "partial_window")
        self.assertIsNone(result["secondary"]["meets_limit"])


    def test_null_settlement_date_is_available_by_reported_cutoff(self):
        evidence = dict(self.evidence)
        evidence["deliveries"] = [self.evidence["deliveries"][0]]
        evidence["outcomes"] = [dict(self.evidence["outcomes"][0], settles_on=None)]
        evidence["secondary_reports"] = [dict(self.evidence["secondary_reports"][0], settles_on=None)]
        result = EvidenceEngine(evidence, self.request).reconstruct()[0]
        self.assertEqual(result["primary"]["confirmed_outcomes"], 10)
        self.assertEqual(result["primary"]["status"], "confirmed")
        self.assertEqual(result["primary"]["value"], 10.0)
        self.assertEqual(result["secondary"]["value"], 5.0)
        self.assertEqual(result["secondary"]["status"], "confirmed")
        self.assertTrue(result["secondary"]["meets_limit"])

    def test_report_published_after_cutoff_is_excluded_even_without_settlement_date(self):
        evidence = dict(self.evidence)
        evidence["deliveries"] = [self.evidence["deliveries"][0]]
        evidence["outcomes"] = [dict(self.evidence["outcomes"][0],
                                     reported_on="2026-12-11", settles_on=None)]
        evidence["secondary_reports"] = [dict(self.evidence["secondary_reports"][0],
                                               reported_on="2026-12-11", settles_on=None)]
        result = EvidenceEngine(evidence, self.request).reconstruct()[0]
        self.assertEqual(result["primary"]["status"], "unavailable")
        self.assertIsNone(result["primary"]["value"])
        self.assertEqual(result["secondary"]["status"], "unavailable")
        self.assertIsNone(result["secondary"]["value"])

    def test_objective_specific_net_value(self):
        request = dict(self.request, objective="net_value",
                       outcome_value_usd="26", incentive_cost_usd="2")
        result = EvidenceEngine(self.evidence, request).reconstruct()[0]
        self.assertEqual(result["primary"]["name"], "net_value")
        self.assertEqual(result["primary"]["value"], 140.0)

    def test_objective_specific_confirmed_outcome_count(self):
        request = dict(self.request, objective="max_confirmed_outcomes")
        result = EvidenceEngine(self.evidence, request).reconstruct()[0]
        self.assertEqual(result["primary"]["name"], "max_confirmed_outcomes")
        self.assertEqual(result["primary"]["value"], 10.0)


if __name__ == "__main__":
    unittest.main()
