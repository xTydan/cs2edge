import unittest

from collector.hltv_collector import parse_matches_html


FIXTURE = """
<!doctype html>
<html>
<head><title>Counter-Strike Matches | HLTV.org</title></head>
<body>
  <h2>Monday - 2026-11-30</h2>
  <section class="match-day">
    <article class="match">
      <a href="/events/999/example-event">Example Event</a>
      <a href="/matches/2400606/1win-vs-nemiga-example-event">
        <time>07:00</time><span>BO3</span>
        <div class="matchTeamName">1win</div>
        <div class="matchTeamName">Nemiga</div>
      </a>
    </article>
    <article class="match">
      <a href="/events/999/example-event">Example Event</a>
      <a href="/matches/2400607/team-a-vs-team-b-example-event">
        <time>09:30</time><span>BO1</span>
        <div class="matchTeamName">Team A</div>
        <div class="matchTeamName">Team B</div>
      </a>
    </article>
  </section>
  <h2>Tuesday - 2026-12-01</h2>
  <section class="match-day">
    <article class="match">
      <a href="/events/1000/another-event">Another Event</a>
      <a href="/matches/2400608/alpha-vs-beta-another-event">
        <time>12:00</time><span>BO5</span>
        <div class="matchTeamName">Alpha</div>
        <div class="matchTeamName">Beta</div>
      </a>
    </article>
  </section>
</body>
</html>
"""


class HltvCollectorTests(unittest.TestCase):
    def test_extracts_unique_matches_and_fields(self):
        matches = parse_matches_html(FIXTURE)
        self.assertEqual(len(matches), 3)
        self.assertEqual(matches[0]["match_id"], "2400606")
        self.assertEqual(matches[0]["team_a"], "1win")
        self.assertEqual(matches[0]["team_b"], "Nemiga")
        self.assertEqual(matches[0]["event"], "Example Event")
        self.assertEqual(matches[0]["date"], "2026-11-30")
        self.assertEqual(matches[0]["time_display"], "07:00")
        self.assertEqual(matches[0]["best_of"], 3)
        self.assertEqual(matches[2]["date"], "2026-12-01")
        self.assertEqual(matches[2]["best_of"], 5)

    def test_ignores_duplicate_match_links(self):
        html = FIXTURE.replace(
            "</body>",
            '<a href="/matches/2400606/duplicate-slug">Duplicate</a></body>',
        )
        matches = parse_matches_html(html)
        self.assertEqual(sum(m["match_id"] == "2400606" for m in matches), 1)

    def test_rejects_empty_or_challenge_pages(self):
        with self.assertRaises(Exception):
            parse_matches_html("<html><body>short</body></html>")
        with self.assertRaises(Exception):
            parse_matches_html("<html><body>Just a moment cf-chl-xyz</body></html>")


if __name__ == "__main__":
    unittest.main()


RESULTS_FIXTURE = """
<!doctype html><html><head><title>CS2 Results | HLTV.org</title></head><body>
<div class="results-all">
 <div class="results-sublist">
  <div class="standard-headline">Results for December 14th 2026</div>
  <div class="result-con" data-zonedgrouping-entry-unix="1765731600000">
   <a href="/matches/2388001/vitality-vs-mouz-blast-final" class="a-reset"><div class="result"><table><tr>
    <td class="team-cell"><div class="line-align team1"><div class="team team-won">Vitality</div></div></td>
    <td class="result-score"><span class="score-won">2</span> - <span class="score-lost">1</span></td>
    <td class="team-cell"><div class="line-align team2"><div class="team">MOUZ</div></div></td>
    <td class="event"><span class="event-name">BLAST Final 2026</span></td>
    <td class="star-cell"><div class="map-text">bo3</div></td></tr></table></div></a>
  </div>
  <div class="result-con" data-zonedgrouping-entry-unix="1765720800000">
   <a href="/matches/2388002/spirit-vs-faze-blast-final" class="a-reset"><div class="result"><table><tr>
    <td class="team-cell"><div class="line-align team1"><div class="team">Spirit</div></div></td>
    <td class="result-score"><span class="score-lost">9</span> - <span class="score-won">13</span></td>
    <td class="team-cell"><div class="line-align team2"><div class="team team-won">FaZe</div></div></td>
    <td class="event"><span class="event-name">BLAST Final 2026</span></td>
    <td class="star-cell"><div class="map-text">nuke</div></td></tr></table></div></a>
  </div>
  <div class="result-con" data-zonedgrouping-entry-unix="1765710000000">
   <a href="/matches/2388003/a-vs-b-cup" class="a-reset"><div class="result"><table><tr>
    <td class="team-cell"><div class="line-align team1"><div class="team">Alpha</div></div></td>
    <td class="result-score"><span>1</span> - <span>0</span></td>
    <td class="team-cell"><div class="line-align team2"><div class="team">Bravo</div></div></td>
    <td class="event"><span class="event-name">Cup</span></td>
    <td class="star-cell"><div class="map-text">def.</div></td></tr></table></div></a>
  </div>
 </div>
</div>
""" + ("<!-- padding -->" * 80) + "</body></html>"


class HltvResultsParserTests(unittest.TestCase):
    def test_parses_series_and_bo1_results_and_skips_forfeits(self):
        from collector.hltv_collector import parse_results_html
        rows = {row["id"]: row for row in parse_results_html(RESULTS_FIXTURE)}
        self.assertEqual(set(rows), {"hltv-2388001", "hltv-2388002"})
        bo3 = rows["hltv-2388001"]
        self.assertEqual((bo3["team_a"], bo3["team_b"], bo3["score_a"], bo3["score_b"]), ("Vitality", "MOUZ", 2, 1))
        self.assertEqual((bo3["best_of"], bo3["winner"]), (3, "a"))
        self.assertEqual(bo3["played_at"], "2025-12-14T17:00:00Z")
        bo1 = rows["hltv-2388002"]
        self.assertEqual((bo1["best_of"], bo1["map"], bo1["score_a"], bo1["score_b"], bo1["winner"]), (1, "Nuke", 0, 1, "b"))
        self.assertEqual(bo1["round_score"], "9-13")

    def test_challenge_page_is_rejected(self):
        from collector.hltv_collector import CollectionError, parse_results_html
        with self.assertRaises(CollectionError):
            parse_results_html("<html>Just a moment...</html>" + "x" * 2000)

    def test_merge_keeps_history_and_counts_new_rows(self):
        from collector.hltv_collector import merge_results, parse_results_html
        rows = parse_results_html(RESULTS_FIXTURE)
        first = merge_results({}, rows, "2025-12-15T00:00:00Z")
        second = merge_results(first, rows, "2025-12-15T00:30:00Z")
        self.assertEqual(first["last_run"]["added"], 2)
        self.assertEqual(second["last_run"]["added"], 0)
        self.assertEqual(second["match_count"], 2)
