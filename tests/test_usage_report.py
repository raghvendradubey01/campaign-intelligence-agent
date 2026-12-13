"""Tests for full-run token and cost report accounting."""
from __future__ import annotations

import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "write_usage_report.py"
SPEC = importlib.util.spec_from_file_location("write_usage_report", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class UsageReportTests(unittest.TestCase):
    def _csv(self, path: Path, ids: list[str]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case_id"])
            writer.writerows([[case_id] for case_id in ids])

    def test_report_requires_exact_full_dataset_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            requests = root / "requests.csv"
            output = root / "output.csv"
            ids = [f"case_{i}" for i in range(500)]
            self._csv(requests, ids)
            self._csv(output, ids)
            report = MODULE.build_report(requests, output, "2026-12-13T00:00:00+00:00")
            self.assertIn("Scored requests in the run: 500", report)
            self.assertIn("| None | None (no model inference) | 0 | 0 | 0 | 0 | $0.00 |", report)

    def test_report_rejects_missing_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            requests = root / "requests.csv"
            output = root / "output.csv"
            ids = [f"case_{i}" for i in range(500)]
            self._csv(requests, ids)
            self._csv(output, ids[:-1])
            with self.assertRaisesRegex(ValueError, "exactly one row"):
                MODULE.build_report(requests, output)


if __name__ == "__main__":
    unittest.main()
