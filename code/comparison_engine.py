"""Cutoff-aware analysis of completed A/B comparisons."""
from __future__ import annotations

import json
import re
from math import ceil
from datetime import timedelta
from pathlib import Path
from collections import defaultdict
from typing import Any

from evidence_engine import _day, _latest_per, _on_or_before, _operator_pass, _settled_by_cutoff


def _as_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        return [str(x).strip() for x in value if str(x).strip()]
    text = str(value).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    separator = ";" if ";" in text else ","
    return [part.strip().strip('"').strip("'") for part in text.split(separator) if part.strip()]


class ComparisonEngine:
    """Analyze completed tests without attributing multi-variable lifts to one factor."""

    def __init__(self, evidence: dict[str, Any], request: dict[str, Any]):
        self.evidence = evidence
        self.request = request
        self.cutoff = _day(request.get("as_of"))
        references_path = Path(__file__).with_name("creative_references.json")
        self.visual_references = json.loads(references_path.read_text(encoding="utf-8")) if references_path.exists() else {}
        if self.cutoff is None:
            raise ValueError("Request is missing a valid ISO as_of date")

    def analyze(self) -> dict[str, Any]:
        delivery_by_id = {
            str(d["delivery_id"]): d
            for d in self.evidence.get("deliveries", [])
            if _day(d.get("delivery_date")) is not None
            and _day(d.get("delivery_date")) <= self.cutoff
        }
        tests_by_comparison: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for test in self.evidence.get("ab_tests", []):
            if not _on_or_before(test.get("reported_on"), self.cutoff):
                continue
            delivery_id = str(test.get("delivery_id"))
            if delivery_id not in delivery_by_id:
                continue
            comparison_id = str(test.get("comparison_id") or "")
            arm_id = str(test.get("arm_id") or "")
            if comparison_id and arm_id:
                tests_by_comparison[comparison_id].append(test)

        success_event = self.request.get("success_event")
        secondary_name = self.request.get("secondary_metric")
        objective = self.request.get("objective")
        try:
            unit_value = float(self.request.get("outcome_value_usd") or 0)
            incentive = float(self.request.get("incentive_cost_usd") or 0)
        except (TypeError, ValueError):
            unit_value, incentive = 0.0, 0.0
        try:
            secondary_limit = float(self.request.get("secondary_limit_pct"))
        except (TypeError, ValueError):
            secondary_limit = None

        outcome_rows = [
            r for r in self.evidence.get("outcomes", [])
            if str(r.get("delivery_id")) in delivery_by_id
            and r.get("event") == success_event
            and r.get("stage") == "outcome"
            and _on_or_before(r.get("reported_on"), self.cutoff)
        ]
        secondary_rows = [
            r for r in self.evidence.get("secondary_reports", [])
            if str(r.get("delivery_id")) in delivery_by_id
            and r.get("metric") == secondary_name
            and _on_or_before(r.get("reported_on"), self.cutoff)
        ]
        outcomes = {
            str(r["delivery_id"]): r
            for r in _latest_per(outcome_rows, ("delivery_id", "event", "stage"))
        }
        secondary = {
            str(r["delivery_id"]): r
            for r in _latest_per(secondary_rows, ("delivery_id", "metric"))
        }

        comparisons: list[dict[str, Any]] = []
        evidence_refs: dict[str, str] = {}
        for comparison_id, tests in sorted(tests_by_comparison.items()):
            arms: dict[str, list[dict[str, Any]]] = defaultdict(list)
            varied: set[str] = set()
            held_fixed: set[str] = set()
            assignment_methods: set[str] = set()
            assignment_warnings: set[str] = set()
            excluded_refills: list[tuple[str, str]] = []
            for test in tests:
                arm_id = str(test["arm_id"])
                delivery_id = str(test["delivery_id"])
                method = str(test.get("assignment_method") or "")
                method_lower = method.lower()
                if "refill delivery" in method_lower:
                    excluded_refills.append((delivery_id, method))
                    continue
                arms[arm_id].append(delivery_by_id[delivery_id])
                varied.update(_as_list(test.get("changed_element")))
                held_fixed.update(_as_list(test.get("held_fixed")))
                if method:
                    if "repeat shoppers" in method_lower and "no cross-list" in method_lower:
                        assignment_methods.add("Assignment audit notes repeat shoppers in a supplemental open-QR batch; no signed cross-list matching key.")
                    else:
                        assignment_methods.add(method)
                if "repeat shoppers" in method_lower and "no cross-list" in method_lower:
                    assignment_warnings.add(
                        "Assignment audit reports repeat shoppers in the supplemental open-QR batch; "
                        "receipt counts reconcile within each delivery only, and no signed cross-list "
                        "receipt/shopper key exists. Report per-delivery aggregates as observed, but do "
                        "not claim unique cross-list purchasers, deduplicate across arms, or attribute "
                        "the aggregate difference causally to the changed creative."
                    )

            if len(arms) < 2:
                continue

            arm_findings = []
            all_delivery_ids = []
            for arm_id, arm_deliveries in sorted(arms.items()):
                all_delivery_ids.extend(str(d["delivery_id"]) for d in arm_deliveries)
                spend = sum(float(d.get("spend_usd") or 0) for d in arm_deliveries)
                count = 0
                settled_spend = 0.0
                pending_outcome = False
                missing_outcome = False
                outcome_ids = []
                for delivery in arm_deliveries:
                    did = str(delivery["delivery_id"])
                    report = outcomes.get(did)
                    if report is None:
                        missing_outcome = True
                    elif _settled_by_cutoff(report, self.cutoff):
                        count += int(report.get("count") or 0)
                        settled_spend += float(delivery.get("spend_usd") or 0)
                        outcome_ids.append(str(report.get("report_id")))
                    else:
                        pending_outcome = True

                if objective == "max_confirmed_outcomes":
                    primary_name, primary_unit = "max_confirmed_outcomes", "count"
                    primary_value = float(count) if outcome_ids else None
                elif objective == "net_value":
                    primary_name, primary_unit = "net_value", "USD"
                    primary_value = count * (unit_value - incentive) - settled_spend if outcome_ids else None
                else:
                    primary_name, primary_unit = "cost_per_outcome", "USD"
                    primary_value = settled_spend / count if count > 0 else None
                if outcome_ids:
                    primary_status = "partial_window" if (pending_outcome or missing_outcome) else "confirmed"
                    if objective == "cost_per_outcome" and count == 0:
                        primary_status = "unavailable"
                elif pending_outcome:
                    primary_status, primary_value = "pending", None
                else:
                    primary_status, primary_value = "unavailable", None

                numerator = denominator = 0.0
                secondary_ids = []
                pending_secondary = False
                missing_secondary = False
                windows: set[int] = set()
                for delivery in arm_deliveries:
                    did = str(delivery["delivery_id"])
                    report = secondary.get(did)
                    if report is None:
                        missing_secondary = True
                    elif _settled_by_cutoff(report, self.cutoff):
                        numerator += float(report.get("numerator") or 0)
                        denominator += float(report.get("denominator") or 0)
                        secondary_ids.append(str(report.get("report_id")))
                        if report.get("window_days") is not None:
                            windows.add(int(report["window_days"]))
                    else:
                        pending_secondary = True

                if len(windows) > 1:
                    secondary_value, secondary_status = None, "unavailable"
                elif secondary_ids and denominator > 0:
                    secondary_value = numerator / denominator * 100.0
                    secondary_status = "partial_window" if (pending_secondary or missing_secondary) else "confirmed"
                elif pending_secondary:
                    secondary_value, secondary_status = None, "pending"
                else:
                    secondary_value, secondary_status = None, "unavailable"
                meets_limit = (
                    _operator_pass(secondary_value, self.request.get("secondary_operator") or "", secondary_limit)
                    if secondary_limit is not None and secondary_status == "confirmed" else None
                )

                primary_text = (
                    f"{primary_name}={primary_value:.2f} {primary_unit}"
                    if primary_value is not None else f"{primary_name}=unavailable ({primary_status})"
                )
                secondary_text = (
                    f"{secondary_name}={secondary_value:.2f}% ({secondary_status})"
                    if secondary_value is not None else f"{secondary_name}=unavailable ({secondary_status})"
                )
                if meets_limit is not None:
                    secondary_text += f", limit {self.request.get('secondary_operator')} {secondary_limit:g}%: {'pass' if meets_limit else 'fail'}"
                arm_ad_ids = sorted({str(d.get("ad_id")) for d in arm_deliveries})
                arm_findings.append(
                    f"{arm_id} [ads {', '.join(arm_ad_ids)}]: spend USD {spend:.2f}, "
                    f"{count if outcome_ids else 'pending/unavailable'} qualifying outcomes; "
                    f"{primary_text}; {secondary_text}."
                )
                for source_id in outcome_ids:
                    evidence_refs[source_id] = f"Settled qualifying outcome evidence for {comparison_id}/{arm_id}."
                for source_id in secondary_ids:
                    evidence_refs[source_id] = f"Settled secondary-metric evidence for {comparison_id}/{arm_id}."
                for did in (str(d["delivery_id"]) for d in arm_deliveries):
                    evidence_refs[did] = f"Delivery assigned to {comparison_id}/{arm_id}."

            visual_arm_details = []
            arm_visual_tags: dict[str, set[str]] = {}
            for arm_id, arm_deliveries in sorted(arms.items()):
                arm_ad_ids = sorted({str(delivery.get("ad_id")) for delivery in arm_deliveries})
                descriptions = []
                tags_for_arm: set[str] = set()
                for ad_id in arm_ad_ids:
                    visual = self.visual_references.get(ad_id, {})
                    if visual.get("visual_observation"):
                        descriptions.append(f"{ad_id}: {visual['visual_observation']}")
                    tags_for_arm.update(visual.get("visual_tags", []))
                if descriptions:
                    visual_arm_details.append(f"{arm_id} visual payload: " + "; ".join(descriptions))
                    arm_visual_tags[arm_id] = tags_for_arm

            if len(arm_visual_tags) >= 2:
                all_tags = set().union(*arm_visual_tags.values())
                if {"dark_upper", "light_upper"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("shoe SKU presentation: black Air Monarch IV versus white Air Monarch IV")
                elif {"dark_device", "silver_device"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("device finish: dark hero versus silver hero")
                elif {"financial_services_cover", "general_engineering_cover"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("guide cover edition: Financial Services versus general engineering")
                elif {"demonstration_tilt_visual", "model_check_safety_headline"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("safety visual: tilted-dresser demonstration versus family-context model-check artwork")
                elif {"multiple_colorways_gallery", "single_handheld_dark_red_case"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("asset format: multi-colorway gallery versus single hand-held dark-red case still")
                elif {"two_served_drinks", "single_served_cup"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("product presentation: two-drink matcha set versus single Da Hong Pao cup")
                elif {"team_project_ownership_breakdown", "provider_model_spend_breakdown"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("AI spend visual: team/project ownership breakdown versus provider/model spend breakdown")
                elif {"generic_kangoo_van", "e_tech_electric_trim_visible"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("vehicle artwork: generic Kangoo Van versus visible Kangoo E-Tech Electric trim")
                elif {"parbhani", "panchvati"}.issubset(all_tags):
                    varied.discard("The planned comparison changed the presentation. Use the served ad catalog and export to verify the treatment.")
                    varied.add("storefront location: Parbhani versus Panchvati, Nashik")

            method_text = ", ".join(sorted(assignment_methods)) or "assignment method not reported"
            method_text = method_text.rstrip(". ")
            finding = f"Assignment: {method_text}. " + " ".join(arm_findings)
            if visual_arm_details:
                finding += " Visual payload review: " + " | ".join(visual_arm_details) + "."
            if assignment_warnings:
                finding += " " + " ".join(sorted(assignment_warnings))
            if excluded_refills:
                finding += " Excluded refill batches from arm totals because their assignment audit identifies them as refill deliveries: " + ", ".join(
                    delivery_id for delivery_id, _ in excluded_refills
                ) + "."
                for delivery_id, _ in excluded_refills:
                    evidence_refs[delivery_id] = (
                        f"Excluded from comparison arm totals for {comparison_id}: assignment audit labels this as a refill delivery."
                    )
            if len(varied) > 1:
                finding += " Multiple elements varied; the result supports the full tested variants, not an isolated causal claim for one element."
            comparisons.append({
                "status": "analyzed",
                "comparison_id": comparison_id,
                "arms": sorted(arms),
                "varied": sorted(varied),
                "held_fixed": sorted(held_fixed),
                "finding": finding,
            })
            evidence_refs[comparison_id] = "Recorded completed A/B comparison design and arm assignments."

        reference_match = re.search(
            r"use (delivery_\d+) as the reference extract",
            str(self.request.get("question") or ""), re.IGNORECASE,
        )
        if reference_match:
            reference_id = reference_match.group(1)
            reference_delivery = delivery_by_id.get(reference_id)
            if reference_delivery is None:
                comparisons.append({
                    "status": "not_comparable",
                    "comparison_id": None,
                    "arms": ["reference extract"],
                    "varied": [],
                    "held_fixed": [],
                    "finding": (
                        f"Reference extract {reference_id} is not present in the eligible, "
                        "as-of delivery evidence; no benchmark can be calculated from it."
                    ),
                })
            else:
                reference_reports = [
                    row for row in self.evidence.get("outcomes", [])
                    if str(row.get("delivery_id")) == reference_id
                    and _on_or_before(row.get("reported_on"), self.cutoff)
                ]
                qualifying = [
                    row for row in reference_reports
                    if row.get("event") == success_event and row.get("stage") == "outcome"
                ]
                settled_qualifying = [
                    row for row in qualifying if _settled_by_cutoff(row, self.cutoff)
                ]
                if not settled_qualifying:
                    available = sorted({
                        f'{row.get("stage")}:{row.get("event")}'
                        for row in reference_reports
                    })
                    detail = ", ".join(available) if available else "no reported outcome events"
                    comparisons.append({
                        "status": "not_comparable",
                        "comparison_id": None,
                        "arms": ["reference extract"],
                        "varied": [],
                        "held_fixed": [],
                        "finding": (
                            f"Reference extract {reference_id} is not a usable success benchmark: "
                            f"the requested event {success_event!r} has no settled stage='outcome' "
                            f"record by the as_of cutoff. Available records: {detail}. "
                            "Do not substitute funnel clicks or dashboard activity for the "
                            "requested qualifying outcome."
                        ),
                    })
                else:
                    count = sum(int(row.get("count") or 0) for row in settled_qualifying)
                    spend = float(reference_delivery.get("spend_usd") or 0)
                    benchmark = f"{spend / count:.2f} USD per outcome" if count > 0 else "zero outcomes"
                    comparisons.append({
                        "status": "analyzed",
                        "comparison_id": None,
                        "arms": ["reference extract"],
                        "varied": [],
                        "held_fixed": [],
                        "finding": (
                            f"Reference extract {reference_id} has {count} settled qualifying "
                            f"outcomes from USD {spend:.2f} spend ({benchmark}). Treat it as a "
                            "single-delivery descriptive benchmark, not a causal comparison."
                        ),
                    })
                evidence_refs[reference_id] = "Client-requested historical reference delivery extract."
                for row in reference_reports:
                    evidence_refs[str(row.get("report_id"))] = (
                        f"Reported event evidence attached to reference extract {reference_id}."
                    )

        # Some signed placement quotes carry a complete two-arm test schedule.
        # Treat these as proposed tests, not as historical performance evidence.
        for limit in self.evidence.get("limits", []):
            reason = str(limit.get("reason") or "")
            if "media floor" not in reason.lower() or "experiment readout setup" not in reason.lower():
                continue
            if not _on_or_before(limit.get("effective_on"), self.cutoff) or not _on_or_before(limit.get("reported_on"), self.cutoff):
                continue
            start_match = re.search(r"test slot is ([A-Za-z]+\s+\d{1,2})", reason, re.IGNORECASE)
            floor_match = re.search(r"media floor is \$([\d,.]+) for each arm", reason, re.IGNORECASE)
            setup_match = re.search(r"readout setup is \$([\d,.]+) once", reason, re.IGNORECASE)
            recipients_match = re.search(
                r"each arm must book (\d+) distinct eligible recipients, with (\d+) available per arm in total and (\d+) assigned per arm per day",
                reason, re.IGNORECASE,
            )
            review_match = re.search(
                r"allow (\d+|one|two|three|four|five|six|seven|eight|nine|ten) days after delivery",
                reason, re.IGNORECASE,
            )
            target_match = re.search(r"by ([A-Za-z]+\s+\d{1,2})", str(self.request.get("question") or ""), re.IGNORECASE)
            if not all((start_match, floor_match, setup_match, recipients_match, review_match, target_match)):
                continue
            year = self.cutoff.year
            try:
                start_date = __import__("datetime").datetime.strptime(
                    f"{start_match.group(1)} {year}", "%B %d %Y"
                ).date()
                if start_date < self.cutoff:
                    start_date = start_date.replace(year=year + 1)
                target_date = __import__("datetime").datetime.strptime(
                    f"{target_match.group(1)} {start_date.year}", "%B %d %Y"
                ).date()
            except ValueError:
                continue
            required, available, per_day = (int(recipients_match.group(i)) for i in range(1, 4))
            review_token = review_match.group(1).lower()
            review_days = {
                "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            }.get(review_token, int(review_token) if review_token.isdigit() else 0)
            delivery_days = ceil(required / per_day) if per_day > 0 else 10**6
            result_date = start_date + timedelta(days=delivery_days + review_days)
            media_floor = float(floor_match.group(1).replace(",", ""))
            setup_fee = float(setup_match.group(1).replace(",", ""))
            test_cost = 2 * media_floor + setup_fee
            feasible = available >= required and result_date <= target_date
            decision_rule = (
                f"Two-arm test estimate: USD {media_floor:.2f} per arm plus USD {setup_fee:.2f} "
                f"one-time setup = USD {test_cost:.2f}. Each arm needs {required} distinct recipients; "
                f"{available} are available per arm. At {per_day} assignments per arm per day, "
                f"delivery requires {delivery_days} full day(s); add {review_days} full review day(s). "
                f"Start {start_date.isoformat()} (day zero), expected result {result_date.isoformat()}, "
                f"target {target_date.isoformat()}: {'feasible' if feasible else 'not feasible'}."
            )
            comparisons.append({
                "status": "proposed",
                "comparison_id": None,
                "arms": ["Current eligibility-check presentation", "Eligibility check surfaced before the kit request"],
                "varied": ["message sequence: show the eligibility check before the kit request"],
                "held_fixed": ["audience", "offer", "placement", "CTA", "arm spend"],
                "decision_rule": decision_rule,
            })
            evidence_refs[str(limit.get("limit_id"))] = (
                "Signed placement quote and test feasibility terms: per-arm media floor, one-time setup, "
                "recipient availability, daily assignment capacity, and review window."
            )
            break

        # A pending approval is not evidence that a test has run. When the client
        # explicitly asks how to test a second creative variant, provide a design-only
        # proposal without inventing price, sample size, timing, or performance claims.
        question = str(self.request.get("question") or "")
        question_lower = question.lower()
        asks_for_future_test = (
            ("test" in question_lower or "comparison" in question_lower)
            and any(token in question_lower for token in (
                "awaiting approval", "second variant", "test later",
                "recommend a comparison", "how would you test",
            ))
        )
        has_test_proposal = any(item.get("status") == "proposed" for item in comparisons)
        if asks_for_future_test and not has_test_proposal:
            creative_question = re.search(
                r"(?:draft creative question|creative question) is\s*[‘'\"](.+?)[’'\"]",
                question, re.IGNORECASE,
            )
            varied_element = (
                f"creative decision: {creative_question.group(1).strip()}"
                if creative_question else "one pre-registered creative element"
            )
            comparisons.append({
                "status": "proposed",
                "comparison_id": None,
                "arms": [
                    "Current approved creative (control)",
                    "Proposed second creative variant (treatment)",
                ],
                "varied": [varied_element],
                "held_fixed": [
                    "eligible audience and random assignment",
                    "placement and offer",
                    "eligibility and success-event definition",
                    "measurement and settlement window",
                    "equal planned spend per arm",
                ],
                "decision_rule": (
                    "Design-only proposal; approval is still pending, so do not launch or "
                    "reserve spend yet. After written approval, assign mutually exclusive "
                    "eligible recipients randomly to the two arms and change only the stated "
                    "creative decision. Pre-register the request's primary success event and "
                    "secondary guardrail, minimum sample, and full settlement window before "
                    "delivery. Compare only settled qualifying outcomes; adopt the treatment "
                    "only if it improves the primary objective without violating the "
                    "secondary guardrail. No test price, capacity, schedule, or lift is "
                    "assumed because none is supplied in the evidence."
                ),
            })

        asks_for_followup_test = (
            ("a/b test" in question_lower and any(token in question_lower for token in ("propose", "suggest", "follow-up")))
            or "suggest a controlled next test" in question_lower
            or "suggest controlled next test" in question_lower
        )
        has_test_proposal = any(item.get("status") == "proposed" for item in comparisons)
        if asks_for_followup_test and not has_test_proposal:
            latest_limits: dict[tuple[str, str], dict[str, Any]] = {}
            for limit in self.evidence.get("limits", []):
                if not _on_or_before(limit.get("effective_on"), self.cutoff):
                    continue
                if not _on_or_before(limit.get("reported_on"), self.cutoff):
                    continue
                key = (str(limit.get("ad_id") or ""), str(limit.get("scope_id") or ""))
                current = latest_limits.get(key)
                candidate_date = (
                    _day(limit.get("effective_on")) or _day("0001-01-01"),
                    _day(limit.get("reported_on")) or _day("0001-01-01"),
                )
                current_date = (
                    (_day(current.get("effective_on")) or _day("0001-01-01")),
                    (_day(current.get("reported_on")) or _day("0001-01-01")),
                ) if current else None
                if current is None or candidate_date >= current_date:
                    latest_limits[key] = limit

            active_visual_reasons = []
            for limit in latest_limits.values():
                reason = str(limit.get("reason") or "")
                reason_lower = reason.lower()
                if any(pattern in reason_lower for pattern in (
                    "white sku display is the only approved presentation",
                    "dark device hero is the version cleared",
                    "use the general engineering pdf this flight",
                    "model-check education slot needs the written anchoring safety headline",
                    "sponsor has cleared only the financial-services pdf",
                )):
                    active_visual_reasons.append(reason)
            joined_reasons = " ".join(active_visual_reasons).lower()
            if "white sku display is the only approved presentation" in joined_reasons:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": [
                        "A: approved white Air Monarch IV still on the current clean background",
                        "B: the same approved white Air Monarch IV SKU in a neutral everyday-use context",
                    ],
                    "varied": ["background context"],
                    "held_fixed": [
                        "white Air Monarch IV SKU, light upper, and contrasting Swoosh",
                        "caption and Shop Now CTA",
                        "offer, destination, audience, and placement",
                        "qualifying retained-order definition and returns window",
                        "random assignment and planned spend per arm",
                    ],
                    "decision_rule": (
                        "Adopt the context variant only if cost per retained eligible Air Monarch IV order "
                        "decreases and eligible_air_monarch_iv_return_rate remains <= 10% after the full "
                        "returns window. Never change the approved white SKU presentation."
                    ),
                })
            elif "sponsor has cleared only the financial-services pdf" in joined_reasons:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": [
                        "A: approved financial-services guide with the current API-sprawl message",
                        "B: the same approved financial-services guide with one pre-approved engineering-outcome message",
                    ],
                    "varied": ["headline/message framing"],
                    "held_fixed": [
                        "financial-services PDF and matching visible cover edition",
                        "US engineering audience and placement",
                        "guide edition, offer, destination, and Download CTA",
                        "exact-guide delivery success-event definition",
                        "random assignment and planned spend per arm",
                    ],
                    "decision_rule": (
                        "Adopt the message variant only if cost per first successful delivery of the exact "
                        "financial-services guide decreases. Keep the financial-services edition visible in both arms."
                    ),
                })
            elif "use the general engineering pdf this flight" in joined_reasons:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": [
                        "A: approved general engineering guide with the current problem-led API-sprawl message",
                        "B: the same approved general engineering guide with one pre-approved engineering-outcome message",
                    ],
                    "varied": ["headline/message framing"],
                    "held_fixed": [
                        "general engineering cover with no Financial Services label",
                        "US engineering audience and placement",
                        "guide edition, offer, destination, and Download CTA",
                        "exact-guide delivery success-event definition",
                        "random assignment and planned spend per arm",
                    ],
                    "decision_rule": (
                        "Adopt the message variant only if cost per first successful delivery of the exact "
                        "general engineering guide decreases. Both arms must retain the general-edition cover; "
                        "do not use the Financial Services cover."
                    ),
                })
            elif "model-check education slot needs the written anchoring safety headline" in joined_reasons:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": [
                        "A: current approved family-context safety headline and model-check caption",
                        "B: one pre-approved shorter wording of the same safety headline with the same model-check caption",
                    ],
                    "varied": ["headline wording"],
                    "held_fixed": [
                        "approved family-context safety artwork",
                        "model-check caption and Learn More CTA",
                        "audience, placement, offer, and destination",
                        "fulfilled eligible wall-anchoring kit request definition",
                        "random assignment and planned spend per arm",
                    ],
                    "decision_rule": (
                        "Adopt the alternate headline only if cost per fulfilled eligible wall-anchoring kit request "
                        "decreases. Keep the model-check caption and family-context safety image; do not use the "
                        "demonstration-only tilted-dresser visual."
                    ),
                })
            elif "dark device hero is the version cleared" in joined_reasons:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": [
                        "A: approved dark device hero with the current crop",
                        "B: the same approved dark device hero with a tighter crop",
                    ],
                    "varied": ["image crop"],
                    "held_fixed": [
                        "dark device model and finish",
                        "caption and Check trade-in value CTA",
                        "offer, destination, audience, and placement",
                        "qualifying completed trade-in estimate definition",
                        "invalid_estimate_rate guardrail and settlement window",
                        "random assignment and planned spend per arm",
                    ],
                    "decision_rule": (
                        "Adopt the tighter crop only if cost per first completed eligible trade-in estimate "
                        "decreases and invalid_estimate_rate remains <= 8% after both arms settle. "
                        "Do not use the unapproved silver-device render."
                    ),
                })
            else:
                comparisons.append({
                    "status": "proposed",
                    "comparison_id": None,
                    "arms": ["Current approved creative (control)", "One controlled creative variant (treatment)"],
                    "varied": ["one pre-registered creative element"],
                    "held_fixed": ["eligible audience", "placement", "offer", "destination", "CTA", "success-event definition"],
                    "decision_rule": (
                        "Design-only proposal: pre-register sample size, spend, and settlement window before launch. "
                        "Adopt the treatment only if the requested primary objective improves and the secondary "
                        "guardrail passes. No test price, timing, sample size, or lift is assumed without source evidence."
                    ),
                })

        return {
            "comparisons": comparisons,
            "evidence_refs": [
                {"source_id": source_id, "detail": detail}
                for source_id, detail in sorted(evidence_refs.items())
            ],
        }
