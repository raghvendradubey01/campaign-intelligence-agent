"""Compare our generated sample plans with HackerRank's published worked plans.

Run from the repository root:
    py scripts/compare_sample_output.py baseline_sample_output.csv

The comparison is diagnostic: it highlights decision differences but does not
assume that matching a worked plan alone proves full-dataset correctness.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "starter" / "dataset"


def _read(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "case_id" not in reader.fieldnames:
            raise ValueError(f"{path} has no case_id column")
        rows = {}
        for row in reader:
            case_id = (row.get("case_id") or "").strip()
            if not case_id:
                continue
            if case_id in rows:
                raise ValueError(f"Duplicate case_id {case_id} in {path}")
            rows[case_id] = row
        return rows


def _array(row: dict[str, str], field: str) -> list[dict[str, Any]]:
    value = json.loads(row.get(field) or "[]")
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a JSON array")
    return value


def _allocations(row: dict[str, str]) -> dict[tuple[str, str], float]:
    result: dict[tuple[str, str], float] = {}
    for item in _array(row, "allocations_json"):
        key = (str(item.get("ad_variant_id")), str((item.get("scope") or {}).get("scope_id")))
        result[key] = result.get(key, 0.0) + float(item.get("allocation_usd") or 0)
    return result


def _metrics(row: dict[str, str]) -> dict[tuple[str, str], tuple[Any, ...]]:
    result = {}
    for item in _array(row, "decision_metrics_json"):
        key = (str(item.get("ad_variant_id")), str((item.get("scope") or {}).get("scope_id")))
        primary = item.get("primary") or {}
        secondary = item.get("secondary") or {}
        result[key] = (
            primary.get("name"), primary.get("value"), primary.get("status"),
            secondary.get("name"), secondary.get("value"), secondary.get("status"),
            secondary.get("meets_limit"),
        )
    return result


def _fmt(mapping: dict[tuple[str, str], float]) -> str:
    if not mapping:
        return "[]"
    return "[" + ", ".join(
        f"{ad}/{scope}=${amount:.2f}"
        for (ad, scope), amount in sorted(mapping.items()) if amount
    ) + "]"


def compare(expected_path: Path, actual_path: Path) -> int:
    expected = _read(expected_path)
    actual = _read(actual_path)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    allocation_mismatches = []
    budget_mismatches = []
    metric_mismatches = []

    for case_id in sorted(set(expected) & set(actual)):
        exp, got = expected[case_id], actual[case_id]
        exp_alloc, got_alloc = _allocations(exp), _allocations(got)
        keys = set(exp_alloc) | set(got_alloc)
        alloc_diff = {
            key: (exp_alloc.get(key, 0.0), got_alloc.get(key, 0.0))
            for key in keys
            if abs(exp_alloc.get(key, 0.0) - got_alloc.get(key, 0.0)) > 0.02
        }
        if alloc_diff:
            allocation_mismatches.append((case_id, exp_alloc, got_alloc, alloc_diff))

        exp_budget = float(exp.get("unallocated_budget_usd") or 0)
        got_budget = float(got.get("unallocated_budget_usd") or 0)
        if abs(exp_budget - got_budget) > 0.02:
            budget_mismatches.append((case_id, exp_budget, got_budget))

        exp_metrics, got_metrics = _metrics(exp), _metrics(got)
        metric_diff = []
        for key in sorted(set(exp_metrics) | set(got_metrics)):
            left, right = exp_metrics.get(key), got_metrics.get(key)
            if left is None or right is None:
                metric_diff.append((key, left, right))
                continue
            # Compare values/statuses only where the published worked plan states them.
            for index, label in ((1, "primary_value"), (2, "primary_status"),
                                 (4, "secondary_value"), (5, "secondary_status"),
                                 (6, "secondary_limit_pass")):
                if left[index] is not None and right[index] != left[index]:
                    if isinstance(left[index], (int, float)) and isinstance(right[index], (int, float)):
                        if abs(float(left[index]) - float(right[index])) <= 0.03:
                            continue
                    metric_diff.append((key, label, left[index], right[index]))
        if metric_diff:
            metric_mismatches.append((case_id, metric_diff))

    print(f"Published sample cases: {len(expected)}")
    print(f"Generated cases:        {len(actual)}")
    print(f"Missing cases:          {len(missing)}")
    print(f"Unexpected cases:       {len(extra)}")
    print(f"Allocation mismatches:  {len(allocation_mismatches)}")
    print(f"Unallocated mismatches: {len(budget_mismatches)}")
    print(f"Metric mismatches:      {len(metric_mismatches)}")

    if missing:
        print("\nMISSING:", ", ".join(missing))
    if extra:
        print("\nUNEXPECTED:", ", ".join(extra))
    for case_id, exp, got, diff in allocation_mismatches:
        print(f"\n[{case_id}] allocation")
        print("  expected:", _fmt(exp))
        print("  actual:  ", _fmt(got))
        for (ad, scope), (left, right) in sorted(diff.items()):
            print(f"  diff {ad}/{scope}: expected ${left:.2f}, actual ${right:.2f}")
    for case_id, left, right in budget_mismatches:
        print(f"\n[{case_id}] unallocated: expected ${left:.2f}, actual ${right:.2f}")
    for case_id, differences in metric_mismatches:
        print(f"\n[{case_id}] metric differences:")
        for difference in differences[:12]:
            print(" ", difference)

    exact = not (missing or extra or allocation_mismatches or budget_mismatches)
    print("\nAllocation/budget reference match:", "YES" if exact else "NO")
    print("Metric comparison is diagnostic; review any differences before finalizing.")
    return 0 if exact else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare generated sample output to HackerRank's worked plans.")
    parser.add_argument("actual", nargs="?", default=str(ROOT / "baseline_sample_output.csv"))
    parser.add_argument("--expected", default=str(DATA / "sample_output.csv"))
    args = parser.parse_args()
    expected_path, actual_path = Path(args.expected), Path(args.actual)
    for path in (expected_path, actual_path):
        if not path.exists():
            raise SystemExit(f"Missing file: {path}")
    try:
        return compare(expected_path, actual_path)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Could not compare sample outputs: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
