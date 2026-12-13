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
from output_validator import validate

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
        constraints = ConstraintEngine(evidence, request.get("as_of"), request)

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


def build_baseline(output_path: Path, sample_only: bool = False) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with CampaignData() as store:
        if sample_only:
            sample_path = DATA_DIR / "sample_marketing_requests.csv"
            with sample_path.open("r", encoding="utf-8-sig", newline="") as sample_file:
                requests = list(csv.DictReader(sample_file))
        else:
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



def _trace_record(request: dict, evidence: dict, plan: dict) -> dict:
    """Capture a compact, source-linked decision trace for one scored request."""
    id_fields = {
        "scopes": "scope_id",
        "deliveries": "delivery_id",
        "ads": "ad_id",
        "peer_ads": "ad_id",
        "outcomes": "report_id",
        "secondary_reports": "report_id",
        "limits": "limit_id",
        "ab_tests": "comparison_id",
        "video_segments": "segment_report_id",
    }
    source_ids = {}
    record_counts = {}
    for kind, id_field in id_fields.items():
        rows = evidence.get(kind, [])
        record_counts[kind] = len(rows)
        source_ids[kind] = sorted({
            str(row[id_field]) for row in rows
            if row.get(id_field) not in (None, "")
        })

    return {
        "trace_version": "1.0",
        "case_id": request["case_id"],
        "campaign_id": request.get("campaign_id"),
        "as_of": request.get("as_of"),
        "request": {
            key: request.get(key) for key in (
                "question", "decision_deadline", "objective", "success_event",
                "outcome_value_usd", "incentive_cost_usd", "secondary_metric",
                "secondary_operator", "secondary_limit_pct", "budget_usd",
            )
        },
        "steps": [
            {
                "step": "retrieve_case_evidence",
                "status": "completed",
                "record_counts": record_counts,
                "source_ids": source_ids,
            },
            {
                "step": "reconstruct_metrics_and_evaluate_candidates",
                "status": "completed",
                "candidate_metrics": plan["decision_metrics"],
            },
            {
                "step": "analyze_comparisons_and_creatives",
                "status": "completed",
                "comparisons": plan["comparisons"],
                "creative_recommendations": plan["creative_recommendations"],
            },
            {
                "step": "apply_constraints_and_allocate",
                "status": "completed",
                "allocations": plan["allocations"],
                "unallocated_budget_usd": plan["unallocated_budget_usd"],
            },
            {
                "step": "explain_decision",
                "status": "completed",
                "evidence_refs": plan["evidence_refs"],
                "rationale": plan["rationale"],
            },
        ],
    }


def run_scored(output_path: Path, trace_path: Path) -> int:
    """Generate the scored CSV and matching per-case agent traces in one run."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with CampaignData() as store:
        requests = store.requests()
        if len(requests) != 500:
            raise ValueError(f"Expected 500 scored requests, found {len(requests)}")
        case_ids = [str(row["case_id"]) for row in requests]
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("Scored request file contains duplicate case_id values")

        with output_path.open("w", encoding="utf-8", newline="") as csv_handle:
            with trace_path.open("w", encoding="utf-8", newline="\n") as trace_handle:
                writer = csv.DictWriter(
                    csv_handle, fieldnames=OUTPUT_FIELDS, lineterminator="\n"
                )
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
                    trace_handle.write(json.dumps(
                        _trace_record(request, evidence, plan),
                        ensure_ascii=False, separators=(",", ":"),
                    ) + "\n")
                    if index % 50 == 0:
                        print(f"Processed {index}/500 scored requests...")

    structural_errors = validate(output_path, set(case_ids))
    trace_lines = sum(1 for _ in trace_path.open("r", encoding="utf-8"))
    if structural_errors:
        print(f"Output validation failed with {len(structural_errors)} issue(s):")
        for error in structural_errors[:30]:
            print(f"- {error}")
        return 1
    if trace_lines != 500:
        print(f"Trace validation failed: expected 500 records, found {trace_lines}")
        return 1

    print(f"Generated scored output: {output_path}")
    print(f"Generated per-case decision traces: {trace_path} ({trace_lines} records)")
    print("CSV structure and scored case coverage: PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Campaign evidence and baseline planner")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--inspect-case", help="Inspect one scored request from marketing_requests.csv")
    group.add_argument("--inspect-sample-case", help="Inspect one published sample request, e.g. case_01")
    group.add_argument("--build-baseline", action="store_true",
                       help="Build a diagnostic baseline CSV")
    group.add_argument("--run", action="store_true",
                       help="Generate the 500-row scored output.csv and per-case agent traces")
    parser.add_argument("--sample-only", action="store_true",
                        help="With --build-baseline, run only the 37 published sample requests")
    parser.add_argument("--baseline-path", default=None,
                        help="Diagnostic CSV path (default depends on sample/full run)")
    parser.add_argument("--output-path", default=str(ROOT / "output.csv"),
                        help="Output path for --run (default: repository-root output.csv)")
    parser.add_argument("--trace-path", default=str(ROOT / "code" / "agent_traces" / "scored_run.jsonl"),
                        help="Per-case JSONL trace path for --run")
    args = parser.parse_args()

    requests_path = DATA_DIR / "marketing_requests.csv"
    if not requests_path.exists():
        print("Official challenge data not found.")
        print("Run: py scripts/bootstrap_dataset.py")
        return 2

    if args.inspect_case:
        return inspect_case(args.inspect_case)
    if args.inspect_sample_case:
        sample_path = DATA_DIR / "sample_marketing_requests.csv"
        with sample_path.open("r", encoding="utf-8-sig", newline="") as sample_file:
            sample_requests = list(csv.DictReader(sample_file))
        request = next((row for row in sample_requests if row.get("case_id") == args.inspect_sample_case), None)
        if request is None:
            print(f"Unknown sample case_id: {args.inspect_sample_case}")
            print("Available sample IDs: " + ", ".join(row["case_id"] for row in sample_requests[:10]))
            return 2
        with CampaignData() as store:
            evidence = store.case_evidence(request)
        metrics = EvidenceEngine(evidence, request).reconstruct()
        constraints = ConstraintEngine(evidence, request.get("as_of"), request)
        summary = {
            "case_id": args.inspect_sample_case,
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
            "note": "Published sample evidence preview only; not a final allocation recommendation.",
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    if args.run:
        if args.sample_only:
            parser.error("--sample-only cannot be combined with --run; use the published sample baseline workflow")
        return run_scored(Path(args.output_path), Path(args.trace_path))
    if args.build_baseline:
        if args.sample_only:
            default_path = ROOT / "baseline_sample_output.csv"
        else:
            default_path = ROOT / "baseline_output.csv"
        return build_baseline(Path(args.baseline_path) if args.baseline_path else default_path,
                              sample_only=args.sample_only)
    if args.sample_only:
        parser.error("--sample-only requires --build-baseline")

    with CampaignData() as store:
        requests = store.requests()
    print(f"Found {len(requests)} scored requests.")
    print(f"Found {len(list(DATA_DIR.glob('*.sqlite')))} SQLite databases.")
    print("Cutoff-aware evidence, spend constraints, objective ranking, and A/B analysis are available.")
    print("Run unit tests: py -m unittest discover -s tests -v")
    print("Inspect a scored case: py code/main.py --inspect-case <case_id>")
    print("Inspect a published sample: py code/main.py --inspect-sample-case case_01")
    print("Build 37-case sample baseline: py code/main.py --build-baseline --sample-only")
    print("Build all 500 diagnostic cases: py code/main.py --build-baseline")
    print("Generate scored output and per-case traces: py code/main.py --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
