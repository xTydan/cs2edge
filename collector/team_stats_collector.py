from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

API_ROOT = "https://api.citoapi.com/api/v1"
LOG = logging.getLogger("cs2edge.team_stats_collector")


class TeamStatsCollectionError(RuntimeError):
    """Raised when Cito team map-stat data cannot be trusted or fetched."""


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def integer(value: Any) -> int | None:
    value_num = number(value)
    return int(value_num) if value_num is not None and value_num.is_integer() else None


def text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def load_matches(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".js":
        match = re.search(r"window\.CS2EDGE_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
        if not match:
            raise TeamStatsCollectionError("Could not find window.CS2EDGE_DATA object in the JS file.")
        raw = match.group(1)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TeamStatsCollectionError(f"Input is not valid JSON/CS2EDGE data: {exc}") from exc
    matches = payload.get("matches") if isinstance(payload, dict) else None
    if not isinstance(matches, list):
        raise TeamStatsCollectionError("Input payload does not contain a matches array.")
    return [item for item in matches if isinstance(item, dict)]


def collect_team_targets(matches: list[dict[str, Any]]) -> list[dict[str, str]]:
    targets: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in matches:
        for id_key, name_key in (("team_a_id", "team_a"), ("team_b_id", "team_b")):
            team_id = text(match.get(id_key))
            team_name = text(match.get(name_key)) or team_id
            if team_id and team_id not in seen:
                seen.add(team_id)
                targets.append({"team_id": team_id, "team_name": team_name or team_id})
    return targets


def normalize_team_stats(target: dict[str, str], payload: dict[str, Any], retrieved_at: str) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise TeamStatsCollectionError("Cito team map-stats response is missing its data object.")
    side = data.get("sideEconomy") if isinstance(data.get("sideEconomy"), dict) else {}
    maps_raw = data.get("maps") if isinstance(data.get("maps"), list) else []
    maps = []
    for row in maps_raw:
        if not isinstance(row, dict):
            continue
        maps.append({
            "map": text(row.get("mapNameCanonical") or row.get("mapName")),
            "played": integer(row.get("played")),
            "wins": integer(row.get("wins")),
            "losses": integer(row.get("losses")),
            "win_percent": number(row.get("winPercent")),
            "round_differential": integer(row.get("roundDifferential")),
            "avg_rounds_for": number(row.get("avgRoundsFor")),
            "avg_rounds_against": number(row.get("avgRoundsAgainst")),
            "pick_percent": number(row.get("pickPercent")),
            "ct_rounds": integer(row.get("ctRounds")),
            "ct_wins": integer(row.get("ctWins")),
            "ct_win_percent": number(row.get("ctWinPercent")),
            "t_rounds": integer(row.get("tRounds")),
            "t_wins": integer(row.get("tWins")),
            "t_win_percent": number(row.get("tWinPercent")),
            "pistol_rounds": integer(row.get("pistolRounds")),
            "pistol_wins": integer(row.get("pistolWins")),
            "pistol_win_percent": number(row.get("pistolWinPercent")),
            "eco_rounds": integer(row.get("ecoRounds")),
            "eco_wins": integer(row.get("ecoWins")),
            "eco_win_percent": number(row.get("ecoWinPercent")),
            "force_rounds": integer(row.get("forceRounds")),
            "force_wins": integer(row.get("forceWins")),
            "force_win_percent": number(row.get("forceWinPercent")),
            "full_buy_rounds": integer(row.get("fullBuyRounds")),
            "full_buy_wins": integer(row.get("fullBuyWins")),
            "full_buy_win_percent": number(row.get("fullBuyWinPercent")),
            "pool_status": text(row.get("poolStatus")),
            "in_pool": row.get("inPool") if isinstance(row.get("inPool"), bool) else None,
            "last_played_at": text(row.get("latestPlayedAt")),
        })
    side_economy = {
        "ct_rounds": integer(side.get("ctRounds")),
        "ct_wins": integer(side.get("ctWins")),
        "t_rounds": integer(side.get("tRounds")),
        "t_wins": integer(side.get("tWins")),
        "pistol_rounds": integer(side.get("pistolRounds")),
        "pistol_wins": integer(side.get("pistolWins")),
        "eco_rounds": integer(side.get("ecoRounds")),
        "eco_wins": integer(side.get("ecoWins")),
        "force_rounds": integer(side.get("forceRounds")),
        "force_wins": integer(side.get("forceWins")),
        "full_buy_rounds": integer(side.get("fullBuyRounds")),
        "full_buy_wins": integer(side.get("fullBuyWins")),
        "ct_win_percent": number(side.get("ctWinPercent")),
        "t_win_percent": number(side.get("tWinPercent")),
        "pistol_win_percent": number(side.get("pistolWinPercent")),
        "eco_win_percent": number(side.get("ecoWinPercent")),
        "force_win_percent": number(side.get("forceWinPercent")),
        "full_buy_win_percent": number(side.get("fullBuyWinPercent")),
    }
    return {
        "team_id": text(data.get("teamId")) or target["team_id"],
        "team_name": text(data.get("teamName")) or target["team_name"],
        "source": "Cito API",
        "source_endpoint": "/api/v1/cs2/teams/{teamId}/map-stats",
        "retrieved_at": retrieved_at,
        "window_days": integer(data.get("windowDays")),
        "match_window": integer(data.get("matchWindow")),
        "total_maps": integer(data.get("totalMaps")),
        "total_map_wins": integer(data.get("totalMapWins")),
        "map_win_percent": number(data.get("mapWinPercent")),
        "side_economy": side_economy,
        "active_duty_pool": data.get("activeDutyPool") if isinstance(data.get("activeDutyPool"), list) else [],
        "pool_filter": text(data.get("poolFilter")),
        "maps": [row for row in maps if row["map"]],
        "data_available": bool(maps or any(value is not None for value in side_economy.values())),
        "unavailable_reason": text(data.get("unavailableReason")),
    }


class CitoClient:
    def __init__(self, api_key: str, timeout: int = 25, session: requests.Session | None = None):
        if not api_key or not api_key.strip():
            raise TeamStatsCollectionError("CITO_API_KEY is missing.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "x-api-key": api_key.strip(),
            "Accept": "application/json",
            "User-Agent": "CS2EDGE-team-stats-collector/0.1 (+https://github.com/xTydan/cs2edge)",
        })
        self.timeout = timeout

    def get_team_map_stats(self, team_id: str, days: int = 90) -> dict[str, Any]:
        if not team_id:
            raise TeamStatsCollectionError("A team ID is required.")
        path = f"/cs2/teams/{quote(team_id, safe='')}/map-stats"
        try:
            response = self.session.get(
                API_ROOT + path, params={"days": days, "pool": "current"}, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise TeamStatsCollectionError(f"Could not reach Cito API: {exc}") from exc
        if response.status_code == 401:
            raise TeamStatsCollectionError("Cito rejected CITO_API_KEY (HTTP 401).")
        if response.status_code == 403:
            raise TeamStatsCollectionError("Cito denied team map-stats for the current API plan (HTTP 403).")
        if response.status_code == 404:
            raise TeamStatsCollectionError(f"Cito could not resolve team ID {team_id} (HTTP 404).")
        if response.status_code == 429:
            raise TeamStatsCollectionError("Cito rate limit or monthly quota reached (HTTP 429); collector stopped without retrying.")
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise TeamStatsCollectionError(f"Invalid Cito response: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise TeamStatsCollectionError("Cito returned an unsuccessful or malformed team stats response.")
        return payload


def collect(
    targets: list[dict[str, str]],
    client: CitoClient,
    max_teams: int,
    pause_seconds: float,
    existing_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    existing_teams = existing_payload.get("teams", {}) if isinstance(existing_payload, dict) else {}
    if not isinstance(existing_teams, dict):
        existing_teams = {}

    def collection_priority(target: dict[str, str]) -> tuple[int, str]:
        record = existing_teams.get(target["team_id"])
        if not isinstance(record, dict):
            return (0, "")
        return (1, text(record.get("retrieved_at")) or "")

    # Fill teams never collected first, then refresh the oldest saved team records.
    ordered_targets = sorted(targets, key=collection_priority)
    selected = ordered_targets[:max_teams]
    updated: dict[str, Any] = {}
    attempted = 0
    for target in selected:
        attempted += 1
        try:
            payload = client.get_team_map_stats(target["team_id"])
            normalized = normalize_team_stats(target, payload, retrieved_at)
            updated[target["team_id"]] = normalized
            LOG.info("Collected team map stats: %s", normalized["team_name"])
        except TeamStatsCollectionError as exc:
            LOG.error("Team %s skipped: %s", target["team_name"], exc)
            if "quota" in str(exc).lower() or "rate limit" in str(exc).lower():
                raise
        if pause_seconds > 0 and attempted < len(selected):
            time.sleep(pause_seconds)

    merged_teams = dict(existing_teams)
    merged_teams.update(updated)
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "data_status": "team_map_stats",
        "source": "Cito API",
        "collected_at": retrieved_at,
        "lookback_days": 90,
        "requested_teams": len(selected),
        "attempted_teams": attempted,
        "updated_teams": len(updated),
        "collected_teams": len(merged_teams),
        "notes": [
            "Side and economy values are team aggregates from the Cito lookback window, not match-specific predictions.",
            "Percentages are provider percentages; unavailable fields remain null.",
            "Map rows are restricted to the current Active Duty pool.",
            "Team records are retained between runs; the collector fills never-collected teams first and refreshes the oldest records next.",
        ],
        "teams": merged_teams,
    }

def main() -> int:
    parser = argparse.ArgumentParser(description="Collect Cito CS2 team map, side and economy stats.")
    parser.add_argument("--input", default="matches-data.js")
    parser.add_argument("--output", default="data/team-stats.json")
    parser.add_argument("--max-teams", type=int, default=10, help="Hard cap on team API calls; default 10.")
    parser.add_argument("--pause", type=float, default=1.0)
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.max_teams < 1 or args.max_teams > 50 or args.pause < 0:
        LOG.error("--max-teams must be 1–50 and --pause cannot be negative.")
        return 2
    try:
        matches = load_matches(Path(args.input))
        targets = collect_team_targets(matches)
        output_path = Path(args.output)
        existing_payload: dict[str, Any] = {}
        if output_path.exists():
            try:
                loaded = json.loads(output_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise TeamStatsCollectionError(f"Existing team stats file is invalid JSON: {exc}") from exc
            if not isinstance(loaded, dict) or not isinstance(loaded.get("teams", {}), dict):
                raise TeamStatsCollectionError("Existing team stats file has an invalid schema; refusing to overwrite it.")
            existing_payload = loaded
        client = CitoClient(os.environ.get("CITO_API_KEY", ""), timeout=args.timeout)
        payload = collect(targets, client, args.max_teams, args.pause, existing_payload)
    except (OSError, TeamStatsCollectionError) as exc:
        LOG.error("%s", exc)
        return 2
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + "\n", encoding="utf-8")
    LOG.info("Saved %s team records (%s updated this run) to %s", payload["collected_teams"], payload.get("updated_teams", 0), output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
