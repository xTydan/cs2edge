from __future__ import annotations

import unittest
from datetime import datetime, timezone

from collector.opponent_history_collector import (
    HistoryCollectionError,
    collect,
    collect_team_targets,
    normalize_team_history,
)


class FakeClient:
    def __init__(self):
        self.calls = []

    def get_team_matches(self, team_id, date_from, date_to):
        self.calls.append((team_id, date_from, date_to))
        return {"success": True, "data": [{
            "id": "match-1", "status": "completed", "startsAt": "2026-11-20T12:00:00Z",
            "team1Id": team_id, "team2Id": "opponent-1",
            "team1Name": "Alpha", "team2Name": "Bravo", "winnerTeamId": team_id,
            "team1": {"id": team_id, "name": "Alpha", "worldRanking": 20},
            "team2": {"id": "opponent-1", "name": "Bravo", "worldRanking": 35},
            "resultType": "played", "isForfeit": False,
            "maps": [
                {"mapName": "Mirage", "status": "completed", "resultType": "played",
                 "winnerTeamId": team_id, "teamScore": 13, "opponentScore": 8},
                {"mapName": "Nuke", "status": "completed", "resultType": "forfeit",
                 "isForfeit": True, "winnerTeamId": team_id},
                {"mapName": "TBA", "status": "upcoming"},
            ],
        }]}


class OpponentHistoryTests(unittest.TestCase):
    def test_targets_are_deduplicated(self):
        rows = [{"team_a_id": "a", "team_a": "Alpha", "team_b_id": "b", "team_b": "Bravo"},
                {"team_a_id": "b", "team_a": "Bravo", "team_b_id": "c", "team_b": "Charlie"}]
        self.assertEqual([x["team_id"] for x in collect_team_targets(rows)], ["a", "b", "c"])

    def test_normalizes_opponent_and_excludes_forfeit_and_unplayed_maps(self):
        payload = FakeClient().get_team_matches("team-a", "2026-09-01", "2026-11-30")
        result = normalize_team_history({"team_id": "team-a", "team_name": "Alpha"}, payload,
                                        "now", "2026-09-01", "2026-11-30")
        self.assertEqual(result["match_count"], 1)
        match = result["matches"][0]
        self.assertEqual(match["opponent_id"], "opponent-1")
        self.assertEqual(match["opponent_world_ranking"], 35)
        self.assertEqual(len(match["maps"]), 1)
        self.assertEqual(match["maps"][0]["map"], "Mirage")
        self.assertEqual(match["maps"][0]["result"], "W")

    def test_reverses_team_perspective(self):
        payload = {"success": True, "data": [{
            "id": "m2", "status": "completed", "team1Id": "other", "team2Id": "target",
            "team1Name": "Other", "team2Name": "Target", "winnerTeamId": "other",
            "maps": [{"mapName": "Dust2", "status": "completed", "resultType": "played",
                      "winnerTeamId": "other", "team1Score": 9, "team2Score": 13}],
        }]}
        result = normalize_team_history({"team_id": "target", "team_name": "Target"}, payload,
                                        "now", "from", "to")
        row = result["matches"][0]["maps"][0]
        self.assertEqual(row["result"], "L")
        self.assertEqual(row["rounds_for"], 13)
        self.assertEqual(row["rounds_against"], 9)

    def test_forfeited_series_is_retained_but_forfeited_maps_are_not_counted(self):
        payload = {"success": True, "data": [{
            "id": "m3", "status": "completed", "team1Id": "a", "team2Id": "b",
            "team1Name": "A", "team2Name": "B", "winnerTeamId": "a",
            "resultType": "forfeit", "isForfeit": True,
            "maps": [{"mapName": "Mirage", "status": "completed", "resultType": "forfeit",
                      "isForfeit": True, "winnerTeamId": "a"}],
        }]}
        result = normalize_team_history({"team_id": "a", "team_name": "A"}, payload,
                                        "now", "from", "to")
        self.assertTrue(result["matches"][0]["is_forfeit"])
        self.assertEqual(result["matches"][0]["maps"], [])

    def test_collection_cap_and_retention(self):
        targets = [{"team_id": str(i), "team_name": str(i)} for i in range(4)]
        client = FakeClient()
        result = collect(targets, client, 2, 0,
                         {"teams": {"old": {"team_id": "old", "retrieved_at": "2026-11-01T00:00:00Z"}}},
                         datetime(2026, 11, 30, tzinfo=timezone.utc))
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(result["attempted_teams"], 2)
        self.assertIn("old", result["teams"])

    def test_rejects_more_than_two_requests(self):
        with self.assertRaises(HistoryCollectionError):
            collect([], FakeClient(), 3, 0)


if __name__ == "__main__":
    unittest.main()
