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
