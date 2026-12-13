"""Synthetic unit tests for as-of spend and capacity constraints."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))

from constraint_engine import AllocationLedger, ConstraintEngine


class ConstraintEngineTests(unittest.TestCase):
    def setUp(self):
        self.evidence = {
            "limits": [
                {"limit_id": "limit_old", "scope_id": "scope_1", "ad_id": "ad_1",
                 "max_spend_usd": 50, "remaining_capacity": 10,
                 "effective_on": "2026-01-01", "reported_on": "2026-01-02",
                 "reason": "signed cap"},
                {"limit_id": "limit_future", "scope_id": "scope_1", "ad_id": "ad_1",
                 "max_spend_usd": 0, "remaining_capacity": 0,
                 "effective_on": "2026-12-11", "reported_on": "2026-12-11",
                 "reason": "future stop"},
            ]
        }
        self.scope = {"scope_id": "scope_1", "eligible": 1, "max_spend_usd": 100}

    def test_future_limit_does_not_leak_before_as_of(self):
        engine = ConstraintEngine(self.evidence, "2026-12-10")
        limit = engine.candidate_limit("ad_1", self.scope)
        self.assertTrue(limit["eligible"])
        self.assertEqual(limit["max_allocation_usd"], 50)
        self.assertEqual(limit["ad_limit_id"], "limit_old")

    def test_zero_remaining_capacity_blocks_candidate(self):
        evidence = {"limits": [{
            "limit_id": "limit_zero", "scope_id": "scope_1", "ad_id": "ad_1",
            "max_spend_usd": 100, "remaining_capacity": 0,
            "effective_on": "2026-12-01", "reported_on": "2026-12-02",
            "reason": "no remaining eligible appointments",
        }]}
        limit = ConstraintEngine(evidence, "2026-12-10").candidate_limit("ad_1", self.scope)
        self.assertFalse(limit["eligible"])
        self.assertEqual(limit["max_allocation_usd"], 0)

    def test_explicit_shared_cap_is_effective_dated_and_cross_ad(self):
        request = {
            "question": (
                "The shared cap covers ad_135 and ad_136 together. "
                "The shared cap published and effective on 2026-09-29 was $133. "
                "The shared cap published and effective on 2026-10-05 is $110."
            )
        }
        engine = ConstraintEngine({"limits": []}, "2026-10-06", request)
        scope_a = {"scope_id": "s1", "eligible": 1, "max_spend_usd": 125}
        scope_b = {"scope_id": "s2", "eligible": 1, "max_spend_usd": 125}
        cap_a = engine.candidate_limit("ad_135", scope_a)
        cap_b = engine.candidate_limit("ad_136", scope_b)
        ledger = AllocationLedger(125)
        a = ledger.allocate({"ad_variant_id": "ad_135", "scope_id": "s1", "eligible": True, "limits": cap_a}, 80)
        b = ledger.allocate({"ad_variant_id": "ad_136", "scope_id": "s2", "eligible": True, "limits": cap_b}, 80)
        self.assertEqual((a, b), (80, 30))
        self.assertEqual(ledger.remaining_budget, 15)

    def test_future_shared_cap_does_not_leak(self):
        request = {
            "question": (
                "The shared cap covers ad_135 and ad_136 together. "
                "The shared cap published and effective on 2026-10-05 was $110. "
                "The shared cap published and effective on 2026-10-10 was $50."
            )
        }
        engine = ConstraintEngine({"limits": []}, "2026-10-06", request)
        caps = engine.candidate_limit("ad_135", self.scope)["shared_caps"]
        self.assertEqual(caps[0]["max_spend_usd"], 110)


    def test_signed_white_sku_clearance_blocks_black_shoe_variant(self):
        evidence = {"limits": [
            {"limit_id": "white-clearance", "scope_id": "scope_1", "ad_id": "ad_218",
             "max_spend_usd": 125, "effective_on": "2026-09-24", "reported_on": "2026-09-24",
             "reason": "Signed trafficking handoff. The white SKU display is the only approved presentation for this placement. The still must visibly show a light upper and contrasting Swoosh."},
            {"limit_id": "white-clearance-ok", "scope_id": "scope_1", "ad_id": "ad_219",
             "max_spend_usd": 125, "effective_on": "2026-09-24", "reported_on": "2026-09-24",
             "reason": "Signed trafficking handoff. The white SKU display is the only approved presentation for this placement. The still must visibly show a light upper and contrasting Swoosh."},
        ]}
        engine = ConstraintEngine(evidence, "2026-09-25")
        blocked = engine.candidate_limit("ad_218", self.scope)
        allowed = engine.candidate_limit("ad_219", self.scope)
        self.assertFalse(blocked["eligible"])
        self.assertIn("signed_visual_clearance_failed", blocked["blocked_reason"])
        self.assertTrue(allowed["eligible"])

    def test_signed_dark_device_clearance_blocks_silver_render(self):
        evidence = {"limits": [
            {"limit_id": "dark-clearance", "scope_id": "scope_1", "ad_id": "ad_214",
             "max_spend_usd": 155, "effective_on": "2026-11-05", "reported_on": "2026-11-05",
             "reason": "Signed handoff. The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation."},
            {"limit_id": "silver-not-approved", "scope_id": "scope_1", "ad_id": "ad_215",
             "max_spend_usd": 155, "effective_on": "2026-11-05", "reported_on": "2026-11-05",
             "reason": "Signed handoff. The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation."},
        ]}
        engine = ConstraintEngine(evidence, "2026-11-06")
        allowed = engine.candidate_limit("ad_214", self.scope)
        blocked = engine.candidate_limit("ad_215", self.scope)
        self.assertTrue(allowed["eligible"])
        self.assertFalse(blocked["eligible"])
        self.assertIn("dark device hero", blocked["blocked_reason"])

    def test_future_signed_visual_clearance_does_not_block_before_effective_date(self):
        evidence = {"limits": [{
            "limit_id": "future-dark-clearance", "scope_id": "scope_1", "ad_id": "ad_215",
            "max_spend_usd": 155, "effective_on": "2026-11-05", "reported_on": "2026-11-05",
            "reason": "Signed handoff. The dark device hero is the version cleared under this display inventory. A silver-device front-and-back render is not approved for this reservation.",
        }]}
        engine = ConstraintEngine(evidence, "2026-11-04")
        self.assertTrue(engine.candidate_limit("ad_215", self.scope)["eligible"])


    def test_explicit_placement_cue_allows_matching_ad_and_blocks_other(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_64", "ad_copy": "New to the DraftKings fantasy app? See what the first session looks like.", "cta": "Learn More", "media_path": "media/draftkings/football-season-app.jpg"},
                {"ad_id": "ad_63", "ad_copy": "Battle Royale is back. Pick your players.", "cta": "Play Now", "media_path": "media/draftkings/battle-royale.jpg"},
            ],
        }
        request = {
            "question": "Placement approval requires the shipped creative to use football-season first-app-session explainer.",
        }
        engine = ConstraintEngine(evidence, "2026-03-14", request)
        self.assertTrue(engine.candidate_limit("ad_64", self.scope)["eligible"])
        blocked = engine.candidate_limit("ad_63", self.scope)
        self.assertFalse(blocked["eligible"])
        self.assertIn("placement_creative_requirement_not_met", blocked["blocked_reason"])

    def test_explicit_no_checklist_cue_blocks_checklist_asset(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_58", "ad_copy": "Schedule a test post. Open on the calendar.", "cta": "Open Calendar"},
                {"ad_id": "ad_59", "ad_copy": "Schedule a test post. Open on scheduled post preview. Scheduling checklist.", "cta": "Open Preview"},
            ],
        }
        request = {
            "question": "Placement approval requires the shipped creative to use calendar-first text proof with no checklist.",
        }
        engine = ConstraintEngine(evidence, "2026-05-12", request)
        self.assertTrue(engine.candidate_limit("ad_58", self.scope)["eligible"])
        blocked = engine.candidate_limit("ad_59", self.scope)
        self.assertFalse(blocked["eligible"])
        self.assertIn("no checklist", blocked["blocked_reason"])

    def test_panchvati_request_blocks_other_store_address_without_limit_row(self):
        evidence = {"ads": [
            {"ad_id": "ad_71", "ad_copy": "Panchvati, Nashik parlour", "cta": "Visit"},
            {"ad_id": "ad_72", "ad_copy": "Parbhani parlour", "cta": "Visit"},
        ]}
        request = {"question": "Use the Panchvati, Nashik storefront image or an image that displays no other store address."}
        engine = ConstraintEngine(evidence, "2026-05-22", request)
        self.assertTrue(engine.candidate_limit("ad_71", self.scope)["eligible"])
        blocked = engine.candidate_limit("ad_72", self.scope)
        self.assertFalse(blocked["eligible"])
        self.assertIn("signed_location_clearance_failed", blocked["blocked_reason"])

    def test_signed_chagee_single_cup_rule_blocks_two_drink_matcha_asset(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_101", "ad_copy": "Da Hong Pao and Matcha Tiramisu", "cta": "Order"},
                {"ad_id": "ad_102", "ad_copy": "Da Hong Pao with Cap", "cta": "Order"},
            ],
            "limits": [
                {"limit_id": "chagee", "scope_id": "scope_1", "ad_id": "ad_101",
                 "max_spend_usd": 100, "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "Signed placement handoff: Da Hong Pao with Cap only. Use a single served cocoa-topped cup. An ingredient inset is fine. Two served drinks or any matcha hero are outside the placement."},
                {"limit_id": "chagee-ok", "scope_id": "scope_1", "ad_id": "ad_102",
                 "max_spend_usd": 100, "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "Signed placement handoff: Da Hong Pao with Cap only. Use a single served cocoa-topped cup. An ingredient inset is fine. Two served drinks or any matcha hero are outside the placement."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-07-24")
        self.assertFalse(engine.candidate_limit("ad_101", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_102", self.scope)["eligible"])


    def test_signed_ramp_artwork_and_cta_require_ownership_breakdown_learn_more(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_54", "cta": "Learn More"},
                {"ad_id": "ad_55", "cta": "Request a demo"},
            ],
            "limits": [
                {"limit_id": "ramp", "scope_id": "scope_1", "ad_id": "ad_54",
                 "max_spend_usd": 100, "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                 "reason": "Signed placement approval: Artwork must show a team, project or key-level ownership breakdown. Keep the low-commitment Learn More action."},
                {"limit_id": "ramp2", "scope_id": "scope_1", "ad_id": "ad_55",
                 "max_spend_usd": 100, "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                 "reason": "Signed placement approval: Artwork must show a team, project or key-level ownership breakdown. Keep the low-commitment Learn More action."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-01-15")
        self.assertTrue(engine.candidate_limit("ad_54", self.scope)["eligible"])
        blocked = engine.candidate_limit("ad_55", self.scope)
        self.assertFalse(blocked["eligible"])
        self.assertIn("signed_visual_clearance_failed", blocked["blocked_reason"])

    def test_signed_renault_trim_clearance_blocks_generic_kangoo_artwork(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_75", "cta": "Learn More"},
                {"ad_id": "ad_76", "cta": "Book Now"},
            ],
            "limits": [
                {"limit_id": "renault", "scope_id": "scope_1", "ad_id": "ad_75",
                 "max_spend_usd": 100, "effective_on": "2026-04-23", "reported_on": "2026-04-23",
                 "reason": "Signed dealer handoff: artwork must show the exact E-Tech Electric trim in the artwork itself. A caption alone does not establish trim. Keep the participating-dealer invitation."},
                {"limit_id": "renault2", "scope_id": "scope_1", "ad_id": "ad_76",
                 "max_spend_usd": 100, "effective_on": "2026-04-23", "reported_on": "2026-04-23",
                 "reason": "Signed dealer handoff: artwork must show the exact E-Tech Electric trim in the artwork itself. A caption alone does not establish trim. Keep the participating-dealer invitation."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-04-24")
        self.assertFalse(engine.candidate_limit("ad_75", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_76", self.scope)["eligible"])


    def test_signed_postman_handoff_blocks_financial_services_cover(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_210"},
                {"ad_id": "ad_211"},
            ],
            "limits": [
                {"limit_id": "postman", "scope_id": "scope_1", "ad_id": "ad_210",
                 "max_spend_usd": 140, "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                 "reason": "Signed trafficking handoff. Use the general engineering PDF this flight. The visible cover must be the general edition, with no 'for Financial Services' label."},
                {"limit_id": "postman2", "scope_id": "scope_1", "ad_id": "ad_211",
                 "max_spend_usd": 140, "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                 "reason": "Signed trafficking handoff. Use the general engineering PDF this flight. The visible cover must be the general edition, with no 'for Financial Services' label."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-02-20")
        self.assertFalse(engine.candidate_limit("ad_210", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_211", self.scope)["eligible"])

    def test_signed_ikea_model_check_handoff_blocks_demonstration_tilt(self):
        evidence = {
            "ads": [{"ad_id": "ad_212"}, {"ad_id": "ad_213"}],
            "limits": [
                {"limit_id": "ikea", "scope_id": "scope_1", "ad_id": "ad_212",
                 "max_spend_usd": 120, "effective_on": "2026-01-28", "reported_on": "2026-01-28",
                 "reason": "Signed trafficking handoff. The model-check education slot needs the written anchoring safety headline and model-check caption. Do not ship the demonstration-only tilt visual in this slot."},
                {"limit_id": "ikea2", "scope_id": "scope_1", "ad_id": "ad_213",
                 "max_spend_usd": 120, "effective_on": "2026-01-28", "reported_on": "2026-01-28",
                 "reason": "Signed trafficking handoff. The model-check education slot needs the written anchoring safety headline and model-check caption. Do not ship the demonstration-only tilt visual in this slot."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-01-29")
        self.assertFalse(engine.candidate_limit("ad_212", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_213", self.scope)["eligible"])

    def test_signed_dailyobjects_handoff_requires_single_handheld_render(self):
        evidence = {
            "ads": [{"ad_id": "ad_33"}, {"ad_id": "ad_34"}],
            "limits": [
                {"limit_id": "dailyobjects", "scope_id": "scope_1", "ad_id": "ad_33",
                 "max_spend_usd": 150, "effective_on": "2026-05-14", "reported_on": "2026-05-14",
                 "reason": "Signed handoff. The paid unit accepts exactly one image. Show a real hand holding the dark-red case and keep the visible camera cutout. The cover showing multiple colorways is not the accepted render."},
                {"limit_id": "dailyobjects2", "scope_id": "scope_1", "ad_id": "ad_34",
                 "max_spend_usd": 150, "effective_on": "2026-05-14", "reported_on": "2026-05-14",
                 "reason": "Signed handoff. The paid unit accepts exactly one image. Show a real hand holding the dark-red case and keep the visible camera cutout. The cover showing multiple colorways is not the accepted render."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-05-15")
        self.assertFalse(engine.candidate_limit("ad_33", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_34", self.scope)["eligible"])

    def test_chagee_current_matcha_slot_requires_both_matcha_presentations(self):
        evidence = {
            "ads": [{"ad_id": "ad_101"}, {"ad_id": "ad_102"}],
            "limits": [
                {"limit_id": "chagee", "scope_id": "scope_1", "ad_id": "ad_101",
                 "max_spend_usd": 135, "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "The current pickup card must show both matcha presentations together, including the green-topped cup. Single-serve oolong artwork is excluded from this placement."},
                {"limit_id": "chagee2", "scope_id": "scope_1", "ad_id": "ad_102",
                 "max_spend_usd": 135, "effective_on": "2026-07-23", "reported_on": "2026-07-23",
                 "reason": "The current pickup card must show both matcha presentations together, including the green-topped cup. Single-serve oolong artwork is excluded from this placement."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-07-24")
        self.assertTrue(engine.candidate_limit("ad_101", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_102", self.scope)["eligible"])

    def test_redbull_weekend_and_festive_cues_select_distinct_video_ads(self):
        evidence = {"ads": [
            {"ad_id": "ad_67", "ad_copy": "Getting together over the holidays? Look for the featured Red Bull multipack at a participating retailer."},
            {"ad_id": "ad_68", "ad_copy": "Picking up drinks for the weekend? Check whether the featured Red Bull multipack is available from your retailer."},
            {"ad_id": "ad_70", "ad_copy": "A season full of plans? Red Bull gives you wiiings."},
        ]}
        weekend = ConstraintEngine(
            evidence, "2026-12-18",
            {"question": "Placement approval requires the shipped creative to use weekend retailer availability multipack video."},
        )
        festive = ConstraintEngine(
            evidence, "2026-12-18",
            {"question": "Placement approval requires the shipped creative to use festive get-together multipack video."},
        )
        self.assertFalse(weekend.candidate_limit("ad_67", self.scope)["eligible"])
        self.assertTrue(weekend.candidate_limit("ad_68", self.scope)["eligible"])
        self.assertTrue(festive.candidate_limit("ad_67", self.scope)["eligible"])
        self.assertFalse(festive.candidate_limit("ad_68", self.scope)["eligible"])

    def test_renault_consideration_slot_requires_learn_more_and_e_tech_caption(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_75", "cta": "Learn More", "ad_copy": "Could the Kangoo E-Tech electric work for your next route?"},
                {"ad_id": "ad_76", "cta": "Book Now", "ad_copy": "Run a small fleet? Book a Kangoo E-Tech electric test drive."},
            ],
            "limits": [
                {"limit_id": "renault-consideration", "scope_id": "scope_1", "ad_id": "ad_75",
                 "max_spend_usd": 100, "effective_on": "2026-04-23", "reported_on": "2026-04-23",
                 "reason": "The consideration page uses Learn More and needs the caption to ask how the exact electric trim fits a route. The picture may carry the generic Kangoo Van title."},
                {"limit_id": "renault-consideration2", "scope_id": "scope_1", "ad_id": "ad_76",
                 "max_spend_usd": 100, "effective_on": "2026-04-23", "reported_on": "2026-04-23",
                 "reason": "The consideration page uses Learn More and needs the caption to ask how the exact electric trim fits a route. The picture may carry the generic Kangoo Van title."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-04-24")
        self.assertTrue(engine.candidate_limit("ad_75", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_76", self.scope)["eligible"])


    def test_scope_signed_provider_monitoring_rule_blocks_unlisted_ownership_ad(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_161", "cta": "See Details"},
                {"ad_id": "ad_54", "cta": "Learn More"},
                {"ad_id": "ad_55", "cta": "Request a demo"},
            ],
            "limits": [
                {"limit_id": "provider-scope", "scope_id": "scope_1", "ad_id": "ad_55",
                 "max_spend_usd": 100, "effective_on": "2026-01-14", "reported_on": "2026-01-14",
                 "reason": "Provider-monitoring follow-up only. The artwork must explicitly use provider and model as the dimensions for tracing AI spend. The reserved destination requires Request a demo."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-01-15")
        self.assertFalse(engine.candidate_limit("ad_161", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_54", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_55", self.scope)["eligible"])

    def test_bose_quietcomfort_placement_blocks_open_ear_variant(self):
        evidence = {"ads": [
            {"ad_id": "ad_123", "ad_copy": "Bose Coastal Collection open-ear earbuds"},
            {"ad_id": "ad_124", "ad_copy": "Bose QuietComfort Coastal Collection headphones"},
        ]}
        request = {"question": "Placement approval requires the shipped creative to use QuietComfort Coastal Collection headphones creative."}
        engine = ConstraintEngine(evidence, "2026-06-01", request)
        self.assertFalse(engine.candidate_limit("ad_123", self.scope)["eligible"])
        self.assertTrue(engine.candidate_limit("ad_124", self.scope)["eligible"])

    def test_caption_only_starbucks_handoff_blocks_video_and_allows_copy_only(self):
        evidence = {
            "ads": [
                {"ad_id": "ad_12", "ad_copy": "On a tight break? Order in the Starbucks app and choose a pickup time at a participating store.", "cta": "Install Now", "media_path": ""},
                {"ad_id": "ad_13", "ad_copy": "On a tight break? Order in the Starbucks app and choose a pickup time at a participating store.", "cta": "Install Now", "media_path": "media/starbucks/scheduled-pickup.mp4"},
            ],
            "limits": [
                {"limit_id": "caption-only", "scope_id": "scope_1", "ad_id": "ad_12",
                 "max_spend_usd": 130, "effective_on": "2026-06-03", "reported_on": "2026-06-03",
                 "reason": "Inventory confirmed a caption-only placement. Show the pickup-time promise in copy with Install Now and send no attached image or video."},
                {"limit_id": "caption-only-2", "scope_id": "scope_1", "ad_id": "ad_13",
                 "max_spend_usd": 130, "effective_on": "2026-06-03", "reported_on": "2026-06-03",
                 "reason": "Inventory confirmed a caption-only placement. Show the pickup-time promise in copy with Install Now and send no attached image or video."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-06-04")
        self.assertTrue(engine.candidate_limit("ad_12", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_13", self.scope)["eligible"])

    def test_gift_focused_cozy_cottage_cue_allows_only_matching_video(self):
        evidence = {"ads": [
            {"ad_id": "ad_50", "ad_copy": "Shopping for a Calico Critters fan? Take a closer look at the Cozy Cottage playset and check delivery before you order."},
            {"ad_id": "ad_51", "ad_copy": "Set the scene for a new story with the Calico Critters Country Home playset."},
        ]}
        request = {"question": "Placement approval requires the shipped creative to use Cozy Cottage unboxing or gift-focused copy."}
        engine = ConstraintEngine(evidence, "2026-12-18", request)
        self.assertTrue(engine.candidate_limit("ad_50", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_51", self.scope)["eligible"])


    def test_latest_postman_financial_services_handoff_blocks_general_cover(self):
        evidence = {
            "ads": [{"ad_id": "ad_210"}, {"ad_id": "ad_211"}],
            "limits": [
                {"limit_id": "old-general-210", "scope_id": "scope_1", "ad_id": "ad_210",
                 "max_spend_usd": 140, "effective_on": "2026-02-17", "reported_on": "2026-02-17",
                 "reason": "Preliminary slot spec. Use the general engineering PDF this flight."},
                {"limit_id": "signed-finserv-210", "scope_id": "scope_1", "ad_id": "ad_210",
                 "max_spend_usd": 140, "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                 "reason": "Signed trafficking handoff. The sponsor has cleared only the financial-services PDF and its matching cover."},
                {"limit_id": "old-general-211", "scope_id": "scope_1", "ad_id": "ad_211",
                 "max_spend_usd": 140, "effective_on": "2026-02-17", "reported_on": "2026-02-17",
                 "reason": "Preliminary slot spec. Use the general engineering PDF this flight."},
                {"limit_id": "signed-finserv-211", "scope_id": "scope_1", "ad_id": "ad_211",
                 "max_spend_usd": 140, "effective_on": "2026-02-19", "reported_on": "2026-02-19",
                 "reason": "Signed trafficking handoff. The sponsor has cleared only the financial-services PDF and its matching cover."},
                {"limit_id": "future-general", "scope_id": "scope_1", "ad_id": "ad_210",
                 "max_spend_usd": 140, "effective_on": "2026-02-21", "reported_on": "2026-02-21",
                 "reason": "Next booking proposal. Use the general engineering PDF this flight."},
            ],
        }
        engine = ConstraintEngine(evidence, "2026-02-20")
        self.assertTrue(engine.candidate_limit("ad_210", self.scope)["eligible"])
        self.assertFalse(engine.candidate_limit("ad_211", self.scope)["eligible"])

    def test_ledger_enforces_shared_scope_and_pair_caps(self):
        engine = ConstraintEngine(self.evidence, "2026-12-10")
        limits_a = engine.candidate_limit("ad_1", self.scope)
        limits_b = engine.candidate_limit("ad_2", self.scope)
        ledger = AllocationLedger(120)
        first = ledger.allocate({
            "ad_variant_id": "ad_1", "scope_id": "scope_1", "eligible": True,
            "limits": limits_a,
        }, 40)
        second = ledger.allocate({
            "ad_variant_id": "ad_1", "scope_id": "scope_1", "eligible": True,
            "limits": limits_a,
        }, 40)
        third = ledger.allocate({
            "ad_variant_id": "ad_2", "scope_id": "scope_1", "eligible": True,
            "limits": limits_b,
        }, 80)
        self.assertEqual((first, second, third), (40, 10, 50))
        self.assertEqual(ledger.remaining_budget, 20)


if __name__ == "__main__":
    unittest.main()
