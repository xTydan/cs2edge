# CS2EDGE

CS2EDGE is a responsive, English-language prototype for a Counter-Strike 2 map-advantage and match-intelligence platform.

## Website

https://xtydan.github.io/cs2edge/

## Current stage: fixture discovery + map-pool ingestion

The repository contains two fixture collectors.

### HLTV HTML parser

- Parses match links and basic fixture fields from a saved or fetched HLTV matches page.
- Uses ordinary HTTP requests only.
- It does not bypass HTTP 403/429 responses or browser challenges.
- In the first GitHub-hosted test, HLTV returned HTTP 403. The job stopped without writing an empty or fabricated schedule.

Run locally:

```bash
python -m pip install -r collector/requirements.txt
python collector/hltv_collector.py --output matches-preview.json --pretty
```

### Cito API fixture feed

The scheduled GitHub Actions workflow uses Cito's upcoming-matches endpoint. It currently has a public, read-only demo-key fallback from Cito's official Quickstart, so the first fixture-feed test does not require registration. The demo key allows 50 requests per day per IP; this workflow polls every four hours (6 scheduled calls per day under normal operation). Manual runs also consume that allowance.

For a more stable quota, create a free Cito account (500 requests per month, no payment card) and add your own key:
1. Open **Settings → Secrets and variables → Actions → New repository secret** in this repository.
2. Name the secret `CITO_API_KEY` and paste your key as its value.
3. Your key automatically overrides the public demo key on the next run.

The collector requests up to 100 upcoming matches in one page and logs a warning if the provider reports additional pages. Check your account's quota before increasing the schedule.

Cito’s current terms permit analytics and research tools for individual bettors, including statistics, models and odds comparison, provided the product is not operated by or for a sportsbook, bookmaker or wagering operator. They prohibit sportsbook/bookmaker operations, redistributing Cito data as a standalone feed/API, and reselling data. The API is an independent aggregator, not an official or rights-cleared feed. Check the current terms and your intended use before commercial launch.

The Cito CS2 API is documented as beta. Its match identifiers are kept separate from future HLTV IDs. HLTV links are not guessed or generated. The adapter writes a small application payload (`matches-data.js`) for the website UI; it does not expose a separate JSON feed or retain the provider response.

## Automated collection

The workflow:
- Runs parser tests.
- Collects fixtures from Cito only when `CITO_API_KEY` is configured.
- Commits the minimal `matches-data.js` application payload only when it changes.
- Skips fixture collection cleanly when no key is configured.

## Current limitations

This stage collects upcoming fixture metadata only. It does **not** yet collect detailed HLTV match statistics, map history, player map stats, round events, utility, veto or odds. These will be separate modules after source matching and data coverage are verified.

GitHub Pages serves the static frontend only. GitHub Actions is an initial scheduled collector. A separate backend/database will eventually be needed for deeper history, richer data ingestion, authenticated users and model inference.

Never store API keys or secrets in this public repository.


### Map-pool comparison collector (manual, quota-capped)

A separate collector requests Cito's documented team-vs-team map-pool endpoint for upcoming fixtures. It captures the current Active Duty pool, each team's map record, sample size, round differential, veto tendencies and the provider's own edge fields. These are stored as **source measurements**, not CS2EDGE predictions.

Run locally:

```bash
python -m pip install -r collector/requirements.txt
python -m unittest discover -s collector/tests -v
python collector/map_pool_collector.py --input matches-data.js --output data/map-pool-comparisons.json --max-matchups 2 --pretty
```

Set `CITO_API_KEY` in the environment before running. The collector has a hard cap of two matchup requests per run (default two); requests above this limit are rejected. The GitHub Actions workflow `Collect CS2 map-pool comparisons` is manual-only. It uploads the JSON result as a 14-day artifact, publishes a browser-readable `data/map-pool-comparisons.js` file to the repository, and deploys the updated GitHub Pages site in the same run. It is intentionally not scheduled: the existing free Cito quota is shared with fixture discovery, and automatic enrichment of every scheduled matchup could exhaust it quickly. Run it manually with a small cap until the account's actual remaining quota is confirmed.

The collector preserves nulls for missing fields, records retrieval time and the 90-day comparison window, rejects malformed responses, and stops on rate-limit/quota errors. Its temporary hard cap is two matchup requests per run (default two). The experimental Map Advantage Index v2 is calculated offline from the collected source measurements; it remains descriptive, not opponent-adjusted and not a match prediction.

Cito's endpoint reference: `GET /api/v1/cs2/teams/{teamId}/map-pool/vs/{opponentId}`. Availability, sample sizes and pool status are supplied by the provider and can vary by team and match coverage.


## Team profiles and world rankings

Two additional quota-capped Cito collectors now enrich the main workspace.

### Team map, side and economy statistics

- Endpoint: `GET /api/v1/cs2/teams/{teamIdOrSlug}/map-stats`.
- Collects the current Active Duty map rows plus aggregate CT/T, pistol, eco, force-buy and full-buy statistics.
- The collector runs once per day and requests two teams per scheduled run. New teams found in the current upcoming-fixture feed are prioritized before refreshing older saved records.
- Existing team records are preserved between runs in `data/team-stats.json`; the browser payload is `data/team-stats.js`.
- Manual workflow runs support a larger batch (1–50 teams), so check the remaining Cito quota before increasing the batch.

### Cito world ranking snapshots

- Endpoint: `GET /api/v1/cs2/rankings/world?limit=100`.
- Collects the top 100 rows from the latest Cito world ranking and records the provider's ranking date, points, movement and region.
- Runs once per day (one API request) and retains dated snapshots in `data/rankings-world-history.json`.
- The UI labels this as a Cito world ranking, not Valve VRS. The first 100 rows are shown; the API currently reports the full ranking size separately.

The scheduled fixture feed uses approximately 6 requests per day (every four hours). Team map stats collect up to two teams per day, opponent history collects up to four teams per day (two requests in each of two daily runs), and world rankings use one request per day. That is approximately 13 requests per day, or 403 requests in a 31-day month before manual runs. Map-pool comparisons remain manual-only. This leaves a meaningful buffer under the documented 500-request monthly Free allowance, but manual runs and provider-side accounting also consume quota; check the actual account balance before large batches.

All these datasets are source measurements. They are kept separate from the experimental CS2EDGE map advantage index and are not match win probabilities.


## Opponent match-history foundation (scheduled, quota-capped)

The scheduled workflow `.github/workflows/opponent-history-collection.yml` runs twice per day and collects up to two teams per run (up to four teams daily) from Cito's documented team-matches endpoint; manual runs remain available. Requests use an explicit rolling 90-day date range and preserve completed match records, opponent IDs, map outcomes and any provider-supplied world-ranking fields. Existing team records are retained and never-collected teams are prioritized before the oldest saved records.

This is a data-foundation step only. Provider world-ranking fields are retained for inspection but are not assumed to be historical as-of rankings. Forfeited and unplayed maps are excluded from map performance rows. No opponent-adjusted score is generated until ranking timestamps / historical ranking semantics and sufficient match coverage are verified. The collector does not make API requests during website builds. Its scheduled runs use a two-team cap; manual runs are optional and should be used only after checking the remaining Cito quota.
