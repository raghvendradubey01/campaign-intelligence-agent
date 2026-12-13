"""Export a compact, local-only audit bundle for campaign-specific rule design.

Run from the repository root:
    py scripts/export_rule_audit.py

The JSON bundle is generated locally and is intentionally not a submission artifact.
It contains representative special-rule requests plus their exact brief and case evidence.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT / "code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data_store import CampaignData

OUTPUT = ROOT / "rule_audit_bundle.json"

RULE_PATTERNS = {
    "signed": re.compile(r"\bsigned\b|\baccount note\b|\bapproved creative\b", re.I),
    "block_booking": re.compile(r"\bblock\b|\bfixed booking\b|\bone of the offered\b", re.I),
    "shared_cap": re.compile(r"\bshared cap\b|\bcovers ad_", re.I),
    "deadline": re.compile(r"\bdeadline\b|\bbefore the booking\b|\boperating cutoff\b", re.I),
    "benchmark": re.compile(r"\bbenchmark\b|\bpeer\b|\bdelivery_\d+ as the reference\b", re.I),
    "test_pricing": re.compile(r"\btest\b|\bexperiment\b|\bproduction note\b|\bsetup fee\b", re.I),
    "zero_or_pending": re.compile(r"\bzero\b|\bpending\b|\bnot settled\b|\bnewer result\b", re.I),
    "new_creative_brief": re.compile(r"\bnew still-image ad\b|\bbrief for one new still\b|\bnew image ad\b", re.I),
    "visual_asset_review": re.compile(r"\bwhich image\b|\bproduct image\b|\bthumbnails\b|\bactual .* still\b", re.I),
}


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def select_cases(requests: list[dict[str, Any]], per_rule: int = 2) -> list[dict[str, Any]]:
    selected: dict[str, dict[str, Any]] = {}
    counts = {key: 0 for key in RULE_PATTERNS}
    # Prioritize requests matching the most specific rule categories first.
    ordered_rules = ["shared_cap", "block_booking", "test_pricing", "zero_or_pending",
                     "new_creative_brief", "visual_asset_review", "deadline", "benchmark", "signed"]
    for rule in ordered_rules:
        pattern = RULE_PATTERNS[rule]
        for request in requests:
            case_id = str(request.get("case_id") or "")
            question = str(request.get("question") or "")
            if not case_id or case_id in selected or not pattern.search(question):
                continue
            selected[case_id] = request
            counts[rule] += 1
            if counts[rule] >= per_rule:
                break
    return list(selected.values())


def main() -> int:
    with CampaignData() as store:
        requests = store.requests()
        ads_catalog = store.rows("ads", "ads")
        selected = select_cases(requests)
        cases = []
        for request in selected:
            evidence = store.case_evidence(request)
            cases.append({
                "request": _json_safe(request),
                "campaign_brief": evidence.get("brief", ""),
                "evidence": _json_safe(evidence),
            })

    payload = {
        "purpose": "Representative, source-grounded inputs for implementing campaign-specific rules.",
        "selected_case_count": len(cases),
        "selection_policy": "Up to two scored requests per special-rule category; duplicate cases are included once.",
        "cases": cases,
        "ads_catalog_brands": sorted({str(ad.get("brand")) for ad in ads_catalog if ad.get("brand")}),
        "ads_catalog_count": len(ads_catalog),
        "ford_reference_ads": _json_safe([
            ad for ad in ads_catalog
            if "ford" in str(ad.get("brand") or "").lower()
            or "ford" in str(ad.get("media_path") or "").lower()
        ]),
        "ford_media_files": sorted(
            str(path.relative_to(store.data_dir))
            for path in (store.data_dir / "media").rglob("*")
            if path.is_file() and "ford" in path.as_posix().lower()
        ) if (store.data_dir / "media").exists() else [],
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    print(f"Selected {len(cases)} representative cases from {len(requests)} scored requests.")
    print("Upload rule_audit_bundle.json in this chat; it is local diagnostic data, not a GitHub commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
