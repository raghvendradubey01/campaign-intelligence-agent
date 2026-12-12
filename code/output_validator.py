"""Structural and arithmetic checks for the Orchestrate output contract."""
from __future__ import annotations
import csv
import json
import math
import sys
from pathlib import Path

EXPECTED = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale",
]
JSON_COLUMNS = EXPECTED[1:2] + EXPECTED[3:7]

def validate(path: Path, expected_cases: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if not path.exists():
        return [f"Output file not found: {path}"]
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != EXPECTED:
            errors.append(f"Header mismatch. Expected {EXPECTED}, got {reader.fieldnames}")
            return errors
        rows = list(reader)

    seen: set[str] = set()
    for line, row in enumerate(rows, start=2):
        case_id = (row.get("case_id") or "").strip()
        if not case_id:
            errors.append(f"Line {line}: empty case_id")
        elif case_id in seen:
            errors.append(f"Line {line}: duplicate case_id {case_id}")
        seen.add(case_id)

        parsed: dict[str, object] = {}
        for column in JSON_COLUMNS:
            try:
                value = json.loads(row[column])
                if not isinstance(value, list):
                    errors.append(f"Line {line}: {column} must contain a JSON array")
                else:
                    parsed[column] = value
            except (TypeError, json.JSONDecodeError) as exc:
                errors.append(f"Line {line}: invalid {column}: {exc}")

        try:
            unallocated = float(row["unallocated_budget_usd"])
            if not math.isfinite(unallocated) or unallocated < -0.01:
                errors.append(f"Line {line}: invalid unallocated budget {unallocated}")
            allocations = parsed.get("allocations_json", [])
            if isinstance(allocations, list):
                total = 0.0
                for item in allocations:
                    amount = float(item["allocation_usd"])
                    if not math.isfinite(amount) or amount < 0:
                        raise ValueError("allocation_usd must be finite and non-negative")
                    scope = item.get("scope") or {}
                    if not item.get("ad_variant_id") or not scope.get("scope_id"):
                        raise ValueError("allocation requires ad_variant_id and scope.scope_id")
                    total += amount
                # Budget reconciliation needs the original request budget; checked by evaluator.
                if not math.isfinite(total + unallocated):
                    errors.append(f"Line {line}: allocation total is not finite")
        except (ValueError, TypeError, KeyError) as exc:
            errors.append(f"Line {line}: invalid allocation/budget field: {exc}")

    if expected_cases is not None:
        missing = expected_cases - seen
        extra = seen - expected_cases
        if missing:
            errors.append(f"Missing case IDs: {sorted(missing)[:20]}")
        if extra:
            errors.append(f"Unexpected case IDs: {sorted(extra)[:20]}")
    return errors

def main() -> int:
    root = Path(__file__).resolve().parents[2]
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "output.csv"
    requests = root / "starter" / "dataset" / "marketing_requests.csv"
    expected = None
    if requests.exists():
        with requests.open("r", encoding="utf-8-sig", newline="") as handle:
            expected = {row["case_id"] for row in csv.DictReader(handle)}
    errors = validate(output, expected)
    if errors:
        print(f"FAILED: {len(errors)} issue(s)")
        for error in errors[:100]:
            print("-", error)
        return 1
    print(f"PASS: output structure valid ({len(expected) if expected is not None else 'case count not checked'} cases)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
