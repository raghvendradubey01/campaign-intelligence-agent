"""Compact data profiling for the official challenge pack.

Run: py scripts/deep_diagnose.py
The report is printed to stdout; no source database is modified.
"""
from __future__ import annotations
import csv
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "starter" / "dataset"

def q(con, sql, args=()):
    return con.execute(sql, args).fetchall()

def main():
    req = DATA / "marketing_requests.csv"
    if not req.exists():
        raise SystemExit("Dataset missing. Run: py scripts/bootstrap_dataset.py")
    with req.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"REQUESTS: {len(rows)}")
    for key in ("objective", "secondary_metric", "success_event", "campaign_id"):
        counts = Counter((r.get(key) or "(blank)") for r in rows)
        print(f"\n{key} ({len(counts)} unique)")
        for value, count in counts.most_common(30):
            print(f"  {count:>3}  {value}")
    print("\nSPECIAL REQUEST LANGUAGE")
    needles = ("signed", "block", "shared cap", "pending", "test", "one additional", "benchmark", "forecast", "deadline", "zero")
    for r in rows:
        hits = [n for n in needles if n in r["question"].lower()]
        if hits:
            print(f"  {r['case_id']}: {', '.join(hits)} | {r['question'][:220]}")
    print("\nDATABASE PROFILES")
    for path in sorted(DATA.glob("*.sqlite")):
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            tables = [x[0] for x in q(con, "SELECT name FROM sqlite_master WHERE type='table'")]
            for table in tables:
                count = q(con, f'SELECT COUNT(*) FROM "{table}"')[0][0]
                cols = [x[1] for x in q(con, f'PRAGMA table_info("{table}")')]
                print(f"  {path.name}.{table}: {count} rows")
                date_col = next((c for c in ("reported_on", "delivery_date", "effective_on") if c in cols), None)
                if date_col:
                    print("    date range:", q(con, f'SELECT MIN("{date_col}"), MAX("{date_col}") FROM "{table}"')[0])
                if table == "outcome_reports" and "event" in cols:
                    print("    events:", q(con, "SELECT event, COUNT(*) FROM outcome_reports GROUP BY event ORDER BY COUNT(*) DESC LIMIT 25"))
                if table == "outcome_reports" and "stage" in cols:
                    print("    stages:", q(con, "SELECT stage, COUNT(*) FROM outcome_reports GROUP BY stage"))
                if table == "secondary_reports" and "metric" in cols:
                    print("    metrics:", q(con, "SELECT metric, COUNT(*) FROM secondary_reports GROUP BY metric ORDER BY COUNT(*) DESC LIMIT 25"))
        finally:
            con.close()
    print("\nCAMPAIGN BRIEFS")
    briefs = sorted((DATA / "campaign_briefs").glob("*.md"))
    print(f"  {len(briefs)} briefs")

if __name__ == "__main__":
    main()
