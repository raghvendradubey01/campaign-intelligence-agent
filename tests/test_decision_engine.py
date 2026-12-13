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
        self.assertIn("15.00% observed; limit <= 8.00%", plan["rationale"])
        self.assertIn("Unallocated budget: USD 30.00 remains", plan["rationale"])
        self.assertIn("scope_a: USD 30.00 of USD 30.00", plan["rationale"])

    def test_feasible_signed_test_budget_is_reserved_after_rollout(self):
        request = {
            "case_id": "case_quote", "as_of": "2026-01-27", "budget_usd": "166",
            "objective": "cost_per_outcome", "success_event": "purchase",
            "secondary_metric": "invalid_code_rate", "secondary_operator": "<=", "secondary_limit_pct": "12",
            "question": "Use the signed quote to decide whether both arms can report by January 31.",
        }
        quote = (
            "The separate New York test slot is January 28. The agreed media floor is $22 for each arm "
            "and the experiment readout setup is $6 once. Each arm must book 15 distinct eligible recipients, "
            "with 34 available per arm in total and 18 assigned per arm per day. Allow two days after delivery "
            "for fulfillment and eligibility reports. Compute the result date by adding full delivery days "
            "and then full review days to the start date. The start date is day zero."
        )
        evidence = {
            "scopes": [
                {"scope_id": "nyc", "eligible": 1, "max_spend_usd": 99},
                {"scope_id": "chicago", "eligible": 1, "max_spend_usd": 68},
            ],
            "ads": [{"ad_id": "ad_01"}, {"ad_id": "ad_05"}],
            "deliveries": [
                {"delivery_id": "ny", "scope_id": "nyc", "ad_id": "ad_01", "delivery_date": "2026-01-16", "spend_usd": 91},
                {"delivery_id": "chi", "scope_id": "chicago", "ad_id": "ad_05", "delivery_date": "2026-01-16", "spend_usd": 91},
            ],
            "outcomes": [
                {"report_id": "ony", "delivery_id": "ny", "event": "purchase", "stage": "outcome",
                 "count": 21, "reported_on": "2026-01-19", "settles_on": None},
                {"report_id": "ochi", "delivery_id": "chi", "event": "purchase", "stage": "outcome",
                 "count": 15, "reported_on": "2026-01-19", "settles_on": None},
            ],
            "secondary_reports": [
                {"report_id": "sny", "delivery_id": "ny", "metric": "invalid_code_rate",
                 "numerator": 4, "denominator": 48, "window_days": 3, "reported_on": "2026-01-19", "settles_on": None},
                {"report_id": "schi", "delivery_id": "chi", "metric": "invalid_code_rate",
                 "numerator": 4, "denominator": 45, "window_days": 3, "reported_on": "2026-01-19", "settles_on": None},
            ],
            "limits": [{
                "limit_id": "signed-quote", "scope_id": "nyc", "ad_id": "ad_01",
                "max_spend_usd": 47, "effective_on": "2026-01-26", "reported_on": "2026-01-26",
                "reason": quote,
            }],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual(plan["unallocated_budget_usd"], 51.0)
        self.assertEqual(plan["diagnostics"]["reserved_test_budget_usd"], 50.0)
        self.assertEqual(sum(a["allocation_usd"] for a in plan["allocations"]), 115.0)
        self.assertIn("combined commitments USD 165.00", plan["comparisons"][0]["decision_rule"])
        self.assertIn("USD 50.00 is earmarked within the remaining USD 51.00 unallocated budget", plan["comparisons"][0]["decision_rule"])
        self.assertNotIn("..", plan["rationale"])

    def test_explicit_minimum_confirmed_outcomes_gate_blocks_small_cohorts(self):
        request = {
            "case_id": "case_minimum", "as_of": "2026-12-10", "budget_usd": "50",
            "objective": "cost_per_outcome", "success_event": "purchase",
            "secondary_metric": "return_rate", "secondary_operator": "<=", "secondary_limit_pct": "10",
            "question": "Require at least 9 confirmed outcomes before funding an unproven option.",
        }
        evidence = {
            "scopes": [{"scope_id": "s", "eligible": 1, "max_spend_usd": 50}],
            "ads": [{"ad_id": "ad_1"}],
            "deliveries": [{"delivery_id": "d", "scope_id": "s", "ad_id": "ad_1",
                            "delivery_date": "2026-12-01", "spend_usd": 40}],
            "outcomes": [{"report_id": "o", "delivery_id": "d", "event": "purchase", "stage": "outcome",
                          "count": 8, "reported_on": "2026-12-08", "settles_on": "2026-12-09"}],
            "secondary_reports": [{"report_id": "s1", "delivery_id": "d", "metric": "return_rate",
                                   "numerator": 1, "denominator": 20, "window_days": 3,
                                   "reported_on": "2026-12-08", "settles_on": "2026-12-09"}],
            "limits": [],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual(plan["allocations"], [])
        self.assertEqual(plan["unallocated_budget_usd"], 50.0)

    def test_signed_per_unit_contribution_is_ad_specific(self):
        request = {
            "case_id": "case_signed", "as_of": "2026-12-16", "budget_usd": "125",
            "objective": "net_value", "success_event": "retained_unit",
            "secondary_metric": "service_limit", "secondary_operator": "<=", "secondary_limit_pct": "20",
            "question": (
                "Calculate value using the signed contribution per qualifying unit for each product. "
                "The signed contribution terms published and effective on 2026-12-15 are "
                "$22 per qualifying unit for ad_09 and $25 for ad_11."
            ),
        }
        evidence = {
            "scopes": [{"scope_id": "s", "eligible": 1, "max_spend_usd": 125}],
            "ads": [{"ad_id": "ad_09"}, {"ad_id": "ad_11"}],
            "deliveries": [
                {"delivery_id": "d9", "scope_id": "s", "ad_id": "ad_09", "delivery_date": "2026-12-03", "spend_usd": 50},
                {"delivery_id": "d11", "scope_id": "s", "ad_id": "ad_11", "delivery_date": "2026-12-03", "spend_usd": 50},
            ],
            "outcomes": [
                {"report_id": "o9", "delivery_id": "d9", "event": "retained_unit", "stage": "outcome", "count": 11, "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
                {"report_id": "o11", "delivery_id": "d11", "event": "retained_unit", "stage": "outcome", "count": 9, "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
            ],
            "secondary_reports": [
                {"report_id": "s9", "delivery_id": "d9", "metric": "service_limit", "numerator": 1, "denominator": 20, "window_days": 1, "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
                {"report_id": "s11", "delivery_id": "d11", "metric": "service_limit", "numerator": 1, "denominator": 20, "window_days": 1, "reported_on": "2026-12-15", "settles_on": "2026-12-15"},
            ],
            "limits": [],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual(plan["allocations"][0]["ad_variant_id"], "ad_09")
        metrics_by_ad = {item["ad_variant_id"]: item for item in plan["decision_metrics"]}
        self.assertEqual(metrics_by_ad["ad_09"]["primary"]["value"], 192.0)
        self.assertEqual(metrics_by_ad["ad_11"]["primary"]["value"], 175.0)
        self.assertIn("Objective ranking (higher net value is better; confirmed primary and secondary-pass candidates): ad_09/s: 192.00 USD; ad_11/s: 175.00 USD.", plan["rationale"])
        self.assertEqual(DecisionEngine._parse_signed_unit_contributions(request["question"], request["as_of"]), {"ad_09": 22.0, "ad_11": 25.0})
        self.assertEqual(
            DecisionEngine._parse_signed_unit_contributions(request["question"], "2026-12-14"),
            {},
        )


    def test_explicit_placement_cue_filters_candidates_and_generates_recommendation(self):
        request = {
            "case_id": "case_placement_cue",
            "as_of": "2026-03-14",
            "budget_usd": "50",
            "objective": "cost_per_outcome",
            "success_event": "first_app_session",
            "secondary_metric": "invalid_signup_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
            "question": "Placement approval requires the shipped creative to use football-season first-app-session explainer.",
        }
        evidence = {
            "scopes": [{"scope_id": "scope_1", "eligible": 1, "max_spend_usd": 50}],
            "ads": [
                {"ad_id": "ad_64", "ad_copy": "New to the DraftKings fantasy app? See what the first session looks like.",
                 "cta": "Learn More", "media_path": "media/draftkings/football-season-app.jpg"},
                {"ad_id": "ad_63", "ad_copy": "Battle Royale is back. Pick your players.",
                 "cta": "Play Now", "media_path": "media/draftkings/battle-royale.jpg"},
            ],
            "deliveries": [
                {"delivery_id": "d64", "scope_id": "scope_1", "ad_id": "ad_64", "delivery_date": "2026-03-01", "spend_usd": 40},
                {"delivery_id": "d63", "scope_id": "scope_1", "ad_id": "ad_63", "delivery_date": "2026-03-01", "spend_usd": 40},
            ],
            "outcomes": [
                {"report_id": "o64", "delivery_id": "d64", "event": "first_app_session", "stage": "outcome",
                 "count": 20, "reported_on": "2026-03-10", "settles_on": "2026-03-11"},
                {"report_id": "o63", "delivery_id": "d63", "event": "first_app_session", "stage": "outcome",
                 "count": 30, "reported_on": "2026-03-10", "settles_on": "2026-03-11"},
            ],
            "secondary_reports": [
                {"report_id": "s64", "delivery_id": "d64", "metric": "invalid_signup_rate",
                 "numerator": 1, "denominator": 50, "window_days": 2, "reported_on": "2026-03-10", "settles_on": "2026-03-11"},
                {"report_id": "s63", "delivery_id": "d63", "metric": "invalid_signup_rate",
                 "numerator": 1, "denominator": 50, "window_days": 2, "reported_on": "2026-03-10", "settles_on": "2026-03-11"},
            ],
            "limits": [],
        }
        plan = DecisionEngine(evidence, request).recommend()
        self.assertEqual([item["ad_variant_id"] for item in plan["allocations"]], ["ad_64"])
        rec = next(item for item in plan["creative_recommendations"] if item["element"] == "placement-required creative cue")
        self.assertEqual(rec["ad_variant_id"], "ad_64")
        self.assertIn("football-season first-app-session explainer", rec["proposed_change"])
        self.assertIn("ad_64", {item["source_id"] for item in plan["evidence_refs"]})


    def test_creative_recommendation_filter_keeps_only_funded_specific_amul_asset(self):
        recommendations = [
            {"ad_variant_id": "ad_188", "element": "Panchvati storefront image and crop"},
            {"ad_variant_id": "ad_71", "element": "Panchvati storefront image and crop"},
            {"ad_variant_id": "ad_188", "element": "placement-required creative cue"},
            {"ad_variant_id": "ad_188", "element": "Panchvati storefront image and crop"},
        ]
        filtered = DecisionEngine._filter_creative_recommendations(recommendations, {"ad_188"})
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["ad_variant_id"], "ad_188")
        self.assertEqual(filtered[0]["element"], "Panchvati storefront image and crop")

    def test_net_value_prefers_higher_net_contribution_per_spend(self):
        request = {
            "case_id": "case_net",
            "as_of": "2026-12-16",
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
