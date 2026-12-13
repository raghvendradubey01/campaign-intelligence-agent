"""Tests for identifying creative requests with missing recommendations."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_creative_request_audit.py"
SPEC = importlib.util.spec_from_file_location("export_creative_request_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MissingCreativeRequestAuditTests(unittest.TestCase):
    def test_selects_visual_request_only_when_recommendation_is_empty(self):
        requests = [
            {"case_id": "case_1", "question": "Which product image is approved?"},
            {"case_id": "case_2", "question": "Which video opening performed best?"},
            {"case_id": "case_3", "question": "How much budget remains?"},
        ]
        outputs = {
            "case_1": {"creative_recommendations_json": "[]"},
            "case_2": {"creative_recommendations_json": '[{"element":"video opening"}]'},
            "case_3": {"creative_recommendations_json": "[]"},
        }
        selected = MODULE.select_missing_creative_cases(requests, outputs)
        self.assertEqual([row["case_id"] for row in selected], ["case_1"])


if __name__ == "__main__":
    unittest.main()
