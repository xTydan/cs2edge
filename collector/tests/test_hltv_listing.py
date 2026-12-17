from __future__ import annotations

import unittest
from datetime import datetime, timezone

from collector.hltv_importer import normalize_closing_odds
from collector.model import (attach_bookmaker, attach_closing_odds, attach_hltv_listing, closing_odds_index, team_key,
                             update_prediction_log)

NOW = datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc)


def fx(fid, a, b, start):
    return {"id": fid, "team_a": a, "team_b": b, "_ka": team_key(a), "_kb": team_key(b), "starts_at": start, "status": "upcoming"}


def row(a, b, start, seen="2026-12-17T20:00Z", odds=None, listing="full", live=False):
    r = {"team_1": a, "team_2": b, "start_utc": start, "last_seen": seen, "listing": listing, "live": live,
         "match_url": f"https://www.hltv.org/matches/1/{a}-vs-{b}", "open_1": None, "open_2": None, "close_1": None, "close_2": None,
         "live_1": None, "live_2": None}
    if odds:
        r.update(close_1=odds[0], close_2=odds[1], close_seen=seen)
    r["has_odds"] = bool(odds)
    return r


class HltvListingTest(unittest.TestCase):
    def test_listed_unlisted_and_outside_window(self):
        f = [fx(1, "Inner Circle Esports", "WBT", "2026-12-18T15:30:00Z"),   # HLTV calls it "Inner Circle"
             fx(2, "kairo", "Milk", "2026-12-18T01:30:00Z"),                  # not on HLTV
             fx(3, "Somebody", "Else", "2026-12-30T10:00:00Z")]               # after the last listed match: unknown
        info = attach_hltv_listing(f, [row("Inner Circle", "WBT", "2026-12-18T15:30Z"), row("BARCA", "Imperial", "2026-12-25T09:00Z")], NOW)
        self.assertTrue(info["active"])
        self.assertEqual([x["on_hltv"] for x in f], [True, False, None])
        self.assertTrue(f[0]["hltv_url"].startswith("https://www.hltv.org/"))

    def test_no_full_listing_or_old_listing_hides_nothing(self):
        f = [fx(2, "kairo", "Milk", "2026-12-18T01:30:00Z")]
        attach_hltv_listing(f, [row("BARCA", "Imperial", "2026-12-25T09:00Z", listing="")], NOW)
        self.assertIsNone(f[0]["on_hltv"])
        info = attach_hltv_listing(f, [row("BARCA", "Imperial", "2026-12-25T09:00Z", seen="2026-12-15T08:00Z")], NOW)
        self.assertFalse(info["active"])
        self.assertIsNone(f[0]["on_hltv"])

    def test_rows_without_odds_are_not_bookmaker_odds(self):
        f = [fx(1, "BARCA", "Imperial", "2026-12-17T22:00:00Z"), fx(2, "Envy", "B8", "2026-12-17T20:00:00Z")]
        n = attach_bookmaker(f, [row("BARCA", "Imperial", "2026-12-17T22:00Z"), row("Envy", "B8", "2026-12-17T20:00Z", odds=(1.98, 1.77))], NOW)
        self.assertEqual(n, 1)
        self.assertIsNone(f[0]["bookmaker"])
        self.assertEqual(f[1]["bookmaker"]["close"]["a"], 1.98)



class ClosingOddsTest(unittest.TestCase):
    def test_import_average_orientation_and_grading(self):
        books = normalize_closing_odds('[{"bookmaker": "LV BET", "odds_1": 1.35, "odds_2": 2.75}, '
                                       '{"bookmaker": "Superbet", "odds_1": 1.37, "odds_2": 2.8}, {"bookmaker": "x", "odds_1": "-", "odds_2": 2}]')
        self.assertEqual([b["bookmaker"] for b in books], ["LV BET", "Superbet"])
        idx = closing_odds_index({"matches": [{"team_a": "Heroic", "team_b": "BBL", "played_at": "2026-12-17T19:30:00Z", "closing_odds": books}]})
        self.assertEqual(idx[0]["odds"], [1.36, 2.775])
        entry = {"team_a": "BBL", "team_b": "Heroic", "starts_at": "2026-12-17T19:15:00Z"}   # other order than HLTV
        attach_closing_odds(entry, idx)
        self.assertEqual(entry["bk_odds"], [2.775, 1.36])
        self.assertEqual((entry["bk_source"], entry["bk_books"]), ("closing", 2))
        far = {"team_a": "BBL", "team_b": "Heroic", "starts_at": "2026-12-25T19:15:00Z"}      # another meeting
        attach_closing_odds(far, idx)
        self.assertNotIn("bk_odds", far)

    def test_settled_entry_is_regraded_with_closing_odds(self):
        entry = {"id": "x", "team_a": "BBL", "team_b": "Heroic", "starts_at": "2026-12-17T19:15:00Z", "prob_a": 0.45, "status": "settled",
                 "winner": "BBL", "games_a": 40, "games_b": 40, "pm_odds": None, "bk_odds": None}
        idx = [{"_ka": team_key("Heroic"), "_kb": team_key("BBL"), "_t": NOW, "books": 3, "odds": [1.36, 2.8]}]
        log = update_prediction_log([entry], [], [], NOW, idx)
        self.assertEqual(log[0]["bk_odds"], [2.8, 1.36])
        self.assertEqual([(b["source"], b["side"], b["odds"], b["won"]) for b in log[0]["value_bets"]], [("bookmaker", "a", 2.8, True)])


if __name__ == "__main__":
    unittest.main()
