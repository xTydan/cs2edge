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
    return {"clobTokenIds": json.dumps(["tok-" + outcomes[0], "tok-" + outcomes[1]]),"sportsMarketType": kind, "groupItemTitle": title, "question": title,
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
        self.assertEqual(map1["token_ids"], ["tok-Luminosity", "tok-Hype Tech"])  # follows the flip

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
        info = attach_markets([f, live], self.odds, None, None, NOW)
        self.assertEqual(info["matched_fixtures"], 2)
        match = f["market"]["markets"]["match"]
        self.assertAlmostEqual(match["ask_a"], 0.27)
        self.assertEqual(match["token_a"], "tok-Hype Tech")
        self.assertEqual(f["market"]["markets"]["map1"]["token_a"], "tok-Hype Tech")
        self.assertEqual(match["model_a"], 0.35)
        self.assertIsNone(f["market"]["markets"]["map2"]["value"])  # unreliable book, no value shown
        opps = opportunities([f, live], NOW)               # the live fixture is never listed
        # map 1 has value on the match page (Hype Tech costs 1 - 0.64 = 0.36, model 0.45 -> edge 0.09) but is not a
        # pick: before the veto the map is unknown. One pick per match, match winner only: 0.35 vs 0.27 -> edge 0.08
        self.assertAlmostEqual(f["market"]["markets"]["map1"]["value"]["a"]["edge"], 0.09)
        self.assertEqual([(o["fixture_id"], o["market"], o["team"]) for o in opps], [("ps-1", "match", "Hype Tech")])
        self.assertAlmostEqual(opps[0]["edge"], 0.08)

    def test_one_pick_per_match_across_sources(self):
        f = fixture("Hype Tech", "Luminosity", p_series=0.35, p_map=0.45)
        attach_markets([f], self.odds, None, None, NOW)
        f["bookmaker"] = {"fresh": True, "url": "u", "value": {"pick": "a", "a": {"odds": 4.0, "price": 0.25, "edge": 0.10, "ev": 0.40},
                                                               "b": {"odds": 1.25, "price": 0.8, "edge": -0.15, "ev": -0.19}}}
        opps = opportunities([f], NOW)
        self.assertEqual(len(opps), 1)
        self.assertEqual(opps[0]["source"], "bookmaker")   # the higher value of the two sources

    def test_market_price_is_logged_and_compared_after_the_result(self):
        f = fixture("Hype Tech", "Luminosity", p_series=0.35)
        attach_markets([f], self.odds, None, None, NOW)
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


from collector import polymarket_flow as pf  # noqa: E402


def raw_trade(ts, outcome, usd, wallet, price=0.5, cond="0xmatch", tx=None):
    return {"side": "BUY", "timestamp": ts, "size": usd / price, "price": price, "condition_id": cond,
            "proxy_wallet": wallet, "outcome": outcome, "transaction_hash": tx or f"0x{ts}{wallet}", "token_id": "1"}


class HistoryTests(unittest.TestCase):
    def test_open_close_and_live_are_kept_apart(self):
        ev = pm.normalize_event(gamma_event(), NOW)            # starts 2026-12-17 12:00
        h = pm.update_history(None, [ev], NOW)
        e = h["events"][ev["id"]]
        self.assertEqual(e["open"]["mid_a"], 0.785)
        self.assertEqual(e["close"]["mid_a"], 0.785)
        later = NOW + timedelta(hours=10)
        ev2 = {**ev, "markets": {**ev["markets"], "match": {**ev["markets"]["match"], "mid_a": 0.70}}}
        h = pm.update_history(h, [ev2], later)
        live = NOW + timedelta(hours=17)                        # after the start
        ev3 = {**ev, "markets": {**ev["markets"], "match": {**ev["markets"]["match"], "mid_a": 0.95}}}
        h = pm.update_history(h, [ev3], live)
        e = h["events"][ev["id"]]
        self.assertEqual((e["open"]["mid_a"], e["close"]["mid_a"], e["live"]["mid_a"]), (0.785, 0.70, 0.95))
        self.assertEqual([p[2] for p in e["points"]], [0, 0, 1])
        h = pm.update_history(h, [], live + timedelta(days=4))
        self.assertEqual(h["events"], {})                      # dropped 3 days after the start

    def test_in_play_prices_are_not_valued_and_close_is_oriented(self):
        ev = pm.normalize_event(gamma_event(), NOW)
        h = pm.update_history(None, [ev], NOW)
        f = fixture("Hype Tech", "Luminosity", p_series=0.35, status="live")
        attach_markets([f], {"events": [ev]}, h, None, NOW)
        mk = f["market"]
        self.assertTrue(mk["in_play"])
        self.assertIsNone(mk["markets"]["match"]["value"])
        self.assertAlmostEqual(mk["history"]["close"]["mid_a"], 0.215)
        self.assertAlmostEqual(mk["history"]["close_edge_a"], 0.135)
        self.assertEqual(opportunities([f], NOW), [])


class FlowTests(unittest.TestCase):
    def test_summary_and_imbalance(self):
        now = int(NOW.timestamp())
        trades = [pf.normalize_trade(raw_trade(now - 4 * 3600, "Luminosity", 600, "w1")),
                  pf.normalize_trade(raw_trade(now - 3 * 3600, "Hype Tech", 400, "w2")),
                  pf.normalize_trade(raw_trade(now - 1200, "Hype Tech", 500, "w3")),
                  pf.normalize_trade(raw_trade(now - 900, "Hype Tech", 400, "w4")),
                  pf.normalize_trade(raw_trade(now - 600, "Hype Tech", 300, "w5")),
                  pf.normalize_trade(raw_trade(now - 300, "Luminosity", 100, "w1"))]
        s = pf.summarise(trades, ["Luminosity", "Hype Tech"], now)
        hype = s["sides"][1]
        self.assertEqual((hype["usd"], hype["recent_usd"], hype["recent_wallets"]), (1600, 1200, 3))
        self.assertAlmostEqual(hype["recent_share"], 1200 / 1300, places=4)
        self.assertAlmostEqual(hype["prior_share"], 0.4)
        imb = pf.imbalance(s)
        self.assertEqual(imb["team"], "Hype Tech")
        self.assertFalse(imb["single_wallet"])
        self.assertAlmostEqual(imb["delta_pp"], round((1200 / 1300 - 0.4) * 100, 1))

    def test_one_wallet_is_flagged_and_sell_or_bad_rows_dropped(self):
        now = int(NOW.timestamp())
        trades = [pf.normalize_trade(raw_trade(now - 100 - i, "Hype Tech", 400, "whale")) for i in range(3)]
        imb = pf.imbalance(pf.summarise(trades, ["Luminosity", "Hype Tech"], now))
        self.assertTrue(imb["single_wallet"])
        self.assertIsNone(pf.normalize_trade({**raw_trade(now, "A", 200, "x"), "side": "SELL"}))
        self.assertIsNone(pf.normalize_trade({**raw_trade(now, "A", 200, "x"), "price": 1.5}))

    def test_flow_is_attached_in_fixture_order(self):
        now = int(NOW.timestamp())
        ev = pm.normalize_event(gamma_event(), NOW)
        ev["markets"]["match"]["condition_id"] = "0xmatch"
        trades = [pf.normalize_trade(raw_trade(now - 60 * i, "Hype Tech", 300, f"w{i}")) for i in range(1, 5)]
        flow = pf.build_flow([ev], trades, NOW, True)
        self.assertEqual(flow["imbalances"][0]["team"], "Hype Tech")
        self.assertFalse(flow["imbalances"][0]["in_play"])   # starts 2026-12-17 12:00, after NOW
        later = NOW + timedelta(hours=17)                    # one hour after the start
        lt = int(later.timestamp())
        live_trades = [pf.normalize_trade(raw_trade(lt - 60 * i, "Hype Tech", 300, f"w{i}")) for i in range(1, 5)]
        live_flow = pf.build_flow([ev], live_trades, later, True)
        self.assertEqual(len(live_flow["imbalances"]), 1)
        self.assertTrue(live_flow["imbalances"][0]["in_play"])
        f = fixture("Hype Tech", "Luminosity")
        attach_markets([f], {"events": [ev]}, None, flow, NOW)
        fm = f["market"]["flow"]["match"]
        self.assertEqual(fm["a"]["team"], "Hype Tech")
        self.assertEqual(fm["imbalance"]["side"], "a")


from collector.model import attach_bookmaker, read_bookmaker_odds, settle_value_bets  # noqa: E402


class BookmakerTests(unittest.TestCase):
    def test_read_attach_orient_and_value(self):
        import tempfile
        from pathlib import Path
        path = Path(tempfile.mkdtemp()) / "bookmaker_odds.csv"
        path.write_text("match_id,match_url,team_1,team_2,start_utc,live,open_1,open_2,open_seen,close_1,close_2,close_seen,live_1,live_2,live_seen,last_seen\n"
                        "2401386,https://www.hltv.org/matches/2401386/x,Without a Roof,DETONATE,2026-12-17T00:30Z,False,"
                        "1.25,3.6,2026-12-16T18:00Z,1.30,3.20,2026-12-16T19:30Z,,,,2026-12-16T19:30Z\n", encoding="utf-8")
        rows = read_bookmaker_odds(path)
        f = fixture("Detonate", "Without a Roof", p_series=0.37, starts="2026-12-17T00:30:00Z")
        stale = fixture("Detonate", "Without a Roof", p_series=0.37, starts="2026-12-19T00:30:00Z", fid="ps-9")
        self.assertEqual(attach_bookmaker([f, stale], rows, NOW), 1)
        bk = f["bookmaker"]
        self.assertEqual((bk["close"]["a"], bk["close"]["b"], bk["open"]["a"]), (3.2, 1.3, 3.6))
        self.assertAlmostEqual(bk["close"]["fair_a"], round((1 / 3.2) / (1 / 3.2 + 1 / 1.3), 4))
        self.assertTrue(bk["fresh"])
        self.assertAlmostEqual(bk["value"]["a"]["ev"], round(0.37 * 3.2 - 1, 4))
        self.assertEqual(bk["value"]["pick"], "a")
        opps = opportunities([f], NOW)
        self.assertEqual([(o["source"], o["team"]) for o in opps], [("bookmaker", "Detonate")])
        self.assertIsNone(stale["bookmaker"])   # different day: not the same match
        late = NOW + timedelta(hours=20)
        attach_bookmaker([f], rows, late)
        self.assertFalse(f["bookmaker"]["fresh"])  # odds older than 12 h are not used for opportunities


from collector.model import market_anomaly  # noqa: E402


class AnomalyTests(unittest.TestCase):
    def base(self, open_a, close_a, points=None, flow=None, bk=None, p=0.6):
        f = fixture("Alpha", "Beta", p_series=p)
        f["tier"] = "d"
        f["market"] = {"in_play": False, "history": {"open": {"t": "2026-12-16T08:00:00Z", "mid_a": open_a},
                                                      "close": {"t": "2026-12-16T19:00:00Z", "mid_a": close_a},
                                                      "points": points or []},
                       "flow": flow}
        f["bookmaker"] = bk
        return f

    def test_two_signals_on_the_same_team_are_flagged(self):
        pts = [["2026-12-16T08:00:00Z", 0.60, 0], ["2026-12-16T15:00:00Z", 0.58, 0], ["2026-12-16T19:00:00Z", 0.35, 0]]
        flow = {"match": {"imbalance": {"side": "b", "share": 0.9, "usd": 3000, "wallets": 5, "single_wallet": False}}}
        a = market_anomaly(self.base(0.60, 0.35, pts, flow), NOW)
        self.assertEqual(a["side"], "b")
        self.assertEqual(a["team"], "Beta")
        self.assertGreaterEqual(a["score"], 65)
        self.assertTrue(a["lower_tier"])
        self.assertTrue(any("since opening" in r for r in a["reasons"]))
        self.assertTrue(any("last 3 hours" in r for r in a["reasons"]))

    def test_single_signal_or_small_moves_are_not_flagged(self):
        self.assertIsNone(market_anomaly(self.base(0.60, 0.35), NOW))          # one signal only
        self.assertIsNone(market_anomaly(self.base(0.60, 0.57), NOW))          # small move
        flow = {"match": {"imbalance": {"side": "a", "share": 0.9, "usd": 3000, "wallets": 5, "single_wallet": False}}}
        self.assertIsNone(market_anomaly(self.base(0.60, 0.35, None, flow), NOW))  # buying the other team: not counted

    def test_one_sharp_late_move_is_flagged(self):
        pts = [["2026-12-16T08:00:00Z", 0.70, 0], ["2026-12-16T15:00:00Z", 0.70, 0], ["2026-12-16T19:00:00Z", 0.30, 0]]
        a = market_anomaly(self.base(0.70, 0.30, pts), NOW)
        self.assertEqual(a["side"], "b")
        slow = [["2026-12-16T08:00:00Z", 0.70, 0], ["2026-12-16T12:00:00Z", 0.45, 0], ["2026-12-16T19:00:00Z", 0.42, 0]]
        self.assertIsNone(market_anomaly(self.base(0.70, 0.42, slow), NOW))   # gradual drift, one source

    def test_bookmaker_confirms(self):
        bk = {"open": {"a": 1.6, "b": 2.3, "fair_a": 0.59}, "close": {"a": 2.4, "b": 1.55, "fair_a": 0.39}}
        a = market_anomaly(self.base(0.60, 0.36, None, None, bk), NOW)
        self.assertEqual(a["side"], "b")
        self.assertTrue(any("bookmaker" in r for r in a["reasons"]))


class HistoryOddsTests(unittest.TestCase):
    def test_closing_odds_are_logged_and_value_bets_settled(self):
        ev = pm.normalize_event(gamma_event(), NOW)              # Luminosity 0.73 / 0.84
        f = fixture("Hype Tech", "Luminosity", p_series=0.35)
        attach_markets([f], {"events": [ev]}, None, None, NOW)
        f["bookmaker"] = {"fresh": True, "close": {"a": 3.6, "b": 1.25}}
        log = update_prediction_log([], [f], [], NOW)
        e = log[0]
        self.assertEqual(e["pm_odds"], [round(1 / 0.27, 3), round(1 / 0.84, 3)])   # Hype Tech buys at 0.27
        self.assertEqual(e["bk_odds"], [3.6, 1.25])
        played = parse_time("2026-12-17T13:00:00Z")
        res = {"id": "x", "_ka": team_key("Luminosity"), "_kb": team_key("Hype Tech"), "_t": played,
               "_winner_key": team_key("Hype Tech"), "score_a": 1, "score_b": 2, "source": "PandaScore"}
        log = update_prediction_log(log, [], [res], played + timedelta(hours=3))
        bets = {b["source"]: b for b in log[0]["value_bets"]}
        self.assertEqual(set(bets), {"polymarket", "bookmaker"})
        self.assertTrue(bets["bookmaker"]["won"])
        self.assertAlmostEqual(bets["bookmaker"]["profit"], 2.6)
        self.assertAlmostEqual(bets["polymarket"]["profit"], round(1 / 0.27 - 1, 3), places=2)
        vb = log_summary(log)["value_bets"]
        self.assertEqual((vb["bookmaker"]["bets"], vb["bookmaker"]["wins"]), (1, 1))
        self.assertAlmostEqual(vb["bookmaker"]["roi"], 2.6)

    def test_long_odds_and_thinly_rated_teams_are_not_value_bets(self):
        base = {"prob_a": 0.3, "pm_odds": [8.0, 1.08], "bk_odds": [3.8, 1.3], "games_a": 40, "games_b": 40}
        self.assertEqual([b["source"] for b in settle_value_bets(base, 0.3, 1)], ["bookmaker"])    # 8.00 skipped
        self.assertEqual(settle_value_bets({**base, "games_a": 12}, 0.3, 1), [])                   # too few matches
        old = {k: v for k, v in base.items() if not k.startswith("games")}                         # logged before games
        self.assertEqual([b["source"] for b in settle_value_bets(old, 0.3, 1)], ["bookmaker"])
