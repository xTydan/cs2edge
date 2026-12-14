from __future__ import annotations

import unittest

from collector.pandascore_collector import PandaScoreError, collect, normalize_match


class FakeClient:
    def __init__(self):
        self.calls = []

    def get_matches(self, state):
        self.calls.append(state)
        if state == "running":
            return [{
                "id": 101, "status": "running", "begin_at": "2026-12-14T16:00:00Z",
                "number_of_games": 3,
                "opponents": [
                    {"opponent": {"id": 11, "name": "Alpha"}},
                    {"opponent": {"id": 22, "name": "Bravo"}},
                ],
                "tournament": {"id": 7, "name": "Winter Cup", "tier": "A"},
                "results": [{"team_id": 11, "score": 1}, {"team_id": 22, "score": 0}],
                "winner_id": 11, "detailed_stats": False,
            }]
        return [{
            "id": 101, "status": "running", "begin_at": "2026-12-14T16:00:00Z",
            "number_of_games": 3,
            "opponents": [
                {"opponent": {"id": 11, "name": "Alpha"}},
                {"opponent": {"id": 22, "name": "Bravo"}},
            ],
            "tournament": {"id": 7, "name": "Winter Cup", "tier": "A"},
            "results": [{"team_id": 11, "score": 1}, {"team_id": 22, "score": 0}],
            "winner_id": 11, "detailed_stats": False,
        }, {
            "id": 102, "status": "not_started", "begin_at": "2026-12-15T16:00:00Z",
            "number_of_games": 3,
            "opponents": [{"opponent": {"id": 33, "name": "Charlie"}}, {"opponent": {"id": 44, "name": "Delta"}}],
            "league": {"name": "Test League"},
        }]


class PandaScoreCollectorTests(unittest.TestCase):
    def test_normalizes_match_and_preserves_provider_ids(self):
        row = normalize_match(FakeClient().get_matches("running")[0], "now")
        self.assertEqual(row["match_id"], "pandascore-101")
        self.assertEqual(row["team_a"], "Alpha")
        self.assertEqual(row["team_b"], "Bravo")
        self.assertEqual(row["team_a_id"], "pandascore-team-11")
        self.assertEqual(row["team_a_score"], 1)
        self.assertEqual(row["event"], "Winter Cup")
        self.assertFalse(row["detailed_stats_available"])

    def test_collection_deduplicates_across_states(self):
        client = FakeClient()
        result = collect(client, "now")
        self.assertEqual(client.calls, ["running", "upcoming"])
        self.assertEqual(result["match_count"], 2)
        self.assertEqual(result["matches"][0]["match_id"], "pandascore-101")
        self.assertEqual(result["matches"][1]["match_id"], "pandascore-102")

    def test_skips_rows_without_ids(self):
        self.assertIsNone(normalize_match({"status": "not_started"}, "now"))

    def test_free_plan_does_not_claim_detailed_statistics(self):
        result = collect(FakeClient(), "now")
        self.assertEqual(result["coverage"], "free_fixtures_results_context")
        self.assertIn("not included", " ".join(result["notes"]).lower())

    def test_missing_token_fails_clearly(self):
        with self.assertRaises(PandaScoreError):
            from collector.pandascore_collector import PandaScoreClient
            PandaScoreClient("")


if __name__ == "__main__":
    unittest.main()
