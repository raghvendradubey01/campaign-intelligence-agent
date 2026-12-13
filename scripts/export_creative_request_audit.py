"""Export scored requests that ask about creative assets but received no creative recommendation."""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any
import sys

ROOT = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT / "code"
sys.path.insert(0, str(CODE_DIR))

from data_store import CampaignData
CREATIVE_REQUEST = re.compile(
    r"\b(image|visual|artwork|render|thumbnail|asset|headline|caption|copy|video|clip|"
    r"still-image|shoe|device|photo|product card|keep visible|visual cue)\b",
    re.I,
)


def select_missing_creative_cases(
    requests: list[dict[str, Any]], output_rows: dict[str, dict[str, str]]
) -> list[dict[str, Any]]:
    selected = []
    for request in requests:
        case_id = str(request.get("case_id") or "")
        row = output_rows.get(case_id)
        if row is None or not CREATIVE_REQUEST.search(str(request.get("question") or "")):
            continue
        try:
            recommendations = json.loads(row.get("creative_recommendations_json") or "[]")
        except json.JSONDecodeError:
            recommendations = []
        if not recommendations:
            selected.append(request)
    return selected


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "creative_request_audit.json")
    args = parser.parse_args()
    if not args.output.is_file():
        parser.error(f"Scored output not found: {args.output}")
    with args.output.open("r", encoding="utf-8-sig", newline="") as handle:
        output_rows = {row["case_id"]: row for row in csv.DictReader(handle)}
    with CampaignData() as store:
        requests = store.requests()
        selected = select_missing_creative_cases(requests, output_rows)
        cases = [
            {"request": request, "evidence": json_safe(store.case_evidence(request))}
            for request in selected
        ]
    payload = {
        "purpose": "Targeted source-grounded audit of scored requests with creative/visual language but no creative recommendation.",
        "selected_case_count": len(cases),
        "selection_policy": "All scored requests matching the creative-request keyword policy whose output creative_recommendations_json is empty.",
        "cases": cases,
    }
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(cases)} creative-request gaps to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
