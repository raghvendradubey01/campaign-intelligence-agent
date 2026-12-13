"""Tests for evidence-based video opening recommendations."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from creative_engine import CreativeEngine


class CreativeEngineTests(unittest.TestCase):
    def test_recommends_later_segment_when_it_has_stronger_cta_engagement(self):
        request = {
            "as_of": "2026-06-15",
            "question": "Compare opening and pickup selector segments, then recommend one opening edit.",
            "objective": "cost_per_outcome",
            "secondary_metric": "seven_day_uninstall_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "10",
        }
        evidence = {
            "deliveries": [
                {"delivery_id": "delivery_1", "ad_id": "ad_13", "delivery_date": "2026-06-10"}
            ],
            "ads": [{"ad_id": "ad_13", "cta": "Order ahead"}],
            "video_segments": [
                {"segment_report_id": "video-segment-opening", "delivery_id": "delivery_1",
                 "segment_start_ms": 0, "segment_end_ms": 3000,
                 "playbacks_at_start": 980, "playbacks_at_end": 598,
                 "cta_clicks": 7, "reported_on": "2026-06-14"},
                {"segment_report_id": "video-segment-selector", "delivery_id": "delivery_1",
                 "segment_start_ms": 4000, "segment_end_ms": 7800,
                 "playbacks_at_start": 549, "playbacks_at_end": 500,
                 "cta_clicks": 29, "reported_on": "2026-06-14"},
            ],
        }
        result = CreativeEngine(evidence, request).recommend()
        recommendation = result["recommendations"][0]
        self.assertEqual(recommendation["ad_variant_id"], "ad_13")
        self.assertEqual(recommendation["reference"], "00:04.0–00:07.8")
        self.assertIn("29 CTA clicks from 549", recommendation["reason"])
        self.assertIn("seven_day_uninstall_rate remains <= 10%", result["comparisons"][0]["decision_rule"])
        self.assertEqual(result["evidence_refs"][0]["source_id"], "video-segment-selector")

    def test_zero_outcome_follow_up_test_is_gated_on_settled_zero(self):
        request = {
            "as_of": "2026-08-19",
            "question": "Recommend a follow-up creative test for ad_46 only if the current cohort has a settled count of zero.",
            "objective": "cost_per_outcome",
            "success_event": "download",
            "secondary_metric": "failed_delivery_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        evidence = {
            "scopes": [{"scope_id": "s", "eligible": 1, "max_spend_usd": 100}],
            "deliveries": [{"delivery_id": "d", "scope_id": "s", "ad_id": "ad_46",
                            "delivery_date": "2026-08-01", "spend_usd": 60}],
            "ads": [{"ad_id": "ad_46"}],
            "outcomes": [{"report_id": "zero-report", "delivery_id": "d", "event": "download",
                          "stage": "outcome", "count": 0, "reported_on": "2026-08-19", "settles_on": None}],
            "secondary_reports": [{"report_id": "sec", "delivery_id": "d", "metric": "failed_delivery_rate",
                                   "numerator": 2, "denominator": 100, "window_days": 3,
                                   "reported_on": "2026-08-19", "settles_on": None}],
            "video_segments": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        self.assertEqual(result["recommendations"][0]["ad_variant_id"], "ad_46")
        self.assertIn("zero qualifying outcomes", result["recommendations"][0]["proposed_change"])
        self.assertEqual(result["comparisons"][0]["status"], "proposed")
        self.assertEqual(result["evidence_refs"][0]["source_id"], "zero-report")

    def test_storefront_artwork_clearance_is_respected(self):
        request = {
            "as_of": "2026-05-22",
            "question": "Check the signed storefront artwork clearance for the next booking.",
        }
        evidence = {
            "ads": [{"ad_id": "ad_71"}, {"ad_id": "ad_167"}],
            "deliveries": [],
            "video_segments": [],
            "limits": [
                {"limit_id": "limit_71", "ad_id": "ad_71", "effective_on": "2026-05-21",
                 "reported_on": "2026-05-21", "reason": "Only cleared render is the top 76% of its height; caption and CTA unchanged."},
                {"limit_id": "limit_167", "ad_id": "ad_167", "effective_on": "2026-05-21",
                 "reported_on": "2026-05-21", "reason": "Only cleared render is the top 76% of its height; caption and CTA unchanged."},
            ],
        }
        result = CreativeEngine(evidence, request).recommend()
        self.assertEqual({r["ad_variant_id"] for r in result["recommendations"]}, {"ad_71", "ad_167"})
        self.assertTrue(all("top 76%" in r["proposed_change"] for r in result["recommendations"]))

    def test_storefront_clearance_uses_the_percentage_in_the_active_signed_limit(self):
        request = {
            "as_of": "2026-05-22",
            "question": "Check the signed storefront artwork clearance for the next booking.",
        }
        evidence = {
            "ads": [{"ad_id": "ad_1"}],
            "deliveries": [],
            "video_segments": [],
            "limits": [{
                "limit_id": "limit_dynamic",
                "ad_id": "ad_1",
                "effective_on": "2026-05-21",
                "reported_on": "2026-05-21",
                "reason": "Only cleared render is the top 62% of its height; supplied caption and CTA unchanged.",
            }],
        }
        result = CreativeEngine(evidence, request).recommend()
        recommendation = result["recommendations"][0]
        self.assertEqual(recommendation["reference"], "top 62% of image height")
        self.assertIn("top 62% of its height", recommendation["proposed_change"])
        self.assertIn("supplied caption and CTA unchanged", result["evidence_refs"][0]["detail"])

    def test_does_not_invent_a_video_recommendation_without_segments(self):
        request = {
            "as_of": "2026-06-15",
            "question": "Suggest a video opening.",
            "objective": "cost_per_outcome",
            "secondary_metric": "return_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "8",
        }
        evidence = {"deliveries": [], "ads": [], "video_segments": []}
        result = CreativeEngine(evidence, request).recommend()
        self.assertEqual(result["recommendations"], [])
        self.assertEqual(result["comparisons"], [])


if __name__ == "__main__":
    unittest.main()
