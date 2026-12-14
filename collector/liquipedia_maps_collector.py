"""Collect played CS2 maps (with CT/T half scores) from Liquipedia's free MediaWiki API.

Liquipedia is reachable from datacenter IPs (GitHub Actions) without Cloudflare
challenges, needs no API key, and stores every played map with side-split rounds
plus the HLTV match ID. The collector follows Liquipedia's API terms of use:
a descriptive User-Agent, gzip, >=2 s between queries and >=30 s between
``action=parse`` / ``action=expandtemplates`` requests.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import unquote

import requests

API_URL = "https://liquipedia.net/counterstrike/api.php"
USER_AGENT = "CS2EDGE-map-collector/1.0 (+https://github.com/xTydan/cs2edge)"
LOG = logging.getLogger("cs2edge.liquipedia")

QUERY_INTERVAL = 2.2
PARSE_INTERVAL = 31.0
TITLES_PER_QUERY = 50
DEFAULT_TIERS = ("S-Tier", "A-Tier")
TIER_ALIASES = {"1": "S-Tier", "2": "A-Tier", "3": "B-Tier", "4": "C-Tier", "5": "D-Tier"}

TIMEZONE_OFFSETS = {
    "UTC": 0, "GMT": 0, "WET": 0, "BST": 1, "WEST": 1, "CET": 1, "CEST": 2,
    "EET": 2, "EEST": 3, "MSK": 3, "GST": 4, "IST": 5.5, "ICT": 7, "WIB": 7,
    "SGT": 8, "CST": 8, "HKT": 8, "PHT": 8, "AWST": 8, "KST": 9, "JST": 9,
    "AEST": 10, "AEDT": 11, "NZDT": 13, "BRT": -3, "ART": -3, "EST": -5,
    "EDT": -4, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7, "SAST": 2,
}


class LiquipediaError(RuntimeError):
    """Raised when Liquipedia data cannot be collected safely."""


# --------------------------------------------------------------------------- wikitext parsing

def _split_top_level(body: str) -> list[str]:
    parts, depth_curly, depth_square, start, i = [], 0, 0, 0, 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "{{":
            depth_curly += 1
            i += 2
            continue
        if two == "}}" and depth_curly:
            depth_curly -= 1
            i += 2
            continue
        if two == "[[":
            depth_square += 1
            i += 2
            continue
        if two == "]]" and depth_square:
            depth_square -= 1
            i += 2
            continue
        if body[i] == "|" and depth_curly == 0 and depth_square == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    parts.append(body[start:])
    return parts


def find_templates(text: str, name: str) -> list[str]:
    """Return the inner body of every ``{{name ...}}`` template, honoring nesting."""
    pattern = re.compile(r"\{\{\s*" + re.escape(name) + r"\s*(?=[|}\n])", re.IGNORECASE)
    bodies: list[str] = []
    for match in pattern.finditer(text):
        depth, i = 0, match.start()
        while i < len(text):
            if text.startswith("{{", i):
                depth += 1
                i += 2
            elif text.startswith("}}", i):
                depth -= 1
                i += 2
                if depth == 0:
                    bodies.append(text[match.end():i - 2])
                    break
            else:
                i += 1
    return bodies


def parse_params(body: str) -> dict[str, str]:
    params: dict[str, str] = {}
    positional = 0
    for part in _split_top_level(body):
        if not part.strip():
            continue
        if "=" in part and re.match(r"^\s*[\w ]+\s*=", part):
            key, value = part.split("=", 1)
            params[key.strip().lower()] = value.strip()
        else:
            positional += 1
            params[str(positional)] = part.strip()
    return params


def _strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def opponent_code(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    inner = find_templates(raw, "TeamOpponent")
    if inner:
        params = parse_params(inner[0])
        code = params.get("1") or params.get("template") or params.get("name")
        return code.strip().lower() if code else None
    if raw.startswith("{{"):
        return None
    return raw.lower() or None


def parse_match_date(raw: str | None) -> str | None:
    if not raw:
        return None
    tz_match = re.search(r"\{\{\s*Abbr/([A-Za-z]+)\s*\}\}", raw)
    offset = TIMEZONE_OFFSETS.get(tz_match.group(1).upper(), None) if tz_match else 0
    cleaned = re.sub(r"\{\{.*?\}\}", "", raw).strip()
    for fmt in ("%B %d, %Y - %H:%M", "%B %d, %Y - %H:%M:%S", "%Y-%m-%d - %H:%M", "%Y-%m-%d %H:%M", "%B %d, %Y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
        if offset is None:
            return None
        return (parsed - timedelta(hours=offset)).replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
    return None


def parse_map(body: str) -> dict[str, Any] | None:
    params = parse_params(body)
    map_name = (params.get("map") or "").strip()
    finished = (params.get("finished") or "").strip().lower()
    if not map_name or finished == "skip":
        return None

    halves = {key: _int(params.get(key)) for key in ("t1t", "t1ct", "t2t", "t2ct")}
    if any(value is None for value in halves.values()):
        # Some events only record final map scores.
        score1, score2 = _int(params.get("score1")), _int(params.get("score2"))
        if score1 is None or score2 is None:
            return None
        halves = {key: None for key in halves}
        ot1 = ot2 = 0
        overtime_periods = 0
    else:
        ot1 = ot2 = 0
        overtime_periods = 0
        n = 1
        while any(params.get(f"o{n}{k}") for k in ("t1t", "t1ct", "t2t", "t2ct")):
            overtime_periods += 1
            ot1 += (_int(params.get(f"o{n}t1t")) or 0) + (_int(params.get(f"o{n}t1ct")) or 0)
            ot2 += (_int(params.get(f"o{n}t2t")) or 0) + (_int(params.get(f"o{n}t2ct")) or 0)
            n += 1
        score1 = halves["t1t"] + halves["t1ct"] + ot1
        score2 = halves["t2t"] + halves["t2ct"] + ot2

    if score1 == score2 == 0:
        return None
    first_side = (params.get("t1firstside") or "").strip().lower() or None
    stats_id = _int(params.get("stats"))
    return {
        "map": map_name,
        "team_a_score": score1,
        "team_b_score": score2,
        "winner": "a" if score1 > score2 else "b" if score2 > score1 else None,
        "team_a_first_side": first_side if first_side in ("ct", "t") else None,
        "team_a_t_rounds": halves["t1t"],
        "team_a_ct_rounds": halves["t1ct"],
        "team_b_t_rounds": halves["t2t"],
        "team_b_ct_rounds": halves["t2ct"],
        "overtime_periods": overtime_periods,
        "team_a_overtime_rounds": ot1 if overtime_periods else 0,
        "team_b_overtime_rounds": ot2 if overtime_periods else 0,
        "hltv_mapstats_id": stats_id,
    }


def parse_page_matches(title: str, wikitext: str, tier: str | None, event_name: str | None) -> list[dict[str, Any]]:
    text = _strip_comments(wikitext)
    results: list[dict[str, Any]] = []
    for body in find_templates(text, "Match"):
        params = parse_params(body)
        code_a = opponent_code(params.get("opponent1"))
        code_b = opponent_code(params.get("opponent2"))
        if not code_a or not code_b:
            continue
        maps: list[dict[str, Any]] = []
        n = 1
        while f"map{n}" in params:
            map_bodies = find_templates(params[f"map{n}"], "Map")
            parsed = parse_map(map_bodies[0]) if map_bodies else None
            if parsed:
                parsed["map_number"] = n
                maps.append(parsed)
            n += 1
        if not maps:
            continue
        hltv_id = _int(params.get("hltv"))
        played_at = parse_match_date(params.get("date"))
        wins_a = sum(1 for m in maps if m["winner"] == "a")
        wins_b = sum(1 for m in maps if m["winner"] == "b")
        if hltv_id:
            match_id = f"hltv-{hltv_id}"
        else:
            digest = hashlib.sha1(f"{title}|{code_a}|{code_b}|{params.get('date', '')}".encode()).hexdigest()[:12]
            match_id = f"liquipedia-{digest}"
        results.append({
            "match_id": match_id,
            "hltv_match_id": hltv_id,
            "hltv_url": f"https://www.hltv.org/matches/{hltv_id}/-" if hltv_id else None,
            "source": "Liquipedia",
            "source_page": title,
            "source_url": "https://liquipedia.net/counterstrike/" + title.replace(" ", "_"),
            "event": event_name,
            "event_tier": tier,
            "played_at_utc": played_at,
            "date_raw": re.sub(r"\{\{\s*Abbr/([A-Za-z]+)\s*\}\}", r"\1", params.get("date", "")).strip() or None,
            "team_a_code": code_a,
            "team_b_code": code_b,
            "team_a": None,
            "team_b": None,
            "team_a_maps_won": wins_a,
            "team_b_maps_won": wins_b,
            "winner": "a" if wins_a > wins_b else "b" if wins_b > wins_a else None,
            "finished": (params.get("finished") or "").strip().lower() == "true",
            "maps": maps,
        })
    return results


def page_tier(wikitext: str) -> str | None:
    match = re.search(r"\|\s*liquipediatier\s*=\s*([^\n|}]+)", wikitext)
    if not match:
        return None
    value = match.group(1).strip()
    return TIER_ALIASES.get(value, value)


def page_event_name(wikitext: str) -> str | None:
    match = re.search(r"\|\s*name\s*=\s*([^\n|}]+)", wikitext)
    return match.group(1).strip() if match else None


def discover_tournament_titles(matches_html: str) -> list[str]:
    links = re.findall(r'match-ticker-card-tournament-name"><a href="/counterstrike/([^"#?]+)', matches_html)
    seen: dict[str, None] = {}
    for link in links:
        title = unquote(html.unescape(link)).replace("_", " ").strip("/")
        if title:
            seen[title] = None
    return list(seen)


def ancestors(title: str) -> list[str]:
    parts = title.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


# --------------------------------------------------------------------------- HTTP client

class LiquipediaClient:
    def __init__(self, session: requests.Session | None = None, timeout: int = 30,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
        self.timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._last_query = -1e9
        self._last_parse = -1e9
        self.request_count = 0

    def _wait(self, heavy: bool) -> None:
        now = self._clock()
        last = self._last_parse if heavy else self._last_query
        interval = PARSE_INTERVAL if heavy else QUERY_INTERVAL
        delay = last + interval - now
        if delay > 0:
            self._sleep(delay)
        stamp = self._clock()
        if heavy:
            self._last_parse = stamp
        self._last_query = stamp

    def _request(self, params: dict[str, Any], heavy: bool = False, data: dict[str, Any] | None = None) -> dict[str, Any]:
        self._wait(heavy)
        params = {**params, "format": "json", "formatversion": "2"}
        self.request_count += 1
        try:
            if data is not None:
                response = self.session.post(API_URL, params=params, data=data, timeout=self.timeout)
            else:
                response = self.session.get(API_URL, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise LiquipediaError(f"Could not reach Liquipedia: {type(exc).__name__}") from exc
        if response.status_code == 429:
            raise LiquipediaError("Liquipedia rate limit reached (HTTP 429). Stopping without retry.")
        if response.status_code >= 400:
            raise LiquipediaError(f"Liquipedia returned HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise LiquipediaError("Liquipedia returned invalid JSON.") from exc
        if "error" in payload:
            raise LiquipediaError(f"Liquipedia API error: {payload['error'].get('info', payload['error'])}")
        return payload

    def matches_page_html(self) -> str:
        payload = self._request({"action": "parse", "page": "Liquipedia:Matches", "prop": "text"}, heavy=True)
        text = payload.get("parse", {}).get("text")
        return text.get("*", "") if isinstance(text, dict) else (text or "")

    def wikitext(self, titles: Iterable[str]) -> dict[str, str]:
        titles = list(dict.fromkeys(titles))
        result: dict[str, str] = {}
        for i in range(0, len(titles), TITLES_PER_QUERY):
            chunk = titles[i:i + TITLES_PER_QUERY]
            payload = self._request({
                "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
                "redirects": "1", "titles": "|".join(chunk),
            })
            query = payload.get("query", {})
            redirect_map = {r["to"]: r["from"] for r in query.get("redirects", [])}
            normalized = {n["to"]: n["from"] for n in query.get("normalized", [])}
            for page in query.get("pages", []):
                revisions = page.get("revisions") or []
                if page.get("missing") or not revisions:
                    continue
                content = revisions[0].get("slots", {}).get("main", {}).get("content")
                if content is None:
                    continue
                title = page["title"]
                result[title] = content
                original = redirect_map.get(title)
                if original:
                    result[normalized.get(original, original)] = content
        return result

    def subpages(self, root: str) -> list[str]:
        payload = self._request({"action": "query", "list": "allpages", "apprefix": root + "/", "aplimit": "100"})
        return [p["title"] for p in payload.get("query", {}).get("allpages", [])]

    def team_names(self, codes: Iterable[str]) -> dict[str, str]:
        codes = sorted({c for c in codes if c and re.fullmatch(r"[\w .'&+-]+", c)})
        if not codes:
            return {}
        text = "".join(f"<cs2edge>{{{{Team|{code}}}}}</cs2edge>" for code in codes)
        payload = self._request({"action": "expandtemplates", "prop": "wikitext"}, heavy=True, data={"text": text})
        expanded = payload.get("expandtemplates", {}).get("wikitext", "")
        return parse_team_names(codes, expanded)


def parse_team_names(codes: list[str], expanded: str) -> dict[str, str]:
    blocks = re.findall(r"<cs2edge>(.*?)</cs2edge>", expanded, re.S)
    resolved: dict[str, str] = {}
    for code, block in zip(codes, blocks):
        name = None
        highlight = re.search(r'data-highlighting-class="([^"]+)"', block)
        if highlight:
            name = highlight.group(1)
        else:
            link = re.search(r'team-template-text">\[\[(?:[^\]|]*\|)?([^\]]+)\]\]', block)
            name = link.group(1) if link else None
        name = html.unescape(name).strip() if name else None
        if name and name.lower() not in ("tbd", "tba"):
            resolved[code] = name
    return resolved


# --------------------------------------------------------------------------- aggregation

def team_map_stats(matches: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for match in matches:
        for side, other in (("a", "b"), ("b", "a")):
            team = match.get(f"team_{side}") or match.get(f"team_{side}_code")
            if not team:
                continue
            for game in match["maps"]:
                row = stats[team].setdefault(game["map"], {
                    "played": 0, "wins": 0, "rounds_won": 0, "rounds_lost": 0,
                    "ct_rounds_won": 0, "ct_rounds_played": 0, "t_rounds_won": 0, "t_rounds_played": 0,
                    "last_played_utc": None,
                })
                row["played"] += 1
                row["wins"] += 1 if game["winner"] == side else 0
                row["rounds_won"] += game[f"team_{side}_score"]
                row["rounds_lost"] += game[f"team_{other}_score"]
                ct_won, t_won = game.get(f"team_{side}_ct_rounds"), game.get(f"team_{side}_t_rounds")
                opp_ct, opp_t = game.get(f"team_{other}_ct_rounds"), game.get(f"team_{other}_t_rounds")
                if None not in (ct_won, t_won, opp_ct, opp_t):
                    row["ct_rounds_won"] += ct_won
                    row["ct_rounds_played"] += ct_won + opp_t
                    row["t_rounds_won"] += t_won
                    row["t_rounds_played"] += t_won + opp_ct
                played = match.get("played_at_utc")
                if played and (row["last_played_utc"] is None or played > row["last_played_utc"]):
                    row["last_played_utc"] = played
    output: dict[str, dict[str, Any]] = {}
    for team, maps in sorted(stats.items(), key=lambda item: item[0].lower()):
        team_rows = {}
        for map_name, row in sorted(maps.items(), key=lambda item: (-item[1]["played"], item[0])):
            row["win_rate"] = round(row["wins"] / row["played"], 3) if row["played"] else None
            row["ct_round_win_rate"] = round(row["ct_rounds_won"] / row["ct_rounds_played"], 3) if row["ct_rounds_played"] else None
            row["t_round_win_rate"] = round(row["t_rounds_won"] / row["t_rounds_played"], 3) if row["t_rounds_played"] else None
            team_rows[map_name] = row
        output[team] = team_rows
    return output


# --------------------------------------------------------------------------- collection

def collect(client: LiquipediaClient, existing: dict[str, Any] | None = None, tiers: Iterable[str] = DEFAULT_TIERS,
            extra_tournaments: Iterable[str] = (), lookback_days: int = 120, max_roots: int = 12,
            now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    allowed = set(tiers)
    existing = existing or {}
    known_teams: dict[str, str] = dict(existing.get("team_names") or {})

    linked = discover_tournament_titles(client.matches_page_html())
    linked += [t.replace("_", " ") for t in extra_tournaments]
    LOG.info("Discovered %d tournament pages from Liquipedia:Matches", len(linked))

    candidate_titles = {a for title in linked for a in ancestors(title) if a.count("/") >= 1}
    texts = client.wikitext(sorted(candidate_titles))
    tier_of = {title: page_tier(text) for title, text in texts.items()}

    roots: dict[str, str] = {}
    for title in linked:
        for ancestor in ancestors(title):
            if tier_of.get(ancestor) in allowed:
                roots.setdefault(ancestor, tier_of[ancestor])
                break
    root_list = list(roots)[:max_roots]
    LOG.info("Tournaments in tiers %s: %s", sorted(allowed), root_list)

    pages_to_fetch: dict[str, str] = {}
    for root in root_list:
        pages_to_fetch[root] = root
        for sub in client.subpages(root):
            pages_to_fetch[sub] = root
    missing = [t for t in pages_to_fetch if t not in texts]
    texts.update(client.wikitext(missing))

    fresh: dict[str, dict[str, Any]] = {}
    for title, root in pages_to_fetch.items():
        text = texts.get(title)
        if not text:
            continue
        event = page_event_name(texts.get(root, "")) or root
        tier = page_tier(text) or roots[root]
        if tier not in allowed:
            continue
        for match in parse_page_matches(title, text, tier, event):
            fresh[match["match_id"]] = match

    unknown_codes = {m[k] for m in fresh.values() for k in ("team_a_code", "team_b_code")} - set(known_teams)
    if unknown_codes:
        known_teams.update(client.team_names(unknown_codes))

    cutoff = (now - timedelta(days=lookback_days)).isoformat(timespec="seconds")
    merged: dict[str, dict[str, Any]] = {}
    for match in existing.get("matches") or []:
        if isinstance(match, dict) and match.get("match_id"):
            merged[match["match_id"]] = match
    merged.update(fresh)

    matches = []
    for match in merged.values():
        played = match.get("played_at_utc")
        if played and played < cutoff:
            continue
        match["team_a"] = known_teams.get(match.get("team_a_code") or "", match.get("team_a"))
        match["team_b"] = known_teams.get(match.get("team_b_code") or "", match.get("team_b"))
        matches.append(match)
    matches.sort(key=lambda m: (m.get("played_at_utc") or "", m["match_id"]), reverse=True)

    collected_at = now.isoformat(timespec="seconds")
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "source": "Liquipedia",
        "source_api": API_URL,
        "license": "CC-BY-SA 3.0, data from Liquipedia (https://liquipedia.net/counterstrike)",
        "collected_at": collected_at,
        "data_status": "played_maps_with_side_rounds",
        "tiers": sorted(allowed),
        "lookback_days": lookback_days,
        "tournaments_scanned": root_list,
        "new_or_updated_matches": len(fresh),
        "match_count": len(matches),
        "map_count": sum(len(m["maps"]) for m in matches),
        "api_requests": client.request_count,
        "notes": [
            "Played maps come from Liquipedia tournament wikitext ({{Match}}/{{Map}} templates).",
            "Half scores are split by side: team_x_ct_rounds / team_x_t_rounds (regulation only); overtime is summed separately.",
            "hltv_match_id / hltv_mapstats_id link each record to HLTV; player stats (K/D, ADR, rating) are not on Liquipedia.",
            "Skipped (unplayed) maps and forfeits without rounds are excluded.",
        ],
        "team_names": dict(sorted(known_teams.items())),
        "team_map_stats": team_map_stats(matches),
        "matches": matches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect played CS2 maps from Liquipedia (free API, no key).")
    parser.add_argument("--output", default="data/liquipedia-maps.json")
    parser.add_argument("--js-output", default="data/liquipedia-maps.js")
    parser.add_argument("--tiers", default=",".join(DEFAULT_TIERS), help="Comma-separated, e.g. S-Tier,A-Tier,B-Tier")
    parser.add_argument("--tournament", action="append", default=[], help="Extra tournament page, e.g. PGL/2026/Singapore")
    parser.add_argument("--lookback-days", type=int, default=120)
    parser.add_argument("--max-tournaments", type=int, default=12)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    output = Path(args.output)
    existing = None
    if output.exists():
        try:
            existing = json.loads(output.read_text(encoding="utf-8"))
        except ValueError:
            LOG.warning("Existing %s is invalid JSON; starting fresh.", output)

    try:
        payload = collect(
            LiquipediaClient(), existing=existing,
            tiers=[t.strip() for t in args.tiers.split(",") if t.strip()],
            extra_tournaments=args.tournament, lookback_days=args.lookback_days, max_roots=args.max_tournaments,
        )
    except LiquipediaError as exc:
        LOG.error("%s", exc)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    js_path = Path(args.js_output)
    js_path.parent.mkdir(parents=True, exist_ok=True)
    js_path.write_text("window.CS2EDGE_LIQUIPEDIA_MAPS = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
    LOG.info("Saved %d matches / %d maps (%d new or updated, %d API requests) to %s",
             payload["match_count"], payload["map_count"], payload["new_or_updated_matches"], payload["api_requests"], output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
