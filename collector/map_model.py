"""Per-map strength on top of the overall Bradley-Terry rating.

P(A wins map m) = logistic( C*(R_A - R_B) + o[A,m] - o[B,m] )
R comes from the overall fit (all PandaScore + HLTV series). o[team,map] is a team's extra strength on
one map, fitted on HLTV map results only (the only source with map names), each map weighted by
0.5^(age / half_life) and shrunk to 0 by a Gaussian prior with standard deviation `tau` (logit units).
With little data o stays near 0, so the per-map chance falls back to the overall map chance.

tau is picked by a chronological backtest (refit every day from earlier matches only): the first part of
the days tunes tau, the remaining days are the holdout. tau = 0 (no map effect) is always a candidate,
so per-map differences are shown only when they predicted unseen maps better than the overall rating.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Callable

from collector.rating_bt import BTFit

C = math.log(10) / 400.0
TAUS = (0.0, 0.15, 0.25, 0.35, 0.5)
HALF_LIFE_DAYS = 60.0
TUNE_SHARE = 0.6
MIN_GAIN = 0.002            # tau > 0 must beat tau = 0 by this log loss on the tuning days
MIN_POOL_SHARE = 0.04       # maps below this share of recent plays are not in the active pool
MIN_TEAM_GAMES = 8          # same eligibility as the series model


def map_rows(payload: dict[str, Any] | None, team_key: Callable[[str], str | None],
             parse_time: Callable[[Any], datetime | None]) -> list[dict[str, Any]]:
    """One row per played map from the normalized HLTV import (forfeits and 'Default' maps skipped)."""
    rows = []
    for m in (payload or {}).get("matches", []) or []:
        if m.get("forfeit") or not m.get("team_a") or not m.get("team_b"):
            continue
        ka, kb = team_key(m["team_a"]), team_key(m["team_b"])
        played = parse_time(m.get("played_at")) or parse_time(m.get("date"))
        if not ka or not kb or ka == kb or not played:
            continue
        for n, mp in enumerate(m.get("maps") or []):
            name, winner = mp.get("map"), mp.get("winner")
            if not name or name == "Default" or winner not in (m["team_a"], m["team_b"]):
                continue
            score = str(mp.get("score") or "")
            if not any(ch.isdigit() for ch in score):
                continue
            picked = mp.get("picked_by")
            rows.append({"_ka": ka, "_kb": kb, "map": name, "y": 1 if winner == m["team_a"] else 0,
                         "_t": played + timedelta(minutes=50 * n),
                         "pick": "a" if picked == m["team_a"] else "b" if picked == m["team_b"] else None})
    rows.sort(key=lambda r: r["_t"])
    return rows


class MapOffsets:
    def __init__(self, tau: float, half_life: float = HALF_LIFE_DAYS, iterations: int = 30):
        self.tau = tau
        self.half_life = half_life
        self.iterations = iterations
        self.off: dict[tuple[str, str], float] = {}
        self.played: dict[tuple[str, str], float] = defaultdict(float)
        self.won: dict[tuple[str, str], float] = defaultdict(float)

    def fit(self, rows: list[dict[str, Any]], base: BTFit, now: datetime) -> "MapOffsets":
        for r in rows:
            for key, won in (((r["_ka"], r["map"]), r["y"]), ((r["_kb"], r["map"]), 1 - r["y"])):
                self.played[key] += 1
                self.won[key] += won
        if self.tau <= 0:
            return self
        lam = math.log(2) / self.half_life
        data = []
        for r in rows:
            w = math.exp(-lam * max(0.0, (now - r["_t"]).total_seconds() / 86400))
            if w >= 1e-3:
                data.append((r["_ka"], r["_kb"], r["map"], r["y"], w, C * (base.get(r["_ka"]) - base.get(r["_kb"]))))
        off: dict[tuple[str, str], float] = defaultdict(float)
        inv_var = 1.0 / self.tau ** 2
        keys = {(d[0], d[2]) for d in data} | {(d[1], d[2]) for d in data}
        for _ in range(self.iterations):
            g = {k: -off[k] * inv_var for k in keys}
            h = {k: inv_var for k in keys}
            for ka, kb, mp, y, w, z in data:
                p = 1.0 / (1.0 + math.exp(-(z + off[(ka, mp)] - off[(kb, mp)])))
                g[(ka, mp)] += w * (y - p)
                g[(kb, mp)] -= w * (y - p)
                c = w * p * (1 - p)
                h[(ka, mp)] += c
                h[(kb, mp)] += c
            step = 0.0
            for k in keys:
                d = max(-0.5, min(0.5, 0.8 * g[k] / h[k]))
                off[k] += d
                step = max(step, abs(d))
            if step < 1e-4:
                break
        self.off = dict(off)
        return self

    def p(self, base: BTFit, ka: str, kb: str, mp: str) -> float:
        z = C * (base.get(ka) - base.get(kb)) + self.off.get((ka, mp), 0.0) - self.off.get((kb, mp), 0.0)
        return 1.0 / (1.0 + math.exp(-z))


def _logloss(pairs: list[tuple[float, int]]) -> float | None:
    if not pairs:
        return None
    eps = 1e-6
    return sum(-(y * math.log(max(p, eps)) + (1 - y) * math.log(max(1 - p, eps))) for p, y in pairs) / len(pairs)


def backtest(results: list[dict[str, Any]], maps: list[dict[str, Any]], half_life: float, prior_sd: float,
             prior_at: Callable[[datetime], dict[str, float]] | None = None) -> dict[str, Any]:
    """Daily refits; returns per-tau log loss on tuning and holdout days and the chosen tau."""
    if len(maps) < 300:
        return {"tau": 0.0, "note": f"Only {len(maps)} HLTV maps; per-map effects not used yet.", "maps": len(maps)}
    days = sorted({r["_t"].date() for r in maps})
    days = days[3:]  # need a few days of map history first
    if len(days) < 10:
        return {"tau": 0.0, "note": "Map history shorter than 2 weeks; per-map effects not used yet.", "maps": len(maps)}
    split_day = days[int(len(days) * TUNE_SHARE)]
    preds: dict[float, list[tuple[float, int, bool]]] = {t: [] for t in TAUS}
    warm = None
    games: dict[str, int] = defaultdict(int)
    ri = 0
    for day in days:
        start = datetime.combine(day, datetime.min.time(), tzinfo=maps[0]["_t"].tzinfo)
        while ri < len(results) and results[ri]["_t"] < start:
            games[results[ri]["_ka"]] += 1
            games[results[ri]["_kb"]] += 1
            ri += 1
        past = results[:ri]
        base = BTFit(half_life, prior_sd, iterations=60 if warm is None else 20).fit(
            past, start, warm, prior_at(start) if prior_at else None)
        warm = base.rating
        hist = [r for r in maps if r["_t"] < start]
        today = [r for r in maps if r["_t"].date() == day
                 and games[r["_ka"]] >= MIN_TEAM_GAMES and games[r["_kb"]] >= MIN_TEAM_GAMES]
        if not today:
            continue
        for tau in TAUS:
            mo = MapOffsets(tau).fit(hist, base, start)
            preds[tau].extend((mo.p(base, r["_ka"], r["_kb"], r["map"]), r["y"], day >= split_day) for r in today)
    tune = {t: _logloss([(p, y) for p, y, h in v if not h]) for t, v in preds.items()}
    hold = {t: _logloss([(p, y) for p, y, h in v if h]) for t, v in preds.items()}
    best = min((t for t in TAUS if t > 0 and tune[t] is not None), key=lambda t: tune[t], default=0.0)
    chosen = best if tune.get(0.0) is not None and tune[best] is not None and tune[best] <= tune[0.0] - MIN_GAIN else 0.0
    n_hold = sum(1 for _, _, h in preds[0.0] if h)
    r4 = lambda v: round(v, 4) if v is not None else None
    return {"tau": chosen, "maps": len(maps), "evaluated_maps": len(preds[0.0]), "holdout_maps": n_hold,
            "split_day": split_day.isoformat(), "half_life_days": HALF_LIFE_DAYS,
            "tuning_log_loss": {str(t): r4(v) for t, v in tune.items()},
            "holdout_log_loss": {str(t): r4(v) for t, v in hold.items()},
            "holdout_without_map_effects": r4(hold.get(0.0)), "holdout_with_map_effects": r4(hold.get(chosen)),
            "holdout_best_tau_found": r4(hold.get(best)), "best_tau_on_tuning": best}


def active_pool(maps: list[dict[str, Any]], now: datetime, days: int = 30) -> list[str]:
    recent = [r["map"] for r in maps if r["_t"] >= now - timedelta(days=days)] or [r["map"] for r in maps]
    counts: dict[str, int] = defaultdict(int)
    for name in recent:
        counts[name] += 1
    total = sum(counts.values()) or 1
    return sorted((m for m, c in counts.items() if c / total >= MIN_POOL_SHARE), key=lambda m: -counts[m])
