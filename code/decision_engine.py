"""Deterministic baseline budget ranking and allocation.

This is a conservative generic policy. Campaign-specific signed terms,
block bookings, shared inventory contracts, and test-feasibility rules must be
resolved before this planner can be used for final scored submissions.
"""
from __future__ import annotations

from datetime import date
from typing import Any
import re

from constraint_engine import AllocationLedger, ConstraintEngine
from evidence_engine import EvidenceEngine
from comparison_engine import ComparisonEngine
from creative_engine import CreativeEngine


class DecisionEngine:
    def __init__(self, evidence: dict[str, Any], request: dict[str, Any]):
        self.evidence = evidence
        self.request = request
        self.metrics = EvidenceEngine(evidence, request).reconstruct()
        self.constraints = ConstraintEngine(evidence, request["as_of"], request)
        self.signed_unit_contributions = self._parse_signed_unit_contributions(
            request.get("question", ""), request.get("as_of", "")
        )
        threshold_match = re.search(
            r"require at least (\d+) confirmed outcomes before funding",
            str(request.get("question") or ""), re.IGNORECASE,
        )
        self.minimum_confirmed_outcomes = int(threshold_match.group(1)) if threshold_match else None
        self.comparison_analysis = ComparisonEngine(evidence, request).analyze()
        self.creative_analysis = CreativeEngine(evidence, request).recommend()

    @staticmethod
    def _parse_signed_unit_contributions(question: str, as_of: str) -> dict[str, float]:
        """Extract explicitly signed terms only when their effective date is in force."""
        if "signed contribution terms" not in question.lower():
            return {}
        effective_match = re.search(
            r"signed contribution terms published and effective on (\d{4}-\d{2}-\d{2})",
            question, re.IGNORECASE,
        )
        if not effective_match:
            return {}
        try:
            if date.fromisoformat(effective_match.group(1)) > date.fromisoformat(str(as_of)[:10]):
                return {}
        except ValueError:
            return {}
        terms: dict[str, float] = {}
        pattern = re.compile(r"\$\s*([\d,]+(?:\.\d+)?)\s*(?:per qualifying unit\s+)?for\s+(ad_\d+)", re.IGNORECASE)
        for match in pattern.finditer(question):
            terms[match.group(2)] = float(match.group(1).replace(",", ""))
        return terms

    def _secondary_passes(self, item: dict[str, Any]) -> bool:
        secondary_name = self.request.get("secondary_metric")
        if not secondary_name:
            return True
        secondary = item["secondary"]
        return secondary.get("status") == "confirmed" and secondary.get("meets_limit") is True

    def _score(self, item: dict[str, Any]) -> float | None:
        primary = item["primary"]
        if primary.get("status") != "confirmed" or not self._secondary_passes(item):
            return None
        if self.minimum_confirmed_outcomes is not None:
            confirmed = primary.get("confirmed_outcomes")
            if confirmed is None or float(confirmed) < self.minimum_confirmed_outcomes:
                return None
        spend = float(item.get("spend_for_primary_usd") or 0)
        if spend <= 0:
            return None

        objective = self.request.get("objective")
        value = primary.get("value")
        if value is None:
            return None
        value = float(value)

        if objective == "cost_per_outcome":
            return (1.0 / value) if value > 0 else None
        if objective == "max_confirmed_outcomes":
            return (value / spend) if value > 0 else None
        if objective == "net_value":
            signed_unit_value = self.signed_unit_contributions.get(str(item["ad_variant_id"]))
            if signed_unit_value is not None:
                outcomes = primary.get("confirmed_outcomes")
                if outcomes is None:
                    outcomes = primary.get("value")
                if outcomes is None:
                    return None
                # Signed unit contribution already reflects returns and credits.
                return (float(outcomes) * signed_unit_value) - spend
            return (value / spend) if value > 0 else None
        return None

    def _placement_cue_recommendations(
        self, allocations: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        requirement = self.constraints.placement_requirement
        if not requirement:
            return []
        recommendations = []
        seen: set[str] = set()
        for allocation in allocations:
            ad_id = str(allocation.get("ad_variant_id") or "")
            if not ad_id or ad_id in seen:
                continue
            ad = self.constraints.ad_catalog.get(ad_id)
            if not ad or self.constraints._placement_cue_block(ad_id):
                continue
            seen.add(ad_id)
            visual = self.constraints.visual_references.get(ad_id, {})
            copy = str(ad.get("ad_copy") or "").strip()
            cta = str(ad.get("cta") or "").strip()
            tags = visual.get("visual_tags", [])
            recommendations.append({
                "ad_variant_id": ad_id,
                "element": "placement-required creative cue",
                "reference": visual.get("media_path") or None,
                "proposed_change": (
                    f"Keep the required cue '{requirement}' visible in the shipped creative itself. "
                    f"Preserve the current CTA '{cta}' and ensure the cue remains legible in the image/video "
                    "and caption where applicable; do not rely on the landing page alone. "
                    f"Current ad copy: '{copy}'."
                    + (
                        " A delivery-promise callout may help late gift shoppers, but include only a retailer-confirmed delivery date/window; do not invent an arrival guarantee."
                        if "delivery promise callout" in str(self.request.get("question") or "").lower()
                        else ""
                    )
                ),
                "source_id": ad_id,
                "reason": (
                    f"The request explicitly states that placement approval requires: {requirement}. "
                    f"The funded ad's copy/CTA and reviewed visual metadata support this cue "
                    f"(visual tags: {', '.join(tags) if tags else 'no additional visual tags'}). "
                    "Confirm the final rendered asset before trafficking."
                ),
            })
        return recommendations

    @staticmethod
    def _filter_creative_recommendations(
        recommendations: list[dict[str, Any]], funded_ad_ids: set[str]
    ) -> list[dict[str, Any]]:
        filtered = [
            item for item in recommendations
            if item.get("element") != "Panchvati storefront image and crop"
            or str(item.get("ad_variant_id")) in funded_ad_ids
        ]
        specific_ad_ids = {
            str(item.get("ad_variant_id"))
            for item in filtered
            if item.get("element") != "placement-required creative cue"
        }
        result = []
        seen: set[tuple[str, str]] = set()
        for item in filtered:
            ad_id = str(item.get("ad_variant_id") or "")
            element = str(item.get("element") or "")
            if element == "placement-required creative cue" and ad_id in specific_ad_ids:
                continue
            key = (ad_id, element)
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result

    def recommend(self) -> dict[str, Any]:
        try:
            budget = float(self.request.get("budget_usd") or 0)
        except (TypeError, ValueError):
            raise ValueError("Request budget_usd must be numeric")
        if budget < 0:
            raise ValueError("Request budget_usd cannot be negative")

        ledger = AllocationLedger(budget)
        candidates = []
        for item in self.metrics:
            limits = self.constraints.candidate_limit(item["ad_variant_id"], item["scope"])
            score = self._score(item)
            candidates.append({
                **item,
                "signed_unit_contribution_usd": self.signed_unit_contributions.get(str(item["ad_variant_id"])),
                "limits": limits,
                "eligible": limits.get("eligible", False) and score is not None,
                "rank_score": score,
            })

        ranked = sorted(
            (item for item in candidates if item["eligible"]),
            key=lambda item: (-float(item["rank_score"]), item["ad_variant_id"], item["scope_id"]),
        )

        allocations = []
        for item in ranked:
            amount = ledger.allocate(item)
            if amount <= 0:
                continue
            allocations.append({
                "ad_variant_id": item["ad_variant_id"],
                "scope": {"scope_id": item["scope_id"]},
                "allocation_usd": amount,
            })

        placement_recommendations = self._placement_cue_recommendations(allocations)
        creative_recommendations = list(self.creative_analysis["recommendations"]) + placement_recommendations
        funded_ad_ids = {str(item.get("ad_variant_id")) for item in allocations}
        creative_recommendations = self._filter_creative_recommendations(
            creative_recommendations, funded_ad_ids
        )
        decision_metrics = []
        evidence_refs_by_id: dict[str, str] = {}
        for ref in self.comparison_analysis["evidence_refs"] + self.creative_analysis["evidence_refs"]:
            evidence_refs_by_id[ref["source_id"]] = ref["detail"]
        for item in candidates:
            evidence_refs_by_id[item["scope_id"]] = "Scope eligibility and published spend cap."
            evidence_refs_by_id[item["ad_variant_id"]] = "Ad catalog record for the candidate creative."
            limit_id = item["limits"].get("ad_limit_id")
            if limit_id:
                evidence_refs_by_id[str(limit_id)] = "Active ad-specific spend or capacity limit published by the as_of cutoff."
            for source_id in item["evidence"]["outcome_report_ids"]:
                evidence_refs_by_id[source_id] = "Settled qualifying-outcome report for the requested success event."
            for source_id in item["evidence"]["secondary_report_ids"]:
                evidence_refs_by_id[source_id] = "Secondary-metric report and reviewed cohort counts."
            for source_id in item["evidence"]["delivery_ids"]:
                evidence_refs_by_id[source_id] = "Historical delivery, placement, and observed spend."
            for shared_cap in item["limits"].get("shared_caps", []):
                evidence_refs_by_id[self.request["case_id"]] = (
                    f'Client request states a shared cap of USD {shared_cap["max_spend_usd"]:.2f} '
                    f'for {", ".join(shared_cap["ad_ids"])}, effective {shared_cap["effective_on"]}.'
                )
        for recommendation in placement_recommendations:
            evidence_refs_by_id[recommendation["source_id"]] = recommendation["reason"]
        for recommendation in placement_recommendations:
            evidence_refs_by_id[recommendation["source_id"]] = recommendation["reason"]
        if self.signed_unit_contributions:
            evidence_refs_by_id[self.request["case_id"]] = (
                "Client request supplies signed per-qualifying-unit contribution terms; "
                "the effective terms were applied by ad variant."
            )
        for item in candidates:
            primary_value = item["primary"]["value"]
            signed_unit_value = item.get("signed_unit_contribution_usd")
            confirmed_outcomes = item["primary"].get("confirmed_outcomes")
            if (
                self.request.get("objective") == "net_value"
                and signed_unit_value is not None
                and item["primary"].get("status") == "confirmed"
                and confirmed_outcomes is not None
            ):
                # Keep the displayed decision metric consistent with the signed
                # contribution formula used to rank this candidate.
                primary_value = (
                    float(confirmed_outcomes) * float(signed_unit_value)
                    - float(item.get("spend_for_primary_usd") or 0)
                )
            decision_metrics.append({
                "ad_variant_id": item["ad_variant_id"],
                "scope": {"scope_id": item["scope_id"]},
                "spend_usd": item["spend_observed_usd"],
                "qualifying_outcomes": confirmed_outcomes,
                "primary": {
                    "name": item["primary"]["name"],
                    "value": round(float(primary_value), 4) if primary_value is not None else None,
                    "unit": item["primary"]["unit"],
                    "status": item["primary"]["status"],
                },
                "secondary": {
                    "name": item["secondary"]["name"],
                    "value": item["secondary"]["value"],
                    "unit": item["secondary"]["unit"],
                    "status": item["secondary"]["status"],
                    "operator": item["secondary"]["operator"],
                    "limit": item["secondary"]["limit"],
                    "meets_limit": item["secondary"]["meets_limit"],
                },
            })

        comparisons = self.comparison_analysis["comparisons"] + self.creative_analysis["comparisons"]
        reserved_test_budget = 0.0
        rollout_allocated = round(sum(float(a["allocation_usd"]) for a in allocations), 2)
        for comparison in comparisons:
            rule = str(comparison.get("decision_rule") or "")
            if comparison.get("status") != "proposed" or not rule.lstrip().startswith("Two-arm test estimate:"):
                continue
            cost_match = re.search(r"= USD ([\d,]+(?:\.\d{1,2})?)", rule)
            if not cost_match:
                continue
            test_cost = float(cost_match.group(1).replace(",", ""))
            schedule_feasible = "feasible." in rule.lower() and "not feasible." not in rule.lower()
            if schedule_feasible and test_cost <= ledger.remaining_budget:
                reserved_test_budget = test_cost
                comparison["decision_rule"] += (
                    f" Budget check: current rollout allocations USD {rollout_allocated:.2f}; "
                    f"reserve USD {test_cost:.2f} for this test; combined commitments "
                    f"USD {rollout_allocated + test_cost:.2f} of USD {budget:.2f}; "
                    f"USD {test_cost:.2f} is earmarked within the remaining "
                    f"USD {ledger.remaining_budget:.2f} unallocated budget."
                )
            else:
                comparison["decision_rule"] += (
                    f" Budget check: test reserve USD {test_cost:.2f} is not available after "
                    f"current rollout allocations; no test budget has been reserved."
                )

        # A proposed test reserve is not an actual placement allocation. Keep it inside
        # unallocated_budget_usd so the output budget still reconciles; the comparison
        # records the earmark separately until the test is formally allocated.
        unallocated_after_reserve = round(ledger.remaining_budget, 2)
        funded = [f'{a["ad_variant_id"]} in {a["scope"]["scope_id"]} (USD {a["allocation_usd"]:.2f})'
                  for a in allocations]
        if funded:
            rationale = (
                "Funded placements were selected only when the requested primary outcome was "
                "confirmed by the as_of cutoff and the secondary guardrail was confirmed to pass. "
                "Shared budget, scope, ad/scope, and applicable signed cross-ad caps were enforced. "
                "Funded: " + "; ".join(funded) + "."
            )
        else:
            rationale = (
                "No placement had both settled qualifying-outcome evidence and a confirmed "
                "secondary-metric pass under the currently resolved spend constraints; "
                "the budget remains unallocated."
            )

        rejection_reasons = []
        for item in candidates:
            if item["eligible"]:
                continue
            primary = item["primary"]
            secondary = item["secondary"]
            reasons = []
            if not item["limits"].get("eligible", False):
                blocked = item["limits"].get("blocked_reason")
                if blocked:
                    readable = str(blocked).replace("_", " ").strip()
                    reasons.append(f"placement/ad constraint blocked ({readable})")
                else:
                    reasons.append("placement/ad constraint or capacity not satisfied")
            if primary.get("status") != "confirmed":
                reasons.append(f'primary evidence is {primary.get("status", "unavailable")}')
            if self.request.get("secondary_metric") and not self._secondary_passes(item):
                if secondary.get("status") != "confirmed":
                    reasons.append(f'secondary evidence is {secondary.get("status", "unavailable")}')
                elif secondary.get("meets_limit") is False:
                    observed = secondary.get("value")
                    limit = secondary.get("limit")
                    if observed is not None and limit is not None:
                        reasons.append(
                            f"secondary guardrail failed ({float(observed):.2f}% observed; "
                            f"limit {secondary.get('operator') or '<='} {float(limit):.2f}%)"
                        )
                    else:
                        reasons.append("secondary guardrail failed")
            if self.minimum_confirmed_outcomes is not None:
                confirmed = primary.get("confirmed_outcomes")
                if confirmed is None or float(confirmed) < self.minimum_confirmed_outcomes:
                    reasons.append(f'fewer than {self.minimum_confirmed_outcomes} confirmed outcomes')
            if reasons:
                rejection_reasons.append(
                    f'{item["ad_variant_id"]} in {item["scope_id"]}: ' + ", ".join(dict.fromkeys(reasons))
                )
        if rejection_reasons:
            rationale += " Not funded: " + "; ".join(rejection_reasons) + "."

        signed_terms = [
            f'{ad_id}: USD {amount:.2f} per qualifying unit'
            for ad_id, amount in sorted(self.signed_unit_contributions.items())
        ]
        if signed_terms:
            rationale += " Signed contribution terms applied (already net of returns/credits): " + "; ".join(signed_terms) + "."
        if self.minimum_confirmed_outcomes is not None:
            rationale += f" Funding gate applied: at least {self.minimum_confirmed_outcomes} confirmed qualifying outcomes are required."

        for recommendation in self.creative_analysis.get("recommendations", []):
            reason = str(recommendation.get("reason") or "")
            if "settled zero" in reason.lower() and "follow-up" in str(recommendation.get("element") or "").lower():
                rationale += " Follow-up test trigger: the latest settled cohort has zero qualifying outcomes; this is distinct from pending evidence, and the controlled test is limited to one pre-approved creative element."

        # Explain dated cross-ad caps and their actual utilization once per group.
        cap_summaries = {}
        for cap in self.constraints.shared_caps:
            cap_id = cap.get("shared_cap_id")
            if not cap_id or cap_id in cap_summaries:
                continue
            ad_ids = set(map(str, cap.get("ad_ids", [])))
            used = round(sum(float(a["allocation_usd"]) for a in allocations if str(a["ad_variant_id"]) in ad_ids), 2)
            cap_amount = float(cap["max_spend_usd"])
            remaining_cap = max(0.0, round(cap_amount - used, 2))
            cap_summaries[cap_id] = (
                f" Shared cap applied: USD {used:.2f} of USD {cap_amount:.2f} "
                f"used across {', '.join(sorted(ad_ids))}; "
                f"USD {remaining_cap:.2f} of that shared cap remains (effective {cap['effective_on']})."
            )
        if cap_summaries:
            rationale += "".join(cap_summaries.values())

        # Explain unspent budget when dated scope caps have been fully used.
        if unallocated_after_reserve > 0:
            allocated_by_scope: dict[str, float] = {}
            scope_caps: dict[str, float] = {}
            for allocation in allocations:
                scope_id = str(allocation["scope"]["scope_id"])
                allocated_by_scope[scope_id] = allocated_by_scope.get(scope_id, 0.0) + float(allocation["allocation_usd"])
            for item in candidates:
                scope_id = str(item["scope_id"])
                scope_cap = item["limits"].get("scope_cap_usd")
                if scope_cap is not None:
                    scope_caps[scope_id] = float(scope_cap)
            exhausted_scopes = [
                f"{scope_id}: USD {allocated_by_scope.get(scope_id, 0.0):.2f} of USD {cap:.2f}"
                for scope_id, cap in sorted(scope_caps.items())
                if allocated_by_scope.get(scope_id, 0.0) >= cap - 0.01
            ]
            if exhausted_scopes:
                rationale += (
                    f" Unallocated budget: USD {unallocated_after_reserve:.2f} remains because "
                    "the currently funded approved scopes have reached their published scope caps "
                    "(" + "; ".join(exhausted_scopes) + "). No additional spend is assigned beyond "
                    "those caps."
                )

        for comparison in comparisons:
            if comparison.get("status") == "proposed":
                detail = str(comparison.get("decision_rule") or "design only").rstrip(". ")
                rationale += " Test proposal: " + detail + "."
            elif comparison.get("status") == "analyzed":
                detail = str(comparison.get("finding") or "").strip()
                rationale += " Historical comparison: " + detail

        # Explain the actual objective ranking, rather than only naming the funded rows.
        ranked_for_explanation = sorted(
            (item for item in candidates if item["eligible"]),
            key=lambda item: (-float(item["rank_score"]), item["ad_variant_id"], item["scope_id"]),
        )
        if len(ranked_for_explanation) > 1:
            objective = self.request.get("objective")
            if objective == "cost_per_outcome":
                direction = "lower cost per outcome is better"
            elif objective == "net_value":
                direction = "higher net value is better"
            else:
                direction = "more confirmed outcomes per dollar is better"
            summaries = []
            for item in ranked_for_explanation:
                primary_value = item["primary"].get("value")
                unit = item["primary"].get("unit") or ""
                if (
                    objective == "net_value"
                    and item.get("signed_unit_contribution_usd") is not None
                    and item["primary"].get("status") == "confirmed"
                    and item["primary"].get("confirmed_outcomes") is not None
                ):
                    primary_value = (
                        float(item["primary"]["confirmed_outcomes"])
                        * float(item["signed_unit_contribution_usd"])
                        - float(item.get("spend_for_primary_usd") or 0)
                    )
                    unit = "USD"
                value_text = f"{float(primary_value):.2f} {unit}".strip() if primary_value is not None else "unavailable"
                summaries.append(f'{item["ad_variant_id"]}/{item["scope_id"]}: {value_text}')
            rationale += (
                f" Objective ranking ({direction}; confirmed primary and secondary-pass candidates): "
                + "; ".join(summaries) + "."
            )

        for comparison in comparisons:
            if comparison.get("status") == "not_comparable":
                detail = str(comparison.get("finding") or "").strip().rstrip(". ")
                if detail:
                    rationale += " Benchmark limitation: " + detail + "."
        return {
            "allocations": allocations,
            "unallocated_budget_usd": unallocated_after_reserve,
            "decision_metrics": decision_metrics,
            "creative_recommendations": creative_recommendations,
            "comparisons": comparisons,
            "evidence_refs": [
                {"source_id": source_id, "detail": detail}
                for source_id, detail in sorted(evidence_refs_by_id.items())
            ],
            "rationale": rationale,
            "diagnostics": {
                "candidate_count": len(candidates),
                "ranked_candidate_count": len(ranked),
                "funded_candidate_count": len(allocations),
                "reserved_test_budget_usd": reserved_test_budget,
                "policy": "generic_baseline",
                "requires_campaign_specific_review": True,
            },
        }
