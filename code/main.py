"""Campaign agent entry point (development scaffold).

The evidence/decision engine is intentionally not allowed to fabricate plans.
Until the schema-aware planner is implemented, this command performs an input
preflight and exits with actionable instructions rather than emitting a fake CSV.
"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "starter" / "dataset"

def main() -> int:
    requests = DATA / "marketing_requests.csv"
    databases = sorted(DATA.glob("*.sqlite"))
    if not requests.exists():
        print("Official challenge data not found.")
        print("Run: python scripts/bootstrap_dataset.py")
        return 2
    print(f"Found scored request file: {requests}")
    print(f"Found {len(databases)} SQLite databases.")
    print("Next: run python scripts/inspect_data.py and implement the schema-aware evidence planner.")
    print("No output.csv was generated: a placeholder plan would be misleading.")
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
