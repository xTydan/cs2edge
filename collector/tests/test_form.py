from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from collector.form import LineupForm
from collector.model import parse_time, team_key

T0 = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)


def m(a, b, when, ra, rb):
    lineup = lambda team, r: [{"player_id": f"{team}{i}", "nick": f"{team}{i}", "rating": r} for i in range(5)]
    return {"team_a": a, "team_b": b, "played_at": when.strftime("%Y-%m-%dT%H:%MZ"),
            "lineups": {"team_1": lineup(a, ra), "team_2": lineup(b, rb)}}


class LineupFormTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"matches": [
            m("Alpha", "Bravo", T0, 1.20, 0.90),
            m("Alpha", "Charlie", T0 + timedelta(days=1), 1.10, 1.00),
            m("Bravo", "Charlie", T0 + timedelta(days=2), 1.00, 1.00),
            # the series being predicted, stored by HLTV 5 minutes before the other source's timestamp
            m("Alpha", "Bravo", T0 + timedelta(days=3), 0.50, 1.50),
        ]}
        self.form = LineupForm(self.payload, team_key, parse_time)

    def test_form_uses_only_earlier_matches(self):
        self.assertIsNone(self.form.team_form("alpha", T0))                       # nothing before the first match
        self.assertAlmostEqual(self.form.team_form("alpha", T0 + timedelta(days=2)), 1.15)

    def test_same_series_from_another_source_is_excluded(self):
        predicted_at = T0 + timedelta(days=3, minutes=5)
        d = self.form.diff("alpha", "bravo", predicted_at)
        # Alpha 1.15 (two earlier matches), Bravo 0.95 - the 0.50 / 1.50 ratings of this series are not used
        self.assertAlmostEqual(d, 1.15 - 0.95)

    def test_needs_enough_players_with_history(self):
        self.assertIsNone(self.form.diff("alpha", "bravo", T0 + timedelta(hours=1)))


if __name__ == "__main__":
    unittest.main()
