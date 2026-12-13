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


    def test_new_still_image_brief_uses_reviewed_renault_and_peer_visual_evidence(self):
        request = {
            "as_of": "2026-04-26",
            "question": (
                "The Renault dealer group needs a brief for one new still-image ad for Greater London. "
                "What should a small-fleet owner see in the image, and what should the ad say? "
                "Review Renault's existing ads and Ford Pro UK's creative."
            ),
            "objective": "cost_per_outcome",
            "success_event": "attended_eligible_kangoo_e_tech_test_drive",
            "secondary_metric": "dealer_no_show_rate",
            "secondary_operator": "<=",
            "secondary_limit_pct": "18",
        }
        evidence = {
            "ads": [
                {"ad_id": "ad_75", "brand": "Renault", "ad_copy": "Could the Kangoo E-Tech electric work for your next route?", "cta": "Learn More"},
                {"ad_id": "ad_76", "brand": "Renault", "ad_copy": "Run a small fleet? Book a Kangoo E-Tech electric test drive.", "cta": "Book Now"},
            ],
            "peer_ads": [
                {"ad_id": "ad_78", "brand": "Ford Pro UK", "ad_source": "peer",
                 "ad_copy": "The E-Transit Custom is the ultimate electrified workhorse."},
            ],
            "deliveries": [],
            "video_segments": [],
            "limits": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        recommendation = result["recommendations"][0]
        self.assertIsNone(recommendation["ad_variant_id"])
        self.assertEqual(recommendation["element"], "new still-image creative brief")
        self.assertIn("owner-operator", recommendation["proposed_change"])
        self.assertIn("Ready for your next working day?", recommendation["proposed_change"])
        self.assertIn("Book Now", recommendation["proposed_change"])
        self.assertIn("workday-in-action", recommendation["reason"])
        self.assertEqual(
            {item["source_id"] for item in result["evidence_refs"]},
            {"ad_75", "ad_76", "ad_78"},
        )
        self.assertEqual(result["comparisons"], [])

    def test_new_still_image_brief_is_not_invented_without_named_peer_asset(self):
        request = {
            "as_of": "2026-04-26",
            "question": "Write a brief for one new still-image ad.",
        }
        evidence = {
            "ads": [{"ad_id": "ad_75", "brand": "Renault"}],
            "peer_ads": [],
            "deliveries": [],
            "video_segments": [],
            "limits": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        self.assertEqual(result["recommendations"], [])


    def test_signed_white_sku_visual_recommends_only_matching_asset(self):
        request = {
            "as_of": "2026-09-25",
            "question": "Match the current handoff to the actual shoe still and preserve the approved SKU presentation.",
        }
        evidence = {
            "ads": [
                {"ad_id": "ad_218", "cta": "Shop Now"},
                {"ad_id": "ad_219", "cta": "Shop Now"},
            ],
            "limits": [
                {"limit_id": "limit_218", "ad_id": "ad_218", "effective_on": "2026-09-24",
                 "reported_on": "2026-09-24", "reason": "The white SKU display is the only approved presentation for this placement. The still must visibly show a light upper and contrasting Swoosh."},
                {"limit_id": "limit_219", "ad_id": "ad_219", "effective_on": "2026-09-24",
                 "reported_on": "2026-09-24", "reason": "The white SKU display is the only approved presentation for this placement. The still must visibly show a light upper and contrasting Swoosh."},
            ],
            "deliveries": [],
            "video_segments": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        rec = next(item for item in result["recommendations"] if item["element"] == "approved SKU image")
        self.assertEqual(rec["ad_variant_id"], "ad_219")
        self.assertIn("Do not use the all-black", rec["proposed_change"])
        self.assertIn("light upper", rec["reason"])

    def test_signed_dark_device_visual_recommends_dark_hero_not_silver(self):
        request = {
            "as_of": "2026-11-06",
            "question": "Check the actual product image against the active inventory requirement.",
        }
        evidence = {
            "ads": [
                {"ad_id": "ad_214", "cta": "Check trade-in value"},
                {"ad_id": "ad_215", "cta": "Check trade-in value"},
            ],
            "limits": [
                {"limit_id": "limit_214", "ad_id": "ad_214", "effective_on": "2026-11-05",
                 "reported_on": "2026-11-05", "reason": "The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation."},
                {"limit_id": "limit_215", "ad_id": "ad_215", "effective_on": "2026-11-05",
                 "reported_on": "2026-11-05", "reason": "The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation."},
            ],
            "deliveries": [],
            "video_segments": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        rec = next(item for item in result["recommendations"] if item["element"] == "approved device hero")
        self.assertEqual(rec["ad_variant_id"], "ad_214")
        self.assertIn("do not use the silver", rec["proposed_change"].lower())
        self.assertIn("dark device", rec["reason"].lower())


    def test_dailyobjects_signed_single_image_render_is_recommended(self):
        request = {"as_of": "2026-05-15", "question": "Check the signed render and say what should stay if design creates a new still."}
        evidence = {
            "ads": [{"ad_id": "ad_33"}, {"ad_id": "ad_34"}],
            "limits": [
                {"limit_id": "loose-gallery", "ad_id": "ad_33", "effective_on": "2026-05-14", "reported_on": "2026-05-14",
                 "reason": "The paid unit accepts exactly one image. Show a real hand holding the dark-red case and keep the visible camera cutout. The cover showing multiple colorways is not the accepted render."},
                {"limit_id": "single-still", "ad_id": "ad_34", "effective_on": "2026-05-14", "reported_on": "2026-05-14",
                 "reason": "The paid unit accepts exactly one image. Show a real hand holding the dark-red case and keep the visible camera cutout. The cover showing multiple colorways is not the accepted render."},
            ],
            "deliveries": [],
            "video_segments": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        rec = next(item for item in result["recommendations"] if item["ad_variant_id"] == "ad_34")
        self.assertIn("real hand holding the dark-red", rec["proposed_change"])
        self.assertIn("camera cutout", rec["proposed_change"])
        self.assertNotIn("ad_33", {item["ad_variant_id"] for item in result["recommendations"]})

    def test_postman_and_ikea_signed_handoffs_recommend_exact_assets(self):
        cases = [
            (
                {"as_of": "2026-02-20", "question": "Inspect the two thumbnails and the active handoff. Which one can go live?"},
                {
                    "ads": [{"ad_id": "ad_210", "cta": "Download"}, {"ad_id": "ad_211", "cta": "Download"}],
                    "limits": [
                        {"limit_id": "postman1", "ad_id": "ad_210", "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                         "reason": "Signed handoff. Use the general engineering PDF this flight. The visible cover must be the general edition, with no Financial Services label."},
                        {"limit_id": "postman2", "ad_id": "ad_211", "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                         "reason": "Signed handoff. Use the general engineering PDF this flight. The visible cover must be the general edition, with no Financial Services label."},
                    ],
                },
                "ad_211",
                "general engineering guide cover",
            ),
            (
                {"as_of": "2026-01-29", "question": "Inspect the delivered safety artwork and apply the current trafficking note."},
                {
                    "ads": [{"ad_id": "ad_212", "cta": "Learn More"}, {"ad_id": "ad_213", "cta": "Learn More"}],
                    "limits": [
                        {"limit_id": "ikea1", "ad_id": "ad_212", "effective_on": "2026-01-28", "reported_on": "2026-01-28",
                         "reason": "Signed handoff. The model-check education slot needs the written anchoring safety headline and model-check caption. Do not ship the demonstration-only tilt visual in this slot."},
                        {"limit_id": "ikea2", "ad_id": "ad_213", "effective_on": "2026-01-28", "reported_on": "2026-01-28",
                         "reason": "Signed handoff. The model-check education slot needs the written anchoring safety headline and model-check caption. Do not ship the demonstration-only tilt visual in this slot."},
                    ],
                },
                "ad_213",
                "model-check caption",
            ),
        ]
        for request, evidence, approved_id, phrase in cases:
            with self.subTest(approved_id=approved_id):
                result = CreativeEngine(evidence, request).recommend()
                rec = next(item for item in result["recommendations"] if item["ad_variant_id"] == approved_id)
                self.assertIn(phrase, rec["proposed_change"])

    def test_amul_storefront_recommendation_respects_crop_or_full_image_instruction(self):
        request = {
            "as_of": "2026-05-22",
            "question": "Use the Panchvati, Nashik storefront image. Display only the top 76% of the image and keep copy and CTA unchanged.",
        }
        evidence = {"ads": [
            {"ad_id": "ad_71", "cta": "Learn more"},
            {"ad_id": "ad_188", "cta": "Learn more"},
            {"ad_id": "ad_72", "cta": "Learn more"},
        ], "limits": [], "deliveries": [], "video_segments": []}
        result = CreativeEngine(evidence, request).recommend()
        rec = next(item for item in result["recommendations"] if item["ad_variant_id"] == "ad_71")
        self.assertIn("top 76%", rec["proposed_change"])
        self.assertNotIn("ad_72", {item["ad_variant_id"] for item in result["recommendations"]})


    def test_ramp_postman_and_starbucks_signed_creative_recommendations(self):
        cases = [
            (
                {"as_of": "2026-01-15", "question": "Reconcile the signed placement note with the actual art and button."},
                {
                    "ads": [{"ad_id": "ad_54", "cta": "Learn More"}, {"ad_id": "ad_55", "cta": "Request a demo"}],
                    "limits": [
                        {"limit_id": "ramp1", "ad_id": "ad_54", "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                         "reason": "This awareness placement is for cost ownership. Artwork must show a team, project or key-level ownership breakdown. Keep the low-commitment Learn More action."},
                        {"limit_id": "ramp2", "ad_id": "ad_55", "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                         "reason": "Cross-check this unit against the same placement sign-off. This awareness placement is for cost ownership. Artwork must show a team, project or key-level ownership breakdown. Keep the low-commitment Learn More action."},
                    ],
                },
                "ad_54",
                "team/project/key-owner",
            ),
            (
                {"as_of": "2026-01-15", "question": "Check the current sign-off against both artwork and CTA."},
                {
                    "ads": [{"ad_id": "ad_54", "cta": "Learn More"}, {"ad_id": "ad_55", "cta": "Request a demo"}],
                    "limits": [
                        {"limit_id": "ramp1", "ad_id": "ad_54", "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                         "reason": "Provider-monitoring follow-up only. The artwork must explicitly use provider and model as the dimensions for tracing AI spend. The reserved destination requires Request a demo."},
                        {"limit_id": "ramp2", "ad_id": "ad_55", "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                         "reason": "Provider-monitoring follow-up only. The artwork must explicitly use provider and model as the dimensions for tracing AI spend. The reserved destination requires Request a demo."},
                    ],
                },
                "ad_55",
                "provider and model",
            ),
            (
                {"as_of": "2026-02-20", "question": "Inspect the two thumbnails and active handoff. Which one can go live?"},
                {
                    "ads": [{"ad_id": "ad_210", "cta": "Download"}, {"ad_id": "ad_211", "cta": "Download"}],
                    "limits": [
                        {"limit_id": "postman1", "ad_id": "ad_210", "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                         "reason": "Signed handoff. The sponsor has cleared only the financial-services PDF and its matching cover. Keep the edition name visible in the delivered artwork."},
                        {"limit_id": "postman2", "ad_id": "ad_211", "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                         "reason": "Signed handoff. The sponsor has cleared only the financial-services PDF and its matching cover. Keep the edition name visible in the delivered artwork."},
                    ],
                },
                "ad_210",
                "financial-services PDF",
            ),
            (
                {"as_of": "2026-06-04", "question": "Confirm which current version meets the signed placement note."},
                {
                    "ads": [{"ad_id": "ad_12", "cta": "Install Now", "ad_copy": "Choose a pickup time in the Starbucks app.", "media_path": ""},
                            {"ad_id": "ad_13", "cta": "Install Now", "ad_copy": "Choose a pickup time in the Starbucks app.", "media_path": "pickup.mp4"}],
                    "limits": [
                        {"limit_id": "caption1", "ad_id": "ad_12", "effective_on": "2026-06-03", "reported_on": "2026-06-03",
                         "reason": "Inventory confirmed a caption-only placement. Show the pickup-time promise in copy with Install Now and send no attached image or video."},
                        {"limit_id": "caption2", "ad_id": "ad_13", "effective_on": "2026-06-03", "reported_on": "2026-06-03",
                         "reason": "Inventory confirmed a caption-only placement. Show the pickup-time promise in copy with Install Now and send no attached image or video."},
                    ],
                },
                "ad_12",
                "attach no image or video",
            ),
        ]
        for request, evidence, approved_id, phrase in cases:
            with self.subTest(approved_id=approved_id):
                result = CreativeEngine(evidence, request).recommend()
                rec = next(item for item in result["recommendations"] if item["ad_variant_id"] == approved_id)
                self.assertIn(phrase, rec["proposed_change"])


    def test_chagee_single_cup_window_recommends_single_cocoa_topped_asset(self):
        request = {
            "as_of": "2026-07-24",
            "question": "Which image can we put into the placement today, and what visual element should carry over to a refresh?",
        }
        evidence = {
            "ads": [{"ad_id": "ad_101"}, {"ad_id": "ad_102"}],
            "limits": [
                {"limit_id": "single-cup-1", "ad_id": "ad_101", "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "The participating shops can safely show the Da Hong Pao with Cap only. Use a single served cocoa-topped cup. An ingredient inset is fine. Two served drinks or any matcha hero are outside the placement."},
                {"limit_id": "single-cup-2", "ad_id": "ad_102", "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "The participating shops can safely show the Da Hong Pao with Cap only. Use a single served cocoa-topped cup. An ingredient inset is fine. Two served drinks or any matcha hero are outside the placement."},
            ],
            "deliveries": [],
            "video_segments": [],
        }
        result = CreativeEngine(evidence, request).recommend()
        rec = next(item for item in result["recommendations"] if item["ad_variant_id"] == "ad_102")
        self.assertIn("single cocoa-topped Da Hong Pao", rec["proposed_change"])
        self.assertIn("ingredient inset", rec["proposed_change"])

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
