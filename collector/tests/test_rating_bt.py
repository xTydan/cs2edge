from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from collector.model import EloModel, team_key
from collector.rating_bt import BTFit, RankPrior, maps_of

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def row(a, b, winner, when, tier, sa=2, sb=0):
    return {"_ka": a, "_kb": b, "team_a": a, "team_b": b, "winner": winner, "_t": when, "tier": tier,
            "score_a": sa if winner == "a" else sb, "score_b": sb if winner == "a" else sa, "best_of": 3}


def schedule():
    """A weak pool (tier D) dominated by 'bully', a strong pool (tier S) where 'mid' wins half its games,
    and a few cross-pool matches in which the weak pool loses to the strong one."""
    rows, t = [], NOW - timedelta(days=60)
    weak, strong = ["bully", "w1", "w2", "w3"], ["top", "mid", "s1", "s2"]
    for rnd in range(12):
        for o in weak[1:]:
            rows.append(row("bully", o, "a", t, "d"))
            t += timedelta(hours=3)
        for i, a in enumerate(strong):
            b = strong[(i + 1 + rnd) % 4]
            if a != b:
                rows.append(row(a, b, "a" if strong.index(a) < strong.index(b) else "b", t, "s", 2, 1))
                t += timedelta(hours=3)
        if rnd % 3 == 0:  # cross-pool: weak-pool teams lose to mid
            rows.append(row("mid", weak[1 + rnd % 3], "a", t, "c"))
            t += timedelta(hours=3)
    rows.append(row("mid", "bully", "a", t, "c", 2, 1))  # the one meeting of the two
    return rows


class RatingBTTests(unittest.TestCase):
    def test_pool_dominance_is_not_rated_above_strong_pool(self):
        rows = schedule()
        fit = BTFit(half_life_days=90, prior_sd=80).fit(rows, NOW)
        self.assertGreater(fit.get("mid"), fit.get("bully"))
        self.assertGreater(fit.get("top"), fit.get("bully") + 50)
        self.assertGreater(fit.p_map("mid", "bully"), 0.5)
        # the sequential Elo baseline shows the problem this model fixes
        elo = EloModel(32)
        for r in sorted(rows, key=lambda x: x["_t"]):
            elo.update(r)
        self.assertGreater(elo.rating["bully"], elo.rating["mid"])

    def test_tier_prior_and_unknown_tier(self):
        fit = BTFit(prior_sd=80).fit([row("x", "y", "a", NOW - timedelta(days=1), "s"),
                                      row("u", "v", "a", NOW - timedelta(days=1), None)], NOW)
        self.assertEqual(fit.mu["x"], 1620.0)
        self.assertEqual(fit.mu["u"], 1450.0)
        self.assertGreater(fit.get("x"), fit.get("y"))

    def test_old_results_fade(self):
        old = [row("a", "b", "a", NOW - timedelta(days=400), "b") for _ in range(10)]
        fresh = [row("a", "b", "b", NOW - timedelta(days=2), "b") for _ in range(3)]
        fit = BTFit(half_life_days=45).fit(old + fresh, NOW)
        self.assertGreater(fit.get("b"), fit.get("a"))

    def test_rank_prior_has_no_look_ahead_and_expires(self):
        snaps = [{"date": "2026-12-07", "teams": [{"rank": 1, "name": "Team Top"}, {"rank": 30, "name": "Mid"}]},
                 {"date": "2026-12-14", "teams": [{"rank": 2, "name": "Top"}]}]
        rp = RankPrior(snaps, 60, team_key)
        self.assertEqual(rp(datetime(2026, 12, 7, 20, tzinfo=timezone.utc)), {})        # published that day: not yet used
        p = rp(datetime(2026, 12, 8, 1, tzinfo=timezone.utc))
        self.assertAlmostEqual(p["mid"], 1550.0)                                          # anchor: rank 30 -> 1550
        self.assertGreater(p["top"], p["mid"])                                            # "Team Top" == "Top"
        self.assertNotIn("mid", rp(datetime(2026, 12, 15, 1, tzinfo=timezone.utc)))      # newer snapshot replaces it
        self.assertEqual(rp(datetime(2027, 1, 30, tzinfo=timezone.utc)), {})              # older than 21 days

    def test_rank_prior_overrides_tier_prior(self):
        rows = schedule()
        prior = {"bully": 1300.0, "top": 1700.0}                                          # ranking says: bully is weak
        plain = BTFit(prior_sd=80).fit(rows, NOW)
        fit = BTFit(prior_sd=80).fit(rows, NOW, prior=prior)
        self.assertEqual(fit.mu["bully"], prior["bully"])
        self.assertEqual(fit.mu["mid"], plain.mu["mid"])                                  # no ranking -> tier prior stays
        self.assertLess(fit.get("bully"), plain.get("bully"))                             # low rank pulls the bully down

    def test_maps_of(self):
        self.assertEqual(maps_of({"winner": "a", "score_a": 2, "score_b": 1}), (2, 1))
        self.assertEqual(maps_of({"winner": "b", "score_a": None, "score_b": None}), (0, 1))
        self.assertEqual(maps_of({"winner": "a", "score_a": 0, "score_b": 2}), (1, 0))  # inconsistent -> series


if __name__ == "__main__":
    unittest.main()
