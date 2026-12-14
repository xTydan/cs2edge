import unittest
from datetime import datetime, timezone

from collector import liquipedia_maps_collector as lq

PLAYOFFS = """{{HiddenDataBox
|name=PGL Major Singapore 2026
|liquipediatier=S-Tier
}}
<!-- {{Match|opponent1={{TeamOpponent|ghost}}|opponent2={{TeamOpponent|ghost2}}|map1={{Map|map=Nuke|t1t=1|t1ct=1|t2t=1|t2ct=1}}}} -->
|R1M1={{Match
	|opponent1={{TeamOpponent|furia}}|opponent2={{TeamOpponent|spirit}}
	|date=December 11, 2026 - 20:40 {{Abbr/SGT}} |finished=true
	|map1={{Map|map=Ancient|finished=true
		|t1firstside=ct|t1t=3|t1ct=7|t2t=5|t2ct=8
		|stats=246278|vod=https://youtu.be/x?t=32}}
	|map2={{Map|map=Dust II|finished=true
		|t1firstside=t|t1t=9|t1ct=3|t2t=9|t2ct=3
		|o1t1firstside=ct|o1t1t=2|o1t1ct=2|o1t2t=1|o1t2ct=1
		|stats=246283}}
	|map3={{Map|map=Mirage|finished=true
		|t1firstside=ct|t1t=7|t1ct=6|t2t=6|t2ct=2}}
	|map4={{Map|map=Nuke|finished=skip}}
	|hltv=2400792
	}}
|R1M2={{Match
	|opponent1={{TeamOpponent|tbd}}|opponent2={{TeamOpponent|vit}}
	|date=December 14, 2026 - 17:00 {{Abbr/SGT}}
	|map1={{Map|map=|finished=}}
	}}
"""

MATCHES_HTML = (
    '<div class="match-ticker-card-tournament-name"><a href="/counterstrike/PGL/2026/Singapore/Playoffs#Results">x</a></div>'
    '<div class="match-ticker-card-tournament-name"><a href="/counterstrike/S%C3%B6ker_Cup/2026">y</a></div>'
    '<div class="match-ticker-card-tournament-name"><a href="/counterstrike/PGL/2026/Singapore/Playoffs">z</a></div>'
)


class FakeClient:
    request_count = 0

    def __init__(self):
        self.team_lookups = []

    def matches_page_html(self):
        return MATCHES_HTML

    def wikitext(self, titles):
        pages = {
            "PGL/2026/Singapore": "{{Infobox league\n|name=PGL Major Singapore 2026\n|liquipediatier=S-Tier\n}}",
            "PGL/2026/Singapore/Playoffs": PLAYOFFS,
            "Söker Cup/2026": "{{Infobox league|name=Söker Cup|liquipediatier=C-Tier}}",
        }
        return {t: pages[t] for t in titles if t in pages}

    def subpages(self, root):
        return ["PGL/2026/Singapore/Playoffs"] if root == "PGL/2026/Singapore" else []

    def team_names(self, codes):
        self.team_lookups.append(set(codes))
        names = {"furia": "FURIA", "spirit": "Team Spirit", "vit": "Team Vitality"}
        return {c: names[c] for c in codes if c in names}


class ParsingTests(unittest.TestCase):
    def test_match_with_halves_overtime_and_skipped_map(self):
        matches = lq.parse_page_matches("PGL/2026/Singapore/Playoffs", lq._strip_comments(PLAYOFFS), "S-Tier", "PGL Major")
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["match_id"], "hltv-2400792")
        self.assertEqual((match["team_a_code"], match["team_b_code"]), ("furia", "spirit"))
        self.assertEqual(match["played_at_utc"], "2026-12-11T12:40:00+00:00")
        self.assertEqual([m["map"] for m in match["maps"]], ["Ancient", "Dust II", "Mirage"])
        ancient, dust, mirage = match["maps"]
        self.assertEqual((ancient["team_a_score"], ancient["team_b_score"], ancient["winner"]), (10, 13, "b"))
        self.assertEqual((ancient["team_a_ct_rounds"], ancient["team_a_t_rounds"]), (7, 3))
        self.assertEqual(ancient["hltv_mapstats_id"], 246278)
        self.assertEqual((dust["team_a_score"], dust["team_b_score"], dust["overtime_periods"]), (16, 14, 1))
        self.assertEqual((mirage["team_a_score"], mirage["team_b_score"]), (13, 8))
        self.assertEqual((match["team_a_maps_won"], match["team_b_maps_won"], match["winner"]), (2, 1, "a"))

    def test_comments_are_ignored(self):
        matches = lq.parse_page_matches("x", PLAYOFFS, "S-Tier", None)
        self.assertNotIn("ghost", {m["team_a_code"] for m in matches})

    def test_discovery_dedupes_and_decodes(self):
        self.assertEqual(lq.discover_tournament_titles(MATCHES_HTML), ["PGL/2026/Singapore/Playoffs", "Söker Cup/2026"])

    def test_tier_aliases(self):
        self.assertEqual(lq.page_tier("|liquipediatier=1\n"), "S-Tier")
        self.assertEqual(lq.page_tier("|liquipediatier=A-Tier}}"), "A-Tier")
        self.assertIsNone(lq.page_tier("no tier"))

    def test_team_name_parsing(self):
        expanded = ('<cs2edge><span data-highlighting-class="Team Vitality">x</span></cs2edge>'
                    '<cs2edge><span class="team-template-text">[[FURIA|FURIA]]</span></cs2edge>')
        self.assertEqual(lq.parse_team_names(["vit", "furia"], expanded), {"vit": "Team Vitality", "furia": "FURIA"})

    def test_unknown_timezone_gives_null_date(self):
        self.assertIsNone(lq.parse_match_date("December 11, 2026 - 20:40 {{Abbr/XYZ}}"))
        self.assertEqual(lq.parse_match_date("December 11, 2026 - 20:40 {{Abbr/CET}}"), "2026-12-11T19:40:00+00:00")


class CollectTests(unittest.TestCase):
    def test_collect_filters_tier_merges_and_aggregates(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        existing = {
            "team_names": {"furia": "FURIA"},
            "matches": [
                {"match_id": "hltv-1", "played_at_utc": "2026-12-01T00:00:00+00:00", "team_a_code": "a", "team_b_code": "b", "maps": []},
                {"match_id": "hltv-0", "played_at_utc": "2025-01-01T00:00:00+00:00", "team_a_code": "a", "team_b_code": "b", "maps": []},
            ],
        }
        client = FakeClient()
        payload = lq.collect(client, existing=existing, now=now)
        self.assertEqual(payload["tournaments_scanned"], ["PGL/2026/Singapore"])
        self.assertEqual([m["match_id"] for m in payload["matches"]], ["hltv-2400792", "hltv-1"])
        self.assertEqual(client.team_lookups, [{"spirit"}])
        first = payload["matches"][0]
        self.assertEqual((first["team_a"], first["team_b"], first["event"]), ("FURIA", "Team Spirit", "PGL Major Singapore 2026"))
        furia_ancient = payload["team_map_stats"]["FURIA"]["Ancient"]
        self.assertEqual((furia_ancient["played"], furia_ancient["wins"]), (1, 0))
        self.assertEqual((furia_ancient["ct_rounds_won"], furia_ancient["ct_rounds_played"]), (7, 12))
        self.assertEqual(payload["map_count"], 3)


class ThrottleTests(unittest.TestCase):
    def test_parse_requests_wait_thirty_seconds(self):
        clock = [100.0]
        sleeps = []

        def sleep(seconds):
            sleeps.append(round(seconds, 1))
            clock[0] += seconds

        client = lq.LiquipediaClient(session=lq.requests.Session(), sleep=sleep, clock=lambda: clock[0])
        client._wait(heavy=True)
        client._wait(heavy=False)
        client._wait(heavy=True)
        self.assertEqual(sleeps, [2.2, 28.8])


if __name__ == "__main__":
    unittest.main()
