from __future__ import annotations

import unittest

from collector.map_pool_collector import MapPoolCollectionError, normalize_map_row, normalize_matchup


class MapPoolNormalizationTests(unittest.TestCase):
    def test_missing_values_remain_none_not_zero(self):
        row = normalize_map_row({
            "mapName": "Mirage",
            "team": {"played": 0, "wins": 0, "winRate": None},
            "opponent": {},
            "headToHead": {},
            "edge": {},
        })
        self.assertEqual(row["team"]["played"], 0)
        self.assertEqual(row["team"]["wins"], 0)
        self.assertIsNone(row["team"]["win_rate_pct"])
        self.assertIsNone(row["opponent"]["played"])
        self.assertIsNone(row["provider_edge"]["win_rate_diff_pct_points"])

    def test_normalizes_source_comparison_without_creating_model_score(self):
        match = {
            "match_id": "cs2-match-test", "team_a_id": "cs2-team-a",
            "team_b_id": "cs2-team-b", "team_a": "Alpha", "team_b": "Bravo",
        }
        source = {
            "success": True,
            "data": {
                "window": {"days": 180},
                "sample": {"teamMatches": 20, "opponentMatches": 18},
                "pool": {"current": ["Mirage"]},
                "maps": [{
                    "mapName": "Mirage", "mapSlug": "mirage", "inPool": True,
                    "team": {"played": 10, "wins": 7, "losses": 3, "winRate": 70.0, "sample": "medium"},
                    "opponent": {"played": 8, "wins": 3, "losses": 5, "winRate": 37.5, "sample": "medium"},
                    "edge": {"edge": "team", "basis": "win_rate", "winRateDiff": 32.5},
                }],
            },
        }
        result = normalize_matchup(match, source, "2026-11-29T00:00:00+00:00")
        self.assertEqual(result["maps"][0]["team"]["win_rate_pct"], 70.0)
        self.assertEqual(result["maps"][0]["opponent"]["played"], 8)
        self.assertEqual(result["maps"][0]["provider_edge"]["edge"], "team")
        self.assertNotIn("cs2edge_score", result["maps"][0])
        self.assertEqual(result["source"], "Cito API")

    def test_rejects_malformed_map_list(self):
        with self.assertRaises(MapPoolCollectionError):
            normalize_matchup({}, {"success": True, "data": {"maps": None}}, "now")


if __name__ == "__main__":
    unittest.main()
