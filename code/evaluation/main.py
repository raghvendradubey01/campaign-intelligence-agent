"""Structural and mechanical constraint evaluator for generated campaign plans.

This evaluator checks the output contract, budget reconciliation, scope/ad caps,
eligibility, and the evidence status of funded candidates. It does not claim to
prove campaign-specific semantics or global optimality.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from data_store import CampaignData
from constraint_engine import ConstraintEngine
from output_validator import validate

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "starter" / "dataset"


def _json_array(row: dict[str, str], column: str) -> list[dict[str, Any]]:
    value = json.loads(row[column])
    if not isinstance(value, list):
        raise ValueError(f"{column} must be a JSON array")
    return value


def _output_count(row: dict[str, str], column: str) -> int:
    """Count parsed output objects for a concise per-case audit trail."""
    try:
        value = json.loads(row.get(column, "[]"))
        return len(value) if isinstance(value, list) else 0
    except (TypeError, json.JSONDecodeError):
        return 0


def _evidence_summary(evidence: dict[str, Any]) -> str:
    labels = (
        ("scopes", "scopes"), ("deliveries", "deliveries"),
        ("ads", "ads"), ("peer_ads", "peer ads"), ("outcomes", "outcome reports"),
        ("secondary_reports", "secondary reports"), ("limits", "limit records"),
        ("ab_tests", "A/B records"), ("video_segments", "video segments"),
    )
    return ", ".join(f"{len(evidence.get(key, []))} {label}" for key, label in labels)


def _audit_case(request: dict[str, str], row: dict[str, str], store: CampaignData) -> list[str]:
    errors: list[str] = []
    case_id = request["case_id"]
    try:
        budget = float(request.get("budget_usd") or 0)
        unallocated = float(row["unallocated_budget_usd"])
        allocations = _json_array(row, "allocations_json")
        metrics = _json_array(row, "decision_metrics_json")
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        return [f"{case_id}: cannot audit parsed output: {exc}"]

    allocated_total = 0.0
    scope_totals: dict[str, float] = {}
    pair_totals: dict[tuple[str, str], float] = {}
    shared_cap_totals: dict[str, float] = {}
    shared_cap_details: dict[str, dict[str, Any]] = {}
    metrics_by_pair = {
        (str(m.get("ad_variant_id")), str(m.get("scope", {}).get("scope_id"))): m
        for m in metrics
    }

    evidence = store.case_evidence(request)
    constraints = ConstraintEngine(evidence, request["as_of"], request)
    scopes = {str(s["scope_id"]): s for s in evidence["scopes"]}

    for item in allocations:
        try:
            ad_id = str(item["ad_variant_id"])
            scope_id = str(item["scope"]["scope_id"])
            amount = float(item["allocation_usd"])
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"{case_id}: malformed allocation: {exc}")
            continue
        if amount <= 0:
            errors.append(f"{case_id}: non-positive allocation for {ad_id}/{scope_id}")
            continue

        allocated_total += amount
        scope_totals[scope_id] = scope_totals.get(scope_id, 0.0) + amount
        pair = (ad_id, scope_id)
        pair_totals[pair] = pair_totals.get(pair, 0.0) + amount

        scope = scopes.get(scope_id)
        if scope is None:
            errors.append(f"{case_id}: unknown scope {scope_id}")
            continue
        limit = constraints.candidate_limit(ad_id, scope)
        for shared_cap in limit.get("shared_caps", []):
            cap_id = str(shared_cap["shared_cap_id"])
            shared_cap_totals[cap_id] = shared_cap_totals.get(cap_id, 0.0) + amount
            shared_cap_details[cap_id] = shared_cap
        if not limit["eligible"]:
            errors.append(f"{case_id}: funded ineligible or blocked candidate {ad_id}/{scope_id}: {limit.get('blocked_reason')}")
        metric = metrics_by_pair.get(pair)
        if metric is None:
            errors.append(f"{case_id}: missing decision metric for funded candidate {ad_id}/{scope_id}")
        else:
            primary = metric.get("primary") or {}
            secondary = metric.get("secondary") or {}
            if primary.get("status") != "confirmed":
                errors.append(f"{case_id}: funded candidate {ad_id}/{scope_id} has non-confirmed primary evidence")
            if secondary.get("status") != "confirmed" or secondary.get("meets_limit") is not True:
                errors.append(f"{case_id}: funded candidate {ad_id}/{scope_id} has not proven its secondary limit")

    if abs((allocated_total + unallocated) - budget) > 0.02:
        errors.append(
            f"{case_id}: budget does not reconcile (allocated {allocated_total:.2f} + "
            f"unallocated {unallocated:.2f} != budget {budget:.2f})"
        )

    for scope_id, total in scope_totals.items():
        raw_cap = scopes[scope_id].get("max_spend_usd")
        if raw_cap not in (None, ""):
            cap = float(raw_cap)
            if total - cap > 0.02:
                errors.append(f"{case_id}: scope {scope_id} exceeds shared cap {cap:.2f} with {total:.2f}")

    for (ad_id, scope_id), total in pair_totals.items():
        if scope_id not in scopes:
            continue
        limit = constraints.candidate_limit(ad_id, scopes[scope_id])
        ad_cap = limit.get("ad_cap_usd")
        if ad_cap is not None and total - float(ad_cap) > 0.02:
            errors.append(f"{case_id}: ad {ad_id} in {scope_id} exceeds ad cap {float(ad_cap):.2f}")

    for cap_id, total in shared_cap_totals.items():
        cap = shared_cap_details[cap_id]
        ceiling = float(cap["max_spend_usd"])
        if total - ceiling > 0.02:
            errors.append(
                f"{case_id}: cross-ad shared cap {cap_id} for "
                f"{', '.join(cap['ad_ids'])} is {ceiling:.2f}, allocated {total:.2f}"
            )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a generated campaign output CSV")
    parser.add_argument("output", nargs="?", default=str(ROOT / "output.csv"), help="Output CSV to audit")
    parser.add_argument("--sample", action="store_true", help="Audit against the 37 published sample requests")
    args = parser.parse_args()
    output_path = Path(args.output).resolve()
    if args.sample:
        requests_path = DATA / "sample_marketing_requests.csv"
    else:
        requests_path = DATA / "marketing_requests.csv"
    if not requests_path.exists():
        raise SystemExit("Missing official dataset. Run: py scripts/bootstrap_dataset.py")
    with requests_path.open("r", encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    expected = {r["case_id"] for r in requests}
    structural_errors = validate(output_path, expected)

    output_rows: dict[str, dict[str, str]] = {}
    if output_path.exists():
        with output_path.open("r", encoding="utf-8-sig", newline="") as handle:
            output_rows = {r["case_id"]: r for r in csv.DictReader(handle)}

    semantic_errors: list[str] = []
    with CampaignData() as store:
        for request in requests:
            case_id = request["case_id"]
            row = output_rows.get(case_id)
            if row is None:
                continue
            semantic_errors.extend(_audit_case(request, row, store))

    all_errors = structural_errors + semantic_errors
    error_by_case: dict[str, list[str]] = {}
    for error in all_errors:
        case_id = error.split(":", 1)[0]
        error_by_case.setdefault(case_id, []).append(error)

    lines = [
        "# Evaluation report",
        "",
        f"- Scored requests: {len(requests)}",
        f"- Output rows found: {len(output_rows)}",
        f"- Structural issues: {len(structural_errors)}",
        f"- Mechanical constraint issues: {len(semantic_errors)}",
        "",
        "> This evaluator checks output structure, budget arithmetic, eligible placements, published caps, and evidence status for funded candidates. It does not certify the correctness of campaign-specific terms, creative claims, A/B interpretation, or global optimality.",
        "",
        "## Per-case verdicts",
        "",
    ]
    with CampaignData() as report_store:
        for request in requests:
            case_id = request["case_id"]
            row = output_rows.get(case_id)
            if row is None:
                status = "FAIL"
                reason = "Missing output row."
                audit_steps = "Evidence retrieval and output checks could not be completed."
            else:
                if error_by_case.get(case_id):
                    status = "FAIL"
                    reason = " ".join(error_by_case[case_id])
                else:
                    status = "MECHANICAL_PASS"
                    reason = "Budget, eligibility, published caps, and funded-evidence status checks passed."

                evidence = report_store.case_evidence(request)
                audit_steps = (
                    f"Cutoff {request.get('as_of')}; retrieved {_evidence_summary(evidence)}. "
                    f"Output contains {_output_count(row, 'allocations_json')} allocations, "
                    f"{_output_count(row, 'decision_metrics_json')} metric records, "
                    f"{_output_count(row, 'creative_recommendations_json')} creative recommendations, "
                    f"{_output_count(row, 'comparisons_json')} comparisons, and "
                    f"{_output_count(row, 'evidence_refs_json')} evidence references."
                )
            lines.append(f"- **{case_id} — {status}:** {reason} **Audit steps:** {audit_steps}")

    lines.extend(["", "## Global findings", ""])
    lines.extend([f"- {error}" for error in all_errors] or ["- No structural or mechanical constraint errors detected."])
    if args.sample and output_path.name.startswith("baseline"):
        report_name = "baseline_sample_evaluation.md"
    elif output_path.name.startswith("baseline"):
        report_name = "baseline_evaluation.md"
    else:
        report_name = "evaluation.md"
    report_path = Path(__file__).resolve().parent / report_name
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {report_path}")
    print(f"Structural issues: {len(structural_errors)}; mechanical issues: {len(semantic_errors)}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
