"""Tests for request-scoped competitor creative retrieval."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1] / "code"
sys.path.insert(0, str(CODE_DIR))

from data_store import CampaignData


class PeerAdRetrievalTests(unittest.TestCase):
    def test_only_explicitly_named_external_brand_ads_are_returned(self):
        store = CampaignData()
        store._ads_cache = [
            {"ad_id": "ad_renault_1", "campaign_id": "campaign_17", "brand": "Renault"},
            {"ad_id": "ad_ford_1", "campaign_id": "campaign_17", "brand": "Ford Pro UK", "ad_source": "peer"},
            {"ad_id": "ad_ford_2", "campaign_id": "campaign_17", "brand": "Ford Pro UK", "ad_source": "peer"},
            {"ad_id": "ad_toyota_1", "campaign_id": "campaign_24", "brand": "Toyota", "ad_source": "peer"},
        ]
        own = [store._ads_cache[0]]
        peers = store._peer_ads_for_question(
            "Review Renault's existing ads and Ford Pro UK's creative.",
            own,
        )
        self.assertEqual({ad["ad_id"] for ad in peers}, {"ad_ford_1", "ad_ford_2"})

    def test_unmentioned_brands_are_not_added_as_peer_evidence(self):
        store = CampaignData()
        store._ads_cache = [
            {"ad_id": "ad_ford_1", "campaign_id": "campaign_22", "brand": "Ford Pro UK", "ad_source": "peer"},
        ]
        self.assertEqual(
            store._peer_ads_for_question("Review the current creative.", []),
            [],
        )


if __name__ == "__main__":
    unittest.main()
