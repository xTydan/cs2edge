# CS2EDGE

CS2EDGE is a static Counter-Strike 2 match-research workspace. Its data pipeline is being migrated away from Cito to free, provider-specific sources.

## Website

https://xtydan.github.io/cs2edge/

## Active source: PandaScore free Fixtures plan

The active scheduled collector is `.github/workflows/pandascore-fixtures.yml`.

It uses PandaScore's documented CS2 endpoints:

- `GET https://api.pandascore.co/csgo/matches/running`
- `GET https://api.pandascore.co/csgo/matches/upcoming`

The collector stores fixture metadata, teams, tournament context, match format, status and any basic score fields returned by the provider. It does not invent team IDs, match IDs, dates, scores or HLTV links. PandaScore identifiers are namespaced and must not be mixed with IDs from other providers.

### Enable the free feed

PandaScore requires an API token for every request. Its Fixtures plan is free, includes 1,000 requests/hour and does not require a payment card.

1. Create a free account at https://app.pandascore.co/.
2. Copy the API token from your dashboard.
3. In this GitHub repository, open **Settings → Secrets and variables → Actions → New repository secret**.
4. Set the secret name to `PANDASCORE_TOKEN` and paste the token as its value.
5. Run **Actions → CS2EDGE free fixture collection (PandaScore) → Run workflow**, or wait for the scheduled run (every four hours).

The token is never stored in the repository or exposed to the browser. Without the secret, tests still run and fixture collection is skipped with a clear warning. The site does not fall back to fabricated demo matches.

Local run:

```bash
python -m pip install -r collector/requirements.txt
python -m unittest collector.tests.test_pandascore_collector -v
PANDASCORE_TOKEN=your_token python collector/pandascore_collector.py --output matches-data.js --pretty
```

On Windows PowerShell, set the token for the current session with:

```powershell
$env:PANDASCORE_TOKEN="your_token"
python collector/pandascore_collector.py --output matches-data.js --pretty
```

## Important free-plan boundary

PandaScore's free plan covers schedules, match context and basic results. Detailed post-match player/team statistics and historical computed statistics are not included; those belong to its paid Historical plan. CS2EDGE therefore does not present the free feed as a replacement for detailed map, player, round, economy or veto statistics.

The previous Cito datasets remain in the repository as **legacy snapshots** so that existing analytical pages do not lose their stored historical context. They are no longer refreshed automatically. The Cito-dependent scheduled workflows have been retired, and no new Cito requests are made by the active pipeline.

Legacy data files:
- `data/map-pool-comparisons.js`
- `data/team-stats.js`
- `data/opponent-history.js`
- `data/rankings-world.js`
- `data/rankings-world-history.js`

Their original collection timestamps and source attribution remain attached. Do not treat old snapshots as current data or combine their IDs with PandaScore IDs.

## Additional source strategy

- **FACEIT Data API** can supplement the project with FACEIT-specific player, team, championship and match statistics. It requires a separate API key and only describes FACEIT activity; it is not a substitute for professional LAN tournament coverage.
- **Liquipedia** can be evaluated only through its approved data API and only if the project qualifies for access. Its terms require caching and source attribution; automated retrieval of generated HTML pages is not permitted.
- **HLTV** is not used as an automated scraping source. The previous GitHub-hosted HTML request returned HTTP 403, and the site's terms restrict automated extraction/data mining. No challenge bypass or fabricated HLTV match link is used.

## Data quality rules

- Every dataset must retain its provider name, provider ID, retrieval timestamp and coverage window where applicable.
- Provider identifiers are namespaced; matching teams across providers requires a separate verified mapping.
- Missing fields remain null / unavailable, never zero or guessed.
- Fixture coverage, historical match results and detailed statistical coverage are distinct capabilities.
- Source measurements are not CS2EDGE predictions. No win probability is displayed until a model has been validated with historical backtesting.
- Scheduled jobs are quota-aware and do not call providers from the static website at page load.

## Tests

```bash
python -m pip install -r collector/requirements.txt
python -m unittest discover -s collector/tests -v
node --check matches-data.js
node --check app.js
```

GitHub Pages serves the static frontend. GitHub Actions performs scheduled ingestion and commits only the small browser-readable payload. API tokens must remain in GitHub Actions secrets and must never be committed.
