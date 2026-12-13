"""Export a compact output extract for the representative semantic audit cases."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

JSON_COLUMNS = {
    "allocations_json",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
}


def _parse_json_cell(value: Any) -> Any:
    if value is None or str(value).strip() == "":
        return None
    return json.loads(str(value))


def build_extract(bundle_path: Path, output_path: Path) -> dict[str, Any]:
    with bundle_path.open("r", encoding="utf-8-sig") as handle:
        bundle = json.load(handle)

    with output_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = {
            str(row.get("case_id")): row
            for row in csv.DictReader(handle)
            if row.get("case_id")
        }

    cases = []
    missing = []
    for item in bundle.get("cases", []):
        request = item.get("request", {})
        case_id = str(request.get("case_id") or "")
        row = rows.get(case_id)
        if row is None:
            missing.append(case_id)
            continue

        parsed_output: dict[str, Any] = {}
        for key, value in row.items():
            if key in JSON_COLUMNS:
                parsed_output[key.removesuffix("_json")] = _parse_json_cell(value)
            else:
                parsed_output[key] = value

        cases.append({
            "request": {
                key: request.get(key)
                for key in (
                    "case_id", "campaign_id", "question", "as_of",
                    "decision_deadline", "budget_usd", "objective",
                    "success_event", "secondary_metric",
                    "secondary_operator", "secondary_limit_pct",
                )
            },
            "output": parsed_output,
        })

    return {
        "purpose": "Compact generated-output extract for the representative semantic audit.",
        "selected_case_count": int(bundle.get("selected_case_count", len(bundle.get("cases", [])))),
        "found_output_count": len(cases),
        "missing_case_ids": missing,
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("rule_audit_bundle.json"))
    parser.add_argument("--output", type=Path, default=Path("baseline_output.csv"))
    parser.add_argument("--out", type=Path, default=Path("semantic_audit_extract.json"))
    args = parser.parse_args()

    if not args.bundle.is_file():
        parser.error(f"Diagnostic bundle not found: {args.bundle}")
    if not args.output.is_file():
        parser.error(f"Generated output CSV not found: {args.output}")

    extract = build_extract(args.bundle, args.output)
    args.out.write_text(
        json.dumps(extract, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Selected representative cases: {extract['selected_case_count']}")
    print(f"Output rows found: {extract['found_output_count']}")
    print(f"Missing case IDs: {', '.join(extract['missing_case_ids']) or 'none'}")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
