"""Campaign Intelligence Agent CLI.

Supports dataset preflight, case-level evidence inspection, and a clearly
labelled generic baseline run. The baseline is diagnostic, not a final
submission: campaign-specific booking and creative rules are still pending.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from data_store import CampaignData
from evidence_engine import EvidenceEngine
from constraint_engine import ConstraintEngine
from decision_engine import DecisionEngine

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "starter" / "dataset"
OUTPUT_FIELDS = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale",
]


def _json_cell(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def inspect_case(case_id: str) -> int:
    with CampaignData() as store:
        requests = store.requests()
        request = next((row for row in requests if row.get("case_id") == case_id), None)
        if request is None:
            print(f"Unknown case_id: {case_id}")
            return 2
        evidence = store.case_evidence(request)
        metrics = EvidenceEngine(evidence, request).reconstruct()
        constraints = ConstraintEngine(evidence, request.get("as_of"))

    summary = {
        "case_id": case_id,
        "as_of": request.get("as_of"),
        "objective": request.get("objective"),
        "success_event": request.get("success_event"),
        "eligible_scopes": sum(1 for s in evidence["scopes"] if bool(s.get("eligible"))),
        "retrieved_deliveries": len(evidence["deliveries"]),
        "ad_scope_metric_records": [
            {
                "ad_variant_id": item["ad_variant_id"],
                "scope_id": item["scope_id"],
                "spend_observed_usd": item["spend_observed_usd"],
                "primary": item["primary"],
                "secondary": item["secondary"],
                "spend_limits": constraints.candidate_limit(item["ad_variant_id"], item["scope"]),
                "evidence": item["evidence"],
            }
            for item in metrics
        ],
        "note": "Evidence preview only; this is not an allocation recommendation.",
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def build_baseline(output_path: Path) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with CampaignData() as store:
        requests = store.requests()
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
            writer.writeheader()
            for index, request in enumerate(requests, start=1):
                evidence = store.case_evidence(request)
                plan = DecisionEngine(evidence, request).recommend()
                writer.writerow({
                    "case_id": request["case_id"],
                    "allocations_json": _json_cell(plan["allocations"]),
                    "unallocated_budget_usd": f'{plan["unallocated_budget_usd"]:.2f}',
                    "decision_metrics_json": _json_cell(plan["decision_metrics"]),
                    "creative_recommendations_json": _json_cell(plan["creative_recommendations"]),
                    "comparisons_json": _json_cell(plan["comparisons"]),
                    "evidence_refs_json": _json_cell(plan["evidence_refs"]),
                    "rationale": plan["rationale"],
                })
                if index % 50 == 0:
                    print(f"Processed {index}/{len(requests)} requests...")
    print(f"Wrote diagnostic baseline: {output_path}")
    print("This file is NOT the final submission; campaign-specific constraints and creative proposals are still pending.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Campaign evidence and baseline planner")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--inspect-case", help="Inspect one case, e.g. case_01")
    group.add_argument("--build-baseline", action="store_true",
                       help="Build a diagnostic baseline CSV for all requests")
    parser.add_argument("--baseline-path", default=str(ROOT / "baseline_output.csv"),
                        help="Diagnostic CSV path (default: baseline_output.csv)")
    args = parser.parse_args()

    requests_path = DATA_DIR / "marketing_requests.csv"
    if not requests_path.exists():
        print("Official challenge data not found.")
        print("Run: py scripts/bootstrap_dataset.py")
        return 2

    if args.inspect_case:
        return inspect_case(args.inspect_case)
    if args.build_baseline:
        return build_baseline(Path(args.baseline_path))

    with CampaignData() as store:
        requests = store.requests()
    print(f"Found {len(requests)} scored requests.")
    print(f"Found {len(list(DATA_DIR.glob('*.sqlite')))} SQLite databases.")
    print("Cutoff-aware evidence, spend constraints, objective ranking, and A/B analysis are available.")
    print("Run unit tests: py -m unittest discover -s tests -v")
    print("Inspect a case: py code/main.py --inspect-case case_01")
    print("Build diagnostic baseline: py code/main.py --build-baseline")
    print("No final output.csv generated: campaign-specific rules and creative proposals are still in development.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
