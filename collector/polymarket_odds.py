"""Collect prices of upcoming CS2 matches from Polymarket's public Gamma API (no key, read only).

Polymarket is a prediction market: a share of a team pays 1 USD if the team wins, so the price is the
market's probability. Only the order book's best bid and best ask are taken; a market whose spread is
wider than MAX_SPREAD is kept but marked unreliable (thin books often sit at a placeholder 0.50/0.50).

Output: data/odds-polymarket.json (current prices) and data/odds-history.json (opening price, last price
before the start and the in-play line of the match-winner market, kept 3 days after the start).

data/odds-polymarket.json
  events[]: slug, url, title, starts_at, best_of, team_a, team_b, markets{match, map1, map2, map3}
  market:   bid_a, ask_a (prices of team_a; team_b costs 1 - bid_a), mid_a, spread, liquidity, reliable
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

LOG = logging.getLogger("cs2edge.polymarket")
API = "https://gamma-api.polymarket.com/events"
TAG = "counter-strike-2"
PAGE = 100
MAX_PAGES = 15
MAX_SPREAD = 0.12          # wider books are shown as "no reliable price"
MIN_LIQUIDITY = 50.0       # USD
LOOKBACK_HOURS = 8         # keep matches that started recently (live)
HORIZON_DAYS = 10
MARKET_KEYS = {"moneyline": "match"}
MAP_TITLE = re.compile(r"map\s*([1-5])\s*winner", re.I)


def _list(value: Any) -> list[Any]:
    """Gamma returns some arrays as JSON text."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except ValueError:
            return []
    return []


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace(" ", "T", 1)
    if text.endswith("+00"):
        text += ":00"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def market_key(market: dict[str, Any]) -> str | None:
    kind = market.get("sportsMarketType")
    if kind == "moneyline":
        return "match"
    if kind == "child_moneyline":
        found = MAP_TITLE.search(str(market.get("groupItemTitle") or market.get("question") or ""))
        return f"map{found.group(1)}" if found else None
    if kind == "totals":  # number of maps played, e.g. "O/U 2.5 Games"
        line = _num(market.get("line"))
        outcomes = [str(o).lower() for o in _list(market.get("outcomes"))]
        if line is not None and outcomes == ["over", "under"]:
            return f"total{line:g}"
    return None


def normalize_market(market: dict[str, Any]) -> dict[str, Any] | None:
    outcomes = [str(o) for o in _list(market.get("outcomes"))]
    if len(outcomes) != 2 or market.get("closed"):
        return None
    bid, ask = _num(market.get("bestBid")), _num(market.get("bestAsk"))
    liquidity = _num(market.get("liquidityNum")) or _num(market.get("liquidity")) or 0.0
    prices = [_num(p) for p in _list(market.get("outcomePrices"))]
    out: dict[str, Any] = {"outcomes": outcomes, "bid_a": bid, "ask_a": ask, "mid_a": None, "spread": None,
                           "liquidity": round(liquidity, 2), "displayed_a": prices[0] if prices else None,
                           "accepting_orders": bool(market.get("acceptingOrders", True)), "reliable": False,
                           "condition_id": str(market.get("conditionId") or "").lower() or None,
                           "token_ids": [str(t) for t in _list(market.get("clobTokenIds"))][:2] or None}
    if bid is not None and ask is not None and 0 < bid < ask < 1:
        out["mid_a"] = round((bid + ask) / 2, 4)
        out["spread"] = round(ask - bid, 4)
        out["reliable"] = out["spread"] <= MAX_SPREAD and liquidity >= MIN_LIQUIDITY and out["accepting_orders"]
    return out


def normalize_event(event: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    title = str(event.get("title") or "")
    if event.get("closed") or not title.lower().startswith("counter-strike"):
        return None
    markets = {}
    starts = _time(event.get("startTime"))
    team_a = team_b = None
    for market in event.get("markets") or []:
        key = market_key(market)
        if not key:
            continue
        normalized = normalize_market(market)
        if not normalized:
            continue
        starts = starts or _time(market.get("gameStartTime"))
        if key == "match":
            team_a, team_b = normalized["outcomes"]
        markets[key] = normalized
    if "match" not in markets or not starts:
        return None
    if starts < now - timedelta(hours=LOOKBACK_HOURS) or starts > now + timedelta(days=HORIZON_DAYS):
        return None
    # a map market lists the teams in its own order; flip it to the match market's order
    for key, m in list(markets.items()):
        if key == "match" or key.startswith("total"):
            continue
        if m["outcomes"] == [team_b, team_a]:
            m["outcomes"] = [team_a, team_b]
            bid, ask = m["bid_a"], m["ask_a"]
            m["bid_a"] = round(1 - ask, 4) if ask is not None else None
            m["ask_a"] = round(1 - bid, 4) if bid is not None else None
            m["mid_a"] = round(1 - m["mid_a"], 4) if m["mid_a"] is not None else None
            m["displayed_a"] = round(1 - m["displayed_a"], 4) if m["displayed_a"] is not None else None
            if m.get("token_ids") and len(m["token_ids"]) == 2:
                m["token_ids"] = m["token_ids"][::-1]
        elif m["outcomes"] != [team_a, team_b]:
            del markets[key]
    best_of = re.search(r"\(BO(\d)\)", title, re.I)
    slug = event.get("slug")
    return {
        "id": str(event.get("id")), "slug": slug, "url": f"https://polymarket.com/event/{slug}" if slug else None,
        "title": title, "starts_at": _iso(starts), "best_of": int(best_of.group(1)) if best_of else None,
        "team_a": team_a, "team_b": team_b, "markets": markets,
    }


def fetch_events(session: requests.Session, now: datetime) -> list[dict[str, Any]]:
    events: dict[str, dict[str, Any]] = {}
    # newest listings first; old listings that were never closed are skipped once paging reaches them
    params = {"tag_slug": TAG, "closed": "false", "limit": PAGE, "order": "startDate", "ascending": "false"}
    oldest_listing = now - timedelta(days=HORIZON_DAYS + 20)
    for page in range(MAX_PAGES):
        response = session.get(API, params={**params, "offset": page * PAGE}, timeout=30)
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list):
            raise ValueError("Unexpected Gamma API response")
        for raw in batch:
            event = normalize_event(raw, now)
            if event:
                events[event["id"]] = event
        listed = [t for t in (_time(raw.get("startDate")) for raw in batch) if t]
        if len(batch) < PAGE or (listed and max(listed) < oldest_listing):
            break
        time.sleep(0.5)
    return sorted(events.values(), key=lambda e: e["starts_at"] or "")


HISTORY_POINTS = 120
HISTORY_KEEP_DAYS = 3


def update_history(history: dict[str, Any] | None, events: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Opening price, last pre-start price ('close') and a price line of each event's match market.

    Only reliable mid prices are recorded. Prices observed after the start are in-play prices and never
    replace the pre-start close."""
    out = dict((history or {}).get("events") or {})
    stamp = _iso(now)
    for event in events:
        match = event["markets"].get("match") or {}
        mid = match.get("mid_a") if match.get("reliable") else None
        entry = out.get(event["id"]) or {"slug": event["slug"], "team_a": event["team_a"], "team_b": event["team_b"],
                                         "open": None, "close": None, "points": []}
        entry["starts_at"] = event["starts_at"]
        if entry.get("team_a") != event["team_a"]:  # sides are defined by the first observation
            mid = round(1 - mid, 4) if mid is not None else None
        if mid is not None:
            started = _time(event["starts_at"]) <= now
            if not entry["open"] and not started:
                entry["open"] = {"t": stamp, "mid_a": mid}
            if not started:
                entry["close"] = {"t": stamp, "mid_a": mid}
            else:
                entry["live"] = {"t": stamp, "mid_a": mid}
            entry["points"] = (entry["points"] + [[stamp, mid, 1 if started else 0]])[-HISTORY_POINTS:]
        out[event["id"]] = entry
    keep_after = now - timedelta(days=HISTORY_KEEP_DAYS)
    out = {k: v for k, v in out.items() if (_time(v.get("starts_at")) or now) >= keep_after}
    return {"schema_version": 1, "updated_at": stamp, "events": out}


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect CS2 match prices from Polymarket.")
    parser.add_argument("--output", type=Path, default=Path("data/odds-polymarket.json"))
    parser.add_argument("--status", default=None)
    parser.add_argument("--history", type=Path, default=Path("data/odds-history.json"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from collector.hltv_collector import write_status
    now = datetime.now(timezone.utc)
    session = requests.Session()
    session.headers["User-Agent"] = "CS2EDGE data refresh (github.com/xTydan/cs2edge)"
    try:
        events = fetch_events(session, now)
    except (requests.RequestException, ValueError) as exc:
        LOG.error("Polymarket request failed: %s", exc)
        write_status(args.status, "polymarket_odds", False, f"Request failed: {exc}")
        return 1
    payload = {"schema_version": 1, "source": "Polymarket Gamma API", "collected_at": _iso(now),
               "max_spread": MAX_SPREAD, "min_liquidity": MIN_LIQUIDITY,
               "event_count": len(events), "events": events}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    try:
        old = json.loads(args.history.read_text(encoding="utf-8")) if args.history.exists() else None
    except ValueError:
        old = None
    args.history.write_text(json.dumps(update_history(old, events, now), ensure_ascii=False, separators=(",", ":")) + "\n",
                            encoding="utf-8")
    reliable = sum(1 for e in events if e["markets"]["match"]["reliable"])
    write_status(args.status, "polymarket_odds", True, f"{len(events)} matches, {reliable} with a usable price", len(events))
    LOG.info("Polymarket: %s CS2 matches, %s with a usable match price", len(events), reliable)
    return 0


if __name__ == "__main__":
    sys.exit(main())
