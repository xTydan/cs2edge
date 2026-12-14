from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from collector.hltv_importer import build_payload, normalize_match, parse_cell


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

    def test_empty_input_produces_empty_payload_without_fabrication(self):
        with tempfile.TemporaryDirectory() as temp:
            payload = build_payload(Path(temp), "now")
            self.assertEqual(payload["match_count"], 0)
            self.assertEqual(payload["team_count"], 0)
            self.assertEqual(payload["player_count"], 0)


if __name__ == "__main__":
    unittest.main()
