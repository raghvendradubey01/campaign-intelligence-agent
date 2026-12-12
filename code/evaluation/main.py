"""Run deterministic structural checks and produce a case-level audit report.

This is a contract evaluator, not a semantic ground-truth scorer. It deliberately
does not claim that an allocation is optimal without inspecting the source evidence.
"""
from __future__ import annotations
import csv
import json
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))
from output_validator import validate

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "starter" / "dataset"
OUTPUT = ROOT / "output.csv"
REPORT = Path(__file__).resolve().parent / "evaluation.md"

def main() -> int:
    requests_path = DATA / "marketing_requests.csv"
    if not requests_path.exists():
        raise SystemExit("Missing official dataset. Run: python scripts/bootstrap_dataset.py")
    with requests_path.open("r", encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    expected = {r["case_id"] for r in requests}
    errors = validate(OUTPUT, expected)

    output_rows = {}
    if OUTPUT.exists():
        with OUTPUT.open("r", encoding="utf-8-sig", newline="") as handle:
            output_rows = {r["case_id"]: r for r in csv.DictReader(handle)}

    lines = [
        "# Evaluation report",
        "",
        f"- Scored requests: {len(requests)}",
        f"- Output rows found: {len(output_rows)}",
        f"- Structural issues: {len(errors)}",
        "",
        "> This automated report checks output structure and case coverage only. It does not certify metric correctness, evidence quality, eligibility, or optimality.",
        "",
        "## Structural verdicts",
        "",
    ]
    for request in requests:
        cid = request["case_id"]
        case_errors = [e for e in errors if cid in e or "Header mismatch" in e or "Output file not found" in e]
        status = "FAIL" if case_errors or cid not in output_rows else "STRUCTURE_PASS"
        lines.append(f"- **{cid} — {status}**")
    lines.extend(["", "## Findings", ""])
    lines.extend([f"- {error}" for error in errors] or ["- No structural errors detected."])
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {REPORT}")
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
