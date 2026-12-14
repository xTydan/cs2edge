from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import logging
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG = logging.getLogger("cs2edge.hltv_import")
DEFAULT_INPUT = Path("data/hltv/import")
DEFAULT_OUTPUT = Path("data/hltv-data.js")


def clean_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"nan", "none", "null"}:
            return None
        return text
    return value


def parse_cell(value: Any) -> Any:
    value = clean_scalar(value)
    if not isinstance(value, str):
        return value
    candidate = re.sub(r"\b(?:nan|NaN)\b", "None", value)
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        pass
    try:
        return ast.literal_eval(candidate)
    except (ValueError, SyntaxError):
        return value


def read_csv(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [
            {str(key): parse_cell(value) for key, value in row.items() if key is not None}
            for row in csv.DictReader(handle)
        ]


def as_number(value: Any) -> int | float | None:
    value = clean_scalar(value)
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace("%", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def slug(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "unknown"


def stable_match_id(row: dict[str, Any]) -> str:
    identity = {key: row.get(key) for key in (
        "team_1", "team_2", "date", "hour", "event", "score_team_1", "score_team_2", "match_url"
    )}
    encoded = json.dumps(identity, sort_keys=True, ensure_ascii=False, default=str)
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]
    return "hltv-import-" + digest


def normalize_match(row: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    team_a, team_b = clean_scalar(row.get("team_1")), clean_scalar(row.get("team_2"))
    if not team_a or not team_b:
        return None
    raw_maps = parse_cell(row.get("maps"))
    maps = raw_maps if isinstance(raw_maps, list) else []
    normalized_maps = []
    for item in maps:
        if isinstance(item, dict):
            normalized_maps.append({
                "map": clean_scalar(item.get("map")),
                "picked_by": clean_scalar(item.get("picked_by")),
                "winner": clean_scalar(item.get("winner")),
                "score": clean_scalar(item.get("score")),
            })
    return {
        "match_id": stable_match_id(row), "source": "HLTV (owner-supplied export)",
        "source_match_id": clean_scalar(row.get("match_id")), "hltv_url": clean_scalar(row.get("match_url")) or clean_scalar(row.get("url")),
        "team_a": str(team_a), "team_b": str(team_b),
        "team_a_id": None, "team_b_id": None,
        "score_team_a": as_number(row.get("score_team_1")),
        "score_team_b": as_number(row.get("score_team_2")),
        "winner": clean_scalar(row.get("winner")),
        "date": clean_scalar(row.get("date")), "hour": clean_scalar(row.get("hour")),
        "event": clean_scalar(row.get("event")), "format": clean_scalar(row.get("mode")),
        "maps": normalized_maps, "retrieved_at": retrieved_at,
    }


def normalize_team(row: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    name = clean_scalar(row.get("team_name"))
    if not name:
        return None
    raw_rates, player_urls = row.get("map_winrates"), row.get("player_urls")
    map_rates = raw_rates if isinstance(raw_rates, dict) else {}
    if not isinstance(player_urls, list):
        player_urls = []
    return {
        "team_key": "hltv-name-" + slug(name), "source_team_id": clean_scalar(row.get("team_id")), "team_url": clean_scalar(row.get("team_url")) or clean_scalar(row.get("url")), "name": str(name),
        "region": clean_scalar(row.get("team_region")),
        "world_ranking": as_number(row.get("world_ranking")),
        "valve_ranking": as_number(row.get("valve_ranking")),
        "average_player_age": as_number(row.get("avg_player_age")),
        "current_winstreak": as_number(row.get("current_winstreak")),
        "winrate": as_number(row.get("winrate")),
        "map_winrates": {str(k): as_number(v) for k, v in map_rates.items()},
        "coach_url": clean_scalar(row.get("coach_url")),
        "player_urls": [str(url) for url in player_urls if clean_scalar(url)],
        "retrieved_at": retrieved_at,
    }


def normalize_player(row: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    name = clean_scalar(row.get("name"))
    if not name:
        return None
    result: dict[str, Any] = {
        "player_key": "hltv-name-" + slug(name), "source_player_id": clean_scalar(row.get("player_id")), "player_url": clean_scalar(row.get("player_url")) or clean_scalar(row.get("url")),
        "name": str(name), "country": clean_scalar(row.get("country")),
        "team": clean_scalar(row.get("team")), "age": as_number(row.get("age")),
        "retrieved_at": retrieved_at,
    }
    for field in ("overall", "opening", "round", "weapon", "ct-side", "t-side"):
        value = row.get(field)
        result[field] = value if isinstance(value, (dict, list)) else None
    return result


def build_payload(input_dir: Path, retrieved_at: str | None = None) -> dict[str, Any]:
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    matches = [item for row in read_csv(input_dir / "recent_match_data.csv")
               if (item := normalize_match(row, retrieved_at)) is not None]
    teams = [item for row in read_csv(input_dir / "team_data.csv")
             if (item := normalize_team(row, retrieved_at)) is not None]
    players = [item for row in read_csv(input_dir / "player_data.csv")
               if (item := normalize_player(row, retrieved_at)) is not None]
    return {
        "schema_version": 2, "project": "CS2EDGE", "source": "HLTV owner-supplied exports",
        "collected_at": retrieved_at, "data_status": "imported_snapshot",
        "match_count": len(matches), "team_count": len(teams), "player_count": len(players),
        "coverage": {"matches": "recent_match_data.csv", "teams": "team_data.csv",
                     "players": "player_data.csv"},
        "field_coverage": {
            "match_fields": ["teams", "scores", "winner", "date", "hour", "event", "mode", "maps", "map_picker", "map_winner", "map_score"],
            "team_fields": ["region", "world_ranking", "valve_ranking", "average_player_age", "current_winstreak", "winrate_3_months", "map_winrates", "coach_url", "player_urls"],
            "player_fields": ["country", "team", "age", "overall", "opening", "round", "weapon", "ct-side", "t-side"],
        },
        "notes": [
            "This importer only normalizes CSV files supplied by the project owner; it does not contact HLTV.",
            "The upstream export omits stable HLTV IDs in some records. CS2EDGE does not invent provider IDs or cross-provider mappings.",
            "Imported snapshots are separate from PandaScore fixtures and legacy analytical datasets.",
            "Missing fields remain null; imported values are not automatically treated as current live data.",
        ],
        "matches": matches, "teams": teams, "players": players,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize owner-supplied HLTV scraper CSV exports for CS2EDGE.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--collected-at", default=None)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    payload = build_payload(args.input_dir, args.collected_at)
    if not any((payload["match_count"], payload["team_count"], payload["player_count"])):
        LOG.error("No valid HLTV CSV rows found in %s.", args.input_dir)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    js = "window.CS2EDGE_HLTV_DATA = " + json.dumps(
        payload, ensure_ascii=False, indent=2 if args.pretty else None
    ) + ";\n"
    args.output.write_text(js, encoding="utf-8")
    LOG.info("Normalized %s matches, %s teams and %s players into %s",
             payload["match_count"], payload["team_count"], payload["player_count"], args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
