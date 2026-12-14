from __future__ import annotations

import unittest
from datetime import datetime, timezone

from collector.pandascore_results import normalize_result, update_history

NOW = datetime(2026, 12, 14, 20, 0, tzinfo=timezone.utc)


def record(i, begin="2026-12-14T10:00:00Z", winner=11, **extra):
    row = {
        "id": i, "status": "finished", "begin_at": begin, "number_of_games": 3, "winner_id": winner,
        "forfeit": False, "draw": False,
        "opponents": [{"opponent": {"id": 11, "name": "Alpha"}}, {"opponent": {"id": 22, "name": "Bravo"}}],
        "results": [{"team_id": 11, "score": 2}, {"team_id": 22, "score": 1}],
        "league": {"name": "ESL"}, "serie": {"full_name": "Pro League 2026"}, "tournament": {"name": "Playoffs", "tier": "a"},
    }
    row.update(extra)
    return row


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.requests_made = 0
        self.calls = []

    def past_page(self, page, begin_from, begin_to):
        self.requests_made += 1
        self.calls.append((page, begin_from, begin_to))
        return self.pages.pop(0) if self.pages else []


class NormalizeTests(unittest.TestCase):
    def test_finished_match_is_normalized(self):
        row = normalize_result(record(5))
        self.assertEqual(row["id"], "pandascore-5")
        self.assertEqual((row["score_a"], row["score_b"], row["winner"], row["tier"]), (2, 1, "a", "a"))
        self.assertEqual(row["event"], "ESL Pro League 2026")

    def test_unratable_matches_are_skipped(self):
        self.assertIsNone(normalize_result(record(1, forfeit=True)))
        self.assertIsNone(normalize_result(record(2, status="canceled")))
        self.assertIsNone(normalize_result(record(3, winner=None)))
        self.assertIsNone(normalize_result(record(4, opponents=[])))


class UpdateTests(unittest.TestCase):
    def test_history_merges_and_marks_backfill_complete(self):
        client = FakeClient([[record(1), record(2)], [record(3, begin="2026-10-01T10:00:00Z")]])
        history = update_history(client, {"matches": []}, NOW, 270, recent_pages=2, backfill_pages=2)
        self.assertEqual(history["match_count"], 3)
        self.assertTrue(history["backfill_complete"])
        self.assertEqual(history["last_run"]["added"], 3)
        again = update_history(FakeClient([[record(1), record(4)]]), history, NOW, 270, 2, 2)
        self.assertEqual(again["match_count"], 4)
        self.assertEqual(again["last_run"]["added"], 1)
        self.assertEqual(again["last_run"]["backfill_pages"], 0)


if __name__ == "__main__":
    unittest.main()
