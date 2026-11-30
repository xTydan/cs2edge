from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

API_ROOT = "https://api.citoapi.com/api/v1"
LOG = logging.getLogger("cs2edge.opponent_history")


class HistoryCollectionError(RuntimeError):
    """Raised when opponent-history data cannot be trusted or fetched."""


def _text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _integer(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else None


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def load_matches(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".js":
        match = re.search(r"window\.CS2EDGE_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
        if not match:
            raise HistoryCollectionError("Could not find window.CS2EDGE_DATA object in the JS file.")
        raw = match.group(1)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HistoryCollectionError(f"Input file is not valid JSON/CS2EDGE data: {exc}") from exc
    matches = payload.get("matches") if isinstance(payload, dict) else None
    if not isinstance(matches, list):
        raise HistoryCollectionError("Input payload does not contain a matches array.")
    return [item for item in matches if isinstance(item, dict)]


def collect_team_targets(matches: list[dict[str, Any]]) -> list[dict[str, str]]:
    targets: dict[str, str] = {}
    for match in matches:
        for id_key, name_key in (("team_a_id", "team_a"), ("team_b_id", "team_b"),
                                 ("team1Id", "team1Name"), ("team2Id", "team2Name")):
            team_id = _text(match.get(id_key))
            team_name = _text(match.get(name_key))
            if team_id and team_name:
                targets.setdefault(team_id, team_name)
    return [{"team_id": team_id, "team_name": name} for team_id, name in targets.items()]


def _team_object(match: dict[str, Any], team_id: str) -> dict[str, Any]:
    for key in ("team1", "team2"):
        value = match.get(key)
        if isinstance(value, dict) and _text(value.get("id") or value.get("teamId")) == team_id:
            return value
    return {}


def normalize_team_history(target: dict[str, str], payload: dict[str, Any],
                           retrieved_at: str, window_from: str, window_to: str) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, list):
        raise HistoryCollectionError("Cito team-matches response is missing its data array.")
    team_id = target["team_id"]
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()

    for match in data:
        if not isinstance(match, dict):
            continue
        match_id = _text(match.get("id") or match.get("matchId"))
        if not match_id or match_id in seen:
            continue
        seen.add(match_id)
        if _text(match.get("status")) != "completed":
            continue

        team1_id = _text(match.get("team1Id"))
        team2_id = _text(match.get("team2Id"))
        if team_id == team1_id:
            own_side, opponent_side = "team1", "team2"
            own_name, opponent_name = _text(match.get("team1Name")), _text(match.get("team2Name"))
        elif team_id == team2_id:
            own_side, opponent_side = "team2", "team1"
            own_name, opponent_name = _text(match.get("team2Name")), _text(match.get("team1Name"))
        else:
            perspective = match.get("teamPerspective")
            if not isinstance(perspective, dict) or _text(perspective.get("teamId")) != team_id:
                continue
            own_side = _text(perspective.get("side"))
            if own_side not in ("team1", "team2"):
                continue
            opponent_side = "team2" if own_side == "team1" else "team1"
            own_name = _text(match.get(own_side + "Name")) or target["team_name"]
            opponent_name = _text(match.get(opponent_side + "Name"))

        opponent_id = _text(match.get(opponent_side + "Id"))
        if not opponent_id:
            perspective = match.get("teamPerspective")
            if isinstance(perspective, dict):
                opponent_id = _text(perspective.get("opponentId"))
        if not opponent_id:
            continue

        result_type = _text(match.get("resultType"))
        is_forfeit = match.get("isForfeit") is True or result_type in ("forfeit", "partial_forfeit")
        maps_out: list[dict[str, Any]] = []
        raw_maps = match.get("maps")
        if isinstance(raw_maps, list):
            for map_row in raw_maps:
                if not isinstance(map_row, dict):
                    continue
                map_status = _text(map_row.get("status"))
                map_result_type = _text(map_row.get("resultType"))
                map_forfeit = map_row.get("isForfeit") is True or map_result_type == "forfeit"
                if map_status != "completed" or map_forfeit or map_result_type not in (None, "played"):
                    continue
                map_name = _text(map_row.get("mapName") or map_row.get("map"))
                if not map_name or map_name.lower() in ("tba", "unknown"):
                    continue
                winner_id = _text(map_row.get("winnerTeamId"))
                if winner_id not in (team_id, opponent_id):
                    continue
                maps_out.append({
                    "map": map_name,
                    "map_id": _text(map_row.get("mapId") or map_row.get("id")),
                    "map_number": _integer(map_row.get("mapNumber")),
                    "result": "W" if winner_id == team_id else "L",
                    "rounds_for": _integer(map_row.get("teamScore") if "teamScore" in map_row else map_row.get(own_side + "Score")),
                    "rounds_against": _integer(map_row.get("opponentScore") if "opponentScore" in map_row else map_row.get(opponent_side + "Score")),
                    "winner_team_id": winner_id,
                })

        own_team = _team_object(match, team_id)
        opponent_team = _team_object(match, opponent_id)
        if not opponent_team:
            opponent_team = match.get(opponent_side) if isinstance(match.get(opponent_side), dict) else {}
        own_rank = _integer(own_team.get("worldRanking"))
        opponent_rank = _integer(opponent_team.get("worldRanking"))
        normalized.append({
            "match_id": match_id,
            "played_at": _text(match.get("startsAt") or match.get("endedAt")),
            "event": _text(match.get("eventName") or (match.get("event") or {}).get("name") if isinstance(match.get("event"), dict) else match.get("eventName")),
            "best_of": _integer(match.get("bestOf")),
            "team_id": team_id,
            "team_name": own_name or target["team_name"],
            "opponent_id": opponent_id,
            "opponent_name": opponent_name or _text(opponent_team.get("name")),
            "team_result": "W" if _text(match.get("winnerTeamId")) == team_id else "L" if _text(match.get("winnerTeamId")) == opponent_id else None,
            "result_type": result_type or "unknown",
            "is_forfeit": is_forfeit,
            "team_world_ranking": own_rank,
            "opponent_world_ranking": opponent_rank,
            "ranking_note": "Provider ranking fields retained as supplied; historical as-of semantics are not assumed.",
            "maps": maps_out,
        })

    normalized.sort(key=lambda row: row.get("played_at") or "", reverse=True)
    return {
        "team_id": team_id,
        "team_name": target["team_name"],
        "source": "Cito API",
        "source_endpoint": "/api/v1/cs2/teams/{teamId}/matches",
        "retrieved_at": retrieved_at,
        "window_from": window_from,
        "window_to": window_to,
        "match_count": len(normalized),
        "matches": normalized,
        "data_available": bool(normalized),
        "unavailable_reason": None if normalized else "no_completed_matches_with_valid_opponent_ids",
    }


class CitoClient:
    def __init__(self, api_key: str, timeout: int = 25, session: requests.Session | None = None):
        if not api_key or not api_key.strip():
            raise HistoryCollectionError("CITO_API_KEY is missing.")
        self.session = session or requests.Session()
        self.session.headers.update({"x-api-key": api_key.strip(), "Accept": "application/json",
                                     "User-Agent": "CS2EDGE-opponent-history/0.1"})
        self.timeout = timeout

    def get_team_matches(self, team_id: str, date_from: str, date_to: str) -> dict[str, Any]:
        if not team_id:
            raise HistoryCollectionError("A valid team ID is required.")
        url = f"{API_ROOT}/cs2/teams/{quote(team_id, safe='')}/matches"
        try:
            response = self.session.get(url, params={
                "from": date_from, "to": date_to, "type": "completed", "limit": 100, "sort": "desc"
            }, timeout=self.timeout)
        except requests.RequestException as exc:
            raise HistoryCollectionError(f"Could not reach Cito API: {exc}") from exc
        if response.status_code == 401:
            raise HistoryCollectionError("Cito rejected CITO_API_KEY (HTTP 401).")
        if response.status_code == 403:
            raise HistoryCollectionError("Cito denied the team-matches endpoint (HTTP 403).")
        if response.status_code == 404:
            raise HistoryCollectionError("Cito could not resolve the team ID (HTTP 404).")
        if response.status_code == 429:
            raise HistoryCollectionError("Cito rate limit or monthly quota reached (HTTP 429); collector stopped.")
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise HistoryCollectionError(f"Invalid Cito response: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise HistoryCollectionError("Cito returned an unsuccessful or malformed team-matches response.")
        return payload


def collect(targets: list[dict[str, str]], client: CitoClient, max_teams: int,
            pause_seconds: float, existing_payload: dict[str, Any] | None = None,
            now: datetime | None = None) -> dict[str, Any]:
    if not 1 <= max_teams <= 2:
        raise HistoryCollectionError("--max-teams must be between 1 and 2 (quota-saving cap).")
    now = now or datetime.now(timezone.utc)
    date_to = now.date().isoformat()
    date_from = (now - timedelta(days=90)).date().isoformat()
    retrieved_at = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    existing = existing_payload.get("teams", {}) if isinstance(existing_payload, dict) else {}
    if not isinstance(existing, dict):
        existing = {}

    def priority(target: dict[str, str]) -> tuple[int, str]:
        saved = existing.get(target["team_id"])
        if not isinstance(saved, dict):
            return (0, "")
        return (1, _text(saved.get("retrieved_at")) or "")

    selected = sorted(targets, key=priority)[:max_teams]
    updated: dict[str, Any] = {}
    attempted = 0
    for target in selected:
        attempted += 1
        try:
            raw = client.get_team_matches(target["team_id"], date_from, date_to)
            updated[target["team_id"]] = normalize_team_history(
                target, raw, retrieved_at, date_from, date_to
            )
            LOG.info("Collected %s completed match records for %s",
                     updated[target["team_id"]]["match_count"], target["team_name"])
        except HistoryCollectionError as exc:
            LOG.error("Team %s skipped: %s", target["team_name"], exc)
            if "quota" in str(exc).lower() or "rate limit" in str(exc).lower():
                raise
        if pause_seconds > 0 and attempted < len(selected):
            time.sleep(pause_seconds)

    merged = dict(existing)
    merged.update(updated)
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "data_status": "opponent_match_history",
        "source": "Cito API",
        "collected_at": retrieved_at,
        "lookback_days": 90,
        "requested_teams": len(selected),
        "attempted_teams": attempted,
        "updated_teams": len(updated),
        "collected_teams": len(merged),
        "notes": [
            "Stores completed match and played-map outcomes with opponent IDs for future opponent-strength research.",
            "Forfeited and unplayed maps are excluded from map performance rows.",
            "Provider worldRanking fields are retained for inspection only; historical as-of semantics are not assumed.",
            "No opponent-adjusted score or prediction is generated by this collector.",
            "Requests are restricted to an explicit rolling 90-day window; maximum two team requests per run.",
            "Missing values remain null and existing team records are retained.",
        ],
        "teams": merged,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect quota-capped Cito completed match history.")
    parser.add_argument("--input", default="matches-data.js")
    parser.add_argument("--output", default="data/opponent-history.json")
    parser.add_argument("--max-teams", type=int, default=2)
    parser.add_argument("--pause", type=float, default=1.0)
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if not 1 <= args.max_teams <= 2:
        parser.error("--max-teams must be between 1 and 2.")
    input_path, output_path = Path(args.input), Path(args.output)
    try:
        targets = collect_team_targets(load_matches(input_path))
        existing = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else {}
        result = collect(targets, CitoClient(os.environ.get("CITO_API_KEY", ""), args.timeout),
                         args.max_teams, args.pause, existing)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, ensure_ascii=False,
                              indent=2 if args.pretty else None) + "\n", encoding="utf-8")
    except (HistoryCollectionError, OSError, json.JSONDecodeError) as exc:
        LOG.error("%s", exc)
        return 1
    LOG.info("Updated %s of %s team records; attempted %s API requests.",
             result["updated_teams"], result["collected_teams"], result["attempted_teams"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
