"""Package source images referenced by the representative creative audit cases."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "starter" / "dataset"


def build_archive(bundle_path: Path, data_dir: Path, output_path: Path) -> dict[str, Any]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8-sig"))
    data_root = data_dir.resolve()
    manifest = []
    written: set[tuple[str, str]] = set()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for case in bundle.get("cases", []):
            request = case.get("request", {})
            case_id = str(request.get("case_id") or "unknown")
            evidence = case.get("evidence", {})
            ads = list(evidence.get("ads", [])) + list(evidence.get("peer_ads", []))
            for ad in ads:
                media_paths = [
                    item.strip() for item in str(ad.get("media_path") or "").splitlines()
                    if item.strip()
                ]
                for media_path in media_paths:
                    source = (data_root / media_path).resolve()
                    if data_root not in source.parents:
                        raise ValueError(f"Media path escapes dataset directory: {media_path}")
                    key = (case_id, media_path)
                    if key in written:
                        continue
                    written.add(key)
                    record = {
                        "case_id": case_id,
                        "ad_id": ad.get("ad_id"),
                        "brand": ad.get("brand"),
                        "ad_source": ad.get("ad_source"),
                        "ad_copy": ad.get("ad_copy"),
                        "cta": ad.get("cta"),
                        "media_path": media_path,
                    }
                    if source.is_file():
                        archive_name = f"media_audit/{case_id}/{media_path}"
                        archive.write(source, archive_name)
                        record["archive_path"] = archive_name
                        record["status"] = "included"
                    else:
                        record["archive_path"] = None
                        record["status"] = "missing"
                    manifest.append(record)
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        )

    return {
        "case_count": len(bundle.get("cases", [])),
        "asset_count": len(manifest),
        "included_count": sum(item["status"] == "included" for item in manifest),
        "missing_count": sum(item["status"] == "missing" for item in manifest),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "rule_audit_bundle.json")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out", type=Path, default=ROOT / "creative_media_audit.zip")
    args = parser.parse_args()
    if not args.bundle.is_file():
        parser.error(f"Audit bundle not found: {args.bundle}")
    if not args.data_dir.is_dir():
        parser.error(f"Dataset directory not found: {args.data_dir}")
    result = build_archive(args.bundle, args.data_dir, args.out)
    print(f"Creative media audit: {result}")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
