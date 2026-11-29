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

API_ROOT = "https://api.citoapi.com/api/v1"
UPCOMING_URL = f"{API_ROOT}/cs2/matches/upcoming"
LOG = logging.getLogger("cs2edge.cito_collector")


class CitoCollectionError(RuntimeError):
    """Raised when the Cito API response cannot be safely used."""


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_match(record: dict[str, Any]) -> dict[str, Any]:
    team1 = record.get("team1") if isinstance(record.get("team1"), dict) else {}
    team2 = record.get("team2") if isinstance(record.get("team2"), dict) else {}
    event = record.get("event") if isinstance(record.get("event"), dict) else {}

    best_of = record.get("bestOf")
    try:
        best_of = int(best_of) if best_of is not None else None
    except (TypeError, ValueError):
        best_of = None

    match_id = _as_text(record.get("id") or record.get("matchId"))
    return {
        "match_id": match_id,
        "source": "cito_api",
        "source_match_id": match_id,
        "hltv_match_id": None,
        "hltv_url": None,
        "starts_at_utc": _as_text(record.get("startsAt") or record.get("startTime")),
        "best_of": best_of,
        "status": _as_text(record.get("status")),
        "team_a": _as_text(record.get("team1Name") or team1.get("name")),
        "team_b": _as_text(record.get("team2Name") or team2.get("name")),
        "team_a_id": _as_text(record.get("team1Id") or team1.get("id")),
        "team_b_id": _as_text(record.get("team2Id") or team2.get("id")),
        "event": _as_text(record.get("eventName") or event.get("name")),
        "event_id": _as_text(record.get("eventId") or event.get("id")),
        "event_tier": _as_text(event.get("tier")),
        "stage": _as_text(record.get("stageName")),
        "last_synced_at": _as_text(record.get("lastSyncedAt")),
        "last_verified_at": _as_text(record.get("lastVerified")),
    }


def parse_api_response(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if payload.get("success") is not True:
        error = payload.get("error")
        raise CitoCollectionError(f"Cito API returned an unsuccessful response: {error!r}")

    records = payload.get("data")
    if not isinstance(records, list):
        raise CitoCollectionError("Cito API response does not contain a data array.")

    matches: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            continue
        normalized = normalize_match(record)
        match_id = normalized["match_id"]
        if not match_id:
            # Never invent identifiers. Skip records that cannot be uniquely identified.
            continue
        if match_id in seen:
            continue
        seen.add(match_id)
        matches.append(normalized)

    matches.sort(key=lambda item: (
        item["starts_at_utc"] or "9999",
        item["event"] or "",
        item["match_id"] or "",
    ))
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    return matches, meta


def fetch_upcoming_matches(api_key: str, timeout: int = 25) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not api_key or not api_key.strip():
        raise CitoCollectionError("CITO_API_KEY is missing.")

    headers = {
        "x-api-key": api_key.strip(),
        "Accept": "application/json",
        "User-Agent": "CS2EDGE-match-collector/0.1",
    }
    try:
        response = requests.get(
            UPCOMING_URL,
            headers=headers,
            params={"limit": 100, "page": 1},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise CitoCollectionError(f"Could not reach Cito API: {exc}") from exc

    if response.status_code == 401:
        raise CitoCollectionError("Cito API rejected CITO_API_KEY (HTTP 401). Check the repository secret.")
    if response.status_code == 403:
        raise CitoCollectionError(
            "Cito API returned HTTP 403. The key may not include CS2 access on its current plan."
        )
    if response.status_code == 429:
        retry_after = response.headers.get("Retry-After", "unknown")
        raise CitoCollectionError(f"Cito API rate limit reached (HTTP 429); Retry-After: {retry_after}.")
    try:
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise CitoCollectionError(f"Invalid Cito API response: {exc}") from exc

    if not isinstance(payload, dict):
        raise CitoCollectionError("Cito API returned JSON that is not an object.")
    return parse_api_response(payload)


def build_payload(matches: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "source": "Cito API",
        "source_endpoint": "/api/v1/cs2/matches/upcoming",
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "match_count": len(matches),
        "data_status": "fixture_discovery_only",
        "source_meta": {
            "total": meta.get("total"),
            "page": meta.get("page"),
            "has_next": meta.get("hasNext"),
        },
        "notes": [
            "This file contains upcoming fixture metadata only.",
            "Cito identifiers are retained separately from future HLTV identifiers.",
            "HLTV links are null until a reliable match-matching step is implemented.",
            "No odds, map analytics, veto predictions or model outputs are generated here.",
        ],
        "matches": matches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CS2EDGE Cito API fixture collector")
    parser.add_argument("--output", default="matches-data.js")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    api_key = os.environ.get("CITO_API_KEY", "")
    try:
        matches, meta = fetch_upcoming_matches(api_key, timeout=args.timeout)
        payload = build_payload(matches, meta)
    except CitoCollectionError as exc:
        LOG.error("%s", exc)
        return 2

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = "window.CS2EDGE_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + ";\\n"
    output_path.write_text(serialized, encoding="utf-8")
    LOG.info("Saved %s upcoming matches to %s", len(matches), output_path)
    if meta.get("hasNext"):
        LOG.warning(
            "The API reports another page of upcoming matches. Current collector stores page 1 only; "
            "pagination needs a deliberate quota budget before enabling more pages."
        )
    for match in matches[:5]:
        LOG.info(
            "%s | %s vs %s | %s | %s",
            match["match_id"],
            match["team_a"] or "?",
            match["team_b"] or "?",
            match["event"] or "event unknown",
            match["starts_at_utc"] or "start unknown",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
