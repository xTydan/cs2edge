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
    if candidate[:1] not in "[{('\"":  # literal_eval tylko dla struktur (bez ostrzezen dla dat itp.)
        return value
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


def iso_date(value: Any) -> str | None:
    """'15/12/2026' (format scrapera) lub '2026-12-15' -> '2026-12-15'."""
    text = clean_scalar(value)
    if not isinstance(text, str):
        return None
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else None


def played_at(row: dict[str, Any]) -> str | None:
    """Czas meczu w UTC (ISO). Preferuje datetime_utc z eksportu; inaczej data + godzina."""
    exact = clean_scalar(row.get("datetime_utc"))
    if isinstance(exact, str) and re.match(r"\d{4}-\d{2}-\d{2}T", exact):
        return exact.replace("+00:00", "Z")
    day = iso_date(row.get("date"))
    if not day:
        return None
    hour = as_number(row.get("hour"))
    return f"{day}T{int(hour):02d}:00:00Z" if isinstance(hour, int) and 0 <= hour < 24 else f"{day}T12:00:00Z"


def best_of(value: Any) -> int | None:
    m = re.search(r"(\d)", str(clean_scalar(value) or ""))
    return int(m.group(1)) if m and m.group(1) in "135" else None


def source_id(value: Any) -> int | None:
    number = as_number(value)
    return int(number) if isinstance(number, (int, float)) and number > 0 else None


def normalize_lineups(value: Any) -> dict[str, list[dict[str, Any]]]:
    """{"team_1": [...], "team_2": [...]} - statystyki graczy z meczu (wszystkie mapy razem)."""
    raw = parse_cell(value)
    if not isinstance(raw, dict):
        return {}
    out = {}
    for side in ("team_1", "team_2"):
        players = []
        for p in raw.get(side) or []:
            if not isinstance(p, dict) or not clean_scalar(p.get("nick")):
                continue
            players.append({
                "player_id": source_id(p.get("player_id")), "nick": str(p.get("nick")),
                "country": clean_scalar(p.get("country")),
                "kills": as_number(p.get("kills")), "deaths": as_number(p.get("deaths")),
                "adr": as_number(p.get("adr")), "kast": as_number(p.get("kast")),
                "swing": as_number(p.get("swing")), "rating": as_number(p.get("rating")),
            })
        if players:
            out[side] = players
    return out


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
            score = clean_scalar(item.get("score"))
            if isinstance(score, str) and not re.fullmatch(r"\d+\s*[:-]\s*\d+", score):
                continue  # mapa nierozegrana ("-:-")
            normalized_maps.append({
                "map": clean_scalar(item.get("map")),
                "picked_by": clean_scalar(item.get("picked_by")),
                "winner": clean_scalar(item.get("winner")),
                "score": clean_scalar(item.get("score")),
            })
    hltv_id = source_id(row.get("match_id"))
    when = played_at(row)
    return {
        # HLTV ID, gdy jest w eksporcie (ten sam format co kolektor HLTV: "hltv-<id>"); inaczej odcisk
        "match_id": f"hltv-{hltv_id}" if hltv_id else stable_match_id(row),
        "source": "HLTV (owner-supplied export)",
        "source_match_id": hltv_id, "hltv_url": clean_scalar(row.get("match_url")) or clean_scalar(row.get("url")),
        "team_a": str(team_a), "team_b": str(team_b),
        "team_a_id": source_id(row.get("team_1_id")), "team_b_id": source_id(row.get("team_2_id")),
        "score_team_a": as_number(row.get("score_team_1")),
        "score_team_b": as_number(row.get("score_team_2")),
        "winner": clean_scalar(row.get("winner")),
        "date": iso_date(row.get("date")) or clean_scalar(row.get("date")), "hour": clean_scalar(row.get("hour")),
        "played_at": when,
        "event": clean_scalar(row.get("event")), "event_id": source_id(row.get("event_id")),
        "format": clean_scalar(row.get("mode")), "best_of": best_of(row.get("mode")),
        "forfeit": str(clean_scalar(row.get("forfeit"))).lower() in ("true", "1")
                   or any(m.get("map") == "Default" for m in normalized_maps),
        "maps": normalized_maps, "lineups": normalize_lineups(row.get("lineups")),
        "lan": {"true": True, "false": False}.get(str(clean_scalar(row.get("lan"))).lower()),
        "veto": normalize_veto(row.get("veto")),
        "closing_odds": normalize_closing_odds(row.get("closing_odds")),
        "retrieved_at": retrieved_at,
    }


def normalize_closing_odds(value: Any) -> list[dict[str, Any]]:
    """[{bookmaker, odds_a, odds_b}] from the scraper's closing_odds column (last odds before the start)."""
    raw = parse_cell(value)
    out = []
    for v in raw if isinstance(raw, list) else []:
        if not isinstance(v, dict):
            continue
        try:
            a, b = float(v.get("odds_1")), float(v.get("odds_2"))
        except (TypeError, ValueError):
            continue
        if a > 1 and b > 1:
            out.append({"bookmaker": clean_scalar(v.get("bookmaker")) or "?", "odds_a": a, "odds_b": b})
    return out


def normalize_veto(value: Any) -> list[dict[str, Any]]:
    """[{step, team, action: ban|pick|left, map}] from the scraper's veto column; anything else -> []."""
    raw = parse_cell(value)
    out = []
    for v in raw if isinstance(raw, list) else []:
        if not isinstance(v, dict) or v.get("action") not in ("ban", "pick", "left") or not v.get("map"):
            continue
        out.append({"step": int(v["step"]) if str(v.get("step", "")).isdigit() else None,
                    "team": clean_scalar(v.get("team")), "action": v["action"], "map": str(v["map"])})
    return out


def normalize_team(row: dict[str, Any], retrieved_at: str) -> dict[str, Any] | None:
    name = clean_scalar(row.get("team_name"))
    if not name:
        return None
    raw_rates, player_urls = row.get("map_winrates"), row.get("player_urls")
    map_rates = raw_rates if isinstance(raw_rates, dict) else {}
    if not isinstance(player_urls, list):
        player_urls = []
    return {
        "team_key": "hltv-name-" + slug(name), "source_team_id": source_id(row.get("team_id")), "team_url": clean_scalar(row.get("team_url")) or clean_scalar(row.get("url")), "name": str(name),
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
        "player_key": "hltv-name-" + slug(name), "source_player_id": source_id(row.get("player_id")), "player_url": clean_scalar(row.get("player_url")) or clean_scalar(row.get("url")),
        "name": str(name), "country": clean_scalar(row.get("country")),
        "team": clean_scalar(row.get("team")), "age": as_number(row.get("age")),
        "retrieved_at": retrieved_at,
    }
    for field in ("overall", "opening", "round", "weapon", "ct-side", "t-side"):
        value = row.get(field)
        result[field] = value if isinstance(value, (dict, list)) else None
    return result


def player_form(matches: list[dict[str, Any]], last_n: int = 10) -> list[dict[str, Any]]:
    """Forma gracza z importowanych meczow: wszystkie mecze + ostatnie `last_n`."""
    games: dict[Any, list[tuple[str, str, dict[str, Any]]]] = {}
    for m in matches:
        for side, team in (("team_1", m["team_a"]), ("team_2", m["team_b"])):
            for p in (m.get("lineups") or {}).get(side, []):
                key = p.get("player_id") or "nick-" + slug(p.get("nick"))
                games.setdefault(key, []).append((m.get("played_at") or "", team, p))

    def avg(rows, field):
        vals = [r[field] for r in rows if isinstance(r.get(field), (int, float))]
        return round(sum(vals) / len(vals), 3) if vals else None

    out = []
    for key, items in games.items():
        items.sort(key=lambda x: x[0], reverse=True)
        stats = [p for _, _, p in items]
        recent = stats[:last_n]
        kills = sum(p.get("kills") or 0 for p in stats)
        deaths = sum(p.get("deaths") or 0 for p in stats)
        out.append({
            "player_id": key if isinstance(key, int) else None, "nick": stats[0]["nick"],
            "team": items[0][1], "country": stats[0].get("country"), "matches": len(stats),
            "last_match_at": items[0][0] or None,
            "avg_rating": avg(stats, "rating"), "avg_adr": avg(stats, "adr"), "avg_kast": avg(stats, "kast"),
            "avg_swing": avg(stats, "swing"), "kd": round(kills / deaths, 3) if deaths else None,
            f"last{last_n}_avg_rating": avg(recent, "rating"),
        })
    out.sort(key=lambda r: (-r["matches"], -(r["avg_rating"] or 0)))
    return out


def read_rankings(path: Path) -> list[dict[str, Any]]:
    """ranking_history.csv (date, rank, team_id, team_name, points) -> weekly snapshots, oldest first."""
    snaps: dict[str, list[dict[str, Any]]] = {}
    for row in read_csv(path):
        day = iso_date(row.get("date"))
        rank = as_number(row.get("rank"))
        name = clean_scalar(row.get("team_name"))
        if not day or not isinstance(rank, (int, float)) or not name:
            continue
        snaps.setdefault(day, []).append({"rank": int(rank), "team_id": source_id(row.get("team_id")),
                                          "name": str(name), "points": as_number(row.get("points"))})
    return [{"date": day, "teams": sorted(teams, key=lambda t: t["rank"])} for day, teams in sorted(snaps.items())]


def build_payload(input_dir: Path, retrieved_at: str | None = None) -> dict[str, Any]:
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    matches = [item for row in read_csv(input_dir / "recent_match_data.csv")
               if (item := normalize_match(row, retrieved_at)) is not None]
    teams = [item for row in read_csv(input_dir / "team_data.csv")
             if (item := normalize_team(row, retrieved_at)) is not None]
    players = [item for row in read_csv(input_dir / "player_data.csv")
               if (item := normalize_player(row, retrieved_at)) is not None]
    form = player_form(matches)
    rankings = read_rankings(input_dir / "ranking_history.csv")
    return {
        "schema_version": 3, "project": "CS2EDGE", "source": "HLTV owner-supplied exports",
        "collected_at": retrieved_at, "data_status": "imported_snapshot",
        "match_count": len(matches), "team_count": len(teams), "player_count": len(players),
        "player_form_count": len(form), "ranking_weeks": len(rankings),
        "coverage": {"matches": "recent_match_data.csv", "teams": "team_data.csv",
                     "players": "player_data.csv"},
        "field_coverage": {
            "match_fields": ["teams", "team_ids", "scores", "winner", "date", "hour", "played_at", "event", "event_id",
                             "mode", "best_of", "maps", "map_picker", "map_winner", "map_score", "lineups"],
            "team_fields": ["region", "world_ranking", "valve_ranking", "average_player_age", "current_winstreak", "winrate_3_months", "map_winrates", "coach_url", "player_urls"],
            "player_fields": ["country", "team", "age", "overall", "opening", "round", "weapon", "ct-side", "t-side"],
            "player_form_fields": ["matches", "avg_rating", "avg_adr", "avg_kast", "avg_swing", "kd", "last10_avg_rating"],
        },
        "notes": [
            "This importer only normalizes CSV files supplied by the project owner; it does not contact HLTV.",
            "HLTV IDs (match, team, event, player) are kept when the export provides them; otherwise they stay null. CS2EDGE does not invent provider IDs or cross-provider mappings.",
            "player_form is computed from match lineups (HLTV Rating 3.0 per match), not from HLTV /stats pages.",
            "Imported snapshots are separate from PandaScore fixtures and legacy analytical datasets.",
            "Missing fields remain null; imported values are not automatically treated as current live data.",
        ],
        "matches": matches, "teams": teams, "players": players, "player_form": form, "rankings": rankings,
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
