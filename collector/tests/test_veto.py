from __future__ import annotations

import random
import unittest
from datetime import datetime, timedelta, timezone

from collector import veto
from collector.hltv_importer import normalize_veto
from collector.model import parse_time, team_key

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
POOL = ["Ancient", "Anubis", "Cache", "Dust2", "Inferno", "Mirage", "Nuke"]


def match(i, a, b, steps, when):
    return {"team_a": a, "team_b": b, "played_at": when.strftime("%Y-%m-%dT%H:%MZ"), "best_of": 3, "forfeit": False,
            "veto": [{"step": n + 1, "team": t, "action": act, "map": m} for n, (t, act, m) in enumerate(steps)],
            "maps": [{"map": m} for t, act, m in steps if act in ("pick", "left")]}


def vetoes(n=160, seed=3):
    """Team 'Bans Nuke' always bans Nuke first and picks Mirage; everybody else chooses at random."""
    rng = random.Random(seed)
    teams = ["Bans Nuke", "Alpha", "Beta", "Gamma", "Delta"]
    out = []
    for i in range(n):
        a, b = rng.sample(teams, 2)
        avail = POOL[:]
        steps = []
        for side, act in [("a", "ban"), ("b", "ban"), ("a", "pick"), ("b", "pick"), ("a", "ban"), ("b", "ban")]:
            team = a if side == "a" else b
            want = ("Nuke" if act == "ban" else "Mirage") if team == "Bans Nuke" else None
            m = want if want in avail else rng.choice(avail)
            avail.remove(m)
            steps.append((team, act, m))
        steps.append((None, "left", avail[0]))
        out.append(match(i, a, b, steps, NOW - timedelta(hours=4 * (n - i))))
    return {"matches": out}


class VetoTests(unittest.TestCase):
    def test_rows_tendencies_and_simulation(self):
        rows = veto.veto_rows(vetoes(), team_key, parse_time)
        self.assertEqual(len(rows), 160)
        tend = veto.fit(rows, NOW)
        s = tend[team_key("Bans Nuke")].summary()
        self.assertEqual(s["bans"][0][0], "Nuke")
        self.assertEqual(s["picks"][0][0], "Mirage")
        base = veto.pool_average(tend)
        sim = veto.for_fixture(tend, base, POOL, team_key("Bans Nuke"), team_key("Alpha"), 3)
        maps = sim["maps"]
        self.assertGreater(maps["Mirage"]["played"], 0.8)
        self.assertLess(maps["Nuke"]["played"], 0.15)
        # its favourite pick (the opponent sometimes bans Mirage first, so not 100%)
        self.assertEqual(max(maps, key=lambda m: maps[m]["pick_a"]), "Mirage")
        self.assertGreater(maps["Mirage"]["pick_a"], 0.5)
        self.assertAlmostEqual(sum(m["played"] for m in maps.values()), 3.0, places=2)
        bo1 = veto.for_fixture(tend, base, POOL, team_key("Bans Nuke"), team_key("Alpha"), 1)
        self.assertAlmostEqual(sum(m["played"] for m in bo1["maps"].values()), 1.0, places=2)
        self.assertIsNone(veto.for_fixture(tend, base, POOL, "nobody", "noone", 3))

    def test_backtest_beats_equal_maps_when_teams_have_habits(self):
        rows = veto.veto_rows(vetoes(400), team_key, parse_time)
        bt = veto.backtest(rows)
        self.assertGreater(bt["matches"], 50)
        self.assertLess(bt["brier"], bt["brier_equal_maps"])
        self.assertEqual(veto.backtest(rows[:50])["matches"], 0)

    def test_importer_normalizes_veto(self):
        raw = '[{"step": 1, "team": "LEO SE", "action": "ban", "map": "Dust2"}, {"step": 7, "team": null, "action": "left", "map": "Nuke"}, {"action": "x"}]'
        self.assertEqual(normalize_veto(raw), [{"step": 1, "team": "LEO SE", "action": "ban", "map": "Dust2"},
                                               {"step": 7, "team": None, "action": "left", "map": "Nuke"}])
        self.assertEqual(normalize_veto(""), [])


if __name__ == "__main__":
    unittest.main()
