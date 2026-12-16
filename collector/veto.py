"""Map veto tendencies and likely maps, from HLTV veto data exported by the owner's scraper.

For every team: how often it banned / picked each map (time-weighted, smoothed towards the pool average).
For a fixture: the veto is simulated many times with both possible starting teams, using each team's
tendencies, which gives the chance that each map is played and who is likely to pick it.

Order of a standard CS2 veto (7-map pool):
  BO1: A ban, B ban, A ban, B ban, A ban, B ban, left over
  BO3: A ban, B ban, A pick, B pick, A ban, B ban, left over (decider)
  BO5: A ban, B ban, A pick, B pick, A pick, B pick, left over
The starting team is unknown before the match, so both orders count half.

A chronological check (predict each match's maps from earlier vetoes only) is reported so the page can say
how much better than "every map equally likely" this is.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Callable

ORDERS = {
    1: [("a", "ban"), ("b", "ban"), ("a", "ban"), ("b", "ban"), ("a", "ban"), ("b", "ban")],
    3: [("a", "ban"), ("b", "ban"), ("a", "pick"), ("b", "pick"), ("a", "ban"), ("b", "ban")],
    5: [("a", "ban"), ("b", "ban"), ("a", "pick"), ("b", "pick"), ("a", "pick"), ("b", "pick")],
}
HALF_LIFE_DAYS = 45.0
PRIOR_WEIGHT = 2.0       # pseudo-observations of the pool-wide average behind every team's tendencies
SIMULATIONS = 2000


class Tendencies:
    """Weighted counts of a team's bans and picks per map (choices made, and maps it could have chosen)."""

    def __init__(self) -> None:
        self.ban: dict[str, float] = defaultdict(float)
        self.pick: dict[str, float] = defaultdict(float)
        self.ban_n = 0.0
        self.pick_n = 0.0
        self.vetoes = 0

    def summary(self, top: int = 3) -> dict[str, Any]:
        def share(counts, n):
            return [[m, round(c / n, 3)] for m, c in sorted(counts.items(), key=lambda x: -x[1])[:top]] if n else []
        return {"vetoes": self.vetoes, "bans": share(self.ban, self.ban_n), "picks": share(self.pick, self.pick_n)}


def veto_rows(payload: dict[str, Any] | None, team_key: Callable[[str], str | None],
              parse_time: Callable[[Any], datetime | None]) -> list[dict[str, Any]]:
    rows = []
    for m in (payload or {}).get("matches", []) or []:
        veto = m.get("veto") or []
        if not veto or m.get("forfeit"):
            continue
        played = parse_time(m.get("played_at")) or parse_time(m.get("date"))
        ka, kb = team_key(m.get("team_a")), team_key(m.get("team_b"))
        if not played or not ka or not kb:
            continue
        names = {team_key(m.get("team_a")): "a", team_key(m.get("team_b")): "b"}
        steps = []
        for v in sorted(veto, key=lambda x: x.get("step") or 0):
            side = names.get(team_key(v.get("team"))) if v.get("team") else None
            steps.append((side, v["action"], v["map"]))
        maps_played = [mp.get("map") for mp in m.get("maps") or [] if mp.get("map")]
        rows.append({"_t": played, "_ka": ka, "_kb": kb, "best_of": m.get("best_of"), "steps": steps,
                     "pool": sorted({s[2] for s in steps}), "played": maps_played})
    rows.sort(key=lambda r: r["_t"])
    return rows


def fit(rows: list[dict[str, Any]], now: datetime) -> dict[str, Tendencies]:
    lam = math.log(2) / HALF_LIFE_DAYS
    out: dict[str, Tendencies] = defaultdict(Tendencies)
    for r in rows:
        if r["_t"] > now:
            continue
        w = math.exp(-lam * max(0.0, (now - r["_t"]).total_seconds() / 86400))
        for key, side in ((r["_ka"], "a"), (r["_kb"], "b")):
            t = out[key]
            t.vetoes += 1
            for s, action, mp in r["steps"]:
                if s != side:
                    continue
                if action == "ban":
                    t.ban[mp] += w
                    t.ban_n += w
                elif action == "pick":
                    t.pick[mp] += w
                    t.pick_n += w
    return out


def _weights(t: Tendencies | None, kind: str, avail: list[str], base: dict[str, float]) -> list[float]:
    counts, n = ((t.ban, t.ban_n) if kind == "ban" else (t.pick, t.pick_n)) if t else ({}, 0.0)
    return [(counts.get(m, 0.0) + PRIOR_WEIGHT * base.get(m, 1 / len(avail))) / (n + PRIOR_WEIGHT) + 1e-6 for m in avail]


def pool_average(tend: dict[str, Tendencies]) -> dict[str, dict[str, float]]:
    out = {}
    for kind in ("ban", "pick"):
        tot: dict[str, float] = defaultdict(float)
        n = 0.0
        for t in tend.values():
            counts, cn = (t.ban, t.ban_n) if kind == "ban" else (t.pick, t.pick_n)
            for m, c in counts.items():
                tot[m] += c
            n += cn
        out[kind] = {m: c / n for m, c in tot.items()} if n else {}
    return out


def simulate(ta: Tendencies | None, tb: Tendencies | None, pool: list[str], best_of: int | None,
             base: dict[str, dict[str, float]], sims: int = SIMULATIONS, seed: int = 7) -> dict[str, Any] | None:
    order = ORDERS.get(best_of or 3)
    if not order or len(pool) != 7:
        return None
    rng = random.Random(seed)
    played = defaultdict(float)
    picked_by = {"a": defaultdict(float), "b": defaultdict(float)}
    decider = defaultdict(float)
    for i in range(sims):
        first = "a" if i % 2 == 0 else "b"           # both starting orders, half each
        who = {"a": first, "b": "b" if first == "a" else "a"}
        avail = list(pool)
        for slot, action in order:
            side = who[slot]
            t = ta if side == "a" else tb
            ws = _weights(t, action, avail, base.get(action, {}))
            mp = rng.choices(avail, weights=ws)[0]
            avail.remove(mp)
            if action == "pick":
                played[mp] += 1
                picked_by[side][mp] += 1
        last = avail[0]                               # left over: the decider (BO3/BO5) or the only map (BO1)
        played[last] += 1
        decider[last] += 1
    return {
        "maps": {m: {"played": round(played[m] / sims, 3), "pick_a": round(picked_by["a"][m] / sims, 3),
                     "pick_b": round(picked_by["b"][m] / sims, 3), "decider": round(decider[m] / sims, 3)} for m in pool},
    }


def backtest(rows: list[dict[str, Any]], share: float = 0.3) -> dict[str, Any]:
    """Predict which maps each later match played from earlier vetoes only; Brier vs 'all maps equal'."""
    eligible = [r for r in rows if len(r["pool"]) == 7 and r["best_of"] in (1, 3, 5)]
    if len(eligible) < 100:
        return {"matches": 0, "note": f"Only {len(eligible)} matches with a full veto; not enough to test yet."}
    start = int(len(eligible) * (1 - share))
    brier_model = brier_flat = 0.0
    n_cells = 0
    hits = total = 0
    random_hits = 0.0
    cache_day, tend, base = None, None, None
    for r in eligible[start:]:
        day = r["_t"].date()
        if day != cache_day:
            past = [x for x in rows if x["_t"] < r["_t"] - timedelta(hours=1)]
            tend = fit(past, r["_t"])
            base = pool_average(tend)
            cache_day = day
        sim = simulate(tend.get(r["_ka"]), tend.get(r["_kb"]), r["pool"], r["best_of"], base, sims=400)
        if not sim:
            continue
        n_maps = {1: 1, 3: 3, 5: 5}[r["best_of"]]
        actual = set(s[2] for s in r["steps"] if s[1] in ("pick", "left"))
        for m in r["pool"]:
            y = 1.0 if m in actual else 0.0
            brier_model += (sim["maps"][m]["played"] - y) ** 2
            brier_flat += (n_maps / 7 - y) ** 2
            n_cells += 1
        top = sorted(r["pool"], key=lambda m: -sim["maps"][m]["played"])[:n_maps]
        hits += len(set(top) & actual)
        total += n_maps
        random_hits += n_maps * n_maps / 7
    if not n_cells:
        return {"matches": 0, "note": "No testable matches."}
    return {"matches": round(n_cells / 7), "brier": round(brier_model / n_cells, 4),
            "brier_equal_maps": round(brier_flat / n_cells, 4), "top_maps_hit_rate": round(hits / total, 3),
            "top_maps_hit_rate_random": round(random_hits / total, 3)}


def for_fixture(tend: dict[str, Tendencies], base: dict[str, dict[str, float]], pool: list[str],
                ka: str | None, kb: str | None, best_of: int | None) -> dict[str, Any] | None:
    ta, tb = tend.get(ka) if ka else None, tend.get(kb) if kb else None
    if not ta and not tb:
        return None
    sim = simulate(ta, tb, pool, best_of, base)
    if not sim:
        return None
    sim["a"] = ta.summary() if ta else None
    sim["b"] = tb.summary() if tb else None
    return sim
