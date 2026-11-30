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
LOG = logging.getLogger("cs2edge.map_pool_collector")


class MapPoolCollectionError(RuntimeError):
    """Raised when matchup map-pool data cannot be trusted or fetched."""


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _integer(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number.is_integer() else None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _veto_value(team: dict[str, Any], field: str) -> float | None:
    veto = team.get("veto")
    return _number(veto.get(field)) if isinstance(veto, dict) else None


def _wilson_interval(wins: int, played: int, z: float = 1.96) -> tuple[float, float]:
    """Return a two-sided 95% Wilson interval for a binomial win rate."""
    if played <= 0:
        raise ValueError("played must be positive")
    p = wins / played
    z2 = z * z
    denominator = 1.0 + z2 / played
    center = (p + z2 / (2.0 * played)) / denominator
    margin = z * ((p * (1.0 - p) / played + z2 / (4.0 * played * played)) ** 0.5) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def assess_map_advantage(team: dict[str, Any], opponent: dict[str, Any]) -> dict[str, Any]:
    """Experimental descriptive index; it is not opponent-adjusted or predictive."""
    def values(side: dict[str, Any]):
        played = _integer(side.get("played"))
        wins = _integer(side.get("wins"))
        avg_round_diff = _number(side.get("avgRoundDiff"))
        if played is None or wins is None or played <= 0 or wins < 0 or wins > played:
            return None
        low, high = _wilson_interval(wins, played)
        return {
            "played": played,
            "smoothed_win_rate": (wins + 4.0) / (played + 8.0),
            "avg_round_diff": avg_round_diff,
            "shrunk_round_diff": (
                avg_round_diff * played / (played + 5.0)
                if avg_round_diff is not None else None
            ),
            "wilson_95_pct": [round(low * 100.0, 1), round(high * 100.0, 1)],
        }

    a, b = values(team), values(opponent)
    if a is None or b is None:
        return {
            "version": "experimental_2", "score": None, "edge": None,
            "confidence": "insufficient", "status": "insufficient_data",
            "reason": "Valid played-map and win counts are required for both teams.",
        }
    n = min(a["played"], b["played"])
    if n < 5:
        return {
            "version": "experimental_2", "score": None, "edge": None,
            "confidence": "insufficient", "status": "insufficient_sample",
            "reason": "At least 5 maps per team are required.",
        }

    win_diff = a["smoothed_win_rate"] - b["smoothed_win_rate"]
    round_available = a["shrunk_round_diff"] is not None and b["shrunk_round_diff"] is not None
    if round_available:
        round_diff = max(-1.0, min(
            1.0, (a["shrunk_round_diff"] - b["shrunk_round_diff"]) / 8.0
        ))
        score = round(100.0 * (0.70 * win_diff + 0.30 * round_diff), 1)
        basis = "win_rate_and_round_differential"
    else:
        round_diff = None
        score = round(100.0 * win_diff, 1)
        basis = "win_rate_only"
    interval_width = (
        (a["wilson_95_pct"][1] - a["wilson_95_pct"][0]) +
        (b["wilson_95_pct"][1] - b["wilson_95_pct"][0])
    ) / 100.0
    confidence = (
        "high" if n >= 20 and interval_width <= 0.65
        else "medium" if n >= 10 and interval_width <= 0.95
        else "low"
    )
    edge = "team" if score >= 8 else "opponent" if score <= -8 else "even"
    reason = (
        "Experimental descriptive index. Wilson intervals describe uncertainty in observed win rates; "
        "the score is not opponent-adjusted and is not a match prediction."
    )
    if not round_available:
        reason += " Average round differential was unavailable for at least one team, so the score uses win rates only."
    return {
        "version": "experimental_2",
        "score": score,
        "edge": edge,
        "confidence": confidence,
        "status": "calculated",
        "basis": basis,
        "components": {
            "smoothed_win_rate_diff_pct_points": round(win_diff * 100.0, 1),
            "shrunk_avg_round_diff_diff": (
                round(a["shrunk_round_diff"] - b["shrunk_round_diff"], 2)
                if round_available else None
            ),
            "team_win_rate_wilson_95_pct": a["wilson_95_pct"],
            "opponent_win_rate_wilson_95_pct": b["wilson_95_pct"],
            "combined_wilson_interval_width": round(interval_width, 3),
        },
        "reason": reason,
    }

def normalize_map_row(row: dict[str, Any]) -> dict[str, Any]:
    """Keep source measurements and sample sizes; never turn missing data into zero."""
    team = row.get("team") if isinstance(row.get("team"), dict) else {}
    opponent = row.get("opponent") if isinstance(row.get("opponent"), dict) else {}
    h2h = row.get("headToHead") if isinstance(row.get("headToHead"), dict) else {}
    edge = row.get("edge") if isinstance(row.get("edge"), dict) else {}

    def side_stats(side: dict[str, Any]) -> dict[str, Any]:
        return {
            "played": _integer(side.get("played")),
            "wins": _integer(side.get("wins")),
            "losses": _integer(side.get("losses")),
            "win_rate_pct": _number(side.get("winRate")),
            "round_diff": _integer(side.get("roundDiff")),
            "avg_round_diff": _number(side.get("avgRoundDiff")),
            "sample": _text(side.get("sample")),
            "last_played_at": _text(side.get("lastPlayedAt")),
            "pick_rate_pct": _veto_value(side, "pickRate"),
            "ban_rate_pct": _veto_value(side, "banRate"),
            "veto_sample_matches": _integer((side.get("veto") or {}).get("matches"))
                if isinstance(side.get("veto"), dict) else None,
        }

    objective = row.get("objectiveStats")
    return {
        "map": _text(row.get("mapNameCanonical") or row.get("mapName")),
        "map_slug": _text(row.get("mapSlug")),
        "in_current_pool": row.get("inPool") if isinstance(row.get("inPool"), bool) else None,
        "pool_status": _text(row.get("poolStatus")),
        "team": side_stats(team),
        "opponent": side_stats(opponent),
        "head_to_head": {
            "played": _integer(h2h.get("played")),
            "team_wins": _integer(h2h.get("teamWins")),
            "opponent_wins": _integer(h2h.get("opponentWins")),
            "sample": _text(h2h.get("sample")),
        },
        "provider_edge": {
            "edge": _text(edge.get("edge")),
            "basis": _text(edge.get("basis")),
            "win_rate_diff_pct_points": _number(edge.get("winRateDiff")),
            "avg_round_diff_diff": _number(edge.get("avgRoundDiffDiff")),
            "summary": _text(edge.get("summary")),
        },
        "cs2edge_assessment": assess_map_advantage(team, opponent),
        "objective_data_available": (
            objective.get("dataAvailable")
            if isinstance(objective, dict) and isinstance(objective.get("dataAvailable"), bool)
            else None
        ),
    }


def normalize_matchup(match: dict[str, Any], payload: dict[str, Any], retrieved_at: str) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("maps"), list):
        raise MapPoolCollectionError("Cito map-pool response is missing its data.maps array.")
    maps = [normalize_map_row(row) for row in data["maps"] if isinstance(row, dict)]
    maps = [row for row in maps if row["map"]]
    pool = data.get("pool") if isinstance(data.get("pool"), dict) else {}
    return {
        "match_id": _text(match.get("match_id") or match.get("id")),
        "team_a_id": _text(match.get("team_a_id") or match.get("team1Id")),
        "team_b_id": _text(match.get("team_b_id") or match.get("team2Id")),
        "team_a": _text(match.get("team_a") or match.get("team1Name")),
        "team_b": _text(match.get("team_b") or match.get("team2Name")),
        "event": _text(match.get("event") or match.get("eventName")),
        "starts_at_utc": _text(match.get("starts_at_utc") or match.get("startsAt")),
        "source": "Cito API",
        "source_endpoint": "/api/v1/cs2/teams/{teamA}/map-pool/vs/{teamB}",
        "retrieved_at": retrieved_at,
        "window": data.get("window") if isinstance(data.get("window"), dict) else None,
        "sample": data.get("sample") if isinstance(data.get("sample"), dict) else None,
        "current_pool": pool.get("current") if isinstance(pool.get("current"), list) else None,
        "maps": maps,
        "data_available": bool(maps),
        "provider_data_quality": _text(data.get("dataQuality")),
    }


class CitoClient:
    def __init__(self, api_key: str, timeout: int = 25, session: requests.Session | None = None):
        if not api_key or not api_key.strip():
            raise MapPoolCollectionError("CITO_API_KEY is missing.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "x-api-key": api_key.strip(),
            "Accept": "application/json",
            "User-Agent": "CS2EDGE-map-pool-collector/0.1 (+https://github.com/xTydan/cs2edge)",
        })
        self.timeout = timeout

    def get_map_pool_comparison(self, team_a_id: str, team_b_id: str, days: int = 90) -> dict[str, Any]:
        if not team_a_id or not team_b_id or team_a_id == team_b_id:
            raise MapPoolCollectionError("A matchup requires two distinct, known team IDs.")
        path = (
            f"/cs2/teams/{quote(team_a_id, safe='')}/map-pool/vs/"
            f"{quote(team_b_id, safe='')}"
        )
        try:
            response = self.session.get(
                API_ROOT + path, params={"days": days, "pool": "current"}, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise MapPoolCollectionError(f"Could not reach Cito API: {exc}") from exc

        if response.status_code == 401:
            raise MapPoolCollectionError("Cito rejected CITO_API_KEY (HTTP 401).")
        if response.status_code == 403:
            raise MapPoolCollectionError("Cito denied this endpoint for the current API plan (HTTP 403).")
        if response.status_code == 404:
            raise MapPoolCollectionError("Cito could not resolve one of the team IDs (HTTP 404).")
        if response.status_code == 429:
            raise MapPoolCollectionError(
                "Cito rate limit or monthly quota reached (HTTP 429); collector stopped without retrying."
            )
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise MapPoolCollectionError(f"Invalid Cito response: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise MapPoolCollectionError("Cito returned an unsuccessful or malformed response.")
        return payload


def load_matches(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".js":
        match = re.search(r"window\.CS2EDGE_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
        if not match:
            raise MapPoolCollectionError("Could not find window.CS2EDGE_DATA object in the JS file.")
        raw = match.group(1)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MapPoolCollectionError(f"Input file is not valid JSON/CS2EDGE data: {exc}") from exc
    matches = payload.get("matches") if isinstance(payload, dict) else None
    if not isinstance(matches, list):
        raise MapPoolCollectionError("Input payload does not contain a matches array.")
    return [item for item in matches if isinstance(item, dict)]


def load_existing_matchups(path: Path | None) -> list[dict[str, Any]]:
    """Load previously published comparisons so manual runs enrich rather than replace them."""
    if path is None or not path.exists():
        return []
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".js":
        match = re.search(
            r"window\\.CS2EDGE_MAP_POOL_DATA\\s*=\\s*(\\{.*\\})\\s*;?\\s*$",
            raw,
            re.DOTALL,
        )
        if not match:
            raise MapPoolCollectionError("Could not find window.CS2EDGE_MAP_POOL_DATA object in existing JS file.")
        raw = match.group(1)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MapPoolCollectionError(f"Existing map-pool data is not valid JSON/JS: {exc}") from exc
    matchups = payload.get("matchups") if isinstance(payload, dict) else None
    if not isinstance(matchups, list):
        raise MapPoolCollectionError("Existing map-pool payload does not contain a matchups array.")
    return [item for item in matchups if isinstance(item, dict)]


def collect(matches: list[dict[str, Any]], client: CitoClient, max_matchups: int, pause_seconds: float, existing_matchups: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    output: list[dict[str, Any]] = []
    existing = list(existing_matchups or [])
    existing_ids = {
        str(item.get("match_id")).strip()
        for item in existing
        if item.get("match_id") is not None and str(item.get("match_id")).strip()
    }
    seen_match_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    eligible = 0
    attempted = 0

    for match in matches:
        team_a_id = _text(match.get("team_a_id") or match.get("team1Id"))
        team_b_id = _text(match.get("team_b_id") or match.get("team2Id"))
        if not team_a_id or not team_b_id or team_a_id == team_b_id:
            continue
        match_id = _text(match.get("match_id") or match.get("id"))
        pair = tuple(sorted((team_a_id, team_b_id)))
        if match_id and (match_id in existing_ids or match_id in seen_match_ids):
            continue
        if not match_id and pair in seen_pairs:
            continue
        if match_id:
            seen_match_ids.add(match_id)
        seen_pairs.add(pair)
        eligible += 1
        if attempted >= max_matchups:
            continue
        attempted += 1
        try:
            raw = client.get_map_pool_comparison(team_a_id, team_b_id)
            output.append(normalize_matchup(match, raw, collected_at))
            LOG.info("Collected map-pool comparison: %s vs %s", match.get("team_a") or team_a_id, match.get("team_b") or team_b_id)
        except MapPoolCollectionError as exc:
            LOG.error("Match %s skipped: %s", match.get("match_id") or match.get("id") or "unknown", exc)
            if "quota" in str(exc).lower() or "rate limit" in str(exc).lower():
                raise
        if pause_seconds > 0 and attempted < max_matchups:
            time.sleep(pause_seconds)

    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "data_status": "map_pool_comparison_only",
        "source": "Cito API",
        "collected_at": collected_at,
        "lookback_days": 90,
        "requested_matchups": min(eligible, max_matchups),
        "attempted_matchups": attempted,
        "eligible_matchups": eligible,
        "newly_collected_matchups": len(output),
        "existing_matchups": len(existing),
        "collected_matchups": len(existing) + len(output),
        "notes": [
            "Map-pool comparisons are source data, not CS2EDGE predictions.",
            "Provider edge fields remain separate from the experimental CS2EDGE map advantage index.",
            "Experimental index v2: 70% shrunk win-rate difference and 30% shrunk average round-differential difference when both are available; otherwise win-rate-only. Requires at least 5 maps per team; Wilson 95% intervals inform confidence.",
            "The experimental index is descriptive, not opponent-adjusted and not a match prediction; veto and H2H are context only.",
            "Missing statistics remain null; unavailable data is never converted to zero.",
            "The comparison window is 90 days and is restricted to the current Active Duty pool.",
        ],
        "matchups": existing + output,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect Cito map-pool comparisons for upcoming CS2 matches.")
    parser.add_argument("--input", default="matches-data.js", help="Upcoming matches JSON or matches-data.js")
    parser.add_argument("--output", default="data/map-pool-comparisons.json")
    parser.add_argument("--existing", default=None, help="Previously published map-pool JSON or JS payload to preserve and deduplicate.")
    parser.add_argument("--max-matchups", type=int, default=2, help="Hard cap on API calls; default 2.")
    parser.add_argument("--pause", type=float, default=1.0, help="Seconds between API calls.")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    if args.max_matchups < 1 or args.max_matchups > 2:
        LOG.error("--max-matchups must be between 1 and 2 (temporary quota-saving cap).")
        return 2
    if args.pause < 0:
        LOG.error("--pause cannot be negative.")
        return 2

    try:
        matches = load_matches(Path(args.input))
        existing = load_existing_matchups(Path(args.existing) if args.existing else None)
        client = CitoClient(os.environ.get("CITO_API_KEY", ""), timeout=args.timeout)
        payload = collect(matches, client, args.max_matchups, args.pause, existing)
    except (OSError, MapPoolCollectionError) as exc:
        LOG.error("%s", exc)
        return 2

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + "\n",
        encoding="utf-8",
    )
    LOG.info(
        "Saved %s/%s matchup comparisons to %s",
        payload["collected_matchups"], payload["eligible_matchups"], output_path,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
