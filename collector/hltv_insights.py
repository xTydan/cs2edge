"""Site-ready HLTV insights built from data/hltv-data.js (owner-supplied scraper exports).

Output: data/hltv-insights.js -> window.CS2EDGE_HLTV, keyed by the same team keys as data/model.js
(collector.model.team_key), so the front end can join fixtures, Elo teams and HLTV detail.

Contents
- teams:   HLTV profile (ranking, region, profile map win rates), per-map record from scraped matches
           (played/won/rounds/picks), current lineup with player form, last results with map scores
- maps:    map pool usage across all scraped matches and the best teams per map
- players: rating leaderboard (HLTV Rating 3.0 averaged over scraped matches)
Forfeits and unplayed maps are excluded. Nothing here feeds the Elo model (yet).
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from collector.model import read_js_payload, team_key

LOG = logging.getLogger("cs2edge.hltv_insights")
RECENT_KEPT = 10
MIN_PLAYER_MATCHES = 5
MIN_TEAM_MAPS_FOR_TOP = 5


def _score(text: Any) -> tuple[int, int] | None:
    m = re.fullmatch(r"\s*(\d+)\s*[:-]\s*(\d+)\s*", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) else None


def _played(m: dict[str, Any]) -> str:
    return (m.get("played_at") or m.get("date") or "")[:16]


def build_insights(payload: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any]:
    payload = payload or {}
    now = now or datetime.now(timezone.utc)
    matches = [m for m in payload.get("matches", []) or []
               if not m.get("forfeit") and m.get("team_a") and m.get("team_b")]
    matches.sort(key=_played)

    team_maps: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    team_recent: dict[str, list] = defaultdict(list)
    team_names: dict[str, str] = {}
    team_ids: dict[str, int] = {}
    latest_lineup: dict[str, tuple[str, list]] = {}
    map_usage: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    for m in matches:
        ka, kb = team_key(m["team_a"]), team_key(m["team_b"])
        if not ka or not kb or ka == kb:
            continue
        sides = ((ka, m["team_a"], kb, m["team_b"], 0, "team_1", m.get("team_a_id")),
                 (kb, m["team_b"], ka, m["team_a"], 1, "team_2", m.get("team_b_id")))
        maps_txt = []
        for mp in m.get("maps", []) or []:
            sc = _score(mp.get("score"))
            name = mp.get("map")
            if not sc or not name or name == "Default":
                continue
            maps_txt.append(f"{name} {sc[0]}:{sc[1]}")
            u = map_usage[name]
            u["played"] += 1
            u["rounds"] += sc[0] + sc[1]
            u["overtime"] += max(sc) > 13
            picked = mp.get("picked_by")
            if picked in (m["team_a"], m["team_b"]):
                u["picks"] += 1
            else:
                u["deciders"] += 1
            for key, name_self, _, _, idx, _, _ in sides:
                rec = team_maps[key][name]
                own, opp = sc[idx], sc[1 - idx]
                won = mp.get("winner") == name_self if mp.get("winner") in (m["team_a"], m["team_b"]) else own > opp
                rec["played"] += 1
                rec["won"] += won
                rec["rounds_for"] += own
                rec["rounds_against"] += opp
                if picked == name_self:
                    rec["picked"] += 1
                    rec["picked_won"] += won
                elif picked in (m["team_a"], m["team_b"]):
                    rec["opp_picked"] += 1
                    rec["opp_picked_won"] += won
        sa, sb = m.get("score_team_a"), m.get("score_team_b")
        for key, name_self, _, opp_name, idx, side, tid in sides:
            team_names[key] = name_self
            if isinstance(tid, int):
                team_ids[key] = tid
            own, opp = (sa, sb) if idx == 0 else (sb, sa)
            won = m.get("winner") == name_self if m.get("winner") else (own or 0) > (opp or 0)
            team_recent[key].append([_played(m)[:10], opp_name, "W" if won else "L",
                                     f"{own}-{opp}" if own is not None and opp is not None else None,
                                     m.get("event"), ", ".join(maps_txt) or None, m.get("hltv_url")])
            lineup = (m.get("lineups") or {}).get(side)
            if lineup:
                latest_lineup[key] = (_played(m), lineup)

    form_by_id = {p["player_id"]: p for p in payload.get("player_form", []) or [] if p.get("player_id")}
    profiles = {}
    for t in payload.get("teams", []) or []:
        k = team_key(t.get("name"))
        if k:
            profiles[k] = t

    teams: dict[str, Any] = {}
    for key in set(team_recent) | set(profiles):
        prof = profiles.get(key) or {}
        recs = team_recent.get(key, [])
        if not prof and len(recs) < 2:
            continue
        maps = {}
        for name, r in sorted(team_maps.get(key, {}).items(), key=lambda x: -x[1]["played"]):
            maps[name] = {k_: int(v) for k_, v in r.items()}
        roster = []
        if key in latest_lineup:
            for p in latest_lineup[key][1]:
                f = form_by_id.get(p.get("player_id")) or {}
                roster.append({
                    "player_id": p.get("player_id"), "nick": p.get("nick"), "country": p.get("country"),
                    "matches": f.get("matches"), "avg_rating": f.get("avg_rating"),
                    "last10_avg_rating": f.get("last10_avg_rating"), "avg_adr": f.get("avg_adr"),
                    "avg_kast": f.get("avg_kast"), "kd": f.get("kd"), "last_match_rating": _num(p.get("rating")),
                })
        ratings = [r["last10_avg_rating"] for r in roster if isinstance(r.get("last10_avg_rating"), (int, float))]
        teams[key] = {
            "name": prof.get("name") or team_names.get(key),
            "hltv_id": prof.get("source_team_id") or team_ids.get(key),
            "hltv_url": prof.get("team_url"),
            "world_ranking": prof.get("world_ranking"), "valve_ranking": prof.get("valve_ranking"),
            "region": prof.get("region"), "winrate_3m": prof.get("winrate"),
            "current_winstreak": prof.get("current_winstreak"), "average_player_age": prof.get("average_player_age"),
            "profile_map_winrates": prof.get("map_winrates") or {},
            "matches": len(recs), "wins": sum(r[2] == "W" for r in recs),
            "maps": maps,
            "roster": roster, "roster_as_of": latest_lineup[key][0][:10] if key in latest_lineup else None,
            "roster_avg_rating": round(sum(ratings) / len(ratings), 3) if ratings else None,
            "recent": recs[-RECENT_KEPT:][::-1],
        }

    map_rows = []
    for name, u in sorted(map_usage.items(), key=lambda x: -x[1]["played"]):
        best = []
        for key, t in teams.items():
            r = t["maps"].get(name)
            if r and r["played"] >= MIN_TEAM_MAPS_FOR_TOP:
                best.append({"key": key, "name": t["name"], "played": r["played"], "won": r["won"],
                             "winrate": round(r["won"] / r["played"], 3)})
        best.sort(key=lambda x: (-x["winrate"], -x["played"]))
        map_rows.append({"map": name, "played": int(u["played"]), "picks": int(u["picks"]), "deciders": int(u["deciders"]),
                         "avg_rounds": round(u["rounds"] / u["played"], 1), "overtime_pct": round(u["overtime"] / u["played"], 3),
                         "top_teams": best[:5]})

    players = []
    for p in payload.get("player_form", []) or []:
        if (p.get("matches") or 0) >= MIN_PLAYER_MATCHES and isinstance(p.get("avg_rating"), (int, float)):
            players.append({**{k: p.get(k) for k in ("player_id", "nick", "team", "country", "matches", "avg_rating",
                                                      "last10_avg_rating", "avg_adr", "avg_kast", "kd", "last_match_at")},
                            "team_key": team_key(p.get("team"))})
    players.sort(key=lambda p: -p["avg_rating"])

    played = [_played(m) for m in matches]
    return {
        "schema_version": 1, "project": "CS2EDGE", "source": "HLTV (owner-supplied scraper exports)",
        "generated_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "collected_at": payload.get("collected_at"),
        "match_count": len(matches), "forfeits_excluded": len(payload.get("matches", []) or []) - len(matches),
        "first_match": played[0] if played else None, "last_match": played[-1] if played else None,
        "params": {"recent_kept": RECENT_KEPT, "min_player_matches": MIN_PLAYER_MATCHES,
                   "min_team_maps_for_top": MIN_TEAM_MAPS_FOR_TOP},
        "teams": teams, "maps": map_rows, "players": players[:150],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build site-ready HLTV insights for CS2EDGE.")
    parser.add_argument("--input", type=Path, default=Path("data/hltv-data.js"))
    parser.add_argument("--output", type=Path, default=Path("data/hltv-insights.js"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    data = build_insights(read_js_payload(args.input))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("window.CS2EDGE_HLTV = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
                           encoding="utf-8")
    LOG.info("HLTV insights: %s matches, %s teams, %s maps, %s players -> %s", data["match_count"], len(data["teams"]),
             len(data["maps"]), len(data["players"]), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
