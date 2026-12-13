"""Tests for compact representative semantic-audit export."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from export_semantic_audit import build_extract


class SemanticAuditExportTests(unittest.TestCase):
    def test_extract_parses_json_cells_and_reports_missing_cases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundle_path = root / "bundle.json"
            output_path = root / "output.csv"
            bundle_path.write_text(json.dumps({
                "selected_case_count": 2,
                "cases": [
                    {"request": {"case_id": "case_1", "campaign_id": "campaign_1",
                                 "question": "Question", "as_of": "2026-01-01"}},
                    {"request": {"case_id": "case_2", "campaign_id": "campaign_2"}},
                ],
            }), encoding="utf-8")
            with output_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "case_id", "allocations_json", "comparisons_json",
                    "unallocated_budget_usd", "rationale",
                ])
                writer.writeheader()
                writer.writerow({
                    "case_id": "case_1",
                    "allocations_json": '[{"ad_variant_id":"ad_1","allocation_usd":10}]',
                    "comparisons_json": "[]",
                    "unallocated_budget_usd": "5",
                    "rationale": "Evidence-backed",
                })

            result = build_extract(bundle_path, output_path)
            self.assertEqual(result["found_output_count"], 1)
            self.assertEqual(result["missing_case_ids"], ["case_2"])
            self.assertEqual(result["cases"][0]["output"]["allocations"], [
                {"ad_variant_id": "ad_1", "allocation_usd": 10}
            ])
            self.assertEqual(result["cases"][0]["output"]["comparisons"], [])
            self.assertEqual(result["cases"][0]["output"]["rationale"], "Evidence-backed")


if __name__ == "__main__":
    unittest.main()
