from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag

BASE_URL = "https://www.hltv.org"
MATCHES_URL = f"{BASE_URL}/matches"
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


def fetch_matches_page(timeout: int = 25) -> tuple[str, str]:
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
        response = session.get(MATCHES_URL, timeout=timeout, allow_redirects=False)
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
        raise CollectionError(f"Could not fetch HLTV matches page: {exc}") from exc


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
            "Match statistics, map data, veto and predictions are not collected in this first stage.",
        ],
        "matches": matches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CS2EDGE HLTV fixture collector")
    parser.add_argument("--output", default="data/matches.json", help="Output JSON path")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        html, final_url = fetch_matches_page(timeout=args.timeout)
        matches = parse_matches_html(html, final_url)
        payload = build_payload(matches, html, final_url)
    except CollectionError as exc:
        LOG.error("%s", exc)
        return 2

    output_path = __import__("pathlib").Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None) + "\n",
        encoding="utf-8",
    )
    LOG.info("Saved %s matches to %s", len(matches), output_path)
    for item in matches[:5]:
        LOG.info(
            "%s %s vs %s | %s | %s %s",
            item["match_id"], item["team_a"] or "?", item["team_b"] or "?",
            item["event"] or "event unknown", item["date"] or "date unknown",
            item["time_display"] or "",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
