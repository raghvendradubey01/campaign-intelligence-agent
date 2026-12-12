"""Campaign Intelligence Agent CLI.

The current CLI supports data preflight and case-level evidence inspection.
It intentionally does not emit a scored output.csv until allocation and
campaign-specific constraint policies have been validated.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from data_store import CampaignData
from evidence_engine import EvidenceEngine
from constraint_engine import ConstraintEngine

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "starter" / "dataset"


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Campaign evidence preflight and inspection")
    parser.add_argument("--inspect-case", help="Inspect one case, e.g. case_01")
    args = parser.parse_args()

    requests_path = DATA_DIR / "marketing_requests.csv"
    if not requests_path.exists():
        print("Official challenge data not found.")
        print("Run: py scripts/bootstrap_dataset.py")
        return 2

    if args.inspect_case:
        return inspect_case(args.inspect_case)

    with CampaignData() as store:
        requests = store.requests()
    print(f"Found {len(requests)} scored requests.")
    print(f"Found {len(list(DATA_DIR.glob('*.sqlite')))} SQLite databases.")
    print("Cutoff-aware evidence reconstruction is available.")
    print("Run unit tests: py -m unittest discover -s tests -v")
    print("Inspect a case: py code/main.py --inspect-case case_01")
    print("No output.csv generated: allocation and campaign-specific constraints are still in development.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
