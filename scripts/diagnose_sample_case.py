"""Print raw records for one case from sample or full scored requests.

This is a diagnostic only: it does not alter source databases or make decisions.
Run: py scripts/diagnose_sample_case.py case_01
     py scripts/diagnose_sample_case.py case_52
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "starter" / "dataset"


def rows(db_name: str, table: str, where: str, params: tuple = ()) -> list[dict]:
    path = DATA / db_name
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(f"SELECT * FROM {table} WHERE {where}", params)]


def load_requests(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    case_id = sys.argv[1] if len(sys.argv) > 1 else "case_01"

    # Prefer the published sample when an ID exists in both files; otherwise
    # fall back to the full scored request set.
    request = None
    source_name = None
    for filename in ("sample_marketing_requests.csv", "marketing_requests.csv"):
        request = next(
            (r for r in load_requests(DATA / filename) if r.get("case_id") == case_id),
            None,
        )
        if request is not None:
            source_name = filename
            break

    if request is None:
        print(f"Unknown case: {case_id}")
        print("Searched sample_marketing_requests.csv and marketing_requests.csv")
        return 2

    scopes = rows("case_scopes.sqlite", "case_scopes", "case_id = ?", (case_id,))
    scope_ids = [r["scope_id"] for r in scopes]
    print(f"REQUEST SOURCE: {source_name}")
    print("REQUEST")
    print(json.dumps(request, indent=2))
    print("\\nSCOPES")
    print(json.dumps(scopes, indent=2))
    if not scope_ids:
        print("No scopes found.")
        return 0

    marks = ",".join("?" for _ in scope_ids)
    deliveries = rows(
        "delivery_report.sqlite", "delivery_report",
        f"scope_id IN ({marks})", tuple(scope_ids)
    )
    delivery_ids = [r["delivery_id"] for r in deliveries]
    print("\\nDELIVERIES")
    print(json.dumps(deliveries, indent=2))
    if not delivery_ids:
        return 0

    marks = ",".join("?" for _ in delivery_ids)
    outcomes = rows(
        "outcome_reports.sqlite", "outcome_reports",
        f"delivery_id IN ({marks})", tuple(delivery_ids)
    )
    secondary = rows(
        "secondary_reports.sqlite", "secondary_reports",
        f"delivery_id IN ({marks})", tuple(delivery_ids)
    )
    print("\\nRAW OUTCOME REPORTS (including reports after as_of)")
    print(json.dumps(outcomes, indent=2))
    print("\\nRAW SECONDARY REPORTS (including reports after as_of)")
    print(json.dumps(secondary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
