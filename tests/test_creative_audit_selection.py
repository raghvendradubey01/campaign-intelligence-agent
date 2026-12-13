"""Tests for representative creative-audit case selection."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_rule_audit.py"
SPEC = importlib.util.spec_from_file_location("export_rule_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CreativeAuditSelectionTests(unittest.TestCase):
    def test_new_still_image_brief_is_included(self):
        requests = [
            {
                "case_id": "case_275",
                "question": "The Renault dealer group needs a brief for one new still-image ad.",
            },
            {
                "case_id": "case_101",
                "question": "Which image can we put into the placement today?",
            },
        ]
        selected = MODULE.select_cases(requests)
        ids = {row["case_id"] for row in selected}
        self.assertIn("case_275", ids)
        self.assertIn("case_101", ids)


if __name__ == "__main__":
    unittest.main()
