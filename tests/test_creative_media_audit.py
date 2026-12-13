"""Tests for safe creative media audit packaging."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_creative_media_audit.py"
SPEC = importlib.util.spec_from_file_location("export_creative_media_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CreativeMediaAuditTests(unittest.TestCase):
    def test_packages_current_and_peer_media_with_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "dataset"
            (data / "media" / "renault").mkdir(parents=True)
            (data / "media" / "ford").mkdir(parents=True)
            (data / "media" / "renault" / "current.jpg").write_bytes(b"renault-image")
            (data / "media" / "renault" / "detail.jpg").write_bytes(b"detail-image")
            (data / "media" / "ford" / "peer.jpg").write_bytes(b"peer-image")
            bundle = root / "bundle.json"
            bundle.write_text(json.dumps({
                "cases": [{
                    "request": {"case_id": "case_275"},
                    "evidence": {
                        "ads": [{"ad_id": "ad_75", "brand": "Renault", "media_path": "media/renault/current.jpg\\nmedia/renault/detail.jpg"}],
                        "peer_ads": [{"ad_id": "ad_77", "brand": "Ford Pro UK", "media_path": "media/ford/peer.jpg"}],
                    },
                }],
            }), encoding="utf-8")
            output = root / "creative.zip"
            result = MODULE.build_archive(bundle, data, output)
            self.assertEqual(result["included_count"], 3)
            with zipfile.ZipFile(output) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(len(manifest), 3)
                self.assertIn("media_audit/case_275/media/renault/detail.jpg", archive.namelist())
                self.assertIn("media_audit/case_275/media/ford/peer.jpg", archive.namelist())

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "dataset"
            data.mkdir()
            bundle = root / "bundle.json"
            bundle.write_text(json.dumps({
                "cases": [{
                    "request": {"case_id": "case_1"},
                    "evidence": {"ads": [{"media_path": "../outside.jpg"}]},
                }],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes"):
                MODULE.build_archive(bundle, data, root / "creative.zip")


if __name__ == "__main__":
    unittest.main()
