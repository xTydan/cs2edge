from __future__ import annotations

import json
import math
import unittest
from datetime import datetime, timedelta, timezone

from collector import polymarket_odds as pm
from collector.map_model import MapOffsets, active_pool, backtest, map_rows
from collector.model import (attach_markets, log_summary, match_market, opportunities, orient_market, parse_time,
                             team_key, update_prediction_log, value_of)
from collector.rating_bt import BTFit

NOW = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


def gamma_market(kind, title, outcomes, bid, ask, liquidity=500.0, prices=None):
    return {"sportsMarketType": kind, "groupItemTitle": title, "question": title,
            "outcomes": json.dumps(outcomes), "outcomePrices": json.dumps(prices or ["0.5", "0.5"]),
            "bestBid": bid, "bestAsk": ask, "liquidityNum": liquidity, "acceptingOrders": True, "closed": False,
            "gameStartTime": "2026-12-17 12:00:00+00"}


def gamma_event(**over):
    event = {"id": "1573277", "slug": "cs2-lg6-ht1-2026-12-17",
             "title": "Counter-Strike: Luminosity vs Hype Tech (BO3) - DraculaN Playoffs",
             "startTime": "2026-12-17T12:00:00Z", "startDate": "2026-12-16T19:55:35Z", "closed": False,
             "markets": [
                 gamma_market("moneyline", "Match Winner", ["Luminosity", "Hype Tech"], 0.73, 0.84, 1668.0),
                 gamma_market("child_moneyline", "Map 1 Winner", ["Hype Tech", "Luminosity"], 0.30, 0.36, 300.0),
                 gamma_market("child_moneyline", "Map 2 Winner", ["Luminosity", "Hype Tech"], 0.04, 0.96, 71.9),
                 gamma_market("totals", "O/U 2.5 Games", ["Over", "Under"], 0.19, 0.41),
             ]}
    event.update(over)
    return event


class PolymarketTests(unittest.TestCase):
    def test_event_is_normalized_and_map_markets_follow_match_order(self):
        ev = pm.normalize_event(gamma_event(), NOW)
        self.assertEqual((ev["team_a"], ev["team_b"], ev["best_of"]), ("Luminosity", "Hype Tech", 3))
        self.assertEqual(ev["starts_at"], "2026-12-17T12:00:00Z")
        self.assertEqual(set(ev["markets"]), {"match", "map1", "map2"})
        match = ev["markets"]["match"]
        self.assertAlmostEqual(match["mid_a"], 0.785)
        self.assertTrue(match["reliable"])          # spread 0.11 <= 0.12, liquidity ok
        map1 = ev["markets"]["map1"]                  # listed Hype Tech first -> flipped
        self.assertEqual(map1["outcomes"], ["Luminosity", "Hype Tech"])
        self.assertAlmostEqual(map1["bid_a"], 0.64)
        self.assertAlmostEqual(map1["ask_a"], 0.70)
        self.assertFalse(ev["markets"]["map2"]["reliable"])  # placeholder book 0.04 / 0.96

    def test_old_closed_or_non_cs_events_are_skipped(self):
        self.assertIsNone(pm.normalize_event(gamma_event(startTime="2026-03-10T11:40:00Z"), NOW))
        self.assertIsNone(pm.normalize_event(gamma_event(closed=True), NOW))
        self.assertIsNone(pm.normalize_event(gamma_event(title="Will FaZe win a Tier 1 event in 2026?"), NOW))

    def test_time_formats(self):
        self.assertEqual(pm._time("2026-12-17 12:00:00+00"), datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
        self.assertIsNone(pm._time("soon"))


def fixture(a, b, p_series=0.7, p_map=0.62, starts="2026-12-17T12:30:00Z", status="upcoming", fid="ps-1"):
    return {"id": fid, "source": "PandaScore", "team_a": a, "team_b": b, "_ka": team_key(a), "_kb": team_key(b),
            "starts_at": starts, "status": status, "best_of": 3, "event": "Cup",
            "prediction": {"series_a": p_series, "map_a": p_map}}


class MarketTests(unittest.TestCase):
    def setUp(self):
        self.odds = {"collected_at": "2026-12-16T19:00:00Z",
                     "events": [pm.normalize_event(gamma_event(), NOW)]}

    def test_matching_handles_flipped_sides_and_time_window(self):
        events = self.odds["events"]
        found = match_market(fixture("Hype Tech", "Team Luminosity"), events)
        self.assertIsNotNone(found)
        self.assertTrue(found[1])
        self.assertIsNone(match_market(fixture("Luminosity", "Hype Tech", starts="2026-12-18T12:00:00Z"), events))
        self.assertIsNone(match_market(fixture("Luminosity Academy", "Hype Tech"), events))

    def test_orientation_and_value_use_the_price_to_buy(self):
        m = orient_market({"bid_a": 0.73, "ask_a": 0.84, "mid_a": 0.785, "spread": 0.11, "liquidity": 1, "reliable": True}, True)
        self.assertAlmostEqual(m["bid_a"], 0.16)
        self.assertAlmostEqual(m["ask_a"], 0.27)
        v = value_of(0.35, m)
        self.assertAlmostEqual(v["a"]["price"], 0.27)
        self.assertAlmostEqual(v["a"]["edge"], 0.08)
        self.assertAlmostEqual(v["b"]["price"], 0.84)
        self.assertEqual(v["pick"], "a")
        self.assertIsNone(value_of(0.5, {**m, "reliable": False}))

    def test_attach_and_opportunities(self):
        f = fixture("Hype Tech", "Luminosity", p_series=0.35, p_map=0.45)
        live = fixture("Hype Tech", "Luminosity", p_series=0.35, status="live", fid="ps-2")
        info = attach_markets([f, live], self.odds)
        self.assertEqual(info["matched_fixtures"], 2)
        match = f["market"]["markets"]["match"]
        self.assertAlmostEqual(match["ask_a"], 0.27)
        self.assertEqual(match["model_a"], 0.35)
        self.assertIsNone(f["market"]["markets"]["map2"]["value"])  # unreliable book, no value shown
        opps = opportunities([f, live], NOW)               # the live fixture is never listed
        # map 1: Hype Tech costs 1 - 0.64 = 0.36, model 0.45 -> edge 0.09; match: 0.35 vs 0.27 -> edge 0.08
        self.assertEqual(sorted((o["fixture_id"], o["market"], o["team"]) for o in opps),
                         [("ps-1", "map1", "Hype Tech"), ("ps-1", "match", "Hype Tech")])
        by_market = {o["market"]: o for o in opps}
        self.assertAlmostEqual(by_market["match"]["edge"], 0.08)
        self.assertAlmostEqual(by_market["map1"]["edge"], 0.09)

    def test_market_price_is_logged_and_compared_after_the_result(self):
        f = fixture("Hype Tech", "Luminosity", p_series=0.35)
        attach_markets([f], self.odds)
        log = update_prediction_log([], [f], [], NOW)
        self.assertAlmostEqual(log[0]["market_a"], 0.215)
        played = parse_time("2026-12-17T13:00:00Z")
        res = {"id": "x", "_ka": team_key("Luminosity"), "_kb": team_key("Hype Tech"), "_t": played,
               "_winner_key": team_key("Hype Tech"), "score_a": 1, "score_b": 2, "source": "PandaScore"}
        log = update_prediction_log(log, [], [res], played + timedelta(hours=3))
        self.assertEqual(log[0]["status"], "settled")
        summary = log_summary(log)["vs_market"]
        self.assertEqual(summary["matches"], 1)
        self.assertAlmostEqual(summary["model_brier"], round((0.35 - 1) ** 2, 4))
        self.assertAlmostEqual(summary["market_brier"], round((0.215 - 1) ** 2, 4))


def hltv_match(i, a, b, when, maps):
    return {"team_a": a, "team_b": b, "played_at": when.strftime("%Y-%m-%dT%H:%MZ"), "forfeit": False,
            "maps": [{"map": m, "winner": w, "score": "13:9", "picked_by": "N/A"} for m, w in maps]}


class MapModelTests(unittest.TestCase):
    def test_rows_skip_default_and_unscored_maps(self):
        payload = {"matches": [hltv_match(1, "A", "B", NOW, [("Mirage", "A"), ("Default", "B")]),
                               {**hltv_match(2, "A", "B", NOW, [("Nuke", "B")]), "forfeit": True}]}
        payload["matches"][0]["maps"].append({"map": "Nuke", "winner": "B", "score": "-:-"})
        rows = map_rows(payload, team_key, parse_time)
        self.assertEqual([(r["map"], r["y"]) for r in rows], [("Mirage", 1)])

    def test_offsets_pick_up_a_map_specialist_and_shrink_to_zero_without_data(self):
        base = BTFit().fit([], NOW)
        base.rating = {"a": 1500.0, "b": 1500.0}
        rows = []
        for d in range(40):
            t = NOW - timedelta(days=d)
            rows.append({"_ka": "a", "_kb": "b", "map": "Nuke", "y": 1 if d % 5 else 0, "_t": t})
            rows.append({"_ka": "a", "_kb": "b", "map": "Mirage", "y": 1 if d % 2 else 0, "_t": t})
        mo = MapOffsets(0.5).fit(rows, base, NOW)
        self.assertGreater(mo.p(base, "a", "b", "Nuke"), 0.6)
        self.assertAlmostEqual(mo.p(base, "a", "b", "Anubis"), 0.5)
        self.assertAlmostEqual(MapOffsets(0.0).fit(rows, base, NOW).p(base, "a", "b", "Nuke"), 0.5)
        self.assertEqual(MapOffsets(0.0).fit(rows, base, NOW).played[("a", "Nuke")], 40)

    def test_backtest_needs_enough_maps_and_pool_drops_rare_maps(self):
        self.assertEqual(backtest([], [], 90, 80)["tau"], 0.0)
        rows = [{"map": "Mirage", "_t": NOW}] * 30 + [{"map": "Vertigo", "_t": NOW}]
        self.assertEqual(active_pool(rows, NOW), ["Mirage"])


if __name__ == "__main__":
    unittest.main()
