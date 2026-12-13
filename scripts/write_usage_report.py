"""Write the required token/cost report for the exact full-dataset output run.

The current planner is deterministic Python/SQLite and makes no generative-model
API calls. This report deliberately records zero model tokens rather than
estimating or inventing usage. Revisit this script if model calls are added.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REQUESTS = ROOT / "starter" / "dataset" / "marketing_requests.csv"
DEFAULT_OUTPUT = ROOT / "output.csv"
DEFAULT_REPORT = ROOT / "code" / "evaluation" / "usage_report.md"


def read_case_ids(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [row["case_id"] for row in csv.DictReader(handle)]


def build_report(requests_path: Path, output_path: Path, generated_at: str | None = None) -> str:
    expected = read_case_ids(requests_path)
    actual = read_case_ids(output_path)
    if len(expected) != 500:
        raise ValueError(f"Expected the official 500 scored requests, found {len(expected)}")
    if len(actual) != len(expected) or set(actual) != set(expected) or len(set(actual)) != len(actual):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise ValueError(
            "Output does not contain exactly one row per scored request; "
            f"expected={len(expected)}, actual={len(actual)}, "
            f"missing={missing[:10]}, extra={extra[:10]}"
        )

    stamp = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    count = len(expected)
    return f"""# Token Usage and Cost Report

- Report generated (UTC): {stamp}
- Output file: `{output_path.name}`
- Scored requests in the run: {count}
- Run implementation: deterministic Python + read-only SQLite; no generative model is called.

## Model usage

| Provider | Model | Calls | Input tokens | Output tokens | Total tokens | Estimated cost |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| None | None (no model inference) | 0 | 0 | 0 | 0 | $0.00 |
| **Total** | | **0** | **0** | **0** | **0** | **$0.00** |

## Per-request averages

- Average model calls per request: 0
- Average input tokens per request: 0
- Average output tokens per request: 0
- Average total tokens per request: 0
- Estimated model cost per request: $0.00

## Accounting notes

- These figures describe the full-dataset campaign-planning run that produced the specified output CSV. The current implementation computes campaign metrics, constraints, comparisons, and allocations in Python/SQLite without calling an LLM or vision API.
- ChatGPT/Codex-style development conversation usage is not part of the campaign agent's runtime usage and is not counted here.
- Zero model usage is not a claim that the solution used no software tools; it means no generative-model API inference was performed by the submitted runtime.
- If a future version adds model calls, replace this zero-usage accounting with measured per-provider input/output token telemetry and the actual pricing applicable to the run. Do not estimate tokens from prompt length.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, default=DEFAULT_REQUESTS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    if not args.requests.is_file():
        parser.error(f"Scored request file not found: {args.requests}")
    if not args.output.is_file():
        parser.error(f"Output CSV not found: {args.output}")
    report = build_report(args.requests, args.output)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8", newline="\n")
    print(f"Validated {len(read_case_ids(args.output))} scored output rows.")
    print(f"Wrote {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
