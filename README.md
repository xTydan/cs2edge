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

The scheduled GitHub Actions workflow uses Cito's upcoming-matches endpoint. It currently has a public, read-only demo-key fallback from Cito's official Quickstart, so the first fixture-feed test does not require registration. The demo key allows 50 requests per day per IP; this workflow polls every two hours (12 scheduled calls per day under normal operation). Manual runs also consume that allowance.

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
