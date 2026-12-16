from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from collector.hltv_importer import build_payload, iso_date, normalize_match, parse_cell, player_form


class HltvImporterTests(unittest.TestCase):
    def test_nested_python_csv_cell_is_parsed(self):
        value = parse_cell("[{'map': 'Mirage', 'winner': 'team_1', 'score': '13-8'}]")
        self.assertIsInstance(value, list)
        self.assertEqual(value[0]["map"], "Mirage")

    def test_match_normalization_keeps_missing_ids_null(self):
        row = normalize_match({
            "team_1": "Alpha", "team_2": "Bravo", "score_team_1": "2",
            "score_team_2": "1", "winner": "Alpha", "mode": "bo3",
            "maps": "[{'map': 'Mirage', 'picked_by': 'team_1', 'winner': 'team_1', 'score': '13-8'}]",
        }, "2026-12-14T12:00:00Z")
        self.assertIsNotNone(row)
        self.assertTrue(row["match_id"].startswith("hltv-import-"))
        self.assertIsNone(row["team_a_id"])
        self.assertEqual(row["score_team_a"], 2)
        self.assertEqual(row["maps"][0]["map"], "Mirage")

    def test_build_payload_reads_all_three_export_types(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            fixtures = {
                "recent_match_data.csv": [{"team_1": "Alpha", "team_2": "Bravo",
                    "score_team_1": "2", "score_team_2": "0", "winner": "Alpha",
                    "maps": "[{'map': 'Nuke'}]"}],
                "team_data.csv": [{"team_name": "Alpha", "world_ranking": "4",
                    "map_winrates": "{'Mirage': '65.5'}",
                    "player_urls": "['https://www.hltv.org/player/1/test']"}],
                "player_data.csv": [{"name": "Player One", "team": "Alpha", "age": "24",
                    "overall": "{'rating': '1.12'}",
                    "ct-side": "{'firepower': {'overall': '80'}}"}],
            }
            for filename, rows in fixtures.items():
                with (folder / filename).open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
            payload = build_payload(folder, "2026-12-14T12:00:00Z")
            self.assertEqual((payload["match_count"], payload["team_count"], payload["player_count"]), (1, 1, 1))
            self.assertEqual(payload["teams"][0]["world_ranking"], 4)
            self.assertEqual(payload["teams"][0]["map_winrates"]["Mirage"], 65.5)
            self.assertEqual(payload["players"][0]["overall"]["rating"], "1.12")
            self.assertEqual(payload["teams"][0]["team_key"], "hltv-name-alpha")
            self.assertEqual(payload["players"][0]["ct-side"]["firepower"]["overall"], "80")
            self.assertEqual(payload["matches"][0]["maps"][0]["map"], "Nuke")
            self.assertIn("field_coverage", payload)
            self.assertEqual(payload["data_status"], "imported_snapshot")

    def test_scraper_v2_export_keeps_hltv_ids_dates_and_lineups(self):
        lineups = ('{"team_1": [{"player_id": 25456, "nick": "kalyambys", "kills": 56, "deaths": 36, "adr": 91.7,'
                   ' "kast": 77.6, "swing": 4.78, "rating": 1.52}], "team_2": [{"player_id": 13539, "nick": "LK",'
                   ' "kills": 30, "deaths": 40, "adr": 70.1, "kast": 65.0, "swing": -3.3, "rating": 0.80}]}')
        row = normalize_match({
            "match_id": "2401252", "team_1": "KOMANDA", "team_2": "LEO SE", "team_1_id": "14181", "team_2_id": "13711",
            "score_team_1": "2", "score_team_2": "1", "winner": "KOMANDA", "date": "15/12/2026", "hour": "21",
            "datetime_utc": "2026-12-15T20:00+00:00", "event": "AR3NA", "event_id": "9538", "mode": "Bo3",
            "maps": '[{"map": "Nuke", "picked_by": "N/A", "winner": "KOMANDA", "score": "13:7"}]',
            "lineups": lineups,
        }, "2026-12-16T00:00:00Z")
        self.assertEqual(row["match_id"], "hltv-2401252")
        self.assertEqual((row["team_a_id"], row["team_b_id"], row["event_id"]), (14181, 13711, 9538))
        self.assertEqual((row["date"], row["played_at"], row["best_of"]), ("2026-12-15", "2026-12-15T20:00Z", 3))
        self.assertEqual(row["lineups"]["team_1"][0]["rating"], 1.52)
        form = player_form([row])
        self.assertEqual({f["nick"]: f["avg_rating"] for f in form}, {"kalyambys": 1.52, "LK": 0.8})
        self.assertEqual(form[0]["team"], "KOMANDA")

    def test_forfeit_is_flagged_and_skipped_by_model(self):
        from collector.model import results_from_csv_import
        row = normalize_match({"match_id": "2400259", "team_1": "Leo", "team_2": "Honved", "score_team_1": "1",
                               "score_team_2": "0", "date": "16/11/2026", "mode": "Bo3", "forfeit": "True",
                               "maps": '[{"map": "Dust2", "score": "-:-"}]'}, "now")
        self.assertTrue(row["forfeit"])
        self.assertEqual(row["maps"], [])
        old_export = normalize_match({"team_1": "A", "team_2": "B", "score_team_1": "1", "score_team_2": "0",
                                      "date": "16/11/2026", "maps": '[{"map": "Default", "score": "1:0"}]'}, "now")
        self.assertTrue(old_export["forfeit"])
        self.assertEqual(results_from_csv_import({"matches": [row, old_export]}), [])

    def test_scraper_date_format_without_datetime_utc(self):
        self.assertEqual(iso_date("01/08/2026"), "2026-08-01")
        row = normalize_match({"team_1": "A", "team_2": "B", "score_team_1": "1", "score_team_2": "0",
                               "date": "01/08/2026", "hour": "9"}, "now")
        self.assertEqual(row["played_at"], "2026-08-01T09:00:00Z")

    def test_ranking_history_is_grouped_by_week(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            rows = [{"date": "2026-12-07", "rank": "2", "team_id": "4494", "team_name": "MOUZ", "points": "576"},
                    {"date": "2026-12-07", "rank": "1", "team_id": "8297", "team_name": "FURIA", "points": "1000"},
                    {"date": "2026-11-30", "rank": "1", "team_id": "4494", "team_name": "MOUZ", "points": "900"},
                    {"date": "bad", "rank": "1", "team_id": "1", "team_name": "X", "points": "1"}]
            with (folder / "ranking_history.csv").open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            payload = build_payload(folder, "now")
            self.assertEqual([s["date"] for s in payload["rankings"]], ["2026-11-30", "2026-12-07"])
            self.assertEqual(payload["rankings"][1]["teams"][0], {"rank": 1, "team_id": 8297, "name": "FURIA", "points": 1000})
            self.assertEqual(payload["ranking_weeks"], 2)

    def test_empty_input_produces_empty_payload_without_fabrication(self):
        with tempfile.TemporaryDirectory() as temp:
            payload = build_payload(Path(temp), "now")
            self.assertEqual(payload["match_count"], 0)
            self.assertEqual(payload["team_count"], 0)
            self.assertEqual(payload["player_count"], 0)


if __name__ == "__main__":
    unittest.main()
