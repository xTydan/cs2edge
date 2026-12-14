from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag

BASE_URL = "https://www.hltv.org"
MATCHES_URL = f"{BASE_URL}/matches"
RESULTS_URL = f"{BASE_URL}/results"
UNIX_ATTRS = ("data-zonedgrouping-entry-unix", "data-unix")
MATCH_PATH_RE = re.compile(r"^/matches/(?P<id>\d+)(?:/|$)")
DATE_RE = re.compile(r"\b(?P<date>20\d{2}-\d{2}-\d{2})\b")
TIME_RE = re.compile(r"\b(?P<time>(?:[01]?\d|2[0-3]):[0-5]\d)\b")
BO_RE = re.compile(r"\bBO(?P<best_of>[135])\b", re.IGNORECASE)
TEAM_CLASS_RE = re.compile(r"(match.?team.?name|team.?name|match.?team)", re.IGNORECASE)
LOG = logging.getLogger("cs2edge.collector")


class CollectionError(RuntimeError):
    """Raised when source data cannot be trusted or fetched."""


def clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def node_text(node: Tag | None) -> str:
    return clean_text(node.get_text(" ", strip=True)) if node else ""


def get_classes(tag: Tag) -> str:
    classes = tag.get("class", [])
    if isinstance(classes, str):
        return classes
    return " ".join(str(item) for item in classes)


def _date_markers(soup: BeautifulSoup) -> list[tuple[int, str]]:
    """Return small date-label elements in document order."""
    all_tags = list(soup.find_all(True))
    positions = {id(tag): i for i, tag in enumerate(all_tags)}
    markers: list[tuple[int, str]] = []
    for tag in all_tags:
        text = node_text(tag)
        if len(text) > 90:
            continue
        match = DATE_RE.search(text)
        if match:
            markers.append((positions[id(tag)], match.group("date")))
    # Several nested tags may repeat the same date label. Keep the last
    # marker at a given position and let the match use the closest preceding one.
    return sorted(set(markers), key=lambda item: item[0])


def _date_for_link(link: Tag, markers: list[tuple[int, str]], soup: BeautifulSoup) -> str | None:
    all_tags = list(soup.find_all(True))
    positions = {id(tag): i for i, tag in enumerate(all_tags)}
    position = positions.get(id(link))
    if position is None:
        return None
    prior = [date for marker_position, date in markers if marker_position <= position]
    return prior[-1] if prior else None


def _find_nearby_match_container(link: Tag) -> Tag:
    """Choose the closest useful container without depending on one CSS class."""
    best = link.parent if isinstance(link.parent, Tag) else link
    for ancestor in link.parents:
        if not isinstance(ancestor, Tag):
            continue
        text = node_text(ancestor)
        if len(text) > 1800:
            break
        classes = get_classes(ancestor).lower()
        match_links = ancestor.select('a[href^="/matches/"]')
        if len(match_links) >= 1 and (
            "match" in classes or len(match_links) <= 3 or len(text) < 700
        ):
            best = ancestor
            if len(match_links) == 1 and len(text) < 700:
                return ancestor
    return best


def _team_names(link: Tag, container: Tag, slug: str) -> tuple[str | None, str | None]:
    candidates: list[str] = []

    # Prefer explicit team-name elements, then links to HLTV team profiles.
    explicit = container.find_all(
        lambda tag: isinstance(tag, Tag)
        and TEAM_CLASS_RE.search(get_classes(tag))
    )
    for tag in explicit:
        value = node_text(tag)
        if value and value not in candidates and len(value) <= 45:
            candidates.append(value)

    if len(candidates) < 2:
        for tag in container.select('a[href*="/team/"]'):
            value = node_text(tag)
            if value and value not in candidates and len(value) <= 45:
                candidates.append(value)

    if len(candidates) >= 2:
        return candidates[0], candidates[1]

    # Some layouts place team names only in image alt/title attributes.
    image_names: list[str] = []
    for image in container.find_all("img"):
        value = clean_text(image.get("alt") or image.get("title"))
        if value and value not in image_names and len(value) <= 45:
            image_names.append(value)
    if len(image_names) >= 2:
        return image_names[0], image_names[1]

    # Slug fallback: use the part before "-vs-" and retain the other side
    # only when an event link gives a clean boundary. Otherwise return partial
    # names rather than guessing by splitting an ambiguous team slug.
    before, sep, after = slug.partition("-vs-")
    if sep and before and after:
        event_link = container.select_one('a[href*="/events/"]')
        event_slug = ""
        if event_link and event_link.get("href"):
            event_slug = PurePosixPath(urlparse(str(event_link["href"])).path).name.lower()
        if event_slug and after.endswith("-" + event_slug):
            after = after[: -(len(event_slug) + 1)]
        return before.replace("-", " ").strip() or None, after.replace("-", " ").strip() or None

    # Last fallback: the link's visible text may contain the two names.
    text = node_text(link)
    text = TIME_RE.sub("", text)
    text = BO_RE.sub("", text)
    text = clean_text(text)
    if " vs " in text.lower():
        left, right = re.split(r"\s+vs\.?\s+", text, maxsplit=1, flags=re.IGNORECASE)
        return left or None, right or None
    return None, None


def _unix_utc(link: Tag, container: Tag) -> str | None:
    """Read HLTV's timestamp attribute (milliseconds) when the page provides one."""
    def convert(value: Any) -> str | None:
        text = str(value or "").strip()
        if not text.isdigit():
            return None
        seconds = int(text) / (1000 if len(text) > 11 else 1)
        return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Own attribute or a descendant of the link/container belongs to this match.
    for tag in (link, container):
        for attr in UNIX_ATTRS:
            found = tag if tag.get(attr) else tag.find(attrs={attr: True})
            if found and (value := convert(found.get(attr))):
                return value
    # Ancestors only count through their own attribute, never a sibling's.
    for parent in [p for p in container.parents if isinstance(p, Tag)][:4]:
        for attr in UNIX_ATTRS:
            if (value := convert(parent.get(attr))):
                return value
    return None


def _event_name(container: Tag, page_title: str) -> str | None:
    for ancestor in [container, *[p for p in container.parents if isinstance(p, Tag)][:4]]:
        event_links = ancestor.select('a[href*="/events/"]')
        for link in event_links:
            name = node_text(link)
            if name and len(name) <= 140:
                return name
    # As a fallback, use short event-like text from the nearest container,
    # after removing time, format and team names. Leave it null if ambiguous.
    text = node_text(container)
    text = TIME_RE.sub("", text)
    text = BO_RE.sub("", text)
    text = clean_text(text)
    return None


def parse_matches_html(html: str, source_url: str = MATCHES_URL) -> list[dict[str, Any]]:
    if not html or len(html) < 1000:
        raise CollectionError("The matches page response is unexpectedly short.")
    lowered = html.lower()
    if "just a moment" in lowered or "cf-chl-" in lowered or "captcha" in lowered:
        raise CollectionError("The source returned an anti-bot challenge, not match data.")

    soup = BeautifulSoup(html, "html.parser")
    markers = _date_markers(soup)
    found: dict[str, dict[str, Any]] = {}

    for link in soup.find_all("a", href=True):
        href = str(link.get("href", ""))
        path = urlparse(href).path
        match = MATCH_PATH_RE.match(path)
        if not match:
            continue

        match_id = match.group("id")
        if match_id in found:
            continue

        slug = PurePosixPath(path).name
        container = _find_nearby_match_container(link)
        team_a, team_b = _team_names(link, container, slug)
        event = _event_name(container, node_text(soup.title))
        context_text = node_text(container)
        time_match = TIME_RE.search(context_text)
        bo_match = BO_RE.search(context_text)
        match_date = _date_for_link(link, markers, soup)

        # The link may contain useful metadata not present in the container.
        if not time_match:
            time_match = TIME_RE.search(node_text(link))
        if not bo_match:
            bo_match = BO_RE.search(node_text(link))

        found[match_id] = {
            "match_id": match_id,
            "url": urljoin(source_url, href),
            "slug": slug,
            "team_a": team_a,
            "team_b": team_b,
            "event": event,
            "date": match_date,
            "time_display": time_match.group("time") if time_match else None,
            "starts_at_utc": _unix_utc(link, container),
            "best_of": int(bo_match.group("best_of")) if bo_match else None,
            "source": "hltv",
            "source_status": "parsed",
        }

    if not found:
        raise CollectionError(
            "No match links were found. The page structure may have changed "
            "or the response did not contain the match list."
        )

    matches = list(found.values())
    matches.sort(key=lambda item: (
        item["date"] or "9999-99-99",
        item["time_display"] or "99:99",
        item["match_id"],
    ))
    return matches


SCORE_RE = re.compile(r"^\s*(\d{1,2})\s*[-:]\s*(\d{1,2})\s*$")
MAP_TEXT_RE = re.compile(r"^(bo[1-5]|def\.?|[a-z0-9]+)$", re.IGNORECASE)


def parse_results_html(html: str, source_url: str = RESULTS_URL) -> list[dict[str, Any]]:
    """Parse finished matches from the HLTV results page.

    Expected structure (per match): a ``.result-con`` element holding a link to
    ``/matches/<id>/...`` with ``.team1 .team``, ``.team2 .team``,
    ``.result-score`` (two numbers), ``.event-name`` and ``.map-text`` (``bo3``
    or a map name for BO1). Rows without two teams and a decisive score are skipped.
    """
    if not html or len(html) < 1000:
        raise CollectionError("The results page response is unexpectedly short.")
    lowered = html.lower()
    if "just a moment" in lowered or "cf-chl-" in lowered or "captcha" in lowered:
        raise CollectionError("The source returned an anti-bot challenge, not results data.")

    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, dict[str, Any]] = {}
    containers = soup.select(".result-con") or [
        link.parent for link in soup.select('a[href^="/matches/"]') if isinstance(link.parent, Tag)
    ]
    for container in containers:
        link = container if container.name == "a" and container.get("href") else container.select_one('a[href^="/matches/"]')
        if not link:
            continue
        path = urlparse(str(link.get("href", ""))).path
        id_match = MATCH_PATH_RE.match(path)
        if not id_match or id_match.group("id") in found:
            continue
        team_a = node_text(container.select_one(".team1 .team")) or None
        team_b = node_text(container.select_one(".team2 .team")) or None
        score_node = container.select_one(".result-score")
        score_a = score_b = None
        if score_node:
            spans = [node_text(span) for span in score_node.find_all("span")]
            numbers = [int(value) for value in spans if value.isdigit()]
            if len(numbers) >= 2:
                score_a, score_b = numbers[0], numbers[1]
            else:
                parsed = SCORE_RE.match(node_text(score_node))
                if parsed:
                    score_a, score_b = int(parsed.group(1)), int(parsed.group(2))
        if not team_a or not team_b or score_a is None or score_b is None or score_a == score_b:
            continue
        map_text = node_text(container.select_one(".map-text")).lower()
        if map_text.startswith("def"):
            continue  # forfeits are not rated
        best_of: int | None = None
        map_name: str | None = None
        bo_match = re.match(r"bo([1-5])", map_text)
        if bo_match:
            best_of = int(bo_match.group(1))
        elif map_text and MAP_TEXT_RE.match(map_text):
            best_of, map_name = 1, map_text.capitalize()
        # In BO1 results HLTV shows round scores, not maps won.
        maps_a, maps_b = (score_a, score_b) if best_of != 1 and max(score_a, score_b) <= 5 else (
            (1, 0) if score_a > score_b else (0, 1))
        found[id_match.group("id")] = {
            "id": f"hltv-{id_match.group('id')}",
            "source": "HLTV",
            "url": urljoin(source_url, path),
            "played_at": _unix_utc(link, container),
            "best_of": best_of,
            "team_a": team_a,
            "team_b": team_b,
            "team_a_id": None,
            "team_b_id": None,
            "score_a": maps_a,
            "score_b": maps_b,
            "round_score": f"{score_a}-{score_b}" if best_of == 1 else None,
            "map": map_name,
            "winner": "a" if score_a > score_b else "b",
            "event": node_text(container.select_one(".event-name")) or None,
            "stage": None,
            "tier": None,
        }
    if not found:
        raise CollectionError("No finished matches were found on the results page; its structure may have changed.")
    return list(found.values())


def merge_results(existing: dict[str, Any], rows: list[dict[str, Any]], now: str, lookback_days: int = 270) -> dict[str, Any]:
    by_id = {row["id"]: row for row in existing.get("matches", []) if isinstance(row, dict) and row.get("id")}
    added = 0
    for row in rows:
        if row["id"] not in by_id:
            added += 1
        previous = by_id.get(row["id"], {})
        if not row.get("played_at") and previous.get("played_at"):
            row = {**row, "played_at": previous["played_at"]}
        if not row.get("played_at"):
            row = {**row, "played_at": now, "played_at_estimated": True}
        by_id[row["id"]] = row
    cutoff = (datetime.fromisoformat(now.replace("Z", "+00:00")) - timedelta(days=lookback_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    matches = sorted((row for row in by_id.values() if (row.get("played_at") or "") >= cutoff),
                     key=lambda row: (row.get("played_at") or "", row["id"]))
    return {
        "schema_version": 1, "project": "CS2EDGE", "source": "HLTV", "source_url": RESULTS_URL,
        "collected_at": now, "lookback_days": lookback_days, "last_run": {"parsed": len(rows), "added": added},
        "match_count": len(matches),
        "notes": ["Parsed from one public results page request per run; no access controls are bypassed.",
                  "Team identity across sources is matched by normalised team name in the model, not by ID."],
        "matches": matches,
    }


def fetch_matches_page(timeout: int = 25) -> tuple[str, str]:
    return fetch_page(MATCHES_URL, timeout)


def fetch_page(url: str, timeout: int = 25) -> tuple[str, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; CS2EDGE-match-collector/0.1; +https://github.com/xTydan/cs2edge)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
    }
    session = requests.Session()
    session.headers.update(headers)

    try:
        # Do not follow redirects: each HTTP request counts against the source limit.
        response = session.get(url, timeout=timeout, allow_redirects=False)
        if response.status_code in (403, 429):
            raise CollectionError(
                f"HLTV returned HTTP {response.status_code}. Collector will not "
                "try to bypass access controls or rate limits."
            )
        if 300 <= response.status_code < 400:
            raise CollectionError(
                f"HLTV returned HTTP {response.status_code} redirect. "
                "Collector stopped to keep this run to one request."
            )
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if "html" not in content_type and "<html" not in response.text[:1000].lower():
            raise CollectionError(f"Unexpected response content type: {content_type or 'unknown'}")
        return response.text, response.url
    except CollectionError:
        raise
    except requests.RequestException as exc:
        raise CollectionError(f"Could not fetch {url}: {type(exc).__name__}") from exc


def build_payload(matches: list[dict[str, Any]], html: str, source_url: str) -> dict[str, Any]:
    collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "schema_version": 1,
        "project": "CS2EDGE",
        "source": "HLTV",
        "source_url": source_url,
        "collected_at": collected_at,
        "source_html_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
        "match_count": len(matches),
        "data_status": "fixture_discovery_only",
        "notes": [
            "This file contains fixture discovery fields only.",
            "Displayed match times are retained as source-local strings; no timezone conversion is assumed.",
            "Missing fields remain null and are not inferred.",
            "Finished matches are collected separately by --mode results; predictions are produced by the CS2EDGE model.",
        ],
        "matches": matches,
    }


def write_status(path: str | None, mode: str, ok: bool, message: str, count: int | None = None) -> None:
    """Record the outcome of the last attempt so the site can show the source health."""
    if not path:
        return
    status_path = Path(path)
    try:
        status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    except ValueError:
        status = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = status.get(mode, {})
    entry.update({"last_attempt_at": now, "ok": ok, "message": message})
    if ok:
        entry["last_success_at"] = now
        entry["count"] = count
    status[mode] = entry
    status_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="CS2EDGE HLTV collector (one page request per run)")
    parser.add_argument("--mode", choices=("fixtures", "results"), default="fixtures")
    parser.add_argument("--output", default=None, help="Output JSON path")
    parser.add_argument("--status", default=None, help="Optional JSON file recording the last attempt")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()
    output_path = Path(args.output or ("data/hltv-fixtures.json" if args.mode == "fixtures" else "data/results-hltv.json"))

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        if args.mode == "fixtures":
            html, final_url = fetch_page(MATCHES_URL, timeout=args.timeout)
            matches = parse_matches_html(html, final_url)
            payload = build_payload(matches, html, final_url)
            count = len(matches)
        else:
            html, final_url = fetch_page(RESULTS_URL, timeout=args.timeout)
            rows = parse_results_html(html, final_url)
            existing = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else {}
            payload = merge_results(existing, rows, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            count = len(rows)
    except (CollectionError, ValueError) as exc:
        LOG.error("%s", exc)
        write_status(args.status, args.mode, False, str(exc))
        return 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + "\n",
        encoding="utf-8",
    )
    write_status(args.status, args.mode, True, f"Parsed {count} rows.", count)
    LOG.info("Saved %s %s rows to %s", count, args.mode, output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
