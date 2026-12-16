# HLTV CSV import for CS2EDGE

This integration normalizes the CSV exports produced by the separately maintained
python-hltv-scraper project and exposes its match, map, team and player fields to CS2EDGE:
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

## Scraper used by the owner

The owner runs a maintained fork of python-hltv-scraper on his own computer (version 2:
SQLite store, cache, resume, block handling). After each run it writes these three files to
`data/export/cs2edge/` in exactly this format; copying them here triggers the import workflow.
Extra columns produced by version 2 and read by the importer (schema_version 3):

- recent_match_data.csv: `match_id`, `team_1_id`, `team_2_id`, `datetime_utc`, `event_id` (HLTV IDs and exact UTC time)
  and `lineups` (JSON: per-player kills, deaths, ADR, KAST, swing, HLTV Rating 3.0 for the whole match).
- team_data.csv: `team_id`. player_data.csv: `player_id`.

Dates in `DD/MM/YYYY` (scraper format) are converted to ISO; `played_at` prefers `datetime_utc`.
`player_form` in data/hltv-data.js is computed from match lineups (all matches + last 10).

## Data integrity

- Match IDs are `hltv-<HLTV match id>` when the export carries the HLTV ID, otherwise deterministic import fingerprints.
- When present in a supplied export, source match/team/player IDs and URLs are preserved; absent identifiers remain null.
- Match exports include teams, scores, winner, date, time, event, format and per-map picker/winner/score.
- Team exports include region, world and Valve ranking, average player age, current win streak, recent win rate, map win rates, coach URL and player URLs.
- Player exports retain overall, opening, round, weapon and CT/T role breakdowns (firepower, entrying, trading, opening, clutching, sniping and utility) as nested source values.
- The Teams workspace displays imported HLTV team and player directories separately from PandaScore records; it does not guess cross-provider identity matches.
- The upstream export omits stable provider IDs for some records; those fields
  remain null rather than being guessed.
- Imported matches are included in the CS2EDGE rating model (data/model.js) on the next scheduled run.
- data/hltv-data.js exposes window.CS2EDGE_HLTV_DATA.
- The page does not load this file directly; it is read by collector/model.py.
