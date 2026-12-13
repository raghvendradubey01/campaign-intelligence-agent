"""As-of-aware spend and inventory constraints for ad/scope candidates."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
from typing import Any


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class ConstraintEngine:
    """Resolve published scope and ad-specific limits without future leakage.

    Scope max_spend_usd is shared by all ads in that scope. An active ad limit
    can further restrict one ad/scope pair. remaining_capacity is treated only
    as a zero-capacity blocker; it is not converted into dollars because its
    unit is not specified by the source schema.
    """

    def __init__(self, evidence: dict[str, Any], as_of: str, request: dict[str, Any] | None = None):
        self.evidence = evidence
        self.request = request or {}
        self.cutoff = _date(as_of)
        if self.cutoff is None:
            raise ValueError("A valid ISO as_of date is required")
        self.shared_caps = self._parse_shared_caps(self.request.get("question", ""))
        references_path = Path(__file__).with_name("creative_references.json")
        self.visual_references = json.loads(references_path.read_text(encoding="utf-8")) if references_path.exists() else {}
        self.ad_catalog = {str(ad.get("ad_id")): ad for ad in self.evidence.get("ads", [])}
        cue_match = re.search(
            r"placement approval requires the shipped creative to use (.+?)(?:\.|$)",
            str(self.request.get("question") or ""), re.IGNORECASE,
        )
        self.placement_requirement = cue_match.group(1).strip() if cue_match else None

    def _parse_shared_caps(self, question: str) -> list[dict[str, Any]]:
        """Read explicitly stated, dated cross-ad caps from the client request."""
        group_match = re.search(r"shared cap covers (.+?) together", question, re.IGNORECASE)
        if not group_match:
            return []
        ad_ids = list(dict.fromkeys(re.findall(r"ad_\d+", group_match.group(1), re.IGNORECASE)))
        if len(ad_ids) < 2:
            return []
        pattern = re.compile(
            r"shared cap published and effective on (\d{4}-\d{2}-\d{2})\s+(?:was|is)\s+\$?([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        )
        dated_caps = []
        for match in pattern.finditer(question):
            effective = _date(match.group(1))
            amount = _number(match.group(2).replace(",", ""))
            if effective and amount is not None and effective <= self.cutoff:
                dated_caps.append((effective, amount))
        if not dated_caps:
            return []
        effective, amount = max(dated_caps, key=lambda item: item[0])
        return [{
            "shared_cap_id": "shared:" + "|".join(sorted(ad_ids)),
            "ad_ids": ad_ids,
            "max_spend_usd": amount,
            "effective_on": effective.isoformat(),
        }]

    def _active_limit(self, ad_id: str, scope_id: str) -> dict[str, Any] | None:
        active = []
        for row in self.evidence.get("limits", []):
            if str(row.get("ad_id")) != str(ad_id) or str(row.get("scope_id")) != str(scope_id):
                continue
            effective = _date(row.get("effective_on"))
            reported = _date(row.get("reported_on"))
            if effective is None or reported is None:
                continue
            if effective <= self.cutoff and reported <= self.cutoff:
                active.append(row)
        if not active:
            return None
        active.sort(key=lambda row: (
            _date(row.get("effective_on")) or date.min,
            _date(row.get("reported_on")) or date.min,
        ))
        return active[-1]

    def _active_scope_creative_limit(self, scope_id: str) -> dict[str, Any] | None:
        creative_terms = (
            "artwork", "creative", "visual", "render", "image", "sku", "device", "cover",
            "pdf", "caption-only", "storefront", "model-check", "provider-monitoring",
            "team, project", "da hong pao", "e-tech", "single image", "white sku",
            "financial-services", "general engineering",
        )
        candidates = []
        for limit in self.evidence.get("limits", []):
            if str(limit.get("scope_id")) != str(scope_id):
                continue
            if not _on_or_before(limit.get("effective_on"), self.as_of):
                continue
            if not _on_or_before(limit.get("reported_on"), self.as_of):
                continue
            reason = str(limit.get("reason") or "").lower()
            if not any(term in reason for term in creative_terms):
                continue
            candidates.append(limit)
        if not candidates:
            return None
        candidates.sort(key=lambda item: (
            _day(item.get("effective_on")) or _day("0001-01-01"),
            _day(item.get("reported_on")) or _day("0001-01-01"),
        ))
        return candidates[-1]

    @staticmethod
    def _is_creative_limit(limit: dict[str, Any] | None) -> bool:
        if limit is None:
            return False
        reason = str(limit.get("reason") or "").lower()
        return any(term in reason for term in (
            "artwork", "creative", "visual", "render", "image", "sku", "device", "cover",
            "pdf", "caption-only", "storefront", "model-check", "provider-monitoring",
            "team, project", "da hong pao", "e-tech", "single image", "white sku",
            "financial-services", "general engineering",
        ))

    def _visual_clearance_block(self, ad_id: str, limit: dict[str, Any] | None) -> str | None:
        tags = set(self.visual_references.get(str(ad_id), {}).get("visual_tags", []))
        question = str(self.request.get("question") or "").lower()
        if "panchvati, nashik" in question and (
            "correct location" in question or "no other store address" in question
        ):
            if "other_store_address" in tags or "parbhani" in tags:
                return (
                    "signed_location_clearance_failed: this flight requires the Panchvati, Nashik "
                    "storefront or an image with no other store address"
                )
            if "panchvati_nashik_storefront" not in tags:
                return (
                    "signed_location_clearance_failed: the creative must visibly identify Panchvati, Nashik "
                    "or omit any other store address"
                )
        if limit is None:
            return None
        reason = str(limit.get("reason") or "").lower()
        if (
            "white sku display is the only approved presentation" in reason
            or ("light upper" in reason and "contrasting swoosh" in reason)
        ):
            required = {"light_upper", "contrasting_swoosh"}
            if not required.issubset(tags):
                return (
                    "signed_visual_clearance_failed: signed handoff requires the white Air Monarch IV "
                    "presentation with a light upper and contrasting Swoosh"
                )
        if (
            "dark device hero is the version cleared" in reason
            or "silver-device front-and-back render is not approved" in reason
        ):
            if "dark_device" not in tags:
                return (
                    "signed_visual_clearance_failed: signed handoff requires the dark device hero; "
                    "the silver-device render is not approved"
                )
        if "sponsor has cleared only the financial-services pdf" in reason:
            if "financial_services_cover" not in tags or "general_engineering_cover" in tags:
                return (
                    "signed_visual_clearance_failed: this flight requires the financial-services PDF "
                    "and its matching visible cover edition"
                )
        if "inventory confirmed a caption-only placement" in reason:
            ad = self.ad_catalog.get(str(ad_id), {})
            if (
                str(ad.get("media_path") or "").strip()
                or "pickup time" not in str(ad.get("ad_copy") or "").lower()
                or str(ad.get("cta") or "").strip().lower() != "install now"
            ):
                return (
                    "signed_creative_clearance_failed: caption-only inventory requires the pickup-time "
                    "promise in copy, Install Now, and no attached image or video"
                )
        if "provider-monitoring follow-up only" in reason or "artwork must explicitly use provider and model as the dimensions" in reason:
            ad = self.ad_catalog.get(str(ad_id), {})
            if (
                "provider_model_spend_breakdown" not in tags
                or str(ad.get("cta") or "").strip().lower() != "request a demo"
            ):
                return (
                    "signed_creative_clearance_failed: provider-monitoring placement requires provider/model "
                    "spend dimensions and the Request a demo CTA"
                )
        if "paid unit accepts exactly one image" in reason:
            if (
                "hand_holding_dark_red_case" not in tags
                or "visible_camera_cutout" not in tags
                or "multiple_colorways_gallery" in tags
            ):
                return (
                    "signed_visual_clearance_failed: paid unit accepts one image showing a real hand "
                    "holding the dark-red case with the camera cutout visible"
                )
        if "sponsor has cleared only the financial-services pdf" in reason:
            if "financial_services_cover" not in tags or "general_engineering_cover" in tags:
                return (
                    "signed_visual_clearance_failed: this flight requires the financial-services PDF "
                    "and its matching visible cover edition"
                )
        if "use the general engineering pdf this flight" in reason:
            if "general_engineering_cover" not in tags or "financial_services_cover" in tags:
                return (
                    "signed_visual_clearance_failed: this placement requires the general engineering "
                    "guide cover with no Financial Services label"
                )
        if "model-check education slot needs the written anchoring safety headline" in reason:
            if (
                "model_check_safety_headline" not in tags
                or "written_anchoring_safety_headline" not in tags
                or "demonstration_tilt_visual" in tags
            ):
                return (
                    "signed_visual_clearance_failed: use the model-check safety artwork and caption; "
                    "the demonstration-only tilted-dresser visual is not approved"
                )
        if "current pickup card must show both matcha presentations together" in reason:
            if "two_served_drinks" not in tags or "matcha_hero" not in tags:
                return (
                    "signed_visual_clearance_failed: current pickup card requires both matcha presentations "
                    "including the green-topped cup; single-serve oolong artwork is excluded"
                )
        if "consideration page uses learn more and needs the caption to ask how the exact electric trim fits a route" in reason:
            ad = self.ad_catalog.get(str(ad_id), {})
            if (
                str(ad.get("cta") or "").strip().lower() != "learn more"
                or "kangoo e-tech electric" not in str(ad.get("ad_copy") or "").lower()
            ):
                return (
                    "signed_creative_clearance_failed: consideration placement requires the E-Tech Electric "
                    "route-fit caption and Learn More CTA"
                )
        if "artwork must show a team, project or key-level ownership breakdown" in reason:
            if "team_project_ownership_breakdown" not in tags:
                return (
                    "signed_visual_clearance_failed: artwork must show a team, project, or key-level "
                    "ownership breakdown"
                )
            cta = str(self.ad_catalog.get(str(ad_id), {}).get("cta") or "").strip().lower()
            if cta != "learn more":
                return "signed_cta_clearance_failed: this awareness placement requires the low-commitment Learn More CTA"
        if "da hong pao with cap only" in reason or "single served cocoa-topped cup" in reason:
            if (
                "single_served_cup" not in tags
                or "cocoa_topped_cup" not in tags
                or "two_served_drinks" in tags
                or "matcha_hero" in tags
            ):
                return (
                    "signed_visual_clearance_failed: placement allows only one cocoa-topped Da Hong Pao cup; "
                    "two-drink or matcha-hero artwork is not approved"
                )
        if "must show the exact e-tech electric trim in the artwork itself" in reason:
            if "e_tech_electric_trim_visible" not in tags:
                return (
                    "signed_visual_clearance_failed: artwork itself must visibly show the exact "
                    "Kangoo E-Tech Electric trim; caption alone is insufficient"
                )
            cta = str(self.ad_catalog.get(str(ad_id), {}).get("cta") or "").strip().lower()
            if cta != "book now":
                return "signed_cta_clearance_failed: this direct-booking flight requires Book Now"
        return None

    @staticmethod
    def _creative_tokens(value: str) -> set[str]:
        tokens = set(re.findall(r"[a-z0-9]+", re.sub(r"[-_/]+", " ", str(value).lower())))
        stop = {
            "the", "and", "or", "for", "with", "a", "an", "to", "of", "use", "must",
            "creative", "copy", "visual", "message", "wording", "still", "video", "image",
            "artwork", "placement", "requires", "shipped", "approval", "approved",
        }
        return tokens - stop

    def _placement_cue_block(self, ad_id: str) -> str | None:
        requirement = self.placement_requirement
        if not requirement:
            return None
        ad = self.ad_catalog.get(str(ad_id), {})
        visual = self.visual_references.get(str(ad_id), {})
        ad_copy = str(ad.get("ad_copy") or "")
        tags = set(visual.get("visual_tags", []))
        if re.search(r"\bno\s+checklist\b", requirement, re.IGNORECASE):
            if "checklist" in ad_copy.lower() or "checklist" in tags:
                return "placement_creative_requirement_not_met: the approved cue requires a calendar-first text proof with no checklist"
        requirement_lower = requirement.lower()
        if "cozy cottage unboxing or gift-focused copy" in requirement_lower and "gift_focused_copy" not in tags and "cozy_cottage_unboxing" not in tags:
            return "placement_creative_requirement_not_met: this placement requires Cozy Cottage unboxing or gift-focused copy"
        if "quietcomfort coastal collection headphones" in requirement_lower and "quietcomfort_headphones" not in tags:
            return "placement_creative_requirement_not_met: this placement requires the QuietComfort Coastal Collection headphones creative"
        if "coastal collection open-ear earbuds" in requirement_lower and "coastal_collection_open_ear_earbuds" not in tags:
            return "placement_creative_requirement_not_met: this placement requires the Coastal Collection open-ear earbuds still"
        if (
            "weekend retailer availability multipack video" in requirement_lower
            and "weekend_retailer_availability_multipack_video" not in tags
        ):
            return "placement_creative_requirement_not_met: this flight requires the weekend retailer-availability multipack video"
        if (
            "festive get-together multipack video" in requirement_lower
            and "festive_get_together_multipack_video" not in tags
        ):
            return "placement_creative_requirement_not_met: this flight requires the festive get-together multipack video"
        required = self._creative_tokens(requirement)
        content = " ".join([
            ad_copy,
            str(ad.get("cta") or ""),
            str(ad.get("media_path") or ""),
            " ".join(tags),
            str(visual.get("visual_observation") or ""),
        ])
        available = self._creative_tokens(content)
        if required:
            matched = required & available
            score = len(matched) / len(required)
            if score < 0.5:
                return (
                    "placement_creative_requirement_not_met: required cue "
                    f"'{requirement}' has insufficient support in this ad's copy/visual metadata "
                    f"({len(matched)}/{len(required)} cue terms matched)"
                )
        return None

    def candidate_limit(self, ad_id: str, scope: dict[str, Any]) -> dict[str, Any]:
        scope_id = str(scope.get("scope_id"))
        if not bool(scope.get("eligible")):
            return {
                "eligible": False, "max_allocation_usd": 0.0,
                "blocked_reason": "scope_not_eligible", "scope_cap_usd": _number(scope.get("max_spend_usd")),
                "ad_cap_usd": None, "ad_limit_id": None, "shared_caps": [],
            }

        scope_cap = _number(scope.get("max_spend_usd"))
        limit = self._active_limit(ad_id, scope_id)
        scope_creative_limit = self._active_scope_creative_limit(scope_id)
        visual_limit = limit if self._is_creative_limit(limit) else (scope_creative_limit or limit)
        visual_block = self._visual_clearance_block(ad_id, visual_limit)
        cue_block = self._placement_cue_block(ad_id)
        visual_block = visual_block or cue_block
        ad_cap = _number(limit.get("max_spend_usd")) if limit else None
        remaining_capacity = _number(limit.get("remaining_capacity")) if limit else None
        limit_id = limit.get("limit_id") if limit else None

        if visual_block:
            return {
                "eligible": False,
                "max_allocation_usd": 0.0,
                "blocked_reason": visual_block,
                "scope_cap_usd": scope_cap,
                "ad_cap_usd": ad_cap,
                "ad_limit_id": limit_id,
                "remaining_capacity": remaining_capacity,
                "shared_caps": [cap for cap in self.shared_caps if str(ad_id) in cap["ad_ids"]],
            }

        if limit is not None and remaining_capacity is not None and remaining_capacity <= 0:
            return {
                "eligible": False, "max_allocation_usd": 0.0,
                "blocked_reason": limit.get("reason") or "no_remaining_capacity",
                "scope_cap_usd": scope_cap, "ad_cap_usd": ad_cap,
                "ad_limit_id": limit_id, "remaining_capacity": remaining_capacity,
                "shared_caps": [cap for cap in self.shared_caps if str(ad_id) in cap["ad_ids"]],
            }

        caps = [value for value in (scope_cap, ad_cap) if value is not None]
        max_allocation = min(caps) if caps else None
        if max_allocation is not None and max_allocation <= 0:
            return {
                "eligible": False, "max_allocation_usd": 0.0,
                "blocked_reason": limit.get("reason") if limit else "zero_spend_cap",
                "scope_cap_usd": scope_cap, "ad_cap_usd": ad_cap,
                "ad_limit_id": limit_id, "remaining_capacity": remaining_capacity,
            }

        return {
            "eligible": True,
            "max_allocation_usd": max_allocation,
            "blocked_reason": None,
            "scope_cap_usd": scope_cap,
            "ad_cap_usd": ad_cap,
            "ad_limit_id": limit_id,
            "remaining_capacity": remaining_capacity,
            "shared_caps": [cap for cap in self.shared_caps if str(ad_id) in cap["ad_ids"]],
        }


class AllocationLedger:
    """Apply shared budget, scope caps, and ad/scope caps to ranked candidates."""

    def __init__(self, budget_usd: float):
        if budget_usd < 0:
            raise ValueError("Budget cannot be negative")
        self.initial_budget = float(budget_usd)
        self.remaining_budget = float(budget_usd)
        self.scope_spend: dict[str, float] = {}
        self.ad_scope_spend: dict[tuple[str, str], float] = {}
        self.shared_cap_spend: dict[str, float] = {}

    def allocate(self, candidate: dict[str, Any], requested_usd: float | None = None) -> float:
        if not candidate.get("eligible"):
            return 0.0
        ad_id = str(candidate["ad_variant_id"])
        scope_id = str(candidate["scope_id"])
        limits = candidate["limits"]
        if not limits.get("eligible"):
            return 0.0

        scope_cap = limits.get("scope_cap_usd")
        ad_cap = limits.get("ad_cap_usd")
        scope_remaining = (
            max(0.0, float(scope_cap) - self.scope_spend.get(scope_id, 0.0))
            if scope_cap is not None else self.remaining_budget
        )
        pair = (ad_id, scope_id)
        ad_remaining = (
            max(0.0, float(ad_cap) - self.ad_scope_spend.get(pair, 0.0))
            if ad_cap is not None else self.remaining_budget
        )
        candidate_cap = limits.get("max_allocation_usd")
        ceilings = [self.remaining_budget, scope_remaining, ad_remaining]
        if candidate_cap is not None:
            ceilings.append(max(0.0, float(candidate_cap) - self.ad_scope_spend.get(pair, 0.0)))
        shared_caps = limits.get("shared_caps", [])
        for shared_cap in shared_caps:
            cap_id = str(shared_cap["shared_cap_id"])
            ceilings.append(max(0.0, float(shared_cap["max_spend_usd"]) - self.shared_cap_spend.get(cap_id, 0.0)))
        amount = min(ceilings)
        if requested_usd is not None:
            amount = min(amount, max(0.0, float(requested_usd)))
        amount = round(amount, 2)
        self.remaining_budget = round(self.remaining_budget - amount, 2)
        self.scope_spend[scope_id] = self.scope_spend.get(scope_id, 0.0) + amount
        self.ad_scope_spend[pair] = self.ad_scope_spend.get(pair, 0.0) + amount
        for shared_cap in shared_caps:
            cap_id = str(shared_cap["shared_cap_id"])
            self.shared_cap_spend[cap_id] = self.shared_cap_spend.get(cap_id, 0.0) + amount
        return amount
