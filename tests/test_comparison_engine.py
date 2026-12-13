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
        self.assertEqual(comparison["varied"], ["composition", "flavor", "product presentation: two-drink matcha set versus single Da Hong Pao cup"])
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

    def test_refill_delivery_is_excluded_and_repeat_shopper_warning_is_preserved(self):
        request = {
            "as_of": "2026-05-22", "objective": "cost_per_outcome",
            "success_event": "purchase", "secondary_metric": "invalid_code_rate",
            "secondary_operator": "<=", "secondary_limit_pct": "10",
        }
        repeat_note = (
            "Main delivery. Supplemental store-code batch contains repeat shoppers. "
            "No cross-list receipt or shopper key has been signed off."
        )
        evidence = {
            "deliveries": [
                {"delivery_id": "control", "ad_id": "a1", "delivery_date": "2026-05-20", "spend_usd": 40},
                {"delivery_id": "treatment", "ad_id": "a2", "delivery_date": "2026-05-20", "spend_usd": 40},
                {"delivery_id": "refill", "ad_id": "a2", "delivery_date": "2026-05-20", "spend_usd": 40},
            ],
            "ab_tests": [
                {"comparison_id": "pilot", "arm_id": "control", "delivery_id": "control",
                 "assignment_method": repeat_note, "changed_element": "caption", "held_fixed": "offer", "reported_on": "2026-05-22"},
                {"comparison_id": "pilot", "arm_id": "treatment", "delivery_id": "treatment",
                 "assignment_method": repeat_note, "changed_element": "caption", "held_fixed": "offer", "reported_on": "2026-05-22"},
                {"comparison_id": "pilot", "arm_id": "treatment", "delivery_id": "refill",
                 "assignment_method": "Refill delivery; repeat shoppers; no cross-list key.",
                 "changed_element": "caption", "held_fixed": "offer", "reported_on": "2026-05-22"},
            ],
            "outcomes": [
                {"report_id": "o1", "delivery_id": "control", "event": "purchase", "stage": "outcome",
                 "count": 48, "reported_on": "2026-05-21", "settles_on": None},
                {"report_id": "o2", "delivery_id": "treatment", "event": "purchase", "stage": "outcome",
                 "count": 24, "reported_on": "2026-05-21", "settles_on": None},
                {"report_id": "o3", "delivery_id": "refill", "event": "purchase", "stage": "outcome",
                 "count": 57, "reported_on": "2026-05-21", "settles_on": None},
            ],
            "secondary_reports": [],
        }
        result = ComparisonEngine(evidence, request).analyze()
        finding = result["comparisons"][0]["finding"]
        self.assertIn("48 qualifying outcomes", finding)
        self.assertIn("24 qualifying outcomes", finding)
        self.assertNotIn("81 qualifying outcomes", finding)
        self.assertIn("no signed cross-list receipt/shopper key", finding)
        self.assertIn("receipt counts reconcile within each delivery only", finding)
        self.assertIn("do not claim unique cross-list purchasers", finding)
        self.assertIn("attribute the aggregate difference causally", finding)
        self.assertNotIn("key..", finding)
        self.assertIn("no signed cross-list matching key.", finding)
        self.assertIn("refill", finding)
        self.assertTrue(any(ref["source_id"] == "refill" for ref in result["evidence_refs"]))

    def test_reference_extract_with_only_funnel_event_is_not_a_benchmark(self):
        request = {
            "as_of": "2026-04-11", "objective": "cost_per_outcome",
            "success_event": "first_confirmed_two_channel_cross_post",
            "secondary_metric": "publication_failure_rate",
            "question": "Use delivery_1963 as the reference extract for this review.",
        }
        evidence = {
            "deliveries": [
                {"delivery_id": "delivery_1963", "ad_id": "ad_61",
                 "delivery_date": "2026-03-11", "spend_usd": 50},
            ],
            "ab_tests": [],
            "outcomes": [
                {"report_id": "clicks", "delivery_id": "delivery_1963", "event": "outbound_click",
                 "stage": "funnel", "count": 1415, "reported_on": "2026-03-11", "settles_on": None},
            ],
            "secondary_reports": [],
        }
        result = ComparisonEngine(evidence, request).analyze()
        benchmark = result["comparisons"][0]
        self.assertEqual(benchmark["status"], "not_comparable")
        self.assertIn("Do not substitute funnel clicks", benchmark["finding"])
        self.assertTrue(any(ref["source_id"] == "clicks" for ref in result["evidence_refs"]))

    def test_signed_two_arm_quote_prices_test_and_checks_result_date(self):
        request = {
            "as_of": "2026-01-27",
            "question": "Use the signed quote to decide whether both arms can report by January 31.",
        }
        reason = (
            "Signed placement clearance. The separate New York test slot is January 28. "
            "The agreed media floor is $22 for each arm and the experiment readout setup is $6 once. "
            "Each arm must book 15 distinct eligible recipients, with 34 available per arm in total "
            "and 18 assigned per arm per day. Allow two days after delivery for fulfillment and "
            "eligibility reports. Compute the result date by adding full delivery days and then full "
            "review days to the start date. The start date is day zero."
        )
        evidence = {
            "deliveries": [], "ab_tests": [], "outcomes": [], "secondary_reports": [],
            "limits": [{"limit_id": "signed-quote", "effective_on": "2026-01-26",
                        "reported_on": "2026-01-26", "reason": reason}],
        }
        result = ComparisonEngine(evidence, request).analyze()
        proposed = result["comparisons"][0]
        self.assertEqual(proposed["status"], "proposed")
        self.assertIn("USD 50.00", proposed["decision_rule"])
        self.assertIn("expected result 2026-01-31", proposed["decision_rule"])
        self.assertIn("feasible", proposed["decision_rule"])
        self.assertTrue(any(ref["source_id"] == "signed-quote" for ref in result["evidence_refs"]))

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



    def test_proposes_followup_ab_test_while_preserving_signed_white_sku(self):
        request = {
            "as_of": "2026-09-25",
            "question": "Propose one follow-up A/B test on the rollout-ready creative. Keep the approved SKU presentation fixed.",
            "success_event": "retained_eligible_air_monarch_iv_order",
            "objective": "cost_per_outcome",
            "secondary_metric": "eligible_air_monarch_iv_return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
        }
        evidence = {"deliveries": [], "outcomes": [], "secondary_reports": [], "ab_tests": [], "limits": [{
            "limit_id": "limit_white",
            "effective_on": "2026-09-24",
            "reported_on": "2026-09-24",
            "reason": "The white SKU display is the only approved presentation for this placement. The still must visibly show a light upper and contrasting Swoosh.",
        }]}
        result = ComparisonEngine(evidence, request).analyze()
        proposal = next(item for item in result["comparisons"] if item["status"] == "proposed")
        self.assertEqual(proposal["varied"], ["background context"])
        self.assertIn("white Air Monarch IV SKU", proposal["held_fixed"][0])
        self.assertIn("returns window", proposal["decision_rule"])

    def test_proposes_followup_test_that_keeps_dark_device_hero(self):
        request = {
            "as_of": "2026-11-06",
            "question": "Suggest a controlled next test. Propose one follow-up A/B test on the rollout-ready creative.",
            "success_event": "first_completed_eligible_trade_in_estimate",
            "objective": "cost_per_outcome",
            "secondary_metric": "invalid_estimate_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        evidence = {"deliveries": [], "outcomes": [], "secondary_reports": [], "ab_tests": [], "limits": [{
            "limit_id": "limit_dark",
            "effective_on": "2026-11-05",
            "reported_on": "2026-11-05",
            "reason": "The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation.",
        }]}
        result = ComparisonEngine(evidence, request).analyze()
        proposal = next(item for item in result["comparisons"] if item["status"] == "proposed")
        self.assertEqual(proposal["varied"], ["image crop"])
        self.assertIn("dark device model and finish", proposal["held_fixed"])
        self.assertIn("silver-device render", proposal["decision_rule"])


    def test_completed_test_names_the_actual_visual_asset_difference(self):
        request = {
            "as_of": "2026-09-25",
            "objective": "cost_per_outcome",
            "success_event": "retained_eligible_air_monarch_iv_order",
            "secondary_metric": "eligible_air_monarch_iv_return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
        }
        generic = "The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment."
        evidence = {
            "deliveries": [
                {"delivery_id": "d_black", "ad_id": "ad_218", "delivery_date": "2026-07-26", "spend_usd": 518.14},
                {"delivery_id": "d_white", "ad_id": "ad_219", "delivery_date": "2026-07-26", "spend_usd": 518.14},
            ],
            "ab_tests": [
                {"comparison_id": "nike-image-test", "arm_id": "arm_01", "delivery_id": "d_black",
                 "changed_element": generic, "held_fixed": "audience, placement, offer", "reported_on": "2026-09-25"},
                {"comparison_id": "nike-image-test", "arm_id": "arm_02", "delivery_id": "d_white",
                 "changed_element": generic, "held_fixed": "audience, placement, offer", "reported_on": "2026-09-25"},
            ],
            "outcomes": [],
            "secondary_reports": [],
        }
        comparison = ComparisonEngine(evidence, request).analyze()["comparisons"][0]
        self.assertEqual(
            comparison["varied"],
            ["shoe SKU presentation: black Air Monarch IV versus white Air Monarch IV"],
        )
        self.assertIn("ad_218: Black Nike Air Monarch IV", comparison["finding"])
        self.assertIn("ad_219: White Nike Air Monarch IV", comparison["finding"])


    def test_postman_followup_test_keeps_general_guide_cover(self):
        request = {
            "as_of": "2026-02-20",
            "question": "Propose one follow-up A/B test on the rollout-ready creative and a clean audience-message test.",
            "success_event": "first_successful_delivery_of_exact_general_engineering_guide",
            "objective": "cost_per_outcome",
        }
        evidence = {
            "deliveries": [], "outcomes": [], "secondary_reports": [], "ab_tests": [],
            "limits": [{
                "limit_id": "postman",
                "effective_on": "2026-02-19",
                "reported_on": "2026-02-19",
                "reason": "Signed handoff. Use the general engineering PDF this flight. The visible cover must be the general edition, with no Financial Services label.",
            }],
        }
        result = ComparisonEngine(evidence, request).analyze()
        proposal = next(item for item in result["comparisons"] if item["status"] == "proposed")
        self.assertEqual(proposal["varied"], ["headline/message framing"])
        self.assertIn("general engineering cover with no Financial Services label", proposal["held_fixed"][0])
        self.assertIn("exact general engineering guide", proposal["decision_rule"])

    def test_ikea_followup_test_keeps_model_check_safety_artwork(self):
        request = {
            "as_of": "2026-01-29",
            "question": "Propose one follow-up A/B test on the rollout-ready creative.",
            "success_event": "fulfilled_eligible_wall_anchoring_kit_request",
            "objective": "cost_per_outcome",
        }
        evidence = {
            "deliveries": [], "outcomes": [], "secondary_reports": [], "ab_tests": [],
            "limits": [{
                "limit_id": "ikea",
                "effective_on": "2026-01-28",
                "reported_on": "2026-01-28",
                "reason": "Signed handoff. The model-check education slot needs the written anchoring safety headline and model-check caption. Do not ship the demonstration-only tilt visual in this slot.",
            }],
        }
        result = ComparisonEngine(evidence, request).analyze()
        proposal = next(item for item in result["comparisons"] if item["status"] == "proposed")
        self.assertEqual(proposal["varied"], ["headline wording"])
        self.assertIn("approved family-context safety artwork", proposal["held_fixed"])
        self.assertIn("demonstration-only tilted-dresser visual", proposal["decision_rule"])


    def test_postman_test_uses_latest_financial_services_handoff_not_superseded_general_pdf(self):
        request = {
            "as_of": "2026-02-20",
            "question": "Propose one follow-up A/B test on the rollout-ready creative.",
            "success_event": "first_successful_delivery_of_exact_financial_services_guide",
            "objective": "cost_per_outcome",
        }
        evidence = {
            "deliveries": [], "outcomes": [], "secondary_reports": [], "ab_tests": [],
            "limits": [
                {"limit_id": "old-general", "scope_id": "scope_1", "ad_id": "ad_210",
                 "effective_on": "2026-02-17", "reported_on": "2026-02-17",
                 "reason": "Preliminary slot spec. Use the general engineering PDF this flight."},
                {"limit_id": "signed-finserv", "scope_id": "scope_1", "ad_id": "ad_210",
                 "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                 "reason": "Signed trafficking handoff. The sponsor has cleared only the financial-services PDF and its matching cover."},
                {"limit_id": "future-general", "scope_id": "scope_1", "ad_id": "ad_210",
                 "effective_on": "2026-02-21", "reported_on": "2026-02-21",
                 "reason": "Next booking proposal. Use the general engineering PDF this flight."},
            ],
        }
        result = ComparisonEngine(evidence, request).analyze()
        proposal = next(item for item in result["comparisons"] if item["status"] == "proposed")
        self.assertIn("financial-services", proposal["arms"][0])
        self.assertIn("financial-services PDF", proposal["held_fixed"][0])
        self.assertNotIn("general engineering cover", " ".join(proposal["held_fixed"]))

    def test_pending_second_variant_gets_design_only_proposal_without_invented_feasibility(self):
        request = {
            "as_of": "2026-10-01",
            "objective": "cost_per_outcome",
            "success_event": "first_submitted_review",
            "secondary_metric": "rework_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
            "question": (
                "The test is awaiting approval. Recommend a comparison if it addresses "
                "the question. The draft creative question is ‘should the ad show a passing "
                "test result before the demo preview?’"
            ),
        }
        evidence = {
            "deliveries": [], "ab_tests": [], "outcomes": [],
            "secondary_reports": [], "limits": [],
        }
        result = ComparisonEngine(evidence, request).analyze()
        self.assertEqual(len(result["comparisons"]), 1)
        proposed = result["comparisons"][0]
        self.assertEqual(proposed["status"], "proposed")
        self.assertIsNone(proposed["comparison_id"])
        self.assertEqual(len(proposed["arms"]), 2)
        self.assertIn("passing test result", proposed["varied"][0])
        self.assertIn("approval is still pending", proposed["decision_rule"])
        self.assertIn("No test price, capacity, schedule, or lift is assumed", proposed["decision_rule"])
        self.assertEqual(result["evidence_refs"], [])

    def test_pending_second_variant_does_not_duplicate_signed_test_proposal(self):
        request = {
            "as_of": "2026-01-27",
            "question": (
                "The test is awaiting approval. Recommend a comparison if it addresses "
                "the question. The draft creative question is ‘move eligibility check earlier?’ "
                "Use the signed quote to decide whether both arms can report by January 31."
            ),
        }
        reason = (
            "Signed placement clearance. The separate New York test slot is January 28. "
            "The agreed media floor is $22 for each arm and the experiment readout setup is $6 once. "
            "Each arm must book 15 distinct eligible recipients, with 34 available per arm in total "
            "and 18 assigned per arm per day. Allow two days after delivery for fulfillment and "
            "eligibility reports."
        )
        evidence = {
            "deliveries": [], "ab_tests": [], "outcomes": [], "secondary_reports": [],
            "limits": [{"limit_id": "signed-quote", "effective_on": "2026-01-26",
                        "reported_on": "2026-01-26", "reason": reason}],
        }
        result = ComparisonEngine(evidence, request).analyze()
        self.assertEqual(len(result["comparisons"]), 1)
        self.assertIn("USD 50.00", result["comparisons"][0]["decision_rule"])

if __name__ == "__main__":
    unittest.main()
