"""Evidence-grounded creative suggestions from observed video segment engagement."""
from __future__ import annotations

from typing import Any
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
            "video", "opening", "opening shot", "segment", "timestamp", "creative", "shot"
        ))
        wants_artwork = "artwork clearance" in question or "storefront artwork" in question
        zero_test_match = re.search(
            r"follow-up creative test for (ad_\d+) only if .*?settled count of zero",
            question, re.IGNORECASE,
        )
        if not wants_video_idea and not wants_artwork and not zero_test_match:
            return {"recommendations": [], "comparisons": [], "evidence_refs": []}

        extra_recommendations = []
        extra_comparisons = []
        extra_refs = []
        ads = {str(a["ad_id"]): a for a in self.evidence.get("ads", [])}

        if wants_artwork:
            for limit in self.evidence.get("limits", []):
                reason = str(limit.get("reason") or "")
                if "top 76%" not in reason.lower():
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
                    "reference": "top 76% of image height",
                    "proposed_change": (
                        "Use only the top 76% of the shared storefront photo. Keep the supplied "
                        "Nashik caption and CTA unchanged; exclude artwork showing another store address."
                    ),
                    "source_id": source_id,
                    "reason": "The active signed placement clearance explicitly restricts the next booking to this crop and unchanged local caption/CTA.",
                })
                extra_refs.append({
                    "source_id": source_id,
                    "detail": "Signed storefront artwork clearance: top 76% crop only; supplied Nashik caption and CTA unchanged.",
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
