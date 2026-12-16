"""Lineup form from HLTV scraper exports (data/hltv-data.js), without look-ahead.

For a match at time t, each team's form is the average HLTV Rating 3.0 of the players in its most
recent lineup BEFORE t, each player averaged over his last LAST_N matches before t. This is exactly
what is known before a real match starts (the actual lineup of the match itself is not used).

The same series can be timestamped a few minutes apart by different sources (HLTV vs PandaScore),
so the HLTV record of the match being predicted could look "earlier". Queries therefore exclude every
HLTV match of the same pair of teams within SAME_MATCH_WINDOW of the predicted match.
"""
from __future__ import annotations

import bisect
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Callable

LAST_N = 10
MIN_PLAYER_MATCHES = 2
MIN_PLAYERS = 3
SAME_MATCH_WINDOW = timedelta(hours=36)


class LineupForm:
    def __init__(self, hltv_payload: dict[str, Any] | None, team_key: Callable[[str], str | None],
                 parse_time: Callable[[Any], datetime | None]):
        self.player_games: dict[Any, list[tuple[datetime, float, frozenset]]] = defaultdict(list)
        self.team_lineups: dict[str, list[tuple[datetime, list[Any], frozenset]]] = defaultdict(list)
        for m in (hltv_payload or {}).get("matches", []) or []:
            if m.get("forfeit"):
                continue
            t = parse_time(m.get("played_at") or m.get("date"))
            if not t:
                continue
            pair = frozenset((team_key(m.get("team_a")), team_key(m.get("team_b"))))
            for side, name in (("team_1", m.get("team_a")), ("team_2", m.get("team_b"))):
                players = (m.get("lineups") or {}).get(side) or []
                key = team_key(name)
                ids = []
                for p in players:
                    pid = p.get("player_id") or ("nick:" + str(p.get("nick", "")).lower())
                    if isinstance(p.get("rating"), (int, float)):
                        self.player_games[pid].append((t, float(p["rating"]), pair))
                    ids.append(pid)
                if key and ids:
                    self.team_lineups[key].append((t, ids, pair))
        for games in self.player_games.values():
            games.sort(key=lambda x: x[0])
        for lineups in self.team_lineups.values():
            lineups.sort(key=lambda x: x[0])
        self._times = {k: [x[0] for x in v] for k, v in self.team_lineups.items()}
        self._ptimes = {k: [x[0] for x in v] for k, v in self.player_games.items()}

    @staticmethod
    def _usable(t: datetime, pair: frozenset, before: datetime, exclude: frozenset | None) -> bool:
        return t < before and not (exclude and pair == exclude and abs(before - t) <= SAME_MATCH_WINDOW)

    def player_rating(self, pid: Any, before: datetime, exclude: frozenset | None = None) -> float | None:
        games = self.player_games.get(pid)
        if not games:
            return None
        n = bisect.bisect_left(self._ptimes[pid], before)
        usable = [g[1] for g in games[:n] if self._usable(g[0], g[2], before, exclude)]
        recent = usable[-LAST_N:]
        if len(recent) < MIN_PLAYER_MATCHES:
            return None
        return sum(recent) / len(recent)

    def team_form(self, key: str | None, before: datetime, exclude: frozenset | None = None) -> float | None:
        if not key or key not in self.team_lineups:
            return None
        n = bisect.bisect_left(self._times[key], before)
        lineup = next((ids for t, ids, pair in reversed(self.team_lineups[key][:n])
                       if self._usable(t, pair, before, exclude)), None)
        if lineup is None:
            return None
        ratings = [r for pid in lineup if (r := self.player_rating(pid, before, exclude)) is not None]
        if len(ratings) < MIN_PLAYERS:
            return None
        return sum(ratings) / len(ratings)

    def diff(self, ka: str | None, kb: str | None, before: datetime) -> float | None:
        """Form of A minus form of B, ignoring any HLTV record of this same A-B series."""
        exclude = frozenset((ka, kb))
        fa, fb = self.team_form(ka, before, exclude), self.team_form(kb, before, exclude)
        return None if fa is None or fb is None else fa - fb
