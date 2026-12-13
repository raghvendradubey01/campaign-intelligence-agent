"""Regression checks tied to the representative campaign rule audit bundle.

These tests preserve campaign-specific rules already implemented in the engines:
effective-dated shared caps, future booking windows, local capacity, market caps,
and signed contribution terms. They intentionally test the exact rule shapes
found in the audit bundle rather than adding unsupported assumptions.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from constraint_engine import AllocationLedger, ConstraintEngine
from decision_engine import DecisionEngine


class CampaignRuleRegressionTests(unittest.TestCase):
    def test_cursor_current_shared_cap_and_next_window_are_separate(self):
        request = {
            "question": (
                "The shared cap covers ad_135 and ad_136 together. "
                "The shared cap published and effective on 2026-09-29 was $133. "
                "The shared cap published and effective on 2026-10-05 is $110."
            )
        }
        evidence = {"limits": [
            {"limit_id": "old", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 84, "effective_on": "2026-09-29", "reported_on": "2026-09-29"},
            {"limit_id": "current_ne", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 72, "effective_on": "2026-10-05", "reported_on": "2026-10-05"},
            {"limit_id": "current_wc", "ad_id": "ad_136", "scope_id": "s_wc",
             "max_spend_usd": 53, "effective_on": "2026-10-05", "reported_on": "2026-10-05"},
            {"limit_id": "future", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 125, "effective_on": "2026-10-10", "reported_on": "2026-10-06"},
        ]}
        engine = ConstraintEngine(evidence, "2026-10-06", request)
        ne = engine.candidate_limit("ad_135", {
            "scope_id": "s_ne", "eligible": 1, "max_spend_usd": 125,
        })
        wc = engine.candidate_limit("ad_136", {
            "scope_id": "s_wc", "eligible": 1, "max_spend_usd": 125,
        })
        self.assertEqual(ne["ad_cap_usd"], 72)
        self.assertEqual(wc["ad_cap_usd"], 53)
        self.assertEqual(ne["shared_caps"][0]["max_spend_usd"], 110)

        ledger = AllocationLedger(125)
        first = ledger.allocate({
            "ad_variant_id": "ad_135", "scope_id": "s_ne",
            "eligible": True, "limits": ne,
        })
        second = ledger.allocate({
            "ad_variant_id": "ad_136", "scope_id": "s_wc",
            "eligible": True, "limits": wc,
        })
        self.assertEqual((first, second), (72, 38))
        self.assertEqual(ledger.remaining_budget, 15)

    def test_lovable_effective_shared_cap_is_145_not_earlier_153(self):
        request = {
            "question": (
                "The shared cap covers ad_113 and ad_114 together. "
                "The shared cap published and effective on 2026-01-28 was $153. "
                "The shared cap published and effective on 2026-02-03 is $145."
            )
        }
        engine = ConstraintEngine({"limits": []}, "2026-02-04", request)
        cap = engine.candidate_limit("ad_113", {
            "scope_id": "s_ne", "eligible": 1, "max_spend_usd": 110,
        })["shared_caps"][0]
        self.assertEqual(cap["max_spend_usd"], 145)
        self.assertEqual(cap["effective_on"], "2026-02-03")

    def test_cursor_zero_local_capacity_blocks_until_future_release(self):
        evidence = {"limits": [
            {"limit_id": "provisional", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 125, "effective_on": "2026-10-01", "reported_on": "2026-10-01"},
            {"limit_id": "zero_local", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 0, "remaining_capacity": 0,
             "effective_on": "2026-10-06", "reported_on": "2026-10-06",
             "reason": "Availability is local and cannot be transferred."},
            {"limit_id": "future_release", "ad_id": "ad_135", "scope_id": "s_ne",
             "max_spend_usd": 125, "effective_on": "2026-10-11", "reported_on": "2026-10-07"},
            {"limit_id": "backup", "ad_id": "ad_136", "scope_id": "s_wc",
             "max_spend_usd": 62, "effective_on": "2026-10-06", "reported_on": "2026-10-06"},
        ]}
        engine = ConstraintEngine(evidence, "2026-10-07")
        blocked = engine.candidate_limit("ad_135", {
            "scope_id": "s_ne", "eligible": 1, "max_spend_usd": 125,
        })
        backup = engine.candidate_limit("ad_136", {
            "scope_id": "s_wc", "eligible": 1, "max_spend_usd": 125,
        })
        self.assertFalse(blocked["eligible"])
        self.assertEqual(blocked["max_allocation_usd"], 0)
        self.assertEqual(backup["max_allocation_usd"], 62)

    def test_puma_approved_market_room_is_scope_specific(self):
        engine = ConstraintEngine({"limits": [
            {"limit_id": "co_ad98", "ad_id": "ad_98", "scope_id": "scope_655",
             "max_spend_usd": 65, "effective_on": "2026-10-14", "reported_on": "2026-10-14"},
            {"limit_id": "co_ad97", "ad_id": "ad_97", "scope_id": "scope_655",
             "max_spend_usd": 65, "effective_on": "2026-10-14", "reported_on": "2026-10-14"},
        ]}, "2026-10-15")
        colorado = {"scope_id": "scope_655", "eligible": 1, "max_spend_usd": 65}
        texas = {"scope_id": "scope_656", "eligible": 1, "max_spend_usd": 35}
        self.assertEqual(engine.candidate_limit("ad_98", colorado)["max_allocation_usd"], 65)
        self.assertEqual(engine.candidate_limit("ad_97", colorado)["max_allocation_usd"], 65)
        self.assertEqual(engine.candidate_limit("ad_98", texas)["scope_cap_usd"], 35)

    def test_barnes_noble_signed_unit_terms_are_ad_specific_and_date_gated(self):
        question = (
            "Calculate value using the signed contribution per qualifying unit for each product. "
            "The signed contribution terms published and effective on 2026-12-15 are "
            "$22 per qualifying unit for ad_50 and $25 for ad_51. "
            "These amounts already reflect returns and offer credits."
        )
        self.assertEqual(
            DecisionEngine._parse_signed_unit_contributions(question, "2026-12-16"),
            {"ad_50": 22.0, "ad_51": 25.0},
        )
        self.assertEqual(
            DecisionEngine._parse_signed_unit_contributions(question, "2026-12-14"),
            {},
        )


if __name__ == "__main__":
    unittest.main()
