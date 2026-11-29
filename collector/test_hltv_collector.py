import unittest

from hltv_collector import parse_matches_html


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
