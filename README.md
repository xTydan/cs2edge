# CS2EDGE

CS2EDGE is a responsive, English-language prototype for a Counter-Strike 2 map-advantage and match-intelligence platform.

## Website

https://xtydan.github.io/cs2edge/

## Current stage: fixture discovery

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

The scheduled GitHub Actions workflow uses the Cito API upcoming-matches endpoint after a repository secret is configured.

1. Create a Cito API account and obtain a CS2 API key.
2. In this repository open **Settings → Secrets and variables → Actions → New repository secret**.
3. Create a secret named `CITO_API_KEY` and paste the key as its value.
4. Run **Actions → CS2EDGE Match Collector → Run workflow** to test it.

The free Cito plan currently documents 500 requests per 30-day period. The workflow is scheduled every two hours to keep its fixture-feed polling within that nominal allowance, assuming one request per run. It requests up to 100 upcoming matches in one page and logs a warning if the provider reports additional pages. Check your account's quota before increasing the schedule.

Cito’s current terms permit analytics and research tools for individual bettors, including statistics, models and odds comparison, provided the product is not operated by or for a sportsbook, bookmaker or wagering operator. They prohibit sportsbook/bookmaker operations, redistributing Cito data as a standalone feed/API, and reselling data. The API is an independent aggregator, not an official or rights-cleared feed. Check the current terms and your intended use before commercial launch.\n\nThe Cito CS2 API is documented as beta. Its match identifiers are kept separate from future HLTV IDs. HLTV links are not guessed or generated. The adapter writes a small application payload (`matches-data.js`) for the website UI; it does not expose a separate JSON feed or retain the provider response.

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
