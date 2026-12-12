"""Inspect challenge inputs and SQLite schemas without changing source data."""
from __future__ import annotations
import csv
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "starter" / "dataset"

def inspect_csv(path: Path) -> None:
    print(f"\n[CSV] {path.name}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        print("columns:", json.dumps(reader.fieldnames, ensure_ascii=False))
        for row in list(reader)[:2]:
            print("sample:", json.dumps(row, ensure_ascii=False)[:1800])

def inspect_sqlite(path: Path) -> None:
    print(f"\n[SQLITE] {path.name}")
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        for (table,) in tables:
            cols = con.execute(f'PRAGMA table_info("{table}")').fetchall()
            print(f"  table={table}")
            print("  columns=" + ", ".join(f"{c[1]}:{c[2]}" for c in cols))
            sample = con.execute(f'SELECT * FROM "{table}" LIMIT 1').fetchone()
            if sample is not None:
                print("  sample=" + repr(sample)[:1000])
    finally:
        con.close()

def main() -> None:
    if not DATA.exists():
        raise SystemExit("Dataset missing. Run: python scripts/bootstrap_dataset.py")
    requests = DATA / "marketing_requests.csv"
    if requests.exists():
        inspect_csv(requests)
    for path in sorted(DATA.glob("*.sqlite")):
        inspect_sqlite(path)
    briefs = sorted((DATA / "campaign_briefs").glob("*.md"))
    print(f"\n[BRIEFS] {len(briefs)} campaign briefs")
    for path in briefs[:3]:
        print(f"--- {path.name} ---")
        print(path.read_text(encoding="utf-8")[:1200])

if __name__ == "__main__":
    main()
