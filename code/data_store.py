"""Read-only access layer for campaign evidence.

All source databases remain untouched. The planner must apply request-specific
measurement semantics before treating a report as a qualifying outcome.
"""
from __future__ import annotations
import csv
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "starter" / "dataset"

DATABASES = {
    "ads": "ads.sqlite",
    "scopes": "case_scopes.sqlite",
    "deliveries": "delivery_report.sqlite",
    "outcomes": "outcome_reports.sqlite",
    "secondary": "secondary_reports.sqlite",
    "limits": "ad_limits.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "video_segments": "video_segment_metrics.sqlite",
}

class CampaignData:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self._connections: dict[str, sqlite3.Connection] = {}
        self._ads_cache: list[dict[str, Any]] | None = None

    def close(self) -> None:
        for connection in self._connections.values():
            connection.close()
        self._connections.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _connection(self, key: str) -> sqlite3.Connection:
        if key not in DATABASES:
            raise KeyError(f"Unknown evidence database: {key}")
        if key not in self._connections:
            path = self.data_dir / DATABASES[key]
            if not path.exists():
                raise FileNotFoundError(f"Missing {path}. Run scripts/bootstrap_dataset.py")
            uri = f"file:{path.resolve().as_posix()}?mode=ro"
            self._connections[key] = sqlite3.connect(uri, uri=True)
            self._connections[key].row_factory = sqlite3.Row
        return self._connections[key]

    def rows(self, key: str, table: str, where: str = "", params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        # Table names are checked against SQLite metadata; values are parameterized.
        con = self._connection(key)
        known = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if table not in known:
            raise ValueError(f"Unknown table {table!r} in {key}")
        sql = f'SELECT * FROM "{table}"'
        if where:
            sql += " WHERE " + where
        return [dict(row) for row in con.execute(sql, params).fetchall()]

    def requests(self) -> list[dict[str, str]]:
        path = self.data_dir / "marketing_requests.csv"
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}. Run scripts/bootstrap_dataset.py")
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def brief(self, campaign_id: str) -> str:
        # Campaign IDs map to the brief's explicit Campaign ID, not a guessed filename.
        folder = self.data_dir / "campaign_briefs"
        for path in folder.glob("*.md"):
            content = path.read_text(encoding="utf-8")
            if f"`{campaign_id}`" in content:
                return content
        return ""

    def _peer_ads_for_question(
        self, question: str, own_ads: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Return only competitor-brand ads explicitly named in the request."""
        if self._ads_cache is None:
            self._ads_cache = self.rows("ads", "ads")
        question_lower = str(question or "").lower()
        own_brands = {
            str(ad.get("brand") or "").strip().lower()
            for ad in own_ads if str(ad.get("brand") or "").strip()
        }
        mentioned = {
            str(ad.get("brand") or "").strip().lower()
            for ad in self._ads_cache
            if str(ad.get("brand") or "").strip()
            and str(ad.get("brand") or "").strip().lower() in question_lower
        }
        peer_brands = mentioned - own_brands
        own_ad_ids = {str(ad.get("ad_id") or "") for ad in own_ads}
        return [
            ad for ad in self._ads_cache
            if str(ad.get("brand") or "").strip().lower() in peer_brands
            and str(ad.get("ad_id") or "") not in own_ad_ids
            and str(ad.get("ad_source") or "").lower() == "peer"
        ]

    def case_evidence(self, request: dict[str, str]) -> dict[str, Any]:
        """Return raw case-scoped evidence without silently resolving metric semantics."""
        case_id = request["case_id"]
        scopes = self.rows("scopes", "case_scopes", "case_id = ?", (case_id,))
        scope_ids = [s["scope_id"] for s in scopes]
        deliveries: list[dict[str, Any]] = []
        if scope_ids:
            placeholders = ",".join("?" for _ in scope_ids)
            deliveries = self.rows("deliveries", "delivery_report", f"scope_id IN ({placeholders})", tuple(scope_ids))
        delivery_ids = [d["delivery_id"] for d in deliveries]
        outcomes: list[dict[str, Any]] = []
        secondary: list[dict[str, Any]] = []
        segments: list[dict[str, Any]] = []
        if delivery_ids:
            placeholders = ",".join("?" for _ in delivery_ids)
            outcomes = self.rows("outcomes", "outcome_reports", f"delivery_id IN ({placeholders})", tuple(delivery_ids))
            secondary = self.rows("secondary", "secondary_reports", f"delivery_id IN ({placeholders})", tuple(delivery_ids))
            segments = self.rows("video_segments", "video_segment_metrics", f"delivery_id IN ({placeholders})", tuple(delivery_ids))
        ad_ids = sorted({d["ad_id"] for d in deliveries if d.get("ad_id")})
        ads = []
        if ad_ids:
            placeholders = ",".join("?" for _ in ad_ids)
            ads = self.rows("ads", "ads", f"ad_id IN ({placeholders})", tuple(ad_ids))
        limits = []
        if scope_ids:
            placeholders = ",".join("?" for _ in scope_ids)
            limits = self.rows("limits", "ad_limits", f"scope_id IN ({placeholders})", tuple(scope_ids))
        tests: list[dict[str, Any]] = []
        if delivery_ids:
            placeholders = ",".join("?" for _ in delivery_ids)
            tests = self.rows("ab_tests", "ab_tests", f"delivery_id IN ({placeholders})", tuple(delivery_ids))
        peer_ads = self._peer_ads_for_question(request.get("question", ""), ads)
        return {
            "brief": self.brief(request["campaign_id"]),
            "scopes": scopes,
            "deliveries": deliveries,
            "ads": ads,
            "peer_ads": peer_ads,
            "outcomes": outcomes,
            "secondary_reports": secondary,
            "limits": limits,
            "ab_tests": tests,
            "video_segments": segments,
        }
