"""Collect finished CS2 matches from PandaScore for the CS2EDGE rating model.

Each run fetches the newest finished matches and, while the stored history is
shorter than the lookback window, a few older pages (backfill). Results are
merged into one JSON file keyed by PandaScore match ID, so the history grows
across runs without refetching everything.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

API_ROOT = "https://api.pandascore.co/csgo"
LOG = logging.getLogger("cs2edge.pandascore_results")
PER_PAGE = 100


class PandaScoreResultsError(RuntimeError):
    """Raised when PandaScore results cannot be safely collected."""


def _text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_result(record: dict[str, Any]) -> dict[str, Any] | None:
    """Return a compact finished-match record, or None when it cannot be rated."""
    match_id = _text(record.get("id"))
    if not match_id or _text(record.get("status")) != "finished":
        return None
    if record.get("forfeit") is True or record.get("draw") is True:
        return None
    opponents = [_obj(_obj(item).get("opponent")) for item in (record.get("opponents") or []) if isinstance(item, dict)]
    if len(opponents) != 2:
        return None
    team_a, team_b = opponents
    a_id, b_id = _text(team_a.get("id")), _text(team_b.get("id"))
    a_name, b_name = _text(team_a.get("name")), _text(team_b.get("name"))
    winner_id = _text(record.get("winner_id"))
    if not (a_id and b_id and a_name and b_name and winner_id) or winner_id not in (a_id, b_id):
        return None

    scores: dict[str, int] = {}
    for result in record.get("results") or []:
        if isinstance(result, dict):
            team_id, score = _text(result.get("team_id")), _int(result.get("score"))
            if team_id and score is not None:
                scores[team_id] = score

    tournament, serie, league = _obj(record.get("tournament")), _obj(record.get("serie")), _obj(record.get("league"))
    event = _text(league.get("name"))
    if _text(serie.get("full_name")):
        event = f"{event} {serie['full_name']}".strip() if event else _text(serie.get("full_name"))
    return {
        "id": f"pandascore-{match_id}",
        "source": "PandaScore",
        "played_at": _text(record.get("begin_at")) or _text(record.get("end_at")),
        "best_of": _int(record.get("number_of_games")),
        "team_a": a_name,
        "team_b": b_name,
        "team_a_id": f"pandascore-team-{a_id}",
        "team_b_id": f"pandascore-team-{b_id}",
        "score_a": scores.get(a_id),
        "score_b": scores.get(b_id),
        "winner": "a" if winner_id == a_id else "b",
        "event": event or _text(tournament.get("name")),
        "stage": _text(tournament.get("name")),
        "tier": _text(tournament.get("tier")) or _text(serie.get("tier")),
    }


class PandaScoreResultsClient:
    def __init__(self, token: str, timeout: int = 25, session: requests.Session | None = None):
        if not token or not token.strip():
            raise PandaScoreResultsError("PANDASCORE_TOKEN is missing.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "Authorization": f"Bearer {token.strip()}",
            "User-Agent": "CS2EDGE-results-collector/1.0 (+https://github.com/xTydan/cs2edge)",
        })
        self.timeout = timeout
        self.requests_made = 0

    def past_page(self, page: int, begin_from: str, begin_to: str) -> list[dict[str, Any]]:
        params = {
            "filter[status]": "finished",
            "range[begin_at]": f"{begin_from},{begin_to}",
            "sort": "-begin_at",
            "per_page": PER_PAGE,
            "page": page,
        }
        try:
            response = self.session.get(f"{API_ROOT}/matches/past", params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise PandaScoreResultsError(f"Could not reach PandaScore past matches ({type(exc).__name__}).") from exc
        self.requests_made += 1
        if response.status_code == 401:
            raise PandaScoreResultsError("PandaScore rejected PANDASCORE_TOKEN (HTTP 401).")
        if response.status_code == 403:
            raise PandaScoreResultsError("PandaScore denied /csgo/matches/past (HTTP 403); the plan may not include past results.")
        if response.status_code == 429:
            raise PandaScoreResultsError("PandaScore rate limit reached (HTTP 429).")
        try:
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise PandaScoreResultsError(f"PandaScore returned HTTP {response.status_code} for past matches.") from exc
        except ValueError as exc:
            raise PandaScoreResultsError("PandaScore returned invalid JSON for past matches.") from exc
        if not isinstance(payload, list):
            raise PandaScoreResultsError("PandaScore past matches response is not a JSON array.")
        return [row for row in payload if isinstance(row, dict)]


def load_history(path: Path) -> dict[str, Any]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("matches"), list):
                return data
        except ValueError:
            LOG.warning("Existing history at %s is not valid JSON; starting a new one.", path)
    return {"matches": []}


def _fetch_range(client, begin_from: str, begin_to: str, max_pages: int, known: set[str] | None = None) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    pages = 0
    for page in range(1, max_pages + 1):
        batch = client.past_page(page, begin_from, begin_to)
        pages += 1
        rows.extend(batch)
        if len(batch) < PER_PAGE:
            break
        # Incremental mode: once a whole page is already stored, older pages are too.
        if known is not None and all(f"pandascore-{row.get('id')}" in known for row in batch):
            break
    return rows, pages


def update_history(client, history: dict[str, Any], now: datetime, lookback_days: int,
                   recent_pages: int, backfill_pages: int) -> dict[str, Any]:
    lookback_start = now - timedelta(days=lookback_days)
    by_id: dict[str, dict[str, Any]] = {row["id"]: row for row in history.get("matches", []) if isinstance(row, dict) and row.get("id")}

    # 1) newest finished matches (since the last 3 days before the newest stored match)
    newest = max((row.get("played_at") or "" for row in by_id.values()), default="")
    recent_from = lookback_start
    if newest:
        try:
            recent_from = max(lookback_start, datetime.fromisoformat(newest.replace("Z", "+00:00")) - timedelta(days=3))
        except ValueError:
            pass
    recent_rows, recent_count = _fetch_range(client, iso(recent_from), iso(now), recent_pages, set(by_id))

    # 2) backfill older matches until the lookback window is covered
    oldest = min((row.get("played_at") or "9999" for row in by_id.values()), default="9999")
    backfill_rows: list[dict[str, Any]] = []
    backfill_count = 0
    backfill_done = bool(history.get("backfill_complete"))
    if not backfill_done and backfill_pages > 0:
        backfill_to = now
        if oldest != "9999":
            try:
                backfill_to = datetime.fromisoformat(oldest.replace("Z", "+00:00"))
            except ValueError:
                pass
        if backfill_to <= lookback_start:
            backfill_done = True
        else:
            backfill_rows, backfill_count = _fetch_range(client, iso(lookback_start), iso(backfill_to), backfill_pages)
            if len(backfill_rows) < backfill_count * PER_PAGE:
                backfill_done = True

    added = 0
    for row in recent_rows + backfill_rows:
        normalized = normalize_result(row)
        if normalized:
            if normalized["id"] not in by_id:
                added += 1
            by_id[normalized["id"]] = normalized

    cutoff = iso(lookback_start)
    matches = [row for row in by_id.values() if (row.get("played_at") or "") >= cutoff]
    matches.sort(key=lambda row: (row.get("played_at") or "", row["id"]))
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "source": "PandaScore",
        "source_endpoint": "/csgo/matches/past",
        "collected_at": iso(now),
        "lookback_days": lookback_days,
        "backfill_complete": backfill_done,
        "last_run": {"requests": client.requests_made, "recent_pages": recent_count,
                     "backfill_pages": backfill_count, "added": added},
        "match_count": len(matches),
        "notes": [
            "Finished, non-forfeit CS2 matches with a declared winner. Scores are maps won when supplied.",
            "Used as input for the CS2EDGE Elo model; not displayed as raw provider statistics.",
        ],
        "matches": matches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect finished CS2 matches from PandaScore.")
    parser.add_argument("--output", type=Path, default=Path("data/results-pandascore.json"))
    parser.add_argument("--lookback-days", type=int, default=270)
    parser.add_argument("--recent-pages", type=int, default=3)
    parser.add_argument("--backfill-pages", type=int, default=12)
    parser.add_argument("--timeout", type=int, default=25)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        client = PandaScoreResultsClient(os.environ.get("PANDASCORE_TOKEN", ""), timeout=args.timeout)
        payload = update_history(client, load_history(args.output), utc_now(), args.lookback_days,
                                 args.recent_pages, args.backfill_pages)
    except PandaScoreResultsError as exc:
        LOG.error("%s", exc)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    LOG.info("Stored %s finished matches (%s new, %s requests, backfill complete: %s).",
             payload["match_count"], payload["last_run"]["added"], payload["last_run"]["requests"],
             payload["backfill_complete"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
