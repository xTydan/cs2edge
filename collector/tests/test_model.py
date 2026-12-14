from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collector.model import (build, combine_results, p_series, series_outcomes, team_key,
                             update_prediction_log)

NOW = datetime(2026, 12, 14, 20, 0, tzinfo=timezone.utc)


def ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def result(i, a, b, winner, when, source="PandaScore", bo=3, sa=2, sb=1):
    if winner == "b":
        sa, sb = sb, sa
    return {"id": f"{source.lower()}-{i}", "source": source, "played_at": ts(when), "best_of": bo,
            "team_a": a, "team_b": b, "score_a": sa, "score_b": sb, "winner": winner, "event": "Cup", "tier": "b"}


class TeamKeyTests(unittest.TestCase):
    def test_provider_name_variants_share_a_key(self):
        self.assertEqual(team_key("Team Vitality"), team_key("Vitality"))
        self.assertEqual(team_key("Natus Vincere"), team_key("NAVI"))
        self.assertEqual(team_key("Team Spirit"), team_key("Spirit"))
        self.assertNotEqual(team_key("Spirit"), team_key("Spirit Academy"))
        self.assertIsNone(team_key(""))


class ProbabilityTests(unittest.TestCase):
    def test_series_probability_amplifies_favourite(self):
        self.assertAlmostEqual(p_series(0.5, 3), 0.5)
        self.assertGreater(p_series(0.6, 3), 0.6)
        self.assertGreater(p_series(0.6, 5), p_series(0.6, 3))
        self.assertAlmostEqual(sum(series_outcomes(0.63, 3).values()), 1.0)
        self.assertAlmostEqual(sum(series_outcomes(0.63, 5).values()), 1.0)


class CombineTests(unittest.TestCase):
    def test_same_series_from_two_sources_is_counted_once(self):
        t = NOW - timedelta(days=1)
        rows = combine_results([[result(1, "Vitality", "MOUZ", "a", t)],
                                [result(9, "Team Vitality", "MOUZ", "a", t + timedelta(hours=3), source="HLTV")]])
        self.assertEqual(len(rows), 1)

    def test_rematch_from_same_source_is_kept(self):
        t = NOW - timedelta(days=1)
        rows = combine_results([[result(1, "Vitality", "MOUZ", "a", t), result(2, "Vitality", "MOUZ", "a", t + timedelta(hours=5))]])
        self.assertEqual(len(rows), 2)


class PredictionLogTests(unittest.TestCase):
    def fixture(self, start, prob=0.7):
        return {"id": "pandascore-77", "source": "PandaScore", "team_a": "Vitality", "team_b": "MOUZ",
                "starts_at": ts(start), "best_of": 3, "event": "Cup", "status": "upcoming",
                "prediction": {"series_a": prob}}

    def test_prediction_is_frozen_at_start_and_settled_by_result(self):
        start = NOW + timedelta(hours=2)
        log = update_prediction_log([], [self.fixture(start, 0.7)], [], NOW)
        self.assertEqual(log[0]["status"], "pending")
        # after the start a changed model output must not overwrite the stored prediction
        later = start + timedelta(hours=4)
        log = update_prediction_log(log, [self.fixture(start, 0.2)], [], later)
        self.assertEqual(log[0]["prob_a"], 0.7)
        results = combine_results([[result(5, "MOUZ", "Vitality", "b", start + timedelta(hours=1), source="HLTV")]])
        log = update_prediction_log(log, [], results, later)
        self.assertEqual(log[0]["status"], "settled")
        self.assertTrue(log[0]["correct"])
        self.assertEqual(log[0]["winner"], "Vitality")
        self.assertEqual(log[0]["score"], "2-1")

    def test_unresolved_prediction_is_voided_after_a_week(self):
        start = NOW - timedelta(days=8)
        log = [{"id": "x", "team_a": "A", "team_b": "B", "starts_at": ts(start), "prob_a": 0.6, "status": "pending"}]
        self.assertEqual(update_prediction_log(log, [], [], NOW)[0]["status"], "void")


class BuildTests(unittest.TestCase):
    def test_build_produces_predictions_for_rated_teams_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            rows, when = [], NOW - timedelta(days=60)
            teams = ["Alpha", "Bravo", "Charlie", "Delta"]
            for i in range(80):
                a, b = teams[i % 4], teams[(i + 1 + i // 4) % 4]
                if a == b:
                    b = teams[(i + 2) % 4]
                winner = "a" if teams.index(a) < teams.index(b) else "b"
                rows.append(result(i, a, b, winner, when))
                when += timedelta(hours=12)
            (root / "data/results-pandascore.json").write_text(json.dumps({"match_count": len(rows), "matches": rows}))
            fixtures = [
                {"match_id": "pandascore-1", "status": "not_started", "starts_at_utc": ts(NOW + timedelta(hours=3)),
                 "team_a": "Alpha", "team_b": "Delta", "best_of": 3, "event": "Cup"},
                {"match_id": "pandascore-2", "status": "not_started", "starts_at_utc": ts(NOW + timedelta(hours=3)),
                 "team_a": "Alpha", "team_b": "Newcomer", "best_of": 3, "event": "Cup"},
            ]
            (root / "matches-data.js").write_text("window.CS2EDGE_DATA = " + json.dumps({"matches": fixtures}) + ";\n")
            payload, log = build(root, NOW)
            by_id = {f["id"]: f for f in payload["fixtures"]}
            self.assertGreater(by_id["pandascore-1"]["prediction"]["series_a"], 0.5)
            self.assertIsNone(by_id["pandascore-2"]["prediction"])
            self.assertEqual(len(log), 1)
            self.assertIn("alpha", payload["teams"])


if __name__ == "__main__":
    unittest.main()
