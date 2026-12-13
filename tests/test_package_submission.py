"""Tests for strict full-run artifact verification before code packaging."""
from __future__ import annotations

import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "package_submission.py"
SPEC = importlib.util.spec_from_file_location("package_submission", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PackageSubmissionTests(unittest.TestCase):
    def _artifacts(self, root: Path):
        ids = [f"case_{i}" for i in range(500)]
        output = root / "output.csv"
        with output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case_id"])
            writer.writerows([[case_id] for case_id in ids])

        traces = root / "traces.jsonl"
        with traces.open("w", encoding="utf-8", newline="\n") as handle:
            for case_id in ids:
                handle.write(json.dumps({"case_id": case_id, "steps": []}) + "\n")

        evaluation = root / "evaluation.md"
        evaluation.write_text(
            "# Evaluation\n\n" + "".join(
                f"- **{case_id} — MECHANICAL_PASS:** checks passed.\n"
                for case_id in ids
            ),
            encoding="utf-8",
        )
        usage = root / "usage_report.md"
        usage.write_text("- Scored requests in the run: 500\n", encoding="utf-8")
        return output, traces, evaluation, usage

    def test_accepts_matching_500_case_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = self._artifacts(Path(tmp))
            ids = MODULE.verify_artifacts(*artifacts)
            self.assertEqual(len(ids), 500)

    def test_rejects_trace_case_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output, traces, evaluation, usage = self._artifacts(root)
            lines = traces.read_text(encoding="utf-8").splitlines()
            lines[0] = json.dumps({"case_id": "wrong_case", "steps": []})
            traces.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "matching record"):
                MODULE.verify_artifacts(output, traces, evaluation, usage)


if __name__ == "__main__":
    unittest.main()
