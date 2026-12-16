# CS2EDGE

CS2EDGE is a static Counter-Strike 2 match-research site with an experimental prediction model.
Every 30 minutes a GitHub Actions workflow collects fixtures and finished matches, rebuilds team
ratings, stores predictions for upcoming matches and grades earlier predictions.

## Website

- https://xtydan.github.io/cs2edge/
- https://cs2edge-rho.vercel.app

## Pipeline (`.github/workflows/data-refresh.yml`, every 30 minutes)

| Step | Source | Output |
| --- | --- | --- |
| Running and upcoming fixtures | PandaScore `/csgo/matches/{running,upcoming}` | `matches-data.js` |
| Finished matches (incremental, 270-day history) | PandaScore `/csgo/matches/past` | `data/results-pandascore.json` |
| Fixtures (one page request) | HLTV `/matches` | `data/hltv-fixtures.json` |
| Finished matches (one page request, 60 s later) | HLTV `/results` | `data/results-hltv.json` |
| Ratings, predictions, prediction log | all of the above + `data/hltv-data.js` | `data/model.js`, `data/prediction-log.json` |
| Site insights: map pools, lineups, player form | `data/hltv-data.js` | `data/hltv-insights.js` |

### HLTV scraper (owner's computer)

The owner runs a maintained fork of python-hltv-scraper locally (HLTV refuses GitHub-hosted runners).
After each run it pushes `recent_match_data.csv` and `team_data.csv` to `data/hltv/import/` through the
GitHub API; `hltv-csv-import.yml` then rebuilds `data/hltv-data.js` and `data/hltv-insights.js`.
The site shows per-map records, picks, lineups and HLTV Rating 3.0 form in each match analysis, on the
Maps page and in the Rankings player table. These inputs are displayed for context and are not part of the
probability yet. Forfeits are flagged and excluded everywhere.

The outcome of each collector is written to `data/source-status.json` and shown on the Analytics page.
A failing source does not stop the run: the model is rebuilt from whatever is available.

### PandaScore

PandaScore needs a free API token (Fixtures plan, 1,000 requests/hour, no card).

1. Create an account at https://app.pandascore.co/ and copy the token.
2. In GitHub: **Settings → Secrets and variables → Actions → New repository secret**, name `PANDASCORE_TOKEN`.

The first runs backfill the 270-day result history 12 pages at a time; after that each run only
fetches the newest finished matches.

### HLTV

The HLTV collector makes exactly one plain HTTP request per page per run, identifies itself in the
User-Agent and stops on HTTP 403/429, redirects or an anti-bot challenge. It does not use headless
browsers, proxies, cookies or challenge solvers. HLTV has previously answered GitHub-hosted runners
with HTTP 403; when that happens the step is marked as failing on the Analytics page and the model
uses the other sources. HLTV's terms restrict automated extraction, so keep the request volume low.

HLTV CSV exports produced elsewhere (see `data/hltv/README.md`) can still be committed to
`data/hltv/import/`; their matches are included in the model on the next run.

## Model (`collector/model.py` + `collector/rating_bt.py`, version `bt-map-v2`)

- Joint map-level Bradley–Terry ratings: all past maps are fitted together (maximum a posteriori),
  each weighted by `0.5^(age / half-life)`. Through common opponents a result moves whole pools of
  teams, not only the two teams that played.
- Each team has a Gaussian prior centred on the average tier of its events (S 1620 … D 1400; teams
  without tier information 1450). This fixes the main weakness of the previous Elo model, which
  over-rated teams that dominate weak pools: with the same backtest accuracy, the ranking agrees much
  better with HLTV's world ranking (Spearman 0.82 vs 0.69 on HLTV top 60, December 2026).
- Map win chance `p = 1 / (1 + 10^(−Δrating/400))`, converted into a BO1/BO3/BO5 series probability.
- The same series from PandaScore and HLTV is counted once (same teams, same winner, within 36 h).
  Teams are matched across sources by normalised name ("Team Vitality" = "Vitality").
- HLTV ranking anchor (optional): when the owner's scraper exports weekly HLTV world rankings
  (`ranking_history.csv`), the prior mean can come from the team's ranking position published **before**
  the match (`RankPrior`, used from the day after publication, max 21 days old; unranked teams keep the
  tier prior). The backtest picks this anchor only if it beats the tier prior by 0.002 log loss on the
  tuning part; the choice and both holdout scores are shown on the Analytics page.
- Chronological backtest: ratings are refitted every day from earlier matches only. Half-life and prior
  strength are chosen on the first 70% of eligible matches; accuracy, log loss, Brier score and calibration
  are reported on the remaining 30%, next to the previous Elo model (`elo-map-v1`) on the same matches.
- A probability is shown only when both teams have at least 8 rated matches.
- Not modelled yet: rosters, maps and vetoes, LAN/online, player form (shown on the site from HLTV data, but not used in the probability).

### Experiments (`python -m collector.experiments`)

Candidate improvements are only adopted when the out-of-sample log loss improves with a bootstrap
interval that excludes zero. Tested on 16 Dec 2026 and **not** adopted: lineup form from HLTV player
ratings (`collector/form.py`, gain −0.0004 on 154 test matches) and a probability scale factor (gain
0.0007, interval includes zero). Re-run when more HLTV data has been collected.

### Prediction log

`data/prediction-log.json` keeps the latest prediction made **before** each match starts. Once the
start time passes the entry is frozen; when the result is collected it is graded (correct/wrong,
Brier score). Entries without a result after 7 days are marked void.

## Market prices and per-map chances

* `collector/polymarket_odds.py` reads Polymarket's public Gamma API (read only, no key) every refresh and writes
  `data/odds-polymarket.json`: match winner and map 1/2/3 winner prices of upcoming CS2 matches. A book wider than
  12 points or under $50 liquidity is kept but marked unreliable and never shown as a price.
* `collector/model.py` matches them to fixtures (exact team key, start within 12 h), computes the edge of the model
  against the price to buy each side, lists upcoming gaps of 3+ points as `opportunities`, and stores the market
  mid price with every logged prediction. After results, `prediction_log_summary.vs_market` compares the Brier score
  of the model and of the market on the same matches. Prices never change the model's probability.
* `collector/map_model.py` adds a team-by-map adjustment fitted on HLTV map results on top of the overall rating.
  Its size is tuned by daily chronological refits and set to 0 unless it predicted unseen maps better
  (`map_model` in `data/model.js`). With one month of HLTV maps it did not, so all maps show the overall chance.
* `map-art.js` draws original map illustrations (not Valve artwork).
* The page itself refreshes Polymarket prices from the public CLOB API (`POST /prices`) on every load and every
  60 s, and recomputes edges and opportunities in the browser. If the request fails, the 30-minute snapshot stays.
* Bookmaker odds: the owner's scraper saves HLTV /matches and exports `bookmaker_odds.csv` (opening, last
  pre-match and in-play odds of the bookmaker HLTV features). The model matches them to fixtures and lists
  value against them only while the pre-match odds are under 12 h old.

## Pages, filters, picks and bans, market watch

* Every page has its own address (`#/matches?only=odds&sort=value`, `#/match/<id>/maps`, `#/opportunities`,
  `#/activity` ...), so links, refresh and the back button work. Matches can be filtered by status, prediction,
  odds, value, unusual market, tier and day, and sorted by start, value or favourite.
* `collector/veto.py`: each team's bans and picks from the scraper's veto data (time-weighted, smoothed to the pool
  average); the veto of a fixture is simulated with either team starting, giving how likely each map is to be
  played and who usually picks it. A chronological check reports how often the most likely maps were played.
* `market_anomaly` in `collector/model.py` flags unusual pre-match market activity when independent signals point
  at the same team (Polymarket move since opening, a sharp late move, the bookmaker moving the same way,
  one-sided buying). It describes the market, not the reason.
* The full parameter search runs once per UTC day (`data/model-tuning.json`); other refreshes reuse it.
* `pages.yml` stamps asset URLs with the commit, so browsers load new files after each deploy.

## Tests

```
python -m pip install -r collector/requirements.txt
python -m unittest discover -s collector/tests -t . -v
node --check app.js
```

Local run:

```
PANDASCORE_TOKEN=your_token python collector/pandascore_collector.py --output matches-data.js --pretty
PANDASCORE_TOKEN=your_token python collector/pandascore_results.py
python collector/hltv_collector.py --mode results --status data/source-status.json
python -m collector.model
```

API tokens must stay in GitHub Actions secrets and must never be committed.
