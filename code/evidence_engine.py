"""Cutoff-aware evidence reconstruction for campaign decisions.

This module deliberately separates observed evidence from allocation policy.
It never promotes unsettled reports to confirmed outcomes and never treats
funnel-stage counts as qualifying outcomes.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Iterable


def _day(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _on_or_before(value: Any, cutoff: date) -> bool:
    parsed = _day(value)
    return parsed is not None and parsed <= cutoff


def _settled_by_cutoff(row: dict[str, Any], cutoff: date) -> bool:
    """A null settlement date means no additional settlement delay is specified.

    Reports are separately filtered by reported_on <= cutoff. An explicit
    settlement date after the cutoff keeps the report pending.
    """
    settlement = row.get("settles_on")
    return settlement in (None, "") or _on_or_before(settlement, cutoff)


def _latest_per(rows: Iterable[dict[str, Any]], key_fields: tuple[str, ...],
                date_field: str = "reported_on") -> list[dict[str, Any]]:
    """Keep the latest dated snapshot for each logical record key."""
    latest: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = tuple(row.get(field) for field in key_fields)
        old = latest.get(key)
        new_day, old_day = _day(row.get(date_field)), _day(old.get(date_field)) if old else None
        if old is None or (new_day is not None and (old_day is None or new_day > old_day)):
            latest[key] = row
    return list(latest.values())


def _operator_pass(value: float | None, operator: str, limit: float) -> bool | None:
    if value is None:
        return None
    if operator == "<=":
        return value <= limit
    if operator == "<":
        return value < limit
    if operator == ">=":
        return value >= limit
    if operator == ">":
        return value > limit
    if operator in ("=", "=="):
        return value == limit
    return None


class EvidenceEngine:
    """Reconstruct conservative ad/scope metrics from one case evidence bundle."""

    def __init__(self, evidence: dict[str, Any], request: dict[str, Any]):
        self.evidence = evidence
        self.request = request
        self.cutoff = _day(request.get("as_of"))
        if self.cutoff is None:
            raise ValueError("Request is missing a valid ISO as_of date")

    def _available_deliveries(self) -> list[dict[str, Any]]:
        scope_by_id = {s["scope_id"]: s for s in self.evidence.get("scopes", [])}
        rows = []
        for row in self.evidence.get("deliveries", []):
            scope = scope_by_id.get(row.get("scope_id"))
            delivery_day = _day(row.get("delivery_date"))
            if scope is None or not row.get("ad_id") or delivery_day is None or delivery_day > self.cutoff:
                continue
            if not bool(scope.get("eligible")):
                continue
            rows.append(row)
        return rows

    def reconstruct(self) -> list[dict[str, Any]]:
        """Return one metric record per eligible ad/scope with explicit status.

        Primary outcomes are taken only from stage='outcome' and the exact
        success_event. Reports published after as_of are excluded. A report
        whose settlement date is after as_of remains pending.
        """
        deliveries = self._available_deliveries()
        if not deliveries:
            return []

        scope_by_id = {s["scope_id"]: s for s in self.evidence.get("scopes", [])}
        ad_by_id = {a["ad_id"]: a for a in self.evidence.get("ads", [])}
        request_event = self.request.get("success_event")
        secondary_name = self.request.get("secondary_metric")
        operator = self.request.get("secondary_operator") or ""
        try:
            limit = float(self.request.get("secondary_limit_pct"))
        except (TypeError, ValueError):
            limit = None

        delivery_by_id = {d["delivery_id"]: d for d in deliveries}
        outcome_rows = [
            r for r in self.evidence.get("outcomes", [])
            if r.get("delivery_id") in delivery_by_id
            and r.get("event") == request_event
            and r.get("stage") == "outcome"
            and _on_or_before(r.get("reported_on"), self.cutoff)
        ]
        secondary_rows = [
            r for r in self.evidence.get("secondary_reports", [])
            if r.get("delivery_id") in delivery_by_id
            and r.get("metric") == secondary_name
            and _on_or_before(r.get("reported_on"), self.cutoff)
        ]

        # Retain the latest report per delivery. Settlement is checked separately.
        latest_outcomes = _latest_per(outcome_rows, ("delivery_id", "event", "stage"))
        latest_secondary = _latest_per(secondary_rows, ("delivery_id", "metric"))

        outcome_by_delivery = {r["delivery_id"]: r for r in latest_outcomes}
        secondary_by_delivery = {r["delivery_id"]: r for r in latest_secondary}

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for delivery in deliveries:
            grouped[(str(delivery.get("ad_id")), str(delivery.get("scope_id")))].append(delivery)

        results: list[dict[str, Any]] = []
        for (ad_id, scope_id), group in sorted(grouped.items()):
            spend = sum(float(d.get("spend_usd") or 0) for d in group)
            confirmed_count = 0
            settled_spend = 0.0
            has_pending_outcome = False
            missing_outcome_report = False
            outcome_evidence: list[str] = []
            for delivery in group:
                report = outcome_by_delivery.get(delivery["delivery_id"])
                if report is None:
                    missing_outcome_report = True
                    continue
                if _settled_by_cutoff(report, self.cutoff):
                    confirmed_count += int(report.get("count") or 0)
                    settled_spend += float(delivery.get("spend_usd") or 0)
                    outcome_evidence.append(str(report.get("report_id")))
                else:
                    has_pending_outcome = True

            objective = self.request.get("objective")
            if objective == "max_confirmed_outcomes":
                primary_name, primary_unit = "max_confirmed_outcomes", "count"
            elif objective == "net_value":
                primary_name, primary_unit = "net_value", "USD"
            else:
                primary_name, primary_unit = "cost_per_outcome", "USD"
            if outcome_evidence:
                primary_status = "partial_window" if (has_pending_outcome or missing_outcome_report) else "confirmed"
                if objective == "max_confirmed_outcomes":
                    primary_value = float(confirmed_count)
                elif objective == "net_value":
                    try:
                        unit_value = float(self.request.get("outcome_value_usd") or 0)
                        incentive = float(self.request.get("incentive_cost_usd") or 0)
                        primary_value = confirmed_count * (unit_value - incentive) - settled_spend
                    except (TypeError, ValueError):
                        primary_value = None
                else:
                    primary_value = (settled_spend / confirmed_count) if confirmed_count > 0 else None
                    if confirmed_count == 0:
                        primary_status = "unavailable"
            elif has_pending_outcome:
                primary_status, primary_value = "pending", None
            else:
                primary_status, primary_value = "unavailable", None
                # Keep the objective-specific metric name even when evidence is pending.

            numerator = denominator = 0.0
            secondary_evidence: list[str] = []
            pending_secondary = False
            missing_secondary_report = False
            window_days: set[int] = set()
            for delivery in group:
                report = secondary_by_delivery.get(delivery["delivery_id"])
                if report is None:
                    missing_secondary_report = True
                    continue
                if _on_or_before(report.get("settles_on"), self.cutoff):
                    numerator += float(report.get("numerator") or 0)
                    denominator += float(report.get("denominator") or 0)
                    secondary_evidence.append(str(report.get("report_id")))
                    if report.get("window_days") is not None:
                        window_days.add(int(report["window_days"]))
                else:
                    pending_secondary = True

            window_mismatch = len(window_days) > 1
            if window_mismatch:
                secondary_value, secondary_status = None, "unavailable"
            elif secondary_evidence and denominator > 0:
                secondary_value = numerator / denominator * 100.0
                secondary_status = "partial_window" if (pending_secondary or missing_secondary_report) else "confirmed"
            elif pending_secondary:
                secondary_value, secondary_status = None, "pending"
            else:
                secondary_value, secondary_status = None, "unavailable"

            scope = scope_by_id[scope_id]
            ad = ad_by_id.get(ad_id, {})
            results.append({
                "ad_variant_id": ad_id,
                "scope_id": scope_id,
                "scope": scope,
                "ad": ad,
                "spend_observed_usd": round(spend, 4),
                "spend_for_primary_usd": round(settled_spend, 4),
                "primary": {
                    "name": primary_name,
                    "value": round(primary_value, 4) if primary_value is not None else None,
                    "unit": primary_unit,
                    "status": primary_status,
                    "confirmed_outcomes": confirmed_count if outcome_evidence else None,
                },
                "secondary": {
                    "name": secondary_name,
                    "value": round(secondary_value, 4) if secondary_value is not None else None,
                    "unit": "percent",
                    "status": secondary_status,
                    "operator": operator,
                    "limit": limit,
                    "meets_limit": _operator_pass(secondary_value, operator, limit)
                        if limit is not None and secondary_status == "confirmed" else None,
                    "numerator": numerator if secondary_evidence else None,
                    "denominator": denominator if secondary_evidence else None,
                    "window_days": sorted(window_days),
                },
                "evidence": {
                    "outcome_report_ids": outcome_evidence,
                    "secondary_report_ids": secondary_evidence,
                    "delivery_ids": [str(d["delivery_id"]) for d in group],
                },
            })
        return results
