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
Elo probability yet. Forfeits are flagged and excluded everywhere.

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

## Model (`collector/model.py`, version `elo-map-v1`)

- Map-level Elo: after each series both teams move by `K × (maps won − expected maps) / √maps`.
- Map win chance `p = 1 / (1 + 10^(−Δrating/400))`, converted into a BO1/BO3/BO5 series probability.
- New teams start from their event tier (S 1620 … D 1400) and move faster for their first 8 matches.
- Teams inactive for 60 days are pulled 10% back towards 1500.
- The same series from PandaScore and HLTV is counted once (same teams, same winner, within 36 h).
  Teams are matched across sources by normalised name ("Team Vitality" = "Vitality").
- K is chosen on the first 70% of eligible matches (chronological replay); accuracy, log loss,
  Brier score and calibration are reported on the remaining 30%.
- A probability is shown only when both teams have at least 8 rated matches.
- Not modelled yet: rosters, maps and vetoes, LAN/online, player form (shown on the site from HLTV data, but not used in the probability).

### Prediction log

`data/prediction-log.json` keeps the latest prediction made **before** each match starts. Once the
start time passes the entry is frozen; when the result is collected it is graded (correct/wrong,
Brier score). Entries without a result after 7 days are marked void.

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
