"""Evidence-grounded creative suggestions from observed video segment engagement."""
from __future__ import annotations

from typing import Any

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
        if not wants_video_idea:
            return {"recommendations": [], "comparisons": [], "evidence_refs": []}

        delivery_by_id = {
            str(d["delivery_id"]): d
            for d in self.evidence.get("deliveries", [])
            if _day(d.get("delivery_date")) is not None
            and _day(d.get("delivery_date")) <= self.cutoff
        }
        ads = {str(a["ad_id"]): a for a in self.evidence.get("ads", [])}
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
            return {"recommendations": [], "comparisons": [], "evidence_refs": []}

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
            "recommendations": [recommendation],
            "comparisons": [comparison],
            "evidence_refs": [{
                "source_id": str(best.get("segment_report_id")),
                "detail": (
                    f"Video segment {timestamp} recorded {clicks} CTA clicks from {starts} "
                    f"playbacks at segment start ({rate:.2f} per 100)."
                ),
            }],
        }
