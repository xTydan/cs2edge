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
LOG = logging.getLogger("cs2edge.rankings_collector")


class RankingsCollectionError(RuntimeError):
    """Raised when a source ranking cannot be safely collected."""


def text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def integer(value: Any) -> int | None:
    parsed = number(value)
    return int(parsed) if parsed is not None and parsed.is_integer() else None


def normalize_ranking(payload: dict[str, Any], retrieved_at: str, limit: int) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RankingsCollectionError("Cito returned an unsuccessful or malformed rankings response.")
    rows = payload.get("data")
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    if not isinstance(rows, list):
        raise RankingsCollectionError("Cito world ranking response does not contain a data array.")
    if meta.get("dataAvailable") is False or not rows:
        raise RankingsCollectionError("Cito world ranking is currently unavailable; existing data was not replaced.")

    teams = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        team = row.get("team") if isinstance(row.get("team"), dict) else {}
        team_id = text(row.get("teamId") or team.get("id"))
        team_name = text(row.get("teamName") or team.get("name"))
        rank = integer(row.get("rank"))
        if not team_id or not team_name or rank is None or rank < 1:
            continue
        teams.append({
            "team_id": team_id,
            "team_name": team_name,
            "rank": rank,
            "points": number(row.get("points")),
            "change": integer(row.get("change")),
            "region": text(row.get("region") or team.get("region")),
            "ranking_date": text(row.get("rankingDate")),
            "synced_at": text(row.get("syncedAt")),
            "team_tag": text(team.get("teamTag")),
            "logo_url": text(team.get("logoUrl")),
            "country_name": text(team.get("countryName")),
            "confidence": text(team.get("confidence")),
        })
    if not teams:
        raise RankingsCollectionError("Cito world ranking contained no valid team rows.")

    ranking_date = text(meta.get("rankingDate")) or next(
        (row["ranking_date"] for row in teams if row["ranking_date"]), None
    )
    if not ranking_date:
        raise RankingsCollectionError("Cito world ranking did not provide a ranking date.")
    teams.sort(key=lambda row: row["rank"])
    return {
        "ranking_type": "world",
        "source": "Cito API",
        "retrieved_at": retrieved_at,
        "ranking_date": ranking_date,
        "total_teams": integer(meta.get("total")),
        "returned_teams": len(teams),
        "requested_limit": limit,
        "page": integer(meta.get("page")) or 1,
        "total_pages": integer(meta.get("totalPages")),
        "has_next": meta.get("hasNext") if isinstance(meta.get("hasNext"), bool) else None,
        "teams": teams,
    }


def merge_history(existing: dict[str, Any] | None, snapshot: dict[str, Any]) -> dict[str, Any]:
    old_snapshots = existing.get("snapshots", []) if isinstance(existing, dict) else []
    if not isinstance(old_snapshots, list):
        old_snapshots = []
    by_date: dict[str, dict[str, Any]] = {}
    for item in old_snapshots:
        if isinstance(item, dict) and text(item.get("ranking_date")):
            by_date[item["ranking_date"]] = item
    by_date[snapshot["ranking_date"]] = snapshot
    snapshots = sorted(by_date.values(), key=lambda item: item["ranking_date"])
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "source": "Cito API",
        "ranking_type": "world",
        "updated_at": snapshot["retrieved_at"],
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
    }


class CitoClient:
    def __init__(self, api_key: str, timeout: int = 25, session: requests.Session | None = None):
        if not api_key or not api_key.strip():
            raise RankingsCollectionError("CITO_API_KEY is missing.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "x-api-key": api_key.strip(),
            "Accept": "application/json",
            "User-Agent": "CS2EDGE-rankings-collector/0.1 (+https://github.com/xTydan/cs2edge)",
        })
        self.timeout = timeout

    def get_world_ranking(self, limit: int = 100) -> dict[str, Any]:
        if limit < 1 or limit > 100:
            raise RankingsCollectionError("World ranking limit must be between 1 and 100.")
        try:
            response = self.session.get(
                API_ROOT + "/cs2/rankings/world",
                params={"limit": limit, "page": 1},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise RankingsCollectionError(f"Could not reach Cito API: {exc}") from exc
        if response.status_code == 401:
            raise RankingsCollectionError("Cito rejected CITO_API_KEY (HTTP 401).")
        if response.status_code == 403:
            raise RankingsCollectionError("Cito denied world rankings for the current API plan (HTTP 403).")
        if response.status_code == 429:
            raise RankingsCollectionError("Cito rate limit or monthly quota reached (HTTP 429); no retry was attempted.")
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise RankingsCollectionError(f"Invalid Cito world ranking response: {exc}") from exc
        if not isinstance(payload, dict):
            raise RankingsCollectionError("Cito world ranking response is not a JSON object.")
        return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect the latest Cito CS2 world team ranking.")
    parser.add_argument("--limit", type=int, default=100, help="Top rows to retain (1–100; default 100).")
    parser.add_argument("--output", default="data/rankings-world.json")
    parser.add_argument("--history-output", default="data/rankings-world-history.json")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.limit < 1 or args.limit > 100:
        LOG.error("--limit must be between 1 and 100.")
        return 2

    output_path = Path(args.output)
    history_path = Path(args.history_output)
    try:
        client = CitoClient(os.environ.get("CITO_API_KEY", ""), timeout=args.timeout)
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        raw = client.get_world_ranking(args.limit)
        snapshot = normalize_ranking(raw, retrieved_at, args.limit)
        existing_history: dict[str, Any] = {}
        if history_path.exists():
            try:
                loaded = json.loads(history_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise RankingsCollectionError(f"Existing ranking history is invalid JSON: {exc}") from exc
            if not isinstance(loaded, dict) or not isinstance(loaded.get("snapshots", []), list):
                raise RankingsCollectionError("Existing ranking history has an invalid schema; refusing to overwrite it.")
            existing_history = loaded
        history = merge_history(existing_history, snapshot)
    except (OSError, RankingsCollectionError) as exc:
        LOG.error("%s", exc)
        return 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    pretty = 2 if args.pretty else None
    output_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=pretty) + "\\n", encoding="utf-8")
    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=pretty) + "\\n", encoding="utf-8")
    LOG.info(
        "Saved %s of %s world-ranked teams (ranking date %s); history has %s snapshots.",
        snapshot["returned_teams"], snapshot["total_teams"], snapshot["ranking_date"], history["snapshot_count"]
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
