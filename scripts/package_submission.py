"""Build code.zip after verifying the full scored run and its reports."""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STAGE = ROOT / "submission-stage"
DEFAULT_ZIP = ROOT / "code.zip"


def _read_case_ids(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "case_id" not in reader.fieldnames:
            raise ValueError(f"{path} has no case_id column")
        return [str(row.get("case_id") or "").strip() for row in reader]


def verify_artifacts(output: Path, traces: Path, evaluation: Path, usage: Path) -> list[str]:
    output_ids = _read_case_ids(output)
    if len(output_ids) != 500 or any(not item for item in output_ids) or len(set(output_ids)) != 500:
        raise ValueError("output.csv must contain exactly 500 unique, non-empty case IDs")

    trace_ids = []
    with traces.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            record = json.loads(line)
            if not record.get("case_id") or not isinstance(record.get("steps"), list):
                raise ValueError(f"Trace line {line_number} lacks case_id or steps")
            trace_ids.append(str(record["case_id"]))
    if len(trace_ids) != 500 or len(set(trace_ids)) != 500 or set(trace_ids) != set(output_ids):
        raise ValueError("Trace file must contain exactly one matching record for every output case")

    report = evaluation.read_text(encoding="utf-8")
    verdicts = re.findall(r"(?m)^- \\*\\*[^\\r\\n]+ — (?:MECHANICAL_PASS|FAIL):", report)
    if len(verdicts) != 500:
        raise ValueError(f"evaluation.md must contain 500 per-case verdicts; found {len(verdicts)}")
    usage_text = usage.read_text(encoding="utf-8")
    if "Scored requests in the run: 500" not in usage_text:
        raise ValueError("usage_report.md does not describe a 500-request run")
    return output_ids


def build_archive(stage: Path, archive_path: Path) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for directory in ("code", "scripts", "tests"):
        source = ROOT / directory
        if not source.is_dir():
            raise FileNotFoundError(source)
        shutil.copytree(source, stage / directory, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "baseline*.md"
        ))
    for filename in ("README.md", "requirements.txt"):
        shutil.copy2(ROOT / filename, stage / filename)

    if archive_path.exists():
        archive_path.unlink()
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(stage).as_posix())

    required = {
        "README.md", "requirements.txt", "code/main.py",
        "code/evaluation/main.py", "code/evaluation/evaluation.md",
        "code/evaluation/usage_report.md", "code/agent_traces/scored_run.jsonl",
    }
    with zipfile.ZipFile(archive_path, "r") as archive:
        names = set(archive.namelist())
        missing = sorted(required - names)
        if missing:
            raise ValueError(f"code.zip is missing required entries: {missing}")
        bad = archive.testzip()
        if bad:
            raise ValueError(f"code.zip integrity check failed at {bad}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output.csv")
    parser.add_argument("--traces", type=Path, default=ROOT / "code" / "agent_traces" / "scored_run.jsonl")
    parser.add_argument("--evaluation", type=Path, default=ROOT / "code" / "evaluation" / "evaluation.md")
    parser.add_argument("--usage", type=Path, default=ROOT / "code" / "evaluation" / "usage_report.md")
    parser.add_argument("--stage", type=Path, default=DEFAULT_STAGE)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ZIP)
    args = parser.parse_args()

    for path in (args.output, args.traces, args.evaluation, args.usage):
        if not path.is_file():
            parser.error(f"Required submission artifact is missing: {path}")
    verify_artifacts(args.output, args.traces, args.evaluation, args.usage)
    build_archive(args.stage, args.archive)
    print(f"Verified and created {args.archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
