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
