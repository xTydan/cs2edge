"""Buying flow on Polymarket CS2 match markets (read only, public Data API), after the owner's CS2 radar.

For every match listed in data/odds-polymarket.json that starts within the next 48 h or started up to 6 h ago,
BUY trades of at least MIN_TRADE_USD from the last BASELINE_HOURS are read from /v2/trades and summarised per
market and team: dollars bought, number of buys and wallets, the share of the largest wallet, the share of
the last WINDOW_MINUTES compared with the hours before.

This only describes observed buys above the threshold. It is not the net position of the market, not the
full volume, and not evidence of manipulation or inside information: one large wallet, hedging or news can
explain any imbalance.

Output: data/flow-polymarket.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from collector.polymarket_odds import _iso, _num, _time

LOG = logging.getLogger("cs2edge.flow")
API = "https://data-api.polymarket.com/v2/trades"
MIN_TRADE_USD = 100
WINDOW_MINUTES = 60
BASELINE_HOURS = 6
UPCOMING_HOURS = 48
CHUNK = 20
MAX_PAGES = 12
# a market is listed as an imbalance when one side has this share of the last hour's buys
IMBALANCE_SHARE = 0.75
IMBALANCE_MIN_USD = 500.0
MIN_WALLETS = 2
DOMINANT_WALLET = 0.85


def normalize_trade(trade: dict[str, Any]) -> dict[str, Any] | None:
    try:
        if str(trade.get("side", "")).upper() != "BUY":
            return None
        ts = int(trade["timestamp"])
        size, price = _num(trade.get("size")), _num(trade.get("price"))
        cond = str(trade.get("condition_id") or trade.get("conditionId") or "").lower()
        if not cond or size is None or price is None or size <= 0 or not 0 < price <= 1:
            return None
        wallet = str(trade.get("proxy_wallet") or trade.get("proxyWallet") or "").lower()
        tx = str(trade.get("transaction_hash") or trade.get("transactionHash") or "").lower()
        outcome = str(trade.get("outcome") or "")
        key = "|".join([tx, cond, str(trade.get("token_id") or trade.get("asset") or ""), wallet, outcome,
                        str(ts), f"{size:.8f}", f"{price:.8f}"])
        return {"id": hashlib.sha1(key.encode()).hexdigest(), "t": ts, "cond": cond, "wallet": wallet,
                "outcome": outcome, "price": price, "usd": round(size * price, 2)}
    except (KeyError, TypeError, ValueError):
        return None


def fetch_trades(session: requests.Session, event_ids: list[str], since: int) -> tuple[list[dict[str, Any]], bool]:
    """All BUY trades >= MIN_TRADE_USD of these events since `since`; returns (trades, complete)."""
    seen: dict[str, dict[str, Any]] = {}
    complete = True
    for start in range(0, len(event_ids), CHUNK):
        cursor = None
        done = False
        for _ in range(MAX_PAGES):
            params: dict[str, Any] = {"event_id": ",".join(event_ids[start:start + CHUNK]), "side": "BUY",
                                      "taker_only": "false", "filter_type": "CASH", "filter_amount": MIN_TRADE_USD,
                                      "limit": 500}
            if cursor:
                params["cursor"] = cursor
            response = session.get(API, params=params, timeout=30)
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                raise ValueError("Unexpected Data API response")
            older = False
            for raw in rows:
                trade = normalize_trade(raw) if isinstance(raw, dict) else None
                if not trade:
                    continue
                if trade["t"] < since:
                    older = True
                    continue
                seen[trade["id"]] = trade
            cursor = (payload.get("pagination") or {}).get("next_cursor")
            if older or not cursor or not rows:
                done = True
                break
            time.sleep(0.3)
        complete = complete and done
    return sorted(seen.values(), key=lambda t: t["t"]), complete


def summarise(trades: list[dict[str, Any]], outcomes: list[str], now: int) -> dict[str, Any] | None:
    """Per-team buying summary of one binary market."""
    names = {o.casefold(): o for o in outcomes}
    if len(names) != 2:
        return None
    cut = now - WINDOW_MINUTES * 60
    sides: dict[str, dict[str, Any]] = {o: {"recent_usd": 0.0, "recent_buys": 0, "prior_usd": 0.0, "total_usd": 0.0,
                                            "buys": 0, "wallets": defaultdict(float), "recent_wallets": defaultdict(float),
                                            "odds_weighted": 0.0} for o in outcomes}
    for t in trades:
        name = names.get(t["outcome"].casefold())
        if not name:
            continue
        s = sides[name]
        s["total_usd"] += t["usd"]
        s["buys"] += 1
        s["wallets"][t["wallet"]] += t["usd"]
        s["odds_weighted"] += t["usd"] / t["price"]
        if t["t"] >= cut:
            s["recent_usd"] += t["usd"]
            s["recent_buys"] += 1
            s["recent_wallets"][t["wallet"]] += t["usd"]
        else:
            s["prior_usd"] += t["usd"]
    total = sum(s["total_usd"] for s in sides.values())
    if total <= 0:
        return None
    recent_total = sum(s["recent_usd"] for s in sides.values())
    prior_total = sum(s["prior_usd"] for s in sides.values())
    out_sides = []
    for name in outcomes:
        s = sides[name]
        out_sides.append({
            "team": name, "usd": round(s["total_usd"], 2), "buys": s["buys"], "wallets": len(s["wallets"]),
            "share": round(s["total_usd"] / total, 4),
            "top_wallet_share": round(max(s["wallets"].values(), default=0) / s["total_usd"], 4) if s["total_usd"] else None,
            "avg_odds": round(s["odds_weighted"] / s["total_usd"], 3) if s["total_usd"] else None,
            "recent_usd": round(s["recent_usd"], 2), "recent_buys": s["recent_buys"], "recent_wallets": len(s["recent_wallets"]),
            "recent_share": round(s["recent_usd"] / recent_total, 4) if recent_total else None,
            "recent_top_wallet_share": round(max(s["recent_wallets"].values(), default=0) / s["recent_usd"], 4) if s["recent_usd"] else None,
            "prior_share": round(s["prior_usd"] / prior_total, 4) if prior_total else None,
        })
    hours_prior = BASELINE_HOURS - WINDOW_MINUTES / 60
    rate_ratio = (recent_total / (prior_total / hours_prior * (WINDOW_MINUTES / 60))) if prior_total > 0 else None
    return {"total_usd": round(total, 2), "recent_usd": round(recent_total, 2), "prior_usd": round(prior_total, 2),
            "rate_vs_prior": round(rate_ratio, 2) if rate_ratio is not None else None, "sides": out_sides}


def imbalance(summary: dict[str, Any]) -> dict[str, Any] | None:
    """The side that took most of the last hour's buys, if the gap is large enough to list."""
    best = max(summary["sides"], key=lambda s: s["recent_usd"])
    share = best.get("recent_share")
    if share is None or share < IMBALANCE_SHARE or best["recent_usd"] < IMBALANCE_MIN_USD:
        return None
    delta = (share - best["prior_share"]) * 100 if best.get("prior_share") is not None else None
    dominant = (best.get("recent_top_wallet_share") or 0) > DOMINANT_WALLET
    score = round(min(100, 30 + (share - 0.5) * 60 + min(20, math.log10(max(1, best["recent_usd"]) / 100) * 10)
                      + min(15, max(0, delta or 0) / 3) + min(10, best["recent_wallets"] * 2) - (25 if dominant else 0)))
    return {"team": best["team"], "share": share, "usd": best["recent_usd"], "buys": best["recent_buys"],
            "wallets": best["recent_wallets"], "delta_pp": round(delta, 1) if delta is not None else None,
            "single_wallet": dominant, "few_wallets": best["recent_wallets"] < MIN_WALLETS, "score": score}


def build_flow(events: list[dict[str, Any]], trades: list[dict[str, Any]], now: datetime, complete: bool) -> dict[str, Any]:
    ts = int(now.timestamp())
    by_cond: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in trades:
        by_cond[t["cond"]].append(t)
    out_events: dict[str, Any] = {}
    ranked = []
    for e in events:
        markets = {}
        for key, m in (e.get("markets") or {}).items():
            cond = m.get("condition_id")
            if not cond or cond not in by_cond:
                continue
            summary = summarise(by_cond[cond], m.get("outcomes") or [], ts)
            if not summary:
                continue
            summary["imbalance"] = imbalance(summary)
            markets[key] = summary
            if summary["imbalance"]:
                start = _time(e.get("starts_at"))
                ranked.append({"event_id": e["id"], "market": key, "title": e.get("title"), "url": e.get("url"),
                               "in_play": bool(start and start <= now),
                               "starts_at": e.get("starts_at"), "team_a": e.get("team_a"), "team_b": e.get("team_b"),
                               **summary["imbalance"]})
        if markets:
            out_events[e["id"]] = {"slug": e.get("slug"), "starts_at": e.get("starts_at"), "markets": markets}
    # pre-match imbalances first: in-play buying mostly follows the live score
    ranked.sort(key=lambda r: (r["in_play"], -r["score"], -r["usd"]))
    return {"schema_version": 1, "source": "Polymarket Data API /v2/trades (BUY)", "collected_at": _iso(now),
            "window_minutes": WINDOW_MINUTES, "baseline_hours": BASELINE_HOURS, "min_trade_usd": MIN_TRADE_USD,
            "complete": complete, "trades": len(trades), "events": out_events, "imbalances": ranked[:20]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarise Polymarket buying flow on CS2 matches.")
    parser.add_argument("--odds", type=Path, default=Path("data/odds-polymarket.json"))
    parser.add_argument("--output", type=Path, default=Path("data/flow-polymarket.json"))
    parser.add_argument("--status", default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from collector.hltv_collector import write_status
    now = datetime.now(timezone.utc)
    try:
        odds = json.loads(args.odds.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        write_status(args.status, "polymarket_flow", False, f"No odds file: {exc}")
        return 1
    events = [e for e in odds.get("events", []) if (t := _time(e.get("starts_at")))
              and now - timedelta(hours=BASELINE_HOURS) <= t <= now + timedelta(hours=UPCOMING_HOURS)]
    session = requests.Session()
    session.headers["User-Agent"] = "CS2EDGE data refresh (github.com/xTydan/cs2edge)"
    try:
        trades, complete = fetch_trades(session, [e["id"] for e in events], int((now - timedelta(hours=BASELINE_HOURS)).timestamp()))
    except (requests.RequestException, ValueError) as exc:
        LOG.error("Data API request failed: %s", exc)
        write_status(args.status, "polymarket_flow", False, f"Request failed: {exc}")
        return 1
    flow = build_flow(events, trades, now, complete)
    args.output.write_text(json.dumps(flow, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    write_status(args.status, "polymarket_flow", True,
                 f"{len(trades)} buys in {len(flow['events'])} matches, {len(flow['imbalances'])} imbalances"
                 + ("" if complete else " (page limit reached)"), len(trades))
    LOG.info("Flow: %s buys >= $%s, %s matches, %s imbalances, complete=%s", len(trades), MIN_TRADE_USD,
             len(flow["events"]), len(flow["imbalances"]), complete)
    return 0


if __name__ == "__main__":
    sys.exit(main())
