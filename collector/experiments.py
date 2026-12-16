"""Reproducible model experiments (not used by the production model).

    python -m collector.experiments

1. Lineup form (collector/form.py): logit(p_map) + beta * (form_A - form_B). Lineup data exists only for the
   HLTV scraper window, so beta is fitted on the first half of the matches that have form for both teams
   and evaluated on the second half (chronological). The HLTV record of the predicted series itself is
   excluded (sources timestamp the same series minutes apart - including it leaks the result).
2. Probability scale: p_map = sigmoid(s * logit(p_map)), s tuned on the model's tuning part, evaluated on its holdout.

Adopt a change only if the out-of-sample log loss improves with a bootstrap interval that excludes zero.

Results, 16 Dec 2026 (5031 results, HLTV lineups 15 Nov - 15 Dec, model bt-map-v2 90d / sd 120):
- form: 307 matches with form for both teams; best beta on the fit half = -1.0; test n=154,
  log-loss gain -0.0004 (90% CI -0.010 .. 0.009). Not adopted. Form alone picks the winner 58% of the
  time but agrees with the rating favourite in 66% of matches - it adds nothing beyond the rating yet.
  (Including the predicted series' own HLTV record produced a fake gain 0.624 -> 0.561.)
- scale: s=0.9; holdout n=737, gain 0.0007 (90% CI -0.0012 .. 0.0027). Not adopted.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from collector import model as M
from collector.form import LineupForm
from collector.rating_bt import RankPrior, chronological


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _loss(rows, prob) -> list[float]:
    return [-(e["y"] * math.log(prob(e)) + (1 - e["y"]) * math.log(1 - prob(e))) for e in rows]


def bootstrap_gain(base: list[float], new: list[float], n: int = 4000, seed: int = 1) -> tuple[float, float, float]:
    rnd = random.Random(seed)
    pairs = list(zip(base, new))
    gains = sorted(sum(a - b for a, b in (rnd.choice(pairs) for _ in pairs)) / len(pairs) for _ in range(n))
    return sum(a - b for a, b in pairs) / len(pairs), gains[int(0.05 * n)], gains[int(0.95 * n)]


def load(root: Path):
    ps = M.read_json(root / "data/results-pandascore.json") or {}
    hl = M.read_json(root / "data/results-hltv.json") or {}
    csv = M.read_js_payload(root / "data/hltv-data.js") or {}
    results = M.combine_results([ps.get("matches", []) or [], hl.get("matches", []) or [], M.results_from_csv_import(csv)])
    return results, csv


def run(root: Path = Path(".")) -> None:
    results, csv = load(root)
    rankings = csv.get("rankings") or []
    (half_life, prior_sd, slope), backtest, _, split = M.tune_bt(results, rankings)
    _, base = M.run_model(results, 32.0)
    prior = RankPrior(rankings, slope, M.team_key) if slope else None
    evals = chronological(results, half_life, prior_sd, M.MIN_GAMES, base[0]["i"] if base else 0, M.p_series,
                          prior_at=prior)
    print(f"{len(results)} results; model {M.MODEL_VERSION} half-life {half_life}d prior sd {prior_sd} "
          f"prior {'HLTV ranking slope ' + str(slope) if slope else 'event tier'}; holdout log loss {backtest.get('log_loss')}")

    # 1. lineup form
    form = LineupForm(csv, M.team_key, M.parse_time)
    rows = [{**e, "d": d} for e in evals if (d := form.diff(e["row"]["_ka"], e["row"]["_kb"], e["row"]["_t"])) is not None]
    if len(rows) >= 60:
        half = len(rows) // 2
        fit_part, test_part = rows[:half], rows[half:]

        def prob_form(beta):
            return lambda e: M.p_series(_sig(_logit(e["pm"]) + beta * e["d"]), e["row"].get("best_of"))
        grid = [x / 2 for x in range(-6, 31)]
        beta = min(grid, key=lambda b: sum(_loss(fit_part, prob_form(b))))
        g = bootstrap_gain(_loss(test_part, prob_form(0)), _loss(test_part, prob_form(beta)))
        print(f"form: {len(rows)} matches with form; beta={beta}; test n={len(test_part)} "
              f"gain {g[0]:.4f} (90% CI {g[1]:.4f} .. {g[2]:.4f})")
    else:
        print(f"form: only {len(rows)} matches with form for both teams - not enough")

    # 2. probability scale
    tune = [e for e in evals if e["i"] < split]
    hold = [e for e in evals if e["i"] >= split]
    if tune and hold:
        def prob_scale(s):
            return lambda e: M.p_series(_sig(s * _logit(e["pm"])), e["row"].get("best_of"))
        scale = min([x / 10 for x in range(6, 21)], key=lambda s: sum(_loss(tune, prob_scale(s))))
        g = bootstrap_gain(_loss(hold, prob_scale(1.0)), _loss(hold, prob_scale(scale)))
        print(f"scale: s={scale}; holdout n={len(hold)} gain {g[0]:.4f} (90% CI {g[1]:.4f} .. {g[2]:.4f})")


if __name__ == "__main__":
    run()
