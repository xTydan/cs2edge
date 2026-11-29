# CS2EDGE

CS2EDGE is a responsive, English-language prototype for a Counter-Strike 2 map-advantage and match-intelligence platform.

## Website

https://xtydan.github.io/cs2edge/

## Current stage: fixture discovery

The first data collector:
- Fetches the public HLTV matches page using a normal HTTP request.
- Finds match links and extracts available fixture metadata.
- Stores the results in `data/matches.json`.
- Preserves missing values as `null`; it does not invent team names, dates or times.
- Fails visibly if HLTV responds with an access challenge, rate limit or unexpected page.

The collector currently does **not** fetch detailed match statistics, map history, veto, round data, utility data or odds. Those are later stages after fixture discovery and entity matching are verified.

## Run locally

```bash
python -m pip install -r collector/requirements.txt
python collector/hltv_collector.py --output data/matches.json --pretty
```

Run parser tests:

```bash
cd collector
python -m unittest -v
```

## Automated collection

GitHub Actions runs the collector hourly and can also be started manually from the **Actions** tab.

The workflow commits `data/matches.json` only when the file changes. The workflow needs **Settings → Actions → General → Workflow permissions → Read and write permissions** to be enabled.

## Architecture notes

GitHub Pages serves the static frontend only. GitHub Actions is used as an initial scheduled collector and publishes the JSON file into the repository. A separate backend/database will be needed later for higher-frequency jobs, larger historical datasets, authenticated users and model inference.

Never store API keys or secrets in this public repository.
