"""Joint map-level Bradley-Terry ratings (all matches fitted at once), anchored by event tier.

Why not only Elo: Elo updates the two teams of one match. Lower-tier teams mostly play each other, so a
team that dominates a weak pool keeps gaining until it finally meets a strong team, and even then only
that one team is corrected. A joint fit uses every result at the same time: when teams of a weak pool
lose to stronger pools, the whole pool moves down together (transitivity), and each team's rating is
anchored to the tier of the events it plays (a Gaussian prior), so dominance inside D-tier events
cannot by itself reach S-tier levels.

Model (per map): P(A wins a map) = 1 / (1 + 10^(-(r_A - r_B) / 400))
Maximum a posteriori over all past matches, each weighted by 0.5^(age / half_life):
    sum_matches w * [maps_A * log p + maps_B * log (1 - p)]  -  sum_teams (r - mu_team)^2 / (2 * sd^2)
mu_team = average tier prior of the events the team played (time weighted); teams without tier
information (HLTV-only) use UNKNOWN_TIER_PRIOR. Solved by damped Newton steps (diagonal Hessian).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime
from typing import Any

C = math.log(10) / 400.0
TIER_PRIOR = {"s": 1620.0, "a": 1560.0, "b": 1500.0, "c": 1450.0, "d": 1400.0}
UNKNOWN_TIER_PRIOR = 1450.0


def maps_of(row: dict[str, Any]) -> tuple[int, int]:
    """Maps won by A and B; series without map scores count as 1-0."""
    sa, sb = row.get("score_a"), row.get("score_b")
    if isinstance(sa, int) and isinstance(sb, int) and 0 < sa + sb <= 9 and (sa > sb) == (row["winner"] == "a"):
        return sa, sb
    return (1, 0) if row["winner"] == "a" else (0, 1)


class BTFit:
    def __init__(self, half_life_days: float = 90.0, prior_sd: float = 120.0, iterations: int = 60):
        self.half_life = half_life_days
        self.prior_sd = prior_sd
        self.iterations = iterations
        self.rating: dict[str, float] = {}
        self.mu: dict[str, float] = {}

    def fit(self, rows: list[dict[str, Any]], now: datetime, warm: dict[str, float] | None = None) -> "BTFit":
        lam = math.log(2) / self.half_life
        data = []
        tier_w: dict[str, float] = defaultdict(float)
        tier_sum: dict[str, float] = defaultdict(float)
        for r in rows:
            age = max(0.0, (now - r["_t"]).total_seconds() / 86400)
            w = math.exp(-lam * age)
            if w < 1e-3:
                continue
            a, b = maps_of(r)
            data.append((r["_ka"], r["_kb"], a, b, w))
            tier = (r.get("tier") or "").lower()
            if tier in TIER_PRIOR:
                for k in (r["_ka"], r["_kb"]):
                    tier_w[k] += w
                    tier_sum[k] += w * TIER_PRIOR[tier]
        teams = {k for d in data for k in d[:2]}
        self.mu = {k: (tier_sum[k] / tier_w[k]) if tier_w[k] > 0 else UNKNOWN_TIER_PRIOR for k in teams}
        r = {k: (warm or {}).get(k, self.mu[k]) for k in teams}
        inv_var = 1.0 / (self.prior_sd ** 2)
        for _ in range(self.iterations):
            g = {k: -(r[k] - self.mu[k]) * inv_var for k in teams}
            h = {k: inv_var for k in teams}
            for ka, kb, a, b, w in data:
                p = 1.0 / (1.0 + math.exp(-C * (r[ka] - r[kb])))
                n = a + b
                grad = w * C * (a - n * p)
                curv = w * C * C * n * p * (1 - p)
                g[ka] += grad
                g[kb] -= grad
                h[ka] += curv
                h[kb] += curv
            max_step = 0.0
            for k in teams:
                step = max(-60.0, min(60.0, 0.8 * g[k] / h[k]))  # damped Newton, bounded
                r[k] += step
                max_step = max(max_step, abs(step))
            if max_step < 0.05:
                break
        self.rating = r
        return self

    def get(self, key: str) -> float:
        return self.rating.get(key, self.mu.get(key, UNKNOWN_TIER_PRIOR))

    def p_map(self, ka: str, kb: str) -> float:
        return 1.0 / (1.0 + 10 ** ((self.get(kb) - self.get(ka)) / 400.0))


def chronological(results: list[dict[str, Any]], half_life: float, prior_sd: float, min_games: int,
                  record_from: int = 0, p_series=None) -> list[dict[str, Any]]:
    """Refit once per calendar day using only earlier matches; predict that day's matches."""
    games: dict[str, int] = defaultdict(int)
    evaluations = []
    fit: BTFit | None = None
    day = None
    for i, row in enumerate(results):
        d = row["_t"].date()
        if i >= record_from and d != day:
            past = results[:i]
            prev = fit.rating if fit else None
            fit = BTFit(half_life, prior_sd, iterations=60 if prev is None else 25).fit(past, row["_t"], prev)
            day = d
        ka, kb = row["_ka"], row["_kb"]
        if i >= record_from and fit and games[ka] >= min_games and games[kb] >= min_games:
            pm = fit.p_map(ka, kb)
            ps = p_series(pm, row.get("best_of")) if p_series else pm
            evaluations.append({"i": i, "p": ps, "pm": pm, "y": 1 if row["winner"] == "a" else 0, "row": row})
        games[ka] += 1
        games[kb] += 1
    return evaluations
