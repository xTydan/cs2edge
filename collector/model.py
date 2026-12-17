"""CS2EDGE rating model: joint map-level Bradley-Terry ratings anchored by event tier (collector/rating_bt.py).

Version bt-map-v2 replaces the sequential Elo of elo-map-v1, which over-rated teams that dominate weak
pools (they mostly play each other, so Elo kept rewarding them). The Elo model is still replayed every
run as a baseline and its backtest is reported next to the new one.

Inputs (all optional, missing files are treated as empty):
  data/results-pandascore.json   finished matches from PandaScore
  data/results-hltv.json         finished matches parsed from the HLTV results page
  data/hltv-data.js              owner-supplied HLTV CSV exports (matches only)
  matches-data.js                PandaScore running/upcoming fixtures
  data/hltv-fixtures.json        HLTV fixtures page
  data/prediction-log.json       predictions stored by earlier runs
  data/odds-polymarket.json      Polymarket prices of upcoming matches (collector/polymarket_odds.py)
  data/hltv/import/bookmaker_odds.csv  bookmaker odds shown on HLTV /matches (owner's scraper)
  data/source-status.json        last attempt of each collector

Outputs:
  data/model.js                  window.CS2EDGE_MODEL for the static site
  data/prediction-log.json       updated prediction log (kept in git)

The model is chronological: every match is predicted with ratings from before
that match, so the backtest never uses information from the future.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from collector.map_model import MapOffsets, active_pool, backtest as map_backtest, map_rows
from collector.rating_bt import UNKNOWN_TIER_PRIOR, BTFit, RankPrior, chronological
from collector import veto as veto_model

LOG = logging.getLogger("cs2edge.model")
MODEL_VERSION = "bt-map-v2"
BT_GRID = ((45, 80), (90, 80), (90, 120), (180, 80), (180, 120))  # (half-life days, prior sd) tuned by backtest
BT_DEFAULT = (90, 80)
RANK_SLOPES = (40, 60, 80, 100)   # HLTV-ranking prior: rating points per ln(rank); tried only when ranking history exists
RANK_MIN_GAIN = 0.002        # the ranking prior must beat the tier prior by this much on the tuning part
TREND_WEEKS = 12
BASE_RATING = 1500.0
TIER_PRIOR = {"s": 1620.0, "a": 1560.0, "b": 1500.0, "c": 1450.0, "d": 1400.0}
MIN_GAMES = 8            # both teams need this many rated matches for a prediction
K_GRID = (12, 16, 24, 32, 40, 48)
TUNE_SHARE = 0.7         # first 70% of eligible matches tune K, last 30% are the holdout
INACTIVITY_DAYS = 60
INACTIVITY_REGRESSION = 0.10
TEAM_RESULTS_KEPT = 15
DROP_WORDS = {"team", "esports", "esport", "gaming", "clan", "club", "gg", "e-sports"}
VALUE_MIN_EDGE = 0.03    # model probability minus the price to buy, listed as an opportunity above this
VALUE_MAX_ODDS = 4.0     # longer odds are never listed: the edge there rests on a few points of probability
VALUE_MIN_GAMES = 20     # both teams need this many rated matches before a value pick is listed
ODDS_MATCH_HOURS = 12
ALIASES = {"navi": "natusvincere", "na'vi": "natusvincere", "vp": "virtuspro", "mouz": "mouz",
           "mousesports": "mouz", "faze": "faze", "nip": "ninjasinpyjamas", "g2": "g2"}


# ---------------------------------------------------------------- helpers
def team_key(name: str | None) -> str | None:
    if not name:
        return None
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower().strip()
    if text in ALIASES:
        return ALIASES[text]
    words = [w for w in re.split(r"[^a-z0-9']+", text) if w]
    kept = [w for w in words if w not in DROP_WORDS] or words
    key = re.sub(r"[^a-z0-9]", "", "".join(kept))
    return ALIASES.get(key, key) or None


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        text += "T12:00:00+00:00"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        LOG.warning("Ignoring invalid JSON in %s", path)
        return None


def read_js_payload(path: Path) -> Any:
    """Read `window.X = {...};` files written by the collectors."""
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        return None
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        LOG.warning("Ignoring unreadable payload in %s", path)
        return None


def p_map(rating_a: float, rating_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def p_series(p: float, best_of: int | None) -> float:
    if best_of == 3:
        return p * p * (3 - 2 * p)
    if best_of == 5:
        return p ** 3 * (10 - 15 * p + 6 * p * p)
    return p


def series_outcomes(p: float, best_of: int | None) -> dict[str, float]:
    q = 1 - p
    if best_of == 3:
        return {"2-0": p * p, "2-1": 2 * p * p * q, "1-2": 2 * q * q * p, "0-2": q * q}
    if best_of == 5:
        return {"3-0": p ** 3, "3-1": 3 * p ** 3 * q, "3-2": 6 * p ** 3 * q * q,
                "2-3": 6 * q ** 3 * p * p, "1-3": 3 * q ** 3 * p, "0-3": q ** 3}
    return {}


# ---------------------------------------------------------------- inputs
def results_from_csv_import(payload: Any) -> list[dict[str, Any]]:
    rows = []
    for item in (payload or {}).get("matches", []) or []:
        a, b = item.get("score_team_a"), item.get("score_team_b")
        if item.get("forfeit"):  # walkower - nie mowi nic o sile druzyn
            continue
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or a == b:
            continue
        played = parse_time(item.get("played_at")) or parse_time(item.get("date"))
        if not played:
            continue
        maps_known = max(a, b) <= 5
        rows.append({
            "id": item.get("match_id"), "source": "HLTV export", "played_at": iso(played),
            "best_of": item.get("best_of"), "team_a": item.get("team_a"), "team_b": item.get("team_b"),
            "score_a": int(a) if maps_known else (1 if a > b else 0),
            "score_b": int(b) if maps_known else (0 if a > b else 1),
            "winner": "a" if a > b else "b", "event": item.get("event"), "tier": None,
        })
    return rows


def combine_results(sources: Iterable[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge sources, dropping the same series reported by more than one provider."""
    combined: list[dict[str, Any]] = []
    index: dict[frozenset, list[dict[str, Any]]] = defaultdict(list)
    for rows in sources:
        for row in rows:
            ka, kb = team_key(row.get("team_a")), team_key(row.get("team_b"))
            played = parse_time(row.get("played_at"))
            if not ka or not kb or ka == kb or not played or row.get("winner") not in ("a", "b"):
                continue
            winner_key = ka if row["winner"] == "a" else kb
            pair = frozenset((ka, kb))
            duplicate = None
            for other in index[pair]:
                if (other.get("source") != row.get("source") and other["_winner_key"] == winner_key
                        and abs((other["_t"] - played).total_seconds()) <= 36 * 3600):
                    duplicate = other
                    break
            if duplicate:
                duplicate.setdefault("also_in", []).append(row.get("source"))
                if not duplicate.get("best_of") and row.get("best_of"):
                    duplicate["best_of"] = row["best_of"]
                continue
            record = {**row, "_ka": ka, "_kb": kb, "_t": played, "_winner_key": winner_key}
            index[pair].append(record)
            combined.append(record)
    combined.sort(key=lambda r: (r["_t"], str(r.get("id"))))
    return combined


def fixtures_from_sources(pandascore: Any, hltv: Any, now: datetime) -> list[dict[str, Any]]:
    fixtures: list[dict[str, Any]] = []
    for item in (pandascore or {}).get("matches", []) or []:
        if item.get("status") not in ("not_started", "running", "upcoming", None):
            continue
        fixtures.append({
            "id": item.get("match_id"), "source": "PandaScore", "starts_at": item.get("starts_at_utc"),
            "status": "live" if item.get("status") == "running" else "upcoming",
            "team_a": item.get("team_a"), "team_b": item.get("team_b"),
            "best_of": item.get("best_of"), "event": item.get("event"), "tier": item.get("event_tier"),
            "score_a": item.get("team_a_score"), "score_b": item.get("team_b_score"), "hltv_url": None,
        })
    for item in (hltv or {}).get("matches", []) or []:
        starts = item.get("starts_at_utc") or (f"{item['date']}T{item.get('time_display') or '12:00'}:00Z" if item.get("date") else None)
        fixtures.append({
            "id": f"hltv-{item.get('match_id')}", "source": "HLTV", "starts_at": starts, "status": "upcoming",
            "team_a": item.get("team_a"), "team_b": item.get("team_b"), "best_of": item.get("best_of"),
            "event": item.get("event"), "tier": None, "score_a": None, "score_b": None, "hltv_url": item.get("url"),
        })

    merged: list[dict[str, Any]] = []
    for fixture in fixtures:
        ka, kb = team_key(fixture["team_a"]), team_key(fixture["team_b"])
        start = parse_time(fixture["starts_at"])
        if start and start < now - timedelta(hours=8) and fixture["status"] != "live":
            continue
        duplicate = None
        if ka and kb:
            for other in merged:
                if {other["_ka"], other["_kb"]} == {ka, kb}:
                    other_start = parse_time(other["starts_at"])
                    if not start or not other_start or abs((other_start - start).total_seconds()) <= 12 * 3600:
                        duplicate = other
                        break
        if duplicate:
            duplicate["hltv_url"] = duplicate.get("hltv_url") or fixture.get("hltv_url")
            duplicate["best_of"] = duplicate.get("best_of") or fixture.get("best_of")
            duplicate.setdefault("sources", [duplicate["source"]]).append(fixture["source"])
            continue
        merged.append({**fixture, "_ka": ka, "_kb": kb})
    merged.sort(key=lambda f: (f["status"] != "live", f["starts_at"] or "9999"))
    return merged


# ---------------------------------------------------------------- model
class EloModel:
    def __init__(self, k: float):
        self.k = k
        self.rating: dict[str, float] = {}
        self.games: dict[str, int] = defaultdict(int)
        self.last_played: dict[str, datetime] = {}

    def get(self, key: str, tier: str | None = None) -> float:
        if key not in self.rating:
            self.rating[key] = TIER_PRIOR.get((tier or "").lower(), BASE_RATING)
        return self.rating[key]

    def _decay(self, key: str, when: datetime) -> None:
        last = self.last_played.get(key)
        if last and (when - last).days >= INACTIVITY_DAYS:
            periods = (when - last).days // INACTIVITY_DAYS
            factor = (1 - INACTIVITY_REGRESSION) ** periods
            self.rating[key] = BASE_RATING + (self.rating[key] - BASE_RATING) * factor

    def predict(self, ka: str, kb: str, best_of: int | None, tier: str | None = None) -> tuple[float, float]:
        pm = p_map(self.get(ka, tier), self.get(kb, tier))
        return pm, p_series(pm, best_of)

    def update(self, row: dict[str, Any]) -> None:
        ka, kb, when, tier = row["_ka"], row["_kb"], row["_t"], row.get("tier")
        self.get(ka, tier), self.get(kb, tier)
        self._decay(ka, when), self._decay(kb, when)
        pm, ps = self.predict(ka, kb, row.get("best_of"))
        sa, sb = row.get("score_a"), row.get("score_b")
        if isinstance(sa, int) and isinstance(sb, int) and sa + sb > 0 and (sa > sb) == (row["winner"] == "a"):
            n = sa + sb
            surprise = (sa - n * pm) / math.sqrt(n)
        else:
            surprise = (1.0 if row["winner"] == "a" else 0.0) - ps
        for key, sign in ((ka, 1), (kb, -1)):
            boost = 1 + max(0, MIN_GAMES - self.games[key]) / MIN_GAMES  # new teams move faster
            self.rating[key] += sign * self.k * boost * surprise
            self.games[key] += 1
            self.last_played[key] = when


def run_model(results: list[dict[str, Any]], k: float, record_from: int = 0):
    """Replay results chronologically; return the model and pre-match predictions."""
    model = EloModel(k)
    evaluations = []
    for i, row in enumerate(results):
        ka, kb = row["_ka"], row["_kb"]
        eligible = model.games[ka] >= MIN_GAMES and model.games[kb] >= MIN_GAMES
        if eligible and i >= record_from:
            _, ps = model.predict(ka, kb, row.get("best_of"), row.get("tier"))
            evaluations.append({"i": i, "p": ps, "y": 1 if row["winner"] == "a" else 0, "row": row})
        model.update(row)
    return model, evaluations


def metrics(evaluations: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(evaluations)
    if not n:
        return {"matches": 0}
    eps = 1e-6
    logloss = -sum(e["y"] * math.log(max(e["p"], eps)) + (1 - e["y"]) * math.log(max(1 - e["p"], eps)) for e in evaluations) / n
    brier = sum((e["p"] - e["y"]) ** 2 for e in evaluations) / n
    accuracy = sum((e["p"] >= 0.5) == (e["y"] == 1) for e in evaluations) / n
    bins = []
    for lo in range(50, 100, 10):
        # fold both sides onto the favourite's perspective
        group = [(max(e["p"], 1 - e["p"]), 1 if (e["p"] >= 0.5) == (e["y"] == 1) else 0)
                 for e in evaluations if lo / 100 <= max(e["p"], 1 - e["p"]) < (lo + 10) / 100 or (lo == 90 and max(e["p"], 1 - e["p"]) >= 1)]
        if group:
            bins.append({"range": f"{lo}-{lo + 10}%", "matches": len(group),
                         "predicted": round(sum(g[0] for g in group) / len(group), 4),
                         "actual": round(sum(g[1] for g in group) / len(group), 4)})
    return {"matches": n, "accuracy": round(accuracy, 4), "brier": round(brier, 4), "log_loss": round(logloss, 4),
            "baseline_log_loss": round(math.log(2), 4), "calibration": bins}


def tune(results: list[dict[str, Any]]) -> tuple[float, dict[str, Any], dict[str, Any], int]:
    _, all_evals = run_model(results, 32.0)
    if len(all_evals) < 50:
        k = 32.0
        _, evals = run_model(results, k)
        return k, metrics(evals), {"note": "Too few eligible matches to tune K; default used."}, 0
    split_index = all_evals[int(len(all_evals) * TUNE_SHARE)]["i"]
    scores = {}
    for k in K_GRID:
        _, evals = run_model(results, k)
        tune_part = [e for e in evals if e["i"] < split_index]
        scores[k] = metrics(tune_part)["log_loss"]
    best_k = float(min(scores, key=scores.get))
    _, evals = run_model(results, best_k)
    holdout = [e for e in evals if e["i"] >= split_index]
    return best_k, metrics(holdout), {"grid_log_loss": {str(k): v for k, v in scores.items()}}, split_index


def tune_bt(results: list[dict[str, Any]], rankings: list[dict[str, Any]] | None = None
            ) -> tuple[tuple[int, int, int | None], dict[str, Any], dict[str, Any], int]:
    """Pick (half-life, prior sd, prior source) on the same tuning part as Elo; report the holdout.

    Prior source: event tier (always) or the HLTV world ranking public before each match (when the
    scraper has exported ranking history). The ranking prior is chosen only if it beats the best tier
    setting by RANK_MIN_GAIN log loss on the tuning part; the holdout is never used for the choice."""
    elo_k, elo_holdout, _, split = tune(results)
    _, base_evals = run_model(results, 32.0)
    first = base_evals[0]["i"] if base_evals else len(results)
    elo = {"elo_baseline": {"k": elo_k, **_summary(elo_holdout)}}
    if len(base_evals) < 50:
        evals = chronological(results, *BT_DEFAULT, MIN_GAMES, first, p_series)
        return (*BT_DEFAULT, None), metrics(evals), {"note": "Too few eligible matches to tune; defaults used.", **elo}, 0
    priors: dict[int | None, Any] = {None: None}
    for slope in RANK_SLOPES:
        rp = RankPrior(rankings or [], slope, team_key)
        if rp:
            priors[slope] = rp
    scores, runs = {}, {}
    for hl, sd in BT_GRID:
        for slope, rp in priors.items():
            ev = chronological(results, hl, sd, MIN_GAMES, first, p_series, prior_at=rp)
            runs[(hl, sd, slope)] = ev
            scores[(hl, sd, slope)] = metrics([e for e in ev if e["i"] < split])["log_loss"]
    best_tier = min((k for k in scores if k[2] is None), key=scores.get)
    rank_keys = [k for k in scores if k[2] is not None]
    best_rank = min(rank_keys, key=scores.get) if rank_keys else None
    best = best_rank if best_rank and scores[best_rank] <= scores[best_tier] - RANK_MIN_GAIN else best_tier
    holdout = metrics([e for e in runs[best] if e["i"] >= split])
    info = {"grid_log_loss": {f"{hl}d/sd{sd}/" + (f"rank{sl}" if sl else "tier"): v for (hl, sd, sl), v in scores.items()}, **elo}
    if best_rank:
        info["tier_prior_holdout"] = _summary(metrics([e for e in runs[best_tier] if e["i"] >= split]))
        info["rank_prior_holdout"] = _summary(metrics([e for e in runs[best_rank] if e["i"] >= split]))
        info["ranking_weeks"] = len(rankings or [])
    return best, holdout, info, split


TUNING_CACHE = "data/model-tuning.json"


def cached_tuning(root: Path, results: list[dict[str, Any]], rankings: list[dict[str, Any]], now: datetime):
    """The full parameter search (every half-life, prior and ranking setting, replayed day by day) takes minutes,
    so it runs once per UTC day; the other runs of the day reuse its choice and its holdout numbers."""
    path = root / TUNING_CACHE
    signature = {"version": MODEL_VERSION, "grid": [list(g) for g in BT_GRID], "slopes": list(RANK_SLOPES),
                 "ranking_weeks": len(rankings or []), "checks": 1}
    cached = read_json(path)
    if (isinstance(cached, dict) and cached.get("day") == now.strftime("%Y-%m-%d")
            and cached.get("signature") == signature and cached.get("result")):
        r = cached["result"]
        info = {**r["tuning"], "cached_from": cached.get("computed_at")}
        return tuple(r["params"]), r["backtest"], info, r["split_index"]
    params, backtest, tuning, split = tune_bt(results, rankings)
    try:
        tuning["deciders"] = decider_check(results, params)
    except Exception as exc:  # a diagnostic only; never block the build
        LOG.warning("Decider check failed: %s", exc)
    try:
        path.write_text(json.dumps({"day": now.strftime("%Y-%m-%d"), "computed_at": iso(now), "signature": signature,
                                    "result": {"params": list(params), "backtest": backtest, "tuning": tuning,
                                               "split_index": split}}, indent=1) + "\n", encoding="utf-8")
    except OSError as exc:
        LOG.warning("Could not write %s: %s", path, exc)
    return params, backtest, tuning, split


def decider_check(results: list[dict[str, Any]], params) -> dict[str, Any]:
    """How often finished BO3s went to a third map vs the model's prediction (maps treated as independent),
    on the later 40% of matches, each predicted only from earlier results."""
    half_life, prior_sd = params[0], params[1]
    start = int(len(results) * 0.6)
    evals = chronological(results, half_life, prior_sd, MIN_GAMES, start, p_series)
    rows = [(e["pm"], e["row"]["score_a"] + e["row"]["score_b"] == 3) for e in evals
            if e["row"].get("best_of") == 3 and (e["row"].get("score_a"), e["row"].get("score_b")) in ((2, 0), (2, 1), (1, 2), (0, 2))]
    if not rows:
        return {"matches": 0}
    return {"matches": len(rows), "predicted_rate": round(sum(2 * pm * (1 - pm) for pm, _ in rows) / len(rows), 3),
            "actual_rate": round(sum(d for _, d in rows) / len(rows), 3)}


def _summary(m: dict[str, Any]) -> dict[str, Any]:
    return {key: m.get(key) for key in ("matches", "accuracy", "log_loss", "brier")}


# ---------------------------------------------------------------- market prices
def match_market(fixture: dict[str, Any], events: list[dict[str, Any]]) -> tuple[dict[str, Any], bool] | None:
    """Find the Polymarket event of a fixture; returns (event, flipped) where flipped means team_a is the fixture's B.

    Only exact team keys match: a prefix rule would pair "Spirit" with "Spirit Academy"."""
    ka, kb = fixture.get("_ka"), fixture.get("_kb")
    start = parse_time(fixture.get("starts_at"))
    if not ka or not kb:
        return None
    best = None
    for event in events:
        ea, eb = team_key(event.get("team_a")), team_key(event.get("team_b"))
        when = parse_time(event.get("starts_at"))
        gap = abs((when - start).total_seconds()) / 3600 if when and start else 0.0
        if gap > ODDS_MATCH_HOURS:
            continue
        for flipped, (x, y) in ((False, (ea, eb)), (True, (eb, ea))):
            if x == ka and y == kb and (best is None or gap < best[0]):
                best = (gap, event, flipped)
    return (best[1], best[2]) if best else None


def orient_market(market: dict[str, Any], flipped: bool) -> dict[str, Any]:
    out = {k: market.get(k) for k in ("bid_a", "ask_a", "mid_a", "spread", "liquidity", "reliable")}
    tokens = market.get("token_ids") or []
    # CLOB token of the fixture's team A: the page refreshes prices with it on every load
    out["token_a"] = (tokens[1] if flipped else tokens[0]) if len(tokens) == 2 else None
    if flipped:
        bid, ask, mid = out["bid_a"], out["ask_a"], out["mid_a"]
        out["bid_a"] = round(1 - ask, 4) if ask is not None else None
        out["ask_a"] = round(1 - bid, 4) if bid is not None else None
        out["mid_a"] = round(1 - mid, 4) if mid is not None else None
    return out


def over_probability(outcomes: dict[str, float], line: float) -> float | None:
    """P(more maps than `line`) from the series score distribution, e.g. {'2-0': .4, '2-1': .25, ...}."""
    if not outcomes:
        return None
    total = 0.0
    for score, prob in outcomes.items():
        try:
            a, b = (int(x) for x in score.split("-"))
        except ValueError:
            return None
        if a + b > line:
            total += prob
    return round(total, 4)


def value_of(p_a: float, market: dict[str, Any]) -> dict[str, Any] | None:
    """Edge of the model against the price to BUY each side (ask for A, 1 - bid for B)."""
    if not market.get("reliable") or market.get("ask_a") is None or market.get("bid_a") is None:
        return None
    cost_a, cost_b = market["ask_a"], 1 - market["bid_a"]
    sides = {"a": (p_a, cost_a), "b": (1 - p_a, cost_b)}
    out = {}
    for side, (p, cost) in sides.items():
        out[side] = {"price": round(cost, 4), "decimal_odds": round(1 / cost, 3) if cost > 0 else None,
                     "edge": round(p - cost, 4), "ev": round(p / cost - 1, 4) if cost > 0 else None}
    out["pick"] = max(("a", "b"), key=lambda k: out[k]["edge"])
    return out


def orient_history(entry: dict[str, Any] | None, event: dict[str, Any], flipped: bool) -> dict[str, Any] | None:
    """Opening, pre-match close and in-play prices of the match market, in the fixture's team order."""
    if not entry:
        return None
    swap = flipped != (entry.get("team_a") != event.get("team_a"))
    fix = lambda v: round(1 - v, 4) if (swap and v is not None) else v
    out = {}
    for key in ("open", "close", "live"):
        point = entry.get(key)
        out[key] = {"t": point["t"], "mid_a": fix(point.get("mid_a"))} if point else None
    out["points"] = [[t, fix(v), live] for t, v, live in (entry.get("points") or [])[-60:]]
    return out


def orient_flow(flow: dict[str, Any] | None, team_a: str, team_b: str) -> dict[str, Any] | None:
    """Buying flow per market with sides in the fixture's team order (matched by team key)."""
    if not flow:
        return None
    ka, kb = team_key(team_a), team_key(team_b)
    out = {}
    for key, m in (flow.get("markets") or {}).items():
        by_key = {team_key(s["team"]): s for s in m.get("sides", [])}
        if ka not in by_key or kb not in by_key:
            continue
        imb = m.get("imbalance")
        out[key] = {**{k: m.get(k) for k in ("total_usd", "recent_usd", "prior_usd", "rate_vs_prior")},
                    "a": by_key[ka], "b": by_key[kb],
                    "imbalance": ({**imb, "side": "a" if team_key(imb["team"]) == ka else "b"} if imb else None)}
    return out or None


def attach_markets(fixtures: list[dict[str, Any]], odds: Any, history: Any = None, flow: Any = None,
                   now: datetime | None = None) -> dict[str, Any]:
    events = (odds or {}).get("events", []) or []
    hist = (history or {}).get("events") or {}
    flows = (flow or {}).get("events") or {}
    now = now or datetime.now(timezone.utc)
    matched = 0
    for fixture in fixtures:
        fixture["market"] = None
        found = match_market(fixture, events)
        if not found:
            continue
        event, flipped = found
        matched += 1
        start = parse_time(fixture.get("starts_at")) or parse_time(event.get("starts_at"))
        in_play = fixture.get("status") == "live" or bool(start and start <= now)
        history_ = orient_history(hist.get(event.get("id")), event, flipped)
        markets = {}
        for key, raw in (event.get("markets") or {}).items():
            total = key.startswith("total")
            m = orient_market(raw, False if total else flipped)   # totals: side a is "Over", independent of teams
            m["in_play"] = in_play
            pred = fixture.get("prediction")
            p = None
            if pred and total:
                p = over_probability(pred.get("outcomes") or {}, float(key[5:]))
            elif pred:
                p = pred["series_a"] if key == "match" else pred["map_a"]
            if p is not None:
                m["model_a"] = round(p, 4)
                # the model is a pre-match number: in-play prices are never compared with it
                m["value"] = None if in_play else value_of(p, m)
            markets[key] = m
        close = (history_ or {}).get("close")
        if in_play and close and fixture.get("prediction"):
            p = fixture["prediction"]["series_a"]
            history_["close_edge_a"] = round(p - close["mid_a"], 4)
        fixture["market"] = {"source": "Polymarket", "event_id": event.get("id"), "url": event.get("url"),
                             "title": event.get("title"), "collected_at": (odds or {}).get("collected_at"),
                             "in_play": in_play, "markets": markets, "history": history_,
                             "flow": orient_flow(flows.get(event.get("id")), fixture["team_a"], fixture["team_b"])}
    return {"source": "Polymarket", "collected_at": (odds or {}).get("collected_at"), "events": len(events),
            "matched_fixtures": matched, "max_spread": (odds or {}).get("max_spread"),
            "min_liquidity": (odds or {}).get("min_liquidity")}


def flow_summary(flow: Any, fixtures: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The largest buying imbalances of the last hour, linked to fixtures where matched."""
    if not flow:
        return None
    by_event = {f["market"]["event_id"]: f["id"] for f in fixtures if f.get("market")}
    return {k: flow.get(k) for k in ("collected_at", "window_minutes", "baseline_hours", "min_trade_usd", "complete", "trades")} | {
        "imbalances": [{**i, "fixture_id": by_event.get(i["event_id"])} for i in (flow.get("imbalances") or [])[:12]]}


BOOKMAKER_MAX_AGE_HOURS = 12   # pre-match bookmaker odds older than this are shown but not used for opportunities


def read_bookmaker_odds(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            def num(key):
                try:
                    v = float(row.get(key) or "")
                except ValueError:
                    return None
                return v if v > 1 else None
            parsed = {**row, **{k: num(k) for k in ("open_1", "open_2", "close_1", "close_2", "live_1", "live_2")},
                      "live": str(row.get("live")).lower() == "true"}
            parsed["has_odds"] = any(parsed[k] for k in ("open_1", "close_1", "live_1"))
            rows.append(parsed)
    return rows


HLTV_LISTING_MAX_AGE_HOURS = 36  # an older HLTV /matches snapshot no longer decides which matches are shown


def _key_like(x: str | None, y: str | None) -> bool:
    """Same team under slightly different names ('inner circle' / 'inner circle esports')."""
    if not x or not y:
        return False
    if x == y:
        return True
    short, long_ = sorted((x, y), key=len)
    return len(short) >= 4 and long_.startswith(short)


def attach_hltv_listing(fixtures: list[dict[str, Any]], rows: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Mark each fixture as listed on HLTV /matches or not (owner's scraper saves the full list).

    on_hltv is True or False only while the newest full snapshot is recent and the fixture starts before the
    last match that snapshot listed; otherwise None (unknown, the fixture stays visible)."""
    full = [r for r in rows if str(r.get("listing") or "") == "full"]
    seen = [t for t in (parse_time(r.get("last_seen")) for r in full) if t]
    info: dict[str, Any] = {"snapshot_at": None, "listed": 0, "window_end": None, "active": False}
    for f in fixtures:
        f["on_hltv"], f["hltv_url"] = None, None
    if not seen:
        return info
    snap = max(seen)
    latest = [r for r in full if parse_time(r.get("last_seen")) == snap]
    ends = [t for t in (parse_time(r.get("start_utc")) for r in latest) if t]
    window_end = max(ends) if ends else snap
    active = now - snap <= timedelta(hours=HLTV_LISTING_MAX_AGE_HOURS)
    info.update(snapshot_at=iso(snap), listed=len(latest), window_end=iso(window_end), active=active)
    for f in fixtures:
        ka, kb = f.get("_ka"), f.get("_kb")
        start = parse_time(f.get("starts_at"))
        hit = None
        for r in full:
            k1, k2 = team_key(r.get("team_1")), team_key(r.get("team_2"))
            both = (_key_like(ka, k1) and _key_like(kb, k2)) or (_key_like(ka, k2) and _key_like(kb, k1))
            one = _key_like(ka, k1) or _key_like(ka, k2) or _key_like(kb, k1) or _key_like(kb, k2)
            when = parse_time(r.get("start_utc"))
            gap = abs((when - start).total_seconds()) / 3600 if when and start else (0.0 if r.get("live") else 99)
            if (both and gap <= ODDS_MATCH_HOURS) or (one and gap <= 1):
                hit = r
                break
        if hit:
            f["on_hltv"], f["hltv_url"] = True, hit.get("match_url") or None
        elif active and start and start <= window_end + timedelta(hours=1):
            f["on_hltv"] = False
    return info


def attach_bookmaker(fixtures: list[dict[str, Any]], rows: list[dict[str, Any]], now: datetime) -> int:
    """Bookmaker odds from HLTV /matches, in the fixture's team order (exact team keys, start within 12 h)."""
    matched = 0
    for f in fixtures:
        f["bookmaker"] = None
        ka, kb = f.get("_ka"), f.get("_kb")
        start = parse_time(f.get("starts_at"))
        best = None
        for r in rows:
            if r.get("has_odds") is False:
                continue
            k1, k2 = team_key(r.get("team_1")), team_key(r.get("team_2"))
            if {k1, k2} != {ka, kb} or not ka or not kb:
                continue
            when = parse_time(r.get("start_utc"))
            gap = abs((when - start).total_seconds()) / 3600 if when and start else (0.0 if r["live"] or f.get("status") == "live" else 99)
            if gap <= ODDS_MATCH_HOURS and (best is None or gap < best[0]):
                best = (gap, r, k1 != ka)
        if not best:
            continue
        _, r, flip = best

        def pair(prefix: str, seen_key: str) -> dict[str, Any] | None:
            o1, o2 = r.get(prefix + "_1"), r.get(prefix + "_2")
            if not o1 or not o2:
                return None
            a, b = (o2, o1) if flip else (o1, o2)
            over = 1 / a + 1 / b
            return {"a": a, "b": b, "fair_a": round((1 / a) / over, 4), "margin": round(over - 1, 4), "seen": r.get(seen_key)}
        close = pair("close", "close_seen")
        out = {"source": "HLTV (featured bookmaker)", "url": r.get("match_url"), "open": pair("open", "open_seen"),
               "close": close, "live": pair("live", "live_seen"), "last_seen": r.get("last_seen")}
        seen = parse_time((close or {}).get("seen"))
        out["fresh"] = bool(close and seen and now - seen <= timedelta(hours=BOOKMAKER_MAX_AGE_HOURS))
        pred = f.get("prediction")
        if pred and close:
            p = pred["series_a"]
            out["value"] = {s_: {"odds": o, "price": round(1 / o, 4), "edge": round(q - 1 / o, 4), "ev": round(q * o - 1, 4)}
                            for s_, q, o in (("a", p, close["a"]), ("b", 1 - p, close["b"]))}
            out["value"]["pick"] = max(("a", "b"), key=lambda k: out["value"][k]["edge"])
        f["bookmaker"] = out
        matched += 1
    return matched


def _logit(p: float) -> float:
    p = min(0.98, max(0.02, p))
    return math.log(p / (1 - p))


def market_anomaly(f: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """Unusual pre-match market activity: several independent signals pointing at the same team.

    Signals (each scored, all measured before the start): Polymarket price move since opening, a fast move in
    the last 3 h, the bookmaker's odds moving the same way, one-sided pre-match buying of that team on
    Polymarket, and a market that moved away from the model's view. Flagged only with 2+ signals and score 45+.
    This describes the market; it does not say why (injury, stand-in, news, inside information, manipulation)."""
    mk, bk, pred = f.get("market") or {}, f.get("bookmaker") or {}, f.get("prediction")
    h = mk.get("history") or {}
    reasons: list[dict[str, Any]] = []
    direction = 0.0
    pts = [(parse_time(t), v) for t, v, live in (h.get("points") or []) if not live and v is not None]
    pts = [(t, v) for t, v in pts if t]
    if h.get("open") and h.get("close"):
        move = _logit(h["close"]["mid_a"]) - _logit(h["open"]["mid_a"])
        if abs(move) >= 0.35:
            reasons.append({"kind": "price_move", "score": min(35, round(abs(move) * 40)), "side": "a" if move > 0 else "b",
                            "text": f"Polymarket odds moved from {1 / max(0.02, h['open']['mid_a'] if move > 0 else 1 - h['open']['mid_a']):.2f} "
                                    f"to {1 / max(0.02, h['close']['mid_a'] if move > 0 else 1 - h['close']['mid_a']):.2f} since opening"})
            direction += move
    if len(pts) >= 2:
        last_t = pts[-1][0]
        before = [v for t, v in pts if t <= last_t - timedelta(hours=3)]
        if before:
            fast = _logit(pts[-1][1]) - _logit(before[-1])   # change over the last 3 h before the latest price
            if abs(fast) >= 0.3:
                reasons.append({"kind": "fast_move", "score": 15, "side": "a" if fast > 0 else "b",
                                "text": "most of the move came in the last 3 hours"})
                direction += fast
    if bk.get("open") and bk.get("close"):
        bmove = _logit(bk["close"]["fair_a"]) - _logit(bk["open"]["fair_a"])
        if abs(bmove) >= 0.3:
            reasons.append({"kind": "bookmaker_move", "score": min(25, round(abs(bmove) * 35)), "side": "a" if bmove > 0 else "b",
                            "text": f"bookmaker odds moved too ({bk['open']['a']:.2f} / {bk['open']['b']:.2f} -> {bk['close']['a']:.2f} / {bk['close']['b']:.2f})"})
            direction += bmove
    side = "a" if direction > 0 else "b" if direction < 0 else None
    imb = (((mk.get("flow") or {}).get("match") or {}).get("imbalance"))
    if imb and not mk.get("in_play") and (side is None or imb.get("side") == side):
        weak = imb.get("single_wallet")
        reasons.append({"kind": "buying", "score": 8 if weak else 20, "side": imb.get("side"),
                        "text": f"{round(imb['share'] * 100)}% of the last hour's Polymarket buys went to this team (${round(imb['usd']):,})"
                                + (" - mostly one wallet" if weak else f" from {imb['wallets']} wallets")})
        side = side or imb.get("side")
    if pred and side and h.get("close"):
        market_p = h["close"]["mid_a"] if side == "a" else 1 - h["close"]["mid_a"]
        model_p = pred["series_a"] if side == "a" else 1 - pred["series_a"]
        if market_p - model_p >= 0.15:
            reasons.append({"kind": "against_model", "score": 10, "side": side,
                            "text": f"the market now gives this team {round(market_p * 100)}%, the model {round(model_p * 100)}%"})
    reasons = [r for r in reasons if r["side"] == side] if side else []
    score = min(100, sum(r["score"] for r in reasons))
    # independent sources: Polymarket price, bookmaker odds, Polymarket buying (the model gap only adds weight)
    kinds = {r["kind"] for r in reasons}
    sources = len({"polymarket" if k in ("price_move", "fast_move") else k for k in kinds} - {"against_model"})
    sharp = "price_move" in kinds and "fast_move" in kinds and score >= 55
    if score < 45 or (sources < 2 and not sharp):
        return None
    return {"score": score, "level": "high" if score >= 65 else "watch", "side": side,
            "team": f["team_a"] if side == "a" else f["team_b"],
            "lower_tier": (f.get("tier") or "").lower() in ("c", "d", ""),
            "reasons": [r["text"] for r in sorted(reasons, key=lambda r: -r["score"])]}


def value_allowed(odds: float | None, f: dict[str, Any]) -> bool:
    """Value picks only at odds up to VALUE_MAX_ODDS and between teams with VALUE_MIN_GAMES+ rated matches."""
    games = [g for g in (f.get("games_a"), f.get("games_b")) if g is not None]
    return bool(odds) and odds <= VALUE_MAX_ODDS and (len(games) < 2 or min(games) >= VALUE_MIN_GAMES)


def opportunities(fixtures: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Upcoming matches where the model's chance is above the price to buy by at least VALUE_MIN_EDGE.

    One pick per match (the highest value), match winner only: before the veto the map order is unknown, so
    map-winner and maps-played markets are shown on the match page but never listed as picks."""
    out = []
    for f in fixtures:
        start = parse_time(f.get("starts_at"))
        if f.get("status") == "live" or not f.get("prediction") or (start and start <= now):
            continue
        for key, m in ((f.get("market") or {}).get("markets") or {}).items():
            if key != "match":
                continue
            v = m.get("value")
            if not v:
                continue
            side = v["pick"]
            if v[side]["edge"] < VALUE_MIN_EDGE or not value_allowed(v[side]["decimal_odds"], f):
                continue
            if key.startswith("total"):
                team, opponent = ("Over " if side == "a" else "Under ") + key[5:] + " maps", f["team_a"] + " vs " + f["team_b"]
            else:
                team, opponent = (f["team_a"], f["team_b"]) if side == "a" else (f["team_b"], f["team_a"])
            out.append({"fixture_id": f["id"], "market": key, "source": "polymarket", "team": team,
                        "opponent": opponent, "side": side,
                        "model": round(m["model_a"] if side == "a" else 1 - m["model_a"], 4),
                        "mid": (m["mid_a"] if side == "a" else round(1 - m["mid_a"], 4)) if m.get("mid_a") is not None else None,
                        **v[side], "liquidity": m.get("liquidity"), "starts_at": f.get("starts_at"),
                        "event": f.get("event"), "best_of": f.get("best_of"), "url": f["market"].get("url")})
        bk = f.get("bookmaker") or {}
        v = bk.get("value")
        if v and bk.get("fresh") and v[v["pick"]]["edge"] >= VALUE_MIN_EDGE and value_allowed(v[v["pick"]]["odds"], f):
            side = v["pick"]
            out.append({"fixture_id": f["id"], "market": "match", "source": "bookmaker",
                        "team": f["team_a"] if side == "a" else f["team_b"], "opponent": f["team_b"] if side == "a" else f["team_a"],
                        "side": side, "model": round(f["prediction"]["series_a"] if side == "a" else 1 - f["prediction"]["series_a"], 4),
                        "price": v[side]["price"], "decimal_odds": v[side]["odds"], "edge": v[side]["edge"], "ev": v[side]["ev"],
                        "starts_at": f.get("starts_at"), "event": f.get("event"), "best_of": f.get("best_of"), "url": bk.get("url")})
    out.sort(key=lambda o: -(o["ev"] or 0))
    seen: set[str] = set()
    best = []
    for o in out:
        if o["fixture_id"] not in seen:
            seen.add(o["fixture_id"])
            best.append(o)
    return best[:40]


# ---------------------------------------------------------------- prediction log
def closing_odds_index(payload: Any) -> list[dict[str, Any]]:
    """Bookmakers' closing odds (last before the start) from finished matches in the scraper export."""
    out = []
    for item in (payload or {}).get("matches", []) or []:
        books = [b for b in item.get("closing_odds") or [] if b.get("odds_a", 0) > 1 and b.get("odds_b", 0) > 1]
        played = parse_time(item.get("played_at")) or parse_time(item.get("date"))
        ka, kb = team_key(item.get("team_a")), team_key(item.get("team_b"))
        if not books or not played or not ka or not kb:
            continue
        out.append({"_ka": ka, "_kb": kb, "_t": played, "books": len(books),
                    "odds": [round(sum(b["odds_a"] for b in books) / len(books), 3), round(sum(b["odds_b"] for b in books) / len(books), 3)]})
    return out


def attach_closing_odds(entry: dict[str, Any], closing: list[dict[str, Any]]) -> None:
    """Bookmaker odds of a logged prediction = average closing odds of the bookmakers listed for that match.
    They are the last odds before the start, so they replace the odds the scraper happened to see earlier."""
    start = parse_time(entry.get("starts_at"))
    ka, kb = team_key(entry.get("team_a")), team_key(entry.get("team_b"))
    if not start or not ka or not kb:
        return
    hits = [c for c in closing if {c["_ka"], c["_kb"]} == {ka, kb} and abs((c["_t"] - start).total_seconds()) <= 36 * 3600]
    if not hits:
        return
    c = min(hits, key=lambda h: abs((h["_t"] - start).total_seconds()))
    entry["bk_odds"] = c["odds"] if c["_ka"] == ka else [c["odds"][1], c["odds"][0]]
    entry["bk_source"], entry["bk_books"] = "closing", c["books"]


def update_prediction_log(log: list[dict[str, Any]], fixtures: list[dict[str, Any]], results: list[dict[str, Any]],
                          now: datetime, closing: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    by_id = {entry["id"]: entry for entry in log}
    for fixture in fixtures:
        pred = fixture.get("prediction")
        start = parse_time(fixture.get("starts_at"))
        if not pred or not start or start <= now or fixture["status"] == "live":
            continue  # never record or change a prediction after the start time
        entry = by_id.get(fixture["id"])
        if entry and entry.get("status") != "pending":
            continue
        match_market_ = ((fixture.get("market") or {}).get("markets") or {}).get("match") or {}
        market_a = match_market_.get("mid_a") if match_market_.get("reliable") else None
        # odds to back each side, as they stood at the last update before the start
        pm_odds = None
        if match_market_.get("reliable") and match_market_.get("ask_a") and match_market_.get("bid_a") is not None and match_market_["bid_a"] < 1:
            pm_odds = [round(1 / match_market_["ask_a"], 3), round(1 / (1 - match_market_["bid_a"]), 3)]
        bk = fixture.get("bookmaker") or {}
        bk_odds = [bk["close"]["a"], bk["close"]["b"]] if bk.get("fresh") and bk.get("close") else None
        by_id[fixture["id"]] = {
            "id": fixture["id"], "source": fixture["source"], "team_a": fixture["team_a"], "team_b": fixture["team_b"],
            "starts_at": fixture["starts_at"], "best_of": fixture.get("best_of"), "event": fixture.get("event"),
            "prob_a": pred["series_a"], "model_version": MODEL_VERSION, "predicted_at": iso(now),
            "first_predicted_at": (entry or {}).get("first_predicted_at") or iso(now), "status": "pending",
            "market_a": market_a if market_a is not None else (entry or {}).get("market_a"),
            "games_a": fixture.get("games_a"), "games_b": fixture.get("games_b"),
            "pm_odds": pm_odds or (entry or {}).get("pm_odds"),
            "bk_odds": bk_odds or (entry or {}).get("bk_odds"),
        }

    results_by_id = {str(r.get("id")): r for r in results}
    by_pair: dict[frozenset, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_pair[frozenset((r["_ka"], r["_kb"]))].append(r)
    for entry in by_id.values():
        if entry.get("status") != "pending":
            continue
        start = parse_time(entry.get("starts_at"))
        if not start or start > now:
            continue
        result = results_by_id.get(entry["id"])
        ka, kb = team_key(entry["team_a"]), team_key(entry["team_b"])
        if not result and ka and kb:
            candidates = [r for r in by_pair.get(frozenset((ka, kb)), []) if abs((r["_t"] - start).total_seconds()) <= 36 * 3600]
            result = candidates[0] if candidates else None
        if result:
            winner_key = result["_winner_key"]
            y = 1 if winner_key == ka else 0
            p = entry["prob_a"]
            if entry.get("market_a") is not None:
                entry["market_brier"] = round((entry["market_a"] - y) ** 2, 4)
            entry["value_bets"] = settle_value_bets(entry, p, y)
            entry.update({
                "status": "settled", "winner": entry["team_a"] if y else entry["team_b"],
                "correct": (p >= 0.5) == bool(y), "brier": round((p - y) ** 2, 4),
                "score": f"{result.get('score_a')}-{result.get('score_b')}" if result["_ka"] == ka else f"{result.get('score_b')}-{result.get('score_a')}",
                "settled_at": iso(now), "result_source": result.get("source"),
            })
        elif now - start > timedelta(days=7):
            entry.update({"status": "void", "settled_at": iso(now), "note": "No result found within 7 days."})
    for entry in by_id.values():
        start = parse_time(entry.get("starts_at"))
        if closing and start and start <= now:
            attach_closing_odds(entry, closing)
    # the value-bet rules apply to every graded entry, so changing them re-grades the history consistently
    for entry in by_id.values():
        if entry.get("status") == "settled" and entry.get("winner"):
            entry["value_bets"] = settle_value_bets(entry, entry["prob_a"], 1 if entry["winner"] == entry["team_a"] else 0)
    entries = sorted(by_id.values(), key=lambda e: e.get("starts_at") or "", reverse=True)
    return entries[:3000]


def settle_value_bets(entry: dict[str, Any], p: float, y: int) -> list[dict[str, Any]]:
    """A 1-unit bet on the side the model valued (edge >= VALUE_MIN_EDGE at the last pre-start odds), per odds source."""
    bets = []
    for source, odds in (("polymarket", entry.get("pm_odds")), ("bookmaker", entry.get("bk_odds"))):
        if not odds or len(odds) != 2 or not all(o and o > 1 for o in odds):
            continue
        side, q, o = max((("a", p, odds[0]), ("b", 1 - p, odds[1])), key=lambda x: x[1] - 1 / x[2])
        edge = q - 1 / o
        if edge < VALUE_MIN_EDGE or not value_allowed(o, entry):
            continue
        won = (side == "a") == bool(y)
        bets.append({"source": source, "side": side, "odds": o, "edge": round(edge, 4), "won": won,
                     "profit": round(o - 1 if won else -1.0, 3)})
    return bets


def log_summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    settled = [e for e in entries if e.get("status") == "settled"]
    out = {"pending": sum(e.get("status") == "pending" for e in entries), "settled": len(settled),
           "void": sum(e.get("status") == "void" for e in entries)}
    if settled:
        out["accuracy"] = round(sum(e["correct"] for e in settled) / len(settled), 4)
        out["brier"] = round(sum(e["brier"] for e in settled) / len(settled), 4)
    priced = [e for e in settled if e.get("market_brier") is not None]
    if priced:  # same matches, model vs the market price at the last update before the start
        out["vs_market"] = {"matches": len(priced),
                            "model_brier": round(sum(e["brier"] for e in priced) / len(priced), 4),
                            "market_brier": round(sum(e["market_brier"] for e in priced) / len(priced), 4)}
    bets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in settled:
        for b in e.get("value_bets") or []:
            bets[b["source"]].append(b)
    if bets:  # flat 1-unit stakes on every value pick, at the last odds before the start
        out["value_bets"] = {src: {"bets": len(bs), "wins": sum(b["won"] for b in bs), "profit": round(sum(b["profit"] for b in bs), 2),
                                   "roi": round(sum(b["profit"] for b in bs) / len(bs), 4)} for src, bs in bets.items()}
    return out


# ---------------------------------------------------------------- build
def build(root: Path, now: datetime | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    now = now or datetime.now(timezone.utc)
    ps_results = read_json(root / "data/results-pandascore.json") or {}
    hltv_results = read_json(root / "data/results-hltv.json") or {}
    csv_import = read_js_payload(root / "data/hltv-data.js") or {}
    results = combine_results([
        ps_results.get("matches", []) or [],
        hltv_results.get("matches", []) or [],
        results_from_csv_import(csv_import),
    ])
    results = [r for r in results if r["_t"] <= now]

    rankings = csv_import.get("rankings") or []
    (half_life, prior_sd, rank_slope), backtest, tuning, split_index = cached_tuning(root, results, rankings, now)
    rank_prior = RankPrior(rankings, rank_slope, team_key) if rank_slope else None
    fit = BTFit(half_life, prior_sd, iterations=200).fit(results, now, None, rank_prior(now) if rank_prior else None)
    games: dict[str, int] = defaultdict(int)
    for row in results:
        games[row["_ka"]] += 1
        games[row["_kb"]] += 1

    # team records and weekly rating snapshots (trend, change over ~30 days)
    names: dict[str, str] = {}
    team_rows: dict[str, list] = defaultdict(list)
    for row in results:
        names[row["_ka"]], names[row["_kb"]] = row["team_a"], row["team_b"]
        for key, opp, won, sf, sa in ((row["_ka"], row["team_b"], row["winner"] == "a", row.get("score_a"), row.get("score_b")),
                                      (row["_kb"], row["team_a"], row["winner"] == "b", row.get("score_b"), row.get("score_a"))):
            team_rows[key].append([iso(row["_t"])[:10], opp, "W" if won else "L",
                                   f"{sf}-{sa}" if sf is not None and sa is not None else None,
                                   row.get("event"), row.get("best_of")])
    history: dict[str, list] = defaultdict(list)
    snapshot_30d: dict[str, float] = {}
    warm = None
    for weeks_back in range(TREND_WEEKS, 0, -1):
        at = now - timedelta(weeks=weeks_back)
        past = [r for r in results if r["_t"] < at]
        if not past:
            continue
        snap = BTFit(half_life, prior_sd, iterations=40 if warm else 120).fit(past, at, warm,
                                                                               rank_prior(at) if rank_prior else None)
        warm = snap.rating
        for key, value in snap.rating.items():
            history[key].append(round(value, 1))
        if weeks_back == 4:
            snapshot_30d = dict(snap.rating)
    for key, value in fit.rating.items():
        history[key].append(round(value, 1))

    # per-map layer on top of the overall rating (HLTV maps only); used only if the backtest shows a gain
    maps = map_rows(csv_import, team_key, parse_time)
    map_test = map_backtest(results, maps, half_life, prior_sd, rank_prior)
    offsets = MapOffsets(map_test["tau"]).fit(maps, fit, now)
    pool = active_pool(maps, now) if maps else []
    expected: dict[tuple[str, str], float] = defaultdict(float)
    for r in maps:
        p_ = offsets.p(fit, r["_ka"], r["_kb"], r["map"]) if map_test["tau"] else fit.p_map(r["_ka"], r["_kb"])
        expected[(r["_ka"], r["map"])] += p_
        expected[(r["_kb"], r["map"])] += 1 - p_

    def map_record(key: str | None) -> dict[str, Any]:
        out = {}
        for name in pool:
            n = offsets.played.get((key, name), 0) if key else 0
            if n:
                out[name] = {"played": int(n), "won": int(offsets.won[(key, name)]),
                             "expected": round(expected[(key, name)], 2),
                             "offset": round(offsets.off.get((key, name), 0.0) / (math.log(10) / 400), 1)}
        return out

    # map veto tendencies (HLTV veto data) and the chronological check of the map predictions
    vrows = veto_model.veto_rows(csv_import, team_key, parse_time)
    veto_tend = veto_model.fit(vrows, now)
    veto_base = veto_model.pool_average(veto_tend)
    veto_pool = (vrows[-1]["pool"] if vrows and len(vrows[-1]["pool"]) == 7 else pool)
    veto_check = veto_model.backtest(vrows) if vrows else {"matches": 0, "note": "No veto data exported yet."}

    fixtures = fixtures_from_sources(read_js_payload(root / "matches-data.js"),
                                     read_json(root / "data/hltv-fixtures.json"), now)
    by_pair: dict[frozenset, list[dict[str, Any]]] = defaultdict(list)
    for row in results:
        by_pair[frozenset((row["_ka"], row["_kb"]))].append(row)
    fixture_keys = set()
    for fixture in fixtures:
        ka, kb = fixture["_ka"], fixture["_kb"]
        fixture_keys.update(k_ for k_ in (ka, kb) if k_)
        fixture["rating_a"] = round(fit.rating[ka], 1) if ka in fit.rating else None
        fixture["rating_b"] = round(fit.rating[kb], 1) if kb in fit.rating else None
        fixture["games_a"] = games.get(ka, 0) if ka else 0
        fixture["games_b"] = games.get(kb, 0) if kb else 0
        fixture["team_a_key"], fixture["team_b_key"] = ka, kb
        meetings = by_pair.get(frozenset((ka, kb)), []) if ka and kb else []
        fixture["h2h"] = [{
            "date": iso(m["_t"])[:10], "event": m.get("event"), "best_of": m.get("best_of"),
            "winner": fixture["team_a"] if m["_winner_key"] == ka else fixture["team_b"],
            "score": (f"{m.get('score_a')}-{m.get('score_b')}" if m["_ka"] == ka else f"{m.get('score_b')}-{m.get('score_a')}")
                     if m.get("score_a") is not None else None,
        } for m in meetings[-10:][::-1]]
        if ka and kb and fixture["games_a"] >= MIN_GAMES and fixture["games_b"] >= MIN_GAMES:
            pm = fit.p_map(ka, kb)
            ps = p_series(pm, fixture.get("best_of"))
            fixture["prediction"] = {"map_a": round(pm, 4), "series_a": round(ps, 4),
                                     "outcomes": {key: round(v, 4) for key, v in series_outcomes(pm, fixture.get("best_of")).items()},
                                     "maps": {name: round(offsets.p(fit, ka, kb, name), 4) for name in pool}}
        else:
            fixture["prediction"] = None
        fixture["map_records"] = {"a": map_record(ka), "b": map_record(kb)} if pool else None
        fixture["veto"] = veto_model.for_fixture(veto_tend, veto_base, veto_pool, ka, kb, fixture.get("best_of")) if vrows else None

    flow_data = read_json(root / "data/flow-polymarket.json")
    market_info = attach_markets(fixtures, read_json(root / "data/odds-polymarket.json"),
                                 read_json(root / "data/odds-history.json"), flow_data, now)
    hltv_rows = read_bookmaker_odds(root / "data/hltv/import/bookmaker_odds.csv")
    bookmaker_matched = attach_bookmaker(fixtures, hltv_rows, now)
    market_info["bookmaker_matched"] = bookmaker_matched
    market_info["hltv_listing"] = attach_hltv_listing(fixtures, hltv_rows, now)
    for fixture in fixtures:
        fixture["anomaly"] = market_anomaly(fixture, now)
    for fixture in fixtures:
        del fixture["_ka"], fixture["_kb"]

    old_log = read_json(root / "data/prediction-log.json") or {}
    log_entries = update_prediction_log(old_log.get("entries", []) if isinstance(old_log, dict) else [], fixtures, results, now,
                                        closing_odds_index(csv_import))

    recent_cut = now - timedelta(days=180)
    teams = {}
    for key, rows in team_rows.items():
        recent = [r for r in rows if r[0] >= iso(recent_cut)[:10]]
        if key not in fixture_keys and len(recent) < 5:
            continue
        if key not in fit.rating:
            continue
        before = snapshot_30d.get(key)
        teams[key] = {
            "name": names[key], "rating": round(fit.rating[key], 1), "games": games[key],
            "prior": round(fit.mu.get(key, UNKNOWN_TIER_PRIOR), 1),
            "wins": sum(r[2] == "W" for r in rows), "losses": sum(r[2] == "L" for r in rows),
            "last_played": rows[-1][0], "rating_30d_ago": round(before, 1) if before is not None else None,
            "recent": rows[-TEAM_RESULTS_KEPT:][::-1],
            "trend": history[key][-(TREND_WEEKS + 1):],
        }

    sources = read_json(root / "data/source-status.json") or {}
    payload = {
        "schema_version": 1, "project": "CS2EDGE", "model_version": MODEL_VERSION, "generated_at": iso(now),
        "parameters": {"half_life_days": half_life, "prior_sd": prior_sd, "min_games": MIN_GAMES,
                       "value_min_edge": VALUE_MIN_EDGE, "value_max_odds": VALUE_MAX_ODDS, "value_min_games": VALUE_MIN_GAMES,
                       "prior_source": "hltv_ranking" if rank_slope else "event_tier", "rank_slope": rank_slope,
                       "rank_anchor": {"rank": RankPrior.ANCHOR_RANK, "rating": RankPrior.ANCHOR_RATING},
                       "tier_prior": TIER_PRIOR, "unknown_tier_prior": UNKNOWN_TIER_PRIOR},
        "inputs": {
            "pandascore_results": ps_results.get("match_count", 0), "pandascore_collected_at": ps_results.get("collected_at"),
            "pandascore_backfill_complete": ps_results.get("backfill_complete"),
            "hltv_results": hltv_results.get("match_count", 0), "hltv_collected_at": hltv_results.get("collected_at"),
            "hltv_csv_matches": len(csv_import.get("matches", []) or []),
            "combined_matches": len(results),
            "first_match": iso(results[0]["_t"]) if results else None,
            "last_match": iso(results[-1]["_t"]) if results else None,
            "source_status": sources,
        },
        "backtest": {**backtest, "method": "Chronological replay: ratings refitted every day from earlier matches only; half-life and "
                               "prior strength tuned on the first 70% of eligible matches, metrics on the last 30%.",
                     "tuning": tuning},
        "map_model": {**map_test, "pool": pool,
                      "method": "Overall rating plus a team-by-map adjustment fitted on HLTV map results, shrunk towards 0; "
                                "the adjustment size is tuned by daily chronological refits and set to 0 unless it "
                                "predicted unseen maps better."},
        "veto_model": {**veto_check, "teams_with_vetoes": len(veto_tend), "vetoes": len(vrows), "pool": veto_pool,
                       "method": "Each team's bans and picks (weighted towards recent matches, smoothed to the pool average) are "
                                 "used to simulate the veto with both possible starting teams."},
        "market": market_info,
        "opportunities": opportunities(fixtures, now),
        "anomalies": sorted(({"fixture_id": f["id"], "team_a": f["team_a"], "team_b": f["team_b"], "starts_at": f.get("starts_at"),
                              "status": f.get("status"), "event": f.get("event"), "tier": f.get("tier"), **f["anomaly"]}
                             for f in fixtures if f.get("anomaly")), key=lambda a: -a["score"]),
        "flow": flow_summary(flow_data, fixtures),
        "prediction_log_summary": log_summary(log_entries),
        "fixtures": fixtures,
        "teams": teams,
        "prediction_log": log_entries[:400],
    }
    return payload, log_entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Build CS2EDGE ratings and predictions.")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("data/model.js"))
    parser.add_argument("--log", type=Path, default=Path("data/prediction-log.json"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    payload, log_entries = build(args.root)
    out = args.root / args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("window.CS2EDGE_MODEL = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    (args.root / args.log).write_text(json.dumps({"schema_version": 1, "model_version": MODEL_VERSION, "entries": log_entries},
                                                 ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LOG.info("Model %s: %s results, half-life=%sd prior_sd=%s, %s fixtures (%s with prediction), %s teams, holdout %s",
             MODEL_VERSION, payload["inputs"]["combined_matches"], payload["parameters"]["half_life_days"],
             payload["parameters"]["prior_sd"], len(payload["fixtures"]),
             sum(1 for f in payload["fixtures"] if f["prediction"]), len(payload["teams"]), payload["backtest"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
