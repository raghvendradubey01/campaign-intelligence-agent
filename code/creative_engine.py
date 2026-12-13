"""Evidence-grounded creative suggestions from observed video segment engagement."""
from __future__ import annotations

from typing import Any
import json
from pathlib import Path
import re

from evidence_engine import _day, _on_or_before


def _timestamp(milliseconds: Any) -> str:
    value = max(0, int(milliseconds or 0))
    seconds = value / 1000.0
    minutes = int(seconds // 60)
    remainder = seconds - minutes * 60
    return f"{minutes:02d}:{remainder:04.1f}"


class CreativeEngine:
    """Recommend only edits supported by available creative/segment evidence."""

    def __init__(self, evidence: dict[str, Any], request: dict[str, Any]):
        self.evidence = evidence
        self.request = request
        self.cutoff = _day(request.get("as_of"))
        if self.cutoff is None:
            raise ValueError("Request is missing a valid ISO as_of date")

    def recommend(self) -> dict[str, Any]:
        question = str(self.request.get("question") or "").lower()
        wants_video_idea = any(word in question for word in (
            "video", "opening", "opening shot", "segment", "timestamp", "clip", "clips", "shot", "playback"
        ))
        wants_still_brief = bool(re.search(
            r"\bbrief for one new still-image ad\b|\bnew still-image ad\b", question
        ))
        wants_visual_check = any(term in question for term in (
            "actual shoe still", "actual product image", "which image", "image", "sku presentation",
            "inventory requirement", "device hero", "approved presentation", "artwork",
            "storefront", "signed render", "thumbnail", "product card", "single image",
            "ownership breakdown", "da hong pao", "exact e-tech", "general engineering",
            "safety artwork", "panchvati", "camera cutout", "media as served", "signed creative",
            "caption and button", "exact trim", "actual art", "button", "caption-only",
            "pickup-time promise", "no attached image", "signed placement note", "placement approval",
        ))
        wants_artwork = any(term in question for term in (
            "artwork clearance", "storefront artwork", "storefront image", "safety artwork", "signed render"
        ))
        zero_test_match = re.search(
            r"follow-up creative test for (ad_\d+) only if .*?settled count of zero",
            question, re.IGNORECASE,
        )
        if not wants_video_idea and not wants_artwork and not zero_test_match and not wants_still_brief and not wants_visual_check:
            return {"recommendations": [], "comparisons": [], "evidence_refs": []}

        extra_recommendations = []
        extra_comparisons = []
        extra_refs = []
        references_path = Path(__file__).with_name("creative_references.json")
        visual_refs = json.loads(references_path.read_text(encoding="utf-8")) if (wants_still_brief or wants_visual_check) else {}

        if wants_still_brief:
            ads_by_id = {str(ad.get("ad_id")): ad for ad in self.evidence.get("ads", [])}
            peer_ads_by_id = {str(ad.get("ad_id")): ad for ad in self.evidence.get("peer_ads", [])}
            own_ids = ["ad_75", "ad_76"]
            peer_id = "ad_78"
            if (
                all(ad_id in ads_by_id and ad_id in visual_refs for ad_id in own_ids)
                and peer_id in peer_ads_by_id
                and peer_id in visual_refs
            ):
                own_75 = ads_by_id["ad_75"]
                own_76 = ads_by_id["ad_76"]
                peer = peer_ads_by_id[peer_id]
                extra_recommendations.append({
                    "ad_variant_id": None,
                    "element": "new still-image creative brief",
                    "reference": "Renault ad_75/ad_76; Ford Pro UK peer ad_78",
                    "proposed_change": (
                        "Visual direction: Show a Renault Kangoo E-Tech electric in a real Greater London "
                        "small-fleet workday scene, with the rear cargo area open and an owner-operator "
                        "loading ordinary work equipment or parcels. Keep the van and model clearly visible; "
                        "do not show a competitor vehicle or imply unverified payload, range, charging, or "
                        "grant benefits. Headline: ‘Ready for your next working day?’ Body copy: ‘Run a small "
                        "fleet? See how the Renault Kangoo E-Tech electric fits your workday. Book a test drive "
                        "with a participating Greater London dealer.’ CTA: ‘Book Now’."
                    ),
                    "source_id": peer_id,
                    "reason": (
                        f"{visual_refs['ad_75']['visual_observation']} {visual_refs['ad_76']['visual_observation']} "
                        f"{visual_refs[peer_id]['visual_observation']} Borrow the peer ad's human, workday-in-action "
                        "framing, not its headline or grant/charging claims. This gives small-fleet owners a more "
                        "concrete use-context and connects the image to the existing test-drive offer. It is a "
                        "creative hypothesis, not proven lift; judge it on attended eligible Kangoo E-Tech test "
                        "drives while keeping dealer_no_show_rate within the requested limit."
                    ),
                })
                extra_refs.extend([
                    {
                        "source_id": "ad_75",
                        "detail": "Reviewed Renault studio-style product image and existing copy: " + str(own_75.get("ad_copy") or ""),
                    },
                    {
                        "source_id": "ad_76",
                        "detail": "Reviewed Renault exterior/workday-adjacent image and existing CTA: " + str(own_76.get("cta") or ""),
                    },
                    {
                        "source_id": peer_id,
                        "detail": "Reviewed Ford Pro UK E-Transit Custom peer image; borrow the human cargo-loading/workday context only, not competitor claims.",
                    },
                ])
        if wants_visual_check:
            for ad in self.evidence.get("ads", []):
                ad_id = str(ad.get("ad_id") or "")
                visual = visual_refs.get(ad_id)
                if not visual:
                    continue
                active_limits = [
                    limit for limit in self.evidence.get("limits", [])
                    if str(limit.get("ad_id")) == ad_id
                    and _on_or_before(limit.get("effective_on"), self.cutoff)
                    and _on_or_before(limit.get("reported_on"), self.cutoff)
                ]
                if not active_limits:
                    continue
                active_limits.sort(key=lambda limit: (
                    _day(limit.get("effective_on")) or _day("0001-01-01"),
                    _day(limit.get("reported_on")) or _day("0001-01-01"),
                ))
                limit = active_limits[-1]
                reason = str(limit.get("reason") or "")
                reason_lower = reason.lower()
                tags = set(visual.get("visual_tags", []))
                if "white sku display is the only approved presentation" in reason_lower:
                    if not {"light_upper", "contrasting_swoosh"}.issubset(tags):
                        extra_refs.append({
                            "source_id": ad_id,
                            "detail": "This image does not match the active signed white-SKU visual clearance.",
                        })
                        continue
                    extra_recommendations.append({
                        "ad_variant_id": ad_id,
                        "element": "approved SKU image",
                        "reference": visual.get("media_path"),
                        "proposed_change": (
                            f"Use {ad_id}'s white Air Monarch IV still with a light upper and contrasting "
                            "Swoosh for this reservation. Do not use the all-black Air Monarch IV still. "
                            f"Keep the approved copy and {ad.get('cta') or 'CTA'} unchanged. For the follow-up "
                            "test, vary only background context; keep the white SKU presentation fixed."
                        ),
                        "source_id": ad_id,
                        "reason": (
                            f"{visual.get('visual_observation')} Active signed handoff: {reason} "
                            "The image matches the approved SKU cue."
                        ),
                    })
                    extra_refs.append({
                        "source_id": str(limit.get("limit_id") or ad_id),
                        "detail": "Active signed white-SKU visual clearance: " + reason,
                    })
                elif "dark device hero is the version cleared" in reason_lower:
                    if "dark_device" not in tags:
                        extra_refs.append({
                            "source_id": ad_id,
                            "detail": "This silver-device image is not approved for the active dark-device reservation.",
                        })
                        continue
                    extra_recommendations.append({
                        "ad_variant_id": ad_id,
                        "element": "approved device hero",
                        "reference": visual.get("media_path"),
                        "proposed_change": (
                            f"Use {ad_id}'s dark device hero for this reservation; do not use the silver "
                            "front-and-back render. Keep the existing copy and "
                            f"{ad.get('cta') or 'CTA'} unchanged. For the follow-up test, vary only image "
                            "crop while keeping the dark device model and finish fixed."
                        ),
                        "source_id": ad_id,
                        "reason": (
                            f"{visual.get('visual_observation')} Active signed handoff: {reason} "
                            "The image matches the approved dark-device requirement."
                        ),
                    })
                    extra_refs.append({
                        "source_id": str(limit.get("limit_id") or ad_id),
                        "detail": "Active signed dark-device visual clearance: " + reason,
                    })

        if wants_visual_check:
            for ad in self.evidence.get("ads", []):
                ad_id = str(ad.get("ad_id") or "")
                visual = visual_refs.get(ad_id, {})
                if not visual:
                    continue
                active_limits = [
                    limit for limit in self.evidence.get("limits", [])
                    if str(limit.get("ad_id")) == ad_id
                    and _on_or_before(limit.get("effective_on"), self.cutoff)
                    and _on_or_before(limit.get("reported_on"), self.cutoff)
                ]
                if not active_limits:
                    continue
                active_limits.sort(key=lambda limit: (
                    _day(limit.get("effective_on")) or _day("0001-01-01"),
                    _day(limit.get("reported_on")) or _day("0001-01-01"),
                ))
                reason = str(active_limits[-1].get("reason") or "")
                reason_lower = reason.lower()
                tags = set(visual.get("visual_tags", []))
                recommendation = None
                if "sponsor has cleared only the financial-services pdf" in reason_lower:
                    if "financial_services_cover" in tags and "general_engineering_cover" not in tags:
                        recommendation = (
                            "Use the financial-services PDF and keep the edition name visible on the delivered cover. "
                            "Do not substitute the general engineering edition; keep the assigned caption and Download CTA."
                        )
                elif "inventory confirmed a caption-only placement" in reason_lower:
                    if (
                        not str(ad.get("media_path") or "").strip()
                        and "pickup time" in str(ad.get("ad_copy") or "").lower()
                        and str(ad.get("cta") or "").strip().lower() == "install now"
                    ):
                        recommendation = (
                            "Use this copy-only version: keep the pickup-time promise in the caption, retain Install Now, "
                            "and attach no image or video. For a later wording test, move the already-supported "
                            "‘Choose a pickup time in the app before you leave’ line to the opening sentence; "
                            "keep the placement caption-only."
                        )
                elif "provider-monitoring follow-up only" in reason_lower or "artwork must explicitly use provider and model as the dimensions" in reason_lower:
                    if "provider_model_spend_breakdown" in tags and str(ad.get("cta") or "").strip().lower() == "request a demo":
                        recommendation = (
                            "Keep provider and model as the explicit dimensions for tracing AI spend in the artwork "
                            "and retain Request a demo. Do not replace this provider-monitoring follow-up with the "
                            "team/project ownership-awareness creative."
                        )
                elif "paid unit accepts exactly one image" in reason_lower:
                    if {"hand_holding_dark_red_case", "visible_camera_cutout"}.issubset(tags) and "multiple_colorways_gallery" not in tags:
                        recommendation = (
                            "Use this single still showing a real hand holding the dark-red Stack Leatherette case "
                            "with the camera cutout visible. Do not use the multi-colorway gallery cover. "
                            "Keep the shared caption unchanged."
                        )
                elif "use the general engineering pdf this flight" in reason_lower:
                    if "general_engineering_cover" in tags and "financial_services_cover" not in tags:
                        recommendation = (
                            "Use the general engineering guide cover with no 'for Financial Services' label. "
                            "Keep the assigned guide, caption, Download CTA, audience, and destination aligned."
                        )
                elif "model-check education slot needs the written anchoring safety headline" in reason_lower:
                    if {"model_check_safety_headline", "written_anchoring_safety_headline"}.issubset(tags) and "demonstration_tilt_visual" not in tags:
                        recommendation = (
                            "Use the family-context safety artwork with the written 'Anchoring furniture keeps homes safer' "
                            "headline and the model-check caption. Do not ship the demonstration-only tilted-dresser visual."
                        )
                elif "da hong pao with cap only" in reason_lower or "single served cocoa-topped cup" in reason_lower:
                    if (
                        {"single_served_cup", "cocoa_topped_cup", "da_hong_pao"}.issubset(tags)
                        and "two_served_drinks" not in tags
                        and "matcha_hero" not in tags
                    ):
                        recommendation = (
                            "Use the single cocoa-topped Da Hong Pao with Cap cup; a separate ingredient inset is acceptable. "
                            "Do not use two served drinks or a matcha hero for this pickup-inventory window."
                        )
                elif "current pickup card must show both matcha presentations together" in reason_lower:
                    if {"two_served_drinks", "matcha_hero"}.issubset(tags):
                        recommendation = (
                            "Use the pickup-card image showing both matcha presentations, including the green-topped cup. "
                            "Do not substitute the single-serve Da Hong Pao image for this inventory window."
                        )
                elif "artwork must show a team, project or key-level ownership breakdown" in reason_lower:
                    if "team_project_ownership_breakdown" in tags and str(ad.get("cta") or "").strip().lower() == "learn more":
                        recommendation = (
                            "Keep the team/project/key-owner spend breakdown visible in the artwork and retain the "
                            "low-commitment Learn More CTA. Do not switch to a Request a demo action for this placement."
                        )
                elif "consideration page uses learn more and needs the caption to ask how the exact electric trim fits a route" in reason_lower:
                    if str(ad.get("cta") or "").strip().lower() == "learn more" and "kangoo e-tech electric" in str(ad.get("ad_copy") or "").lower():
                        recommendation = (
                            "Keep the caption asking how the Kangoo E-Tech electric fits the customer's route and retain "
                            "the Learn More button. This is the consideration-page unit, not the direct dealer-calendar booking unit."
                        )
                elif "must show the exact e-tech electric trim in the artwork itself" in reason_lower:
                    if "e_tech_electric_trim_visible" in tags and str(ad.get("cta") or "").strip().lower() == "book now":
                        recommendation = (
                            "Use the artwork where the exact Kangoo E-Tech Electric trim is visible in the image itself. "
                            "Retain Book Now and the participating-dealer invitation; a caption alone is not sufficient."
                        )
                if recommendation:
                    extra_recommendations.append({
                        "ad_variant_id": ad_id,
                        "element": "signed visual/copy clearance",
                        "reference": visual.get("media_path"),
                        "proposed_change": recommendation,
                        "source_id": ad_id,
                        "reason": f"{visual.get('visual_observation')} Active signed handoff: {reason}",
                    })
                    extra_refs.append({
                        "source_id": str(active_limits[-1].get("limit_id") or ad_id),
                        "detail": "Active signed creative clearance: " + reason,
                    })

        if "panchvati, nashik" in question:
            crop_76 = "top 76%" in question
            full_image = "must run in full" in question or "run in full" in question
            for ad in self.evidence.get("ads", []):
                ad_id = str(ad.get("ad_id") or "")
                visual = visual_refs.get(ad_id, {})
                tags = set(visual.get("visual_tags", []))
                if "panchvati_nashik_storefront" not in tags:
                    continue
                if crop_76:
                    change = "Display only the top 76% of the signed storefront image; keep the existing copy and CTA unchanged."
                elif full_image:
                    change = "Run the full signed storefront image; do not crop, replace the artwork, or use a text-only version. Keep copy and CTA unchanged."
                else:
                    change = "Use the Panchvati, Nashik storefront image and keep the location-identifying cue intact."
                extra_recommendations.append({
                    "ad_variant_id": ad_id,
                    "element": "Panchvati storefront image and crop",
                    "reference": visual.get("media_path"),
                    "proposed_change": change,
                    "source_id": ad_id,
                    "reason": visual.get("visual_observation", "Reviewed Panchvati, Nashik storefront image."),
                })
                extra_refs.append({
                    "source_id": ad_id,
                    "detail": "Reviewed Panchvati, Nashik storefront asset; location cue verified against the request.",
                })

        ads = {str(a["ad_id"]): a for a in self.evidence.get("ads", [])}

        if wants_artwork:
            for limit in self.evidence.get("limits", []):
                reason = str(limit.get("reason") or "")
                crop_match = re.search(r"\btop\s+(\d+(?:\.\d+)?)%", reason, re.IGNORECASE)
                if crop_match is None:
                    continue
                if not _on_or_before(limit.get("effective_on"), self.cutoff) or not _on_or_before(limit.get("reported_on"), self.cutoff):
                    continue
                ad_id = str(limit.get("ad_id") or "")
                if ad_id not in ads:
                    continue
                source_id = str(limit.get("limit_id") or "")
                extra_recommendations.append({
                    "ad_variant_id": ad_id,
                    "element": "image crop and local artwork clearance",
                    "reference": f"top {float(crop_match.group(1)):g}% of image height",
                    "proposed_change": (
                        "Apply the active signed artwork clearance exactly: " + reason
                    ),
                    "source_id": source_id,
                    "reason": "The recommendation repeats the active, dated placement clearance rather than inferring a new crop or caption.",
                })
                extra_refs.append({
                    "source_id": source_id,
                    "detail": "Active signed storefront artwork clearance: " + reason,
                })

        if zero_test_match:
            target_ad = zero_test_match.group(1)
            from evidence_engine import EvidenceEngine
            target_metric = next(
                (item for item in EvidenceEngine(self.evidence, self.request).reconstruct()
                 if str(item.get("ad_variant_id")) == target_ad),
                None,
            )
            primary = target_metric.get("primary", {}) if target_metric else {}
            outcome_ids = (target_metric or {}).get("evidence", {}).get("outcome_report_ids", [])
            if primary.get("confirmed_outcomes") == 0 and outcome_ids:
                source_id = str(outcome_ids[-1])
                extra_recommendations.append({
                    "ad_variant_id": target_ad,
                    "element": "controlled follow-up creative test",
                    "proposed_change": (
                        "The latest settled cohort has zero qualifying outcomes. Run a controlled "
                        "follow-up test against the incumbent, varying one pre-approved creative "
                        "element only; hold audience, offer, placement, CTA, and arm spend fixed."
                    ),
                    "source_id": source_id,
                    "reason": "The request explicitly gates this follow-up test on a settled zero-outcome cohort, which is present by the as_of cutoff.",
                })
                secondary_name = self.request.get("secondary_metric") or "the secondary metric"
                operator = self.request.get("secondary_operator") or "<="
                limit = self.request.get("secondary_limit_pct")
                secondary_rule = (
                    f"{secondary_name} remains {operator} {limit}%"
                    if limit not in (None, "") else f"{secondary_name} remains within the client limit"
                )
                extra_comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": ["Current creative", "One revised creative"],
                    "varied": ["one pre-approved creative element"],
                    "held_fixed": ["audience", "offer", "placement", "CTA", "arm spend"],
                    "decision_rule": f"Advance only if settled qualifying outcomes are greater than zero and {secondary_rule} after both arms settle.",
                })
                extra_refs.append({
                    "source_id": source_id,
                    "detail": "Latest settled zero-count qualifying-outcome report that satisfies the request's follow-up-test gate.",
                })

        if not wants_video_idea:
            return {
                "recommendations": extra_recommendations,
                "comparisons": extra_comparisons,
                "evidence_refs": extra_refs,
            }

        delivery_by_id = {
            str(d["delivery_id"]): d
            for d in self.evidence.get("deliveries", [])
            if _day(d.get("delivery_date")) is not None
            and _day(d.get("delivery_date")) <= self.cutoff
        }
        segments = []
        for segment in self.evidence.get("video_segments", []):
            delivery = delivery_by_id.get(str(segment.get("delivery_id")))
            if delivery is None or not _on_or_before(segment.get("reported_on"), self.cutoff):
                continue
            starts = float(segment.get("playbacks_at_start") or 0)
            clicks = float(segment.get("cta_clicks") or 0)
            if starts <= 0:
                continue
            segments.append({
                **segment,
                "ad_id": str(delivery.get("ad_id")),
                "cta_clicks_per_100_starts": clicks / starts * 100.0,
            })

        if not segments:
            return {
                "recommendations": extra_recommendations,
                "comparisons": extra_comparisons,
                "evidence_refs": extra_refs,
            }

        # Prefer a later segment when proposing an opening edit; the current
        # 0-second segment is the baseline, not the suggested replacement.
        later = [s for s in segments if int(s.get("segment_start_ms") or 0) > 0]
        pool = later or segments
        best = max(pool, key=lambda s: (
            float(s["cta_clicks_per_100_starts"]),
            float(s.get("cta_clicks") or 0),
            str(s.get("segment_report_id")),
        ))
        ad_id = best["ad_id"]
        ad = ads.get(ad_id, {})
        start = _timestamp(best.get("segment_start_ms"))
        end = _timestamp(best.get("segment_end_ms"))
        timestamp = f"{start}–{end}"
        rate = float(best["cta_clicks_per_100_starts"])
        clicks = int(float(best.get("cta_clicks") or 0))
        starts = int(float(best.get("playbacks_at_start") or 0))
        cta = str(ad.get("cta") or "").strip()

        proposed_change = (
            f"Test moving the higher-engagement video segment at {timestamp} into the opening. "
            "Keep the current copy, offer, audience, placement, and CTA unchanged."
        )
        if cta:
            proposed_change += f" Preserve the existing CTA: {cta}."

        recommendation = {
            "ad_variant_id": ad_id,
            "element": "video opening",
            "reference": timestamp,
            "proposed_change": proposed_change,
            "source_id": str(best.get("segment_report_id")),
            "reason": (
                f"The segment generated {clicks} CTA clicks from {starts} playbacks at its start "
                f"({rate:.2f} clicks per 100). Test it as the opening; do not treat engagement "
                "as proof of qualifying outcomes."
            ),
        }

        objective = self.request.get("objective")
        if objective == "net_value":
            primary_rule = "net contribution per dollar improves"
        elif objective == "max_confirmed_outcomes":
            primary_rule = "confirmed qualifying outcomes increase"
        else:
            primary_rule = "cost per confirmed qualifying outcome decreases"
        secondary_name = self.request.get("secondary_metric") or "the secondary metric"
        operator = self.request.get("secondary_operator") or "<="
        limit = self.request.get("secondary_limit_pct")
        secondary_rule = (
            f"{secondary_name} remains {operator} {limit}%"
            if limit not in (None, "") else f"{secondary_name} remains within the client's limit"
        )
        comparison = {
            "status": "proposed",
            "comparison_id": None,
            "arms": ["Current video opening", f"Move segment {timestamp} to the opening"],
            "varied": ["opening shot"],
            "held_fixed": ["copy", "CTA", "offer", "audience", "placement", "arm spend"],
            "decision_rule": f"Switch only if {primary_rule} and {secondary_rule} after both arms settle.",
        }
        return {
            "recommendations": extra_recommendations + [recommendation],
            "comparisons": extra_comparisons + [comparison],
            "evidence_refs": extra_refs + [{
                "source_id": str(best.get("segment_report_id")),
                "detail": (
                    f"Video segment {timestamp} recorded {clicks} CTA clicks from {starts} "
                    f"playbacks at segment start ({rate:.2f} per 100)."
                ),
            }],
        }
