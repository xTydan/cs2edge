from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from collector.map_pool_collector import (
    MapPoolCollectionError,
    assess_map_advantage,
    collect,
    load_matches,
    load_existing_matchups,
    normalize_map_row,
    normalize_matchup,
)


class FakeCitoClient:
    def __init__(self):
        self.calls = []

    def get_map_pool_comparison(self, team_a_id, team_b_id):
        self.calls.append((team_a_id, team_b_id))
        return {
            "success": True,
            "data": {
                "window": {"days": 90},
                "sample": {"teamMatches": 20, "opponentMatches": 18},
                "pool": {"current": ["Mirage"]},
                "maps": [{
                    "mapName": "Mirage",
                    "mapSlug": "mirage",
                    "inPool": True,
                    "team": {"played": 10, "wins": 7, "losses": 3, "winRate": 70.0, "avgRoundDiff": 1.7, "sample": "medium"},
                    "opponent": {"played": 8, "wins": 3, "losses": 5, "winRate": 37.5, "avgRoundDiff": -0.5, "sample": "medium"},
                    "edge": {"edge": "team", "basis": "win_rate", "winRateDiff": 32.5},
                }],
            },
        }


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

    def test_normalizes_source_comparison_and_calculates_cs2edge_assessment(self):
        match = {
            "match_id": "cs2-match-test", "team_a_id": "cs2-team-a",
            "team_b_id": "cs2-team-b", "team_a": "Alpha", "team_b": "Bravo",
        }
        result = normalize_matchup(match, FakeCitoClient().get_map_pool_comparison("a", "b"),
                                   "2026-11-29T00:00:00+00:00")
        self.assertEqual(result["maps"][0]["team"]["win_rate_pct"], 70.0)
        self.assertEqual(result["maps"][0]["opponent"]["played"], 8)
        self.assertEqual(result["maps"][0]["provider_edge"]["edge"], "team")
        assessment = result["maps"][0]["cs2edge_assessment"]
        self.assertEqual(assessment["status"], "calculated")
        self.assertEqual(assessment["version"], "experimental_2")
        self.assertEqual(assessment["edge"], "team")
        self.assertIsInstance(assessment["score"], float)
        self.assertEqual(result["source"], "Cito API")

    def test_map_advantage_is_directional_and_sample_shrunk(self):
        result = assess_map_advantage({"played":19,"wins":11,"avgRoundDiff":0.6}, {"played":17,"wins":13,"avgRoundDiff":2.6})
        self.assertEqual(result["status"], "calculated")
        self.assertIn(result["confidence"], ("medium", "high"))
        self.assertEqual(result["edge"], "opponent")
        self.assertLess(result["score"], 0)

    def test_map_advantage_rejects_tiny_and_missing_samples(self):
        tiny = assess_map_advantage({"played":4,"wins":3,"avgRoundDiff":1.8}, {"played":1,"wins":1,"avgRoundDiff":6.0})
        missing = assess_map_advantage({"played":0,"wins":0,"avgRoundDiff":None}, {"played":16,"wins":11,"avgRoundDiff":1.6})
        self.assertIsNone(tiny["score"]); self.assertEqual(tiny["confidence"], "insufficient")
        self.assertIsNone(missing["score"]); self.assertEqual(missing["status"], "insufficient_data")

    def test_map_advantage_falls_back_to_win_rate_when_round_data_missing(self):
        result = assess_map_advantage(
            {"played": 12, "wins": 9, "avgRoundDiff": None},
            {"played": 11, "wins": 5, "avgRoundDiff": 0.8},
        )
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(result["basis"], "win_rate_only")
        self.assertIsNotNone(result["score"])
        self.assertIsNone(result["components"]["shrunk_avg_round_diff_diff"])
        self.assertIn("win rates only", result["reason"])

    def test_map_advantage_rejects_impossible_win_counts(self):
        result = assess_map_advantage(
            {"played": 10, "wins": 11, "avgRoundDiff": 1.0},
            {"played": 12, "wins": 7, "avgRoundDiff": 0.5},
        )
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["score"])

    def test_map_advantage_includes_wilson_intervals(self):
        result = assess_map_advantage(
            {"played": 20, "wins": 12, "avgRoundDiff": 0.5},
            {"played": 20, "wins": 10, "avgRoundDiff": 0.0},
        )
        self.assertEqual(result["status"], "calculated")
        self.assertEqual(len(result["components"]["team_win_rate_wilson_95_pct"]), 2)
        low, high = result["components"]["team_win_rate_wilson_95_pct"]
        self.assertLess(low, 60.0)
        self.assertGreater(high, 60.0)

    def test_rejects_malformed_map_list(self):
        with self.assertRaises(MapPoolCollectionError):
            normalize_matchup({}, {"success": True, "data": {"maps": None}}, "now")

    def test_loads_existing_website_payload_script(self):
        payload = {"data_status": "fixture_discovery_only", "matches": [
            {"match_id": "m1", "team_a_id": "a", "team_b_id": "b"}
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matches-data.js"
            path.write_text("window.CS2EDGE_DATA = " + json.dumps(payload) + ";", encoding="utf-8")
            self.assertEqual(load_matches(path), payload["matches"])

    def test_loads_existing_published_js_payload(self):
        payload = {"matchups": [{"match_id": "m1", "team_a_id": "a", "team_b_id": "b"}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map-pool-comparisons.js"
            path.write_text("window.CS2EDGE_MAP_POOL_DATA = " + json.dumps(payload) + ";", encoding="utf-8")
            self.assertEqual(load_existing_matchups(path), payload["matchups"])

    def test_existing_matchups_are_preserved_and_not_requested_again(self):
        matches = [
            {"match_id": "m1", "team_a_id": "a", "team_b_id": "b", "team_a": "A", "team_b": "B"},
            {"match_id": "m2", "team_a_id": "c", "team_b_id": "d", "team_a": "C", "team_b": "D"},
        ]
        previous = [{"match_id": "m1", "team_a_id": "a", "team_b_id": "b", "team_a": "A", "team_b": "B", "maps": []}]
        client = FakeCitoClient()
        result = collect(matches, client, max_matchups=1, pause_seconds=0, existing_matchups=previous)
        self.assertEqual(client.calls, [("c", "d")])
        self.assertEqual(result["existing_matchups"], 1)
        self.assertEqual(result["newly_collected_matchups"], 1)
        self.assertEqual(result["collected_matchups"], 2)
        self.assertEqual([item["match_id"] for item in result["matchups"]], ["m1", "m2"])

    def test_api_call_cap_and_pair_deduplication(self):
        matches = [
            {"match_id": "m1", "team_a_id": "a", "team_b_id": "b", "team_a": "A", "team_b": "B"},
            {"match_id": "m2", "team_a_id": "b", "team_b_id": "a", "team_a": "B", "team_b": "A"},
            {"match_id": "m3", "team_a_id": "c", "team_b_id": "d", "team_a": "C", "team_b": "D"},
        ]
        client = FakeCitoClient()
        result = collect(matches, client, max_matchups=1, pause_seconds=0)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["attempted_matchups"], 1)
        self.assertEqual(result["eligible_matchups"], 2)
        self.assertEqual(result["collected_matchups"], 1)


if __name__ == "__main__":
    unittest.main()
