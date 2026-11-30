from __future__ import annotations

import unittest

from collector.rankings_collector import (
    RankingsCollectionError,
    merge_history,
    normalize_ranking,
)


class RankingsCollectorTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "success": True,
            "data": [
                {
                    "teamId": "team-a",
                    "teamName": "Alpha",
                    "rank": 1,
                    "points": 912,
                    "change": 3,
                    "region": "Europe",
                    "rankingDate": "2026-11-29T00:00:00.000Z",
                    "syncedAt": "2026-11-29T04:00:00.000Z",
                    "team": {
                        "id": "team-a",
                        "name": "Alpha",
                        "teamTag": "ALP",
                        "logoUrl": "https://example.test/alpha.svg",
                        "countryName": "Europe",
                        "confidence": "high",
                    },
                },
                {
                    "teamId": "team-b",
                    "teamName": "Bravo",
                    "rank": 2,
                    "points": 850,
                    "change": -1,
                    "region": "Europe",
                    "rankingDate": "2026-11-29T00:00:00.000Z",
                    "team": {"id": "team-b", "name": "Bravo"},
                },
            ],
            "meta": {
                "ranking": "world",
                "rankingDate": "2026-11-29",
                "total": 252,
                "page": 1,
                "totalPages": 3,
                "hasNext": True,
                "dataAvailable": True,
            },
        }

    def test_normalizes_world_ranking_rows(self):
        result = normalize_ranking(self.payload, "now", 100)
        self.assertEqual(result["ranking_date"], "2026-11-29")
        self.assertEqual(result["total_teams"], 252)
        self.assertEqual(result["returned_teams"], 2)
        self.assertEqual(result["teams"][0]["team_id"], "team-a")
        self.assertEqual(result["teams"][0]["points"], 912)
        self.assertEqual(result["teams"][0]["team_tag"], "ALP")

    def test_rejects_unavailable_or_empty_ranking(self):
        with self.assertRaises(RankingsCollectionError):
            normalize_ranking({"success": True, "data": [], "meta": {"dataAvailable": False}}, "now", 100)

    def test_merges_history_by_ranking_date(self):
        first = normalize_ranking(self.payload, "2026-11-29T04:00:00Z", 100)
        history = merge_history(None, first)
        changed = normalize_ranking(self.payload, "2026-11-29T05:00:00Z", 100)
        history = merge_history(history, changed)
        self.assertEqual(history["snapshot_count"], 1)
        self.assertEqual(history["snapshots"][0]["retrieved_at"], "2026-11-29T05:00:00Z")

        next_day_payload = dict(self.payload)
        next_day_payload["meta"] = dict(self.payload["meta"], rankingDate="2026-11-30")
        next_day = normalize_ranking(next_day_payload, "2026-11-30T04:00:00Z", 100)
        history = merge_history(history, next_day)
        self.assertEqual(history["snapshot_count"], 2)


if __name__ == "__main__":
    unittest.main()
