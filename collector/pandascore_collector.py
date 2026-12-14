from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

API_ROOT = "https://api.pandascore.co/csgo"
LOG = logging.getLogger("cs2edge.pandascore")


class PandaScoreError(RuntimeError):
    """Raised when PandaScore data cannot be safely collected."""


def _text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _team(opponents: list[Any], index: int) -> dict[str, Any]:
    if index >= len(opponents) or not isinstance(opponents[index], dict):
        return {}
    return _object(opponents[index].get("opponent"))


def normalize_match(record: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    match_id = _text(record.get("id"))
    if not match_id:
        return None

    opponents = record.get("opponents")
    opponents = opponents if isinstance(opponents, list) else []
    team_a = _team(opponents, 0)
    team_b = _team(opponents, 1)

    tournament = _object(record.get("tournament"))
    serie = _object(record.get("serie"))
    league = _object(record.get("league"))
    event = (
        _text(tournament.get("name"))
        or _text(serie.get("full_name"))
        or _text(serie.get("name"))
        or _text(league.get("name"))
    )

    scores: dict[str, int] = {}
    raw_results = record.get("results")
    if isinstance(raw_results, list):
        for result in raw_results:
            if isinstance(result, dict):
                team_id = _text(result.get("team_id"))
                score = _int(result.get("score"))
                if team_id and score is not None:
                    scores[team_id] = score

    team_a_id = _text(team_a.get("id"))
    team_b_id = _text(team_b.get("id"))
    winner_id = _text(record.get("winner_id"))
    best_of = _int(record.get("number_of_games"))
    status = _text(record.get("status")) or "unknown"

    return {
        "match_id": f"pandascore-{match_id}",
        "source": "PandaScore",
        "source_match_id": match_id,
        "hltv_match_id": None,
        "hltv_url": None,
        "starts_at_utc": _text(record.get("begin_at")),
        "best_of": best_of,
        "status": status,
        "team_a": _text(team_a.get("name")),
        "team_b": _text(team_b.get("name")),
        "team_a_id": f"pandascore-team-{team_a_id}" if team_a_id else None,
        "team_b_id": f"pandascore-team-{team_b_id}" if team_b_id else None,
        "team_a_score": scores.get(team_a_id) if team_a_id else None,
        "team_b_score": scores.get(team_b_id) if team_b_id else None,
        "winner_team_id": f"pandascore-team-{winner_id}" if winner_id else None,
        "event": event,
        "event_id": _text(tournament.get("id")) or _text(serie.get("id")),
        "event_tier": _text(tournament.get("tier")),
        "stage": _text(tournament.get("name")),
        "last_synced_at": retrieved_at,
        "last_verified_at": retrieved_at,
        "detailed_stats_available": record.get("detailed_stats") if isinstance(record.get("detailed_stats"), bool) else None,
    }


class PandaScoreClient:
    def __init__(self, token: str, timeout: int = 25, session: requests.Session | None = None):
        if not token or not token.strip():
            raise PandaScoreError("PANDASCORE_TOKEN is missing. Add a free PandaScore API token as a GitHub Actions secret.")
        self.token = token.strip()
        self.session = session or requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "CS2EDGE-fixture-collector/1.0 (+https://github.com/xTydan/cs2edge)",
        })
        self.timeout = timeout

    def get_matches(self, state: str) -> list[dict[str, Any]]:
        if state not in ("upcoming", "running"):
            raise PandaScoreError(f"Unsupported match state: {state}")
        try:
            response = self.session.get(
                f"{API_ROOT}/matches/{state}",
                params={"token": self.token, "per_page": 100, "page": 1},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise PandaScoreError(f"Could not reach PandaScore ({state}): {type(exc).__name__}") from exc
        if response.status_code == 401:
            raise PandaScoreError("PandaScore rejected PANDASCORE_TOKEN (HTTP 401). Check the repository secret.")
        if response.status_code == 403:
            raise PandaScoreError("PandaScore denied the fixtures endpoint (HTTP 403). Check account access and plan.")
        if response.status_code == 429:
            raise PandaScoreError("PandaScore rate limit reached (HTTP 429). Collector stopped without retrying.")
        try:
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise PandaScoreError(f"PandaScore returned an HTTP error for {state} ({type(exc).__name__}).") from exc
        except ValueError as exc:
            raise PandaScoreError(f"PandaScore returned invalid JSON for {state}.") from exc
        if not isinstance(payload, list):
            raise PandaScoreError(f"PandaScore {state} response is not a JSON array.")
        return [row for row in payload if isinstance(row, dict)]


def collect(client: PandaScoreClient, retrieved_at: str | None = None) -> dict[str, Any]:
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    by_id: dict[str, dict[str, Any]] = {}
    endpoint_counts: dict[str, int] = {}
    for state in ("running", "upcoming"):
        records = client.get_matches(state)
        endpoint_counts[state] = len(records)
        for record in records:
            normalized = normalize_match(record, retrieved_at)
            if normalized:
                by_id[normalized["match_id"]] = normalized

    matches = list(by_id.values())
    matches.sort(key=lambda row: (
        row.get("starts_at_utc") or "9999",
        row.get("event") or "",
        row.get("match_id") or "",
    ))
    return {
        "schema_version": 2,
        "project": "CS2EDGE",
        "source": "PandaScore",
        "source_endpoint": "/csgo/matches/{running,upcoming}",
        "collected_at": retrieved_at,
        "match_count": len(matches),
        "data_status": "fixture_discovery_only",
        "coverage": "free_fixtures_results_context",
        "source_meta": {"running_returned": endpoint_counts["running"], "upcoming_returned": endpoint_counts["upcoming"]},
        "notes": [
            "PandaScore free Fixtures plan supplies schedules, match context and basic results.",
            "Detailed post-match player/team statistics and historical computed statistics are not included in the free plan.",
            "Missing teams, scores, event fields and IDs remain null; CS2EDGE does not infer them.",
            "PandaScore IDs are namespaced and are not interchangeable with Cito, FACEIT or HLTV identifiers.",
        ],
        "matches": matches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect free-plan CS2 fixtures from PandaScore.")
    parser.add_argument("--output", default="matches-data.js")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        client = PandaScoreClient(os.environ.get("PANDASCORE_TOKEN", ""), timeout=args.timeout)
        payload = collect(client)
    except PandaScoreError as exc:
        LOG.error("%s", exc)
        return 2

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    js = "window.CS2EDGE_DATA = " + json.dumps(
        payload, ensure_ascii=False, indent=2 if args.pretty else None
    ) + ";\n"
    output.write_text(js, encoding="utf-8")
    LOG.info("Saved %s running/upcoming CS2 matches to %s", payload["match_count"], output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
