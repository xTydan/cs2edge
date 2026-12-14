# HLTV CSV import for CS2EDGE

This integration normalizes CSV exports produced by the separately maintained
python-hltv-scraper project:
https://github.com/ClassicalClemi/python-hltv-scraper

It does not launch a browser, make requests to HLTV, use login cookies, rotate
proxies or attempt to bypass access controls.

## Expected input files

Place owner-supplied CSV exports in data/hltv/import/:

- recent_match_data.csv
- team_data.csv
- player_data.csv

Any subset is accepted. Nested Python dict/list values inside CSV cells are
parsed with ast.literal_eval after safe scalar cleanup.

## Run locally

    python -m unittest collector.tests.test_hltv_importer -v
    python collector/hltv_importer.py --input-dir data/hltv/import --output data/hltv-data.js --pretty
    node --check data/hltv-data.js

## GitHub Actions

The workflow .github/workflows/hltv-csv-import.yml runs when CSV exports are
committed to data/hltv/import/, or manually via Actions. It validates and
normalizes the files, then commits only data/hltv-data.js.

The workflow is intentionally not scheduled hourly: it processes supplied
exports and does not automatically access HLTV. Automatic collection should
only be enabled through an authorized HLTV data-access method.

## Data integrity

- Match IDs are deterministic import fingerprints, not official HLTV IDs.
- The upstream export omits stable provider IDs for some records; those fields
  remain null rather than being guessed.
- Imported snapshots remain separate from PandaScore fixtures and legacy
  analytical datasets.
- data/hltv-data.js exposes window.CS2EDGE_HLTV_DATA.
- The current frontend does not yet consume this payload in its visible pages;
  this phase establishes a tested ingestion boundary before wiring individual views.
