from __future__ import annotations

import unittest
from datetime import datetime, timezone

from collector.hltv_insights import build_insights


def match(mid, a, b, winner, maps, played_at, lineups=None, forfeit=False, sa=None, sb=None):
    won_a = sum(1 for m in maps if m["winner"] == a)
    return {"match_id": f"hltv-{mid}", "team_a": a, "team_b": b, "winner": winner, "played_at": played_at,
            "score_team_a": sa if sa is not None else won_a, "score_team_b": sb if sb is not None else len(maps) - won_a,
            "event": "Test Cup", "maps": maps, "lineups": lineups or {}, "forfeit": forfeit, "hltv_url": f"https://www.hltv.org/matches/{mid}/x"}


class HltvInsightsTests(unittest.TestCase):
    def setUp(self):
        lineup = {"team_1": [{"player_id": 1, "nick": "alpha1", "rating": 1.3}],
                  "team_2": [{"player_id": 2, "nick": "bravo1", "rating": 0.9}]}
        self.payload = {
            "collected_at": "2026-12-16T00:00:00Z",
            "matches": [
                match(1, "Team Alpha", "Bravo", "Team Alpha", [
                    {"map": "Mirage", "picked_by": "Team Alpha", "winner": "Team Alpha", "score": "13:9"},
                    {"map": "Nuke", "picked_by": "Bravo", "winner": "Bravo", "score": "10:13"},
                    {"map": "Inferno", "picked_by": "N/A", "winner": "Team Alpha", "score": "16:14"}],
                    "2026-12-10T18:00Z", lineup),
                match(2, "Bravo", "Team Alpha", "Bravo", [
                    {"map": "Mirage", "picked_by": "Bravo", "winner": "Bravo", "score": "13:5"}], "2026-12-12T18:00Z"),
                match(3, "Team Alpha", "Ghost", "Team Alpha", [], "2026-12-13T18:00Z", forfeit=True, sa=1, sb=0),
            ],
            "teams": [{"name": "Alpha", "source_team_id": 77, "world_ranking": 3, "map_winrates": {"Mirage": 61.5}}],
            "player_form": [{"player_id": 1, "nick": "alpha1", "team": "Team Alpha", "matches": 6, "avg_rating": 1.21,
                             "last10_avg_rating": 1.25, "avg_adr": 85.0, "avg_kast": 74.0, "kd": 1.2}],
        }
        self.data = build_insights(self.payload, datetime(2026, 12, 16, tzinfo=timezone.utc))

    def test_team_keys_match_model_and_profile_is_joined(self):
        alpha = self.data["teams"]["alpha"]          # "Team Alpha" and "Alpha" share the model's team key
        self.assertEqual((alpha["world_ranking"], alpha["hltv_id"]), (3, 77))
        self.assertEqual(alpha["profile_map_winrates"], {"Mirage": 61.5})

    def test_map_records_rounds_and_picks(self):
        alpha = self.data["teams"]["alpha"]["maps"]
        self.assertEqual(alpha["Mirage"]["played"], 2)
        self.assertEqual(alpha["Mirage"]["won"], 1)
        self.assertEqual((alpha["Mirage"]["rounds_for"], alpha["Mirage"]["rounds_against"]), (18, 22))
        self.assertEqual((alpha["Mirage"]["picked"], alpha["Mirage"]["opp_picked"]), (1, 1))
        self.assertEqual(alpha["Nuke"]["won"], 0)
        bravo_mirage = self.data["teams"]["bravo"]["maps"]["Mirage"]
        self.assertEqual((bravo_mirage["won"], bravo_mirage["rounds_for"]), (1, 22))

    def test_forfeits_are_excluded(self):
        self.assertEqual((self.data["match_count"], self.data["forfeits_excluded"]), (2, 1))
        self.assertEqual(self.data["teams"]["alpha"]["matches"], 2)

    def test_roster_form_and_recent(self):
        alpha = self.data["teams"]["alpha"]
        self.assertEqual(alpha["roster"][0]["nick"], "alpha1")
        self.assertEqual((alpha["roster"][0]["last10_avg_rating"], alpha["roster"][0]["last_match_rating"]), (1.25, 1.3))
        self.assertEqual(alpha["roster_avg_rating"], 1.25)
        self.assertEqual(alpha["recent"][0][:4], ["2026-12-12", "Bravo", "L", "0-1"])
        self.assertIn("Mirage 13:9", alpha["recent"][1][5])

    def test_map_pool_and_players(self):
        maps = {m["map"]: m for m in self.data["maps"]}
        self.assertEqual((maps["Mirage"]["played"], maps["Mirage"]["picks"]), (2, 2))
        self.assertEqual(maps["Inferno"]["deciders"], 1)
        self.assertEqual(maps["Inferno"]["overtime_pct"], 1.0)
        self.assertEqual(self.data["players"][0]["team_key"], "alpha")

    def test_empty_payload(self):
        data = build_insights(None)
        self.assertEqual((data["match_count"], data["teams"], data["maps"]), (0, {}, []))


if __name__ == "__main__":
    unittest.main()
