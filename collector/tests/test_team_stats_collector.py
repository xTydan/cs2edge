from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from collector.team_stats_collector import (
    TeamStatsCollectionError,
    collect,
    collect_team_targets,
    load_matches,
    normalize_team_stats,
)


class FakeClient:
    def __init__(self):
        self.calls = []

    def get_team_map_stats(self, team_id):
        self.calls.append(team_id)
        return {
            "success": True,
            "data": {
                "teamId": team_id,
                "teamName": "Alpha",
                "windowDays": 90,
                "totalMaps": 20,
                "totalMapWins": 12,
                "mapWinPercent": 60,
                "sideEconomy": {
                    "ctRounds": 100, "ctWins": 60, "ctWinPercent": 60.0,
                    "tRounds": 90, "tWins": 45, "tWinPercent": 50.0,
                    "pistolRounds": 30, "pistolWins": 18, "pistolWinPercent": 60.0,
                    "ecoRounds": None, "ecoWins": None, "ecoWinPercent": None,
                },
                "activeDutyPool": ["Mirage"],
                "poolFilter": "current",
                "maps": [{
                    "mapNameCanonical": "Mirage", "played": 10, "wins": 7,
                    "losses": 3, "winPercent": 70, "roundDifferential": 20,
                    "pickPercent": 25, "ctRounds": 50, "ctWins": 30, "ctWinPercent": 60.0, "tRounds": 40, "tWins": 20, "tWinPercent": 50.0, "pistolRounds": 10, "pistolWins": 6, "pistolWinPercent": 60.0, "poolStatus": "in_pool", "inPool": True,
                }],
            },
        }


class TeamStatsCollectorTests(unittest.TestCase):
    def test_normalizes_side_economy_and_map_data(self):
        target = {"team_id": "team-a", "team_name": "Alpha"}
        result = normalize_team_stats(target, FakeClient().get_team_map_stats("team-a"), "now")
        self.assertEqual(result["side_economy"]["ct_win_percent"], 60.0)
        self.assertEqual(result["side_economy"]["pistol_win_percent"], 60.0)
        self.assertIsNone(result["side_economy"]["eco_win_percent"])
        self.assertEqual(result["maps"][0]["win_percent"], 70.0)
        self.assertEqual(result["maps"][0]["ct_win_percent"], 60.0)
        self.assertEqual(result["maps"][0]["pistol_win_percent"], 60.0)
        self.assertTrue(result["data_available"])

    def test_team_targets_are_deduplicated(self):
        matches = [
            {"team_a_id": "a", "team_a": "Alpha", "team_b_id": "b", "team_b": "Bravo"},
            {"team_a_id": "b", "team_a": "Bravo", "team_b_id": "c", "team_b": "Charlie"},
        ]
        self.assertEqual([x["team_id"] for x in collect_team_targets(matches)], ["a", "b", "c"])

    def test_collection_obeys_hard_cap(self):
        targets = [{"team_id": str(i), "team_name": str(i)} for i in range(4)]
        client = FakeClient()
        result = collect(targets, client, max_teams=2, pause_seconds=0)
        self.assertEqual(client.calls, ["0", "1"])
        self.assertEqual(result["attempted_teams"], 2)
        self.assertEqual(result["collected_teams"], 2)

    def test_preserves_existing_teams_and_collects_missing_first(self):
        targets = [
            {"team_id": "a", "team_name": "Alpha"},
            {"team_id": "b", "team_name": "Bravo"},
        ]
        existing = {
            "teams": {
                "a": {"team_id": "a", "team_name": "Alpha", "retrieved_at": "2026-11-01T00:00:00Z"}
            }
        }
        client = FakeClient()
        result = collect(targets, client, max_teams=1, pause_seconds=0, existing_payload=existing)
        self.assertEqual(client.calls, ["b"])
        self.assertEqual(set(result["teams"]), {"a", "b"})
        self.assertEqual(result["updated_teams"], 1)
        self.assertEqual(result["collected_teams"], 2)

    def test_loads_matches_data_js(self):
        payload = {"matches": [{"team_a_id": "a", "team_b_id": "b"}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matches-data.js"
            path.write_text("window.CS2EDGE_DATA = " + json.dumps(payload) + ";", encoding="utf-8")
            self.assertEqual(load_matches(path), payload["matches"])

    def test_rejects_missing_data_object(self):
        with self.assertRaises(TeamStatsCollectionError):
            normalize_team_stats({"team_id": "a", "team_name": "A"}, {"success": True}, "now")


if __name__ == "__main__":
    unittest.main()
