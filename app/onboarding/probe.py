"""Source probing: turn one URL into reviewable candidate configurations.

Nothing is saved here. The probe fetches the page, checks robots.txt, looks for
feeds, JSON list endpoints, repeated HTML list structures, and a sitemap, then
returns candidates with a small sample so a human can judge them.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any

from bs4 import BeautifulSoup

from ..collectors.jsonapi import dig
from ..collectors.rss import parse_feed
from ..collectors.sitemap import parse_sitemap
from ..config import Settings
from ..fetch import FetchError, safe_get, validate_url
from .robots import is_allowed

FEED_TYPES = {"application/rss+xml", "application/atom+xml"}
COMMON_FEED_PATHS = ("/feed", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/feeds/posts/default")
MAX_SAMPLE = 5


class ProbeError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Candidate:
    type: str
    url: str
    config: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5
    sample: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ua_token(settings: Settings) -> str:
    return (settings.fetch_user_agent.split("/", 1)[0] or "discoveryonebot").strip()


def _origin(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}"


def _text(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _looks_like_feed(result: Any, body: bytes) -> bool:
    head = body.lstrip()[:200].lower()
    ctype = (result.content_type or "").lower()
    return head.startswith(b"<?xml") or b"<rss" in head or b"<feed" in head or "xml" in ctype


def _feed_candidate(url: str, body: bytes, *, confidence: float) -> Candidate | None:
    try:
        items = parse_feed(body)
    except Exception:
        return None
    if not items:
        return None
    sample = [
        {"title": item.title, "url": item.url, "published": str(item.published or "")[:40]}
        for item in items[:MAX_SAMPLE]
    ]
    return Candidate(
        type="rss",
        url=url,
        config={"content_type": "article", "max_items": 60},
        confidence=confidence,
        sample=sample,
        notes=["RSS/Atom feed detected. Review the publisher's terms before enabling."],
    )


def _discover_feed_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for node in soup.find_all("link", href=True):
        rel = " ".join(node.get("rel") or []).lower()
        ctype = (node.get("type") or "").lower()
        if "alternate" in rel and any(ft in ctype for ft in FEED_TYPES):
            links.append(urllib.parse.urljoin(base_url, node["href"]))
    return links


def _license_hint(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all("a", href=True):
        rel = " ".join(node.get("rel") or []).lower()
        if "license" in rel:
            return urllib.parse.urljoin(base_url, node["href"])
    match = re.search(r"(CC BY[- ]?[0-9.]+|CC0|MIT License|Apache License)", html, re.I)
    return match.group(1) if match else None


def _json_candidate(payload: Any, url: str) -> Candidate | None:
    path, rows = _find_item_list(payload)
    if not rows:
        return None
    title_key = _pick_key(rows, ("title", "name", "headline", "subject", "question"))
    url_key = _pick_key(rows, ("url", "link", "permalink", "html_url", "story_url", "web_url", "uri"))
    if not title_key or not url_key:
        return None
    summary_key = _pick_key(rows, ("summary", "description", "excerpt", "story_text", "content", "text"))
    published_key = _pick_key(rows, ("published_at", "published", "created_at", "created", "date", "updated_at", "updated", "time"))
    guid_key = _pick_key(rows, ("id", "objectID", "guid", "uuid", "slug"))
    config: dict[str, Any] = {
        "items_path": path,
        "title_field": title_key,
        "url_field": url_key,
        "content_type": "article",
        "max_items": 60,
    }
    if summary_key:
        config["summary_field"] = summary_key
    if published_key:
        config["published_field"] = published_key
    if guid_key:
        config["guid_field"] = guid_key
    sample = []
    for row in rows[:MAX_SAMPLE]:
        sample.append(
            {
                "title": str(dig(row, title_key) or "")[:160],
                "url": str(dig(row, url_key) or "")[:300],
                "published": str(dig(row, published_key) or "")[:40] if published_key else "",
            }
        )
    return Candidate(
        type="jsonapi",
        url=url,
        config=config,
        confidence=0.78,
        sample=sample,
        notes=["Public JSON list detected. Confirm the endpoint is intended for public use."],
    )


def _find_item_list(payload: Any, depth: int = 0) -> tuple[str, list[dict[str, Any]]]:
    best: tuple[float, str, list[dict[str, Any]]] = (0.0, "", [])
    if isinstance(payload, list):
        dicts = [row for row in payload if isinstance(row, dict)]
        if dicts:
            with_url = sum(
                1
                for row in dicts
                if any(key in row for key in ("url", "link", "permalink", "html_url", "story_url", "web_url", "uri"))
            )
            score = len(dicts) * (1 + with_url / max(1, len(dicts)))
            best = (score, "", dicts)
        return best[1], best[2]
    if isinstance(payload, dict) and depth < 4:
        for key, value in payload.items():
            if isinstance(value, (dict, list)):
                path, rows = _find_item_list(value, depth + 1)
                if rows:
                    score = len(rows)
                    if score > best[0]:
                        best = (score, f"{key}.{path}".rstrip("."), rows)
    return best[1], best[2]


def _pick_key(rows: list[dict[str, Any]], candidates: tuple[str, ...]) -> str | None:
    for key in candidates:
        present = sum(1 for row in rows if row.get(key) not in (None, "", [], {}))
        if present >= max(1, len(rows) // 2):
            return key
    return None


def _css_selector(tag: str, classes: list[str]) -> str:
    safe = [c for c in classes if re.fullmatch(r"[A-Za-z0-9_-]+", c)]
    return f"{tag}.{safe[0]}" if safe else tag


def _html_list_candidate(html_text: str, base_url: str) -> Candidate | None:
    soup = BeautifulSoup(html_text, "html.parser")
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for link in soup.find_all("a", href=True):
        href = (link.get("href") or "").strip()
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        title = link.get_text(" ", strip=True)
        if len(title) < 8:
            continue
        parent = link.parent
        for _level in range(3):
            if parent is None or parent.name in {"html", "body", "main"}:
                break
            selector = _css_selector(parent.name, parent.get("class") or [])
            key = (selector, parent.name)
            entry = groups.setdefault(key, {"count": 0, "sample": [], "parent_name": parent.name})
            entry["count"] += 1
            if len(entry["sample"]) < MAX_SAMPLE:
                entry["sample"].append({"title": title[:160], "url": urllib.parse.urljoin(base_url, href)})
            parent = parent.parent
    candidates = [
        (key, value)
        for key, value in groups.items()
        if value["count"] >= 3 and key[1] not in {"a", "li", "span"}
    ]
    if not candidates:
        return None
    # Prefer the smallest repeated container (usually a card or item row).
    (selector, tag), entry = min(candidates, key=lambda item: item[1]["count"])
    config: dict[str, Any] = {
        "item_selector": selector,
        "link_selector": "a[href]",
        "title_selector": "a[href]",
        "content_type": "article",
        "max_items": 60,
    }
    # A heading inside the item is a better title than the whole link.
    for heading in ("h2 a", "h3 a", "h4 a", ".title a"):
        node = soup.select_one(f"{selector} {heading}")
        if node is not None and node.find("a") is not None:
            config["title_selector"] = heading
            break
    if soup.select_one(f"{selector} p"):
        config["summary_selector"] = "p"
    if soup.select_one(f"{selector} time"):
        config["published_selector"] = "time"
    return Candidate(
        type="html_list",
        url=base_url,
        config=config,
        confidence=0.58,
        sample=entry["sample"][:MAX_SAMPLE],
        notes=[
            "HTML list detected from repeated link containers. Selectors are a guess; review the trial output.",
            "Only title, excerpt and link are stored. Do not use this for full-text republication.",
        ],
    )


def _sitemap_candidate(origin: str, settings: Settings) -> Candidate | None:
    url = origin.rstrip("/") + "/sitemap.xml"
    try:
        result = safe_get(url, settings=settings, max_bytes=1024 * 1024, accept="application/xml, text/xml")
    except FetchError:
        return None
    if result.status >= 400:
        return None
    try:
        kind, rows = parse_sitemap(result.body)
    except Exception:
        return None
    if not rows:
        return None
    sample = [{"title": row["loc"].rstrip("/").rsplit("/", 1)[-1][:120], "url": row["loc"]} for row in rows[:MAX_SAMPLE]]
    return Candidate(
        type="sitemap",
        url=url,
        config={"content_type": "page", "max_items": 60},
        confidence=0.45,
        sample=sample,
        notes=["Sitemap found. Titles come from URL slugs; quality depends on the site's URLs."],
    )


def probe(url: str, settings: Settings) -> dict[str, Any]:
    validate_url(url, allowed_ports=settings.fetch_allowed_ports)
    try:
        result = safe_get(url, settings=settings, accept="text/html, application/json, application/xml, text/xml")
    except FetchError as exc:
        raise ProbeError(exc.code, str(exc)) from exc
    if result.status >= 400:
        raise ProbeError("http_error", f"HTTP {result.status} for {url}")

    path = urllib.parse.urlsplit(result.url).path or "/"
    origin = _origin(result.url)
    robots_status = "unknown"
    robots_text = ""
    # Deliberately NOT robots.robots_text(): onboarding decides whether a source
    # may be added at all, so it must read robots.txt fresh rather than from the
    # 24h cache. A stale "allow" would let a user add a path the site has since
    # disallowed, and sharing the cached copy with the save-time check in
    # agent.save_candidate would make the two checks one check. The cost is one
    # extra request per probe; these fetches are therefore not in cache_stats().
    try:
        robots = safe_get(origin + "/robots.txt", settings=settings, max_bytes=65536, accept="text/plain")
        if robots.status < 400:
            robots_text = robots.text
            robots_status = "allow" if is_allowed(robots_text, _ua_token(settings), path) else "disallow"
        else:
            robots_status = "allow"
    except FetchError:
        robots_status = "unknown"

    warnings: list[str] = []
    candidates: list[Candidate] = []

    if robots_status == "disallow":
        warnings.append(
            "robots.txt disallows this path for our user agent. Pick another URL or do not add this source."
        )

    if robots_status != "disallow":
        body = result.body
        html_text = ""
        if _looks_like_feed(result, body):
            feed = _feed_candidate(result.url, body, confidence=0.92)
            if feed:
                candidates.append(feed)
        content_type = (result.content_type or "").lower()
        if "json" in content_type or body.lstrip()[:1] in {b"{", b"["}:
            try:
                payload = json.loads(_text(body))
                json_candidate = _json_candidate(payload, result.url)
                if json_candidate:
                    candidates.append(json_candidate)
            except (ValueError, UnicodeError):
                pass
        if not candidates or "html" in content_type:
            html_text = _text(body)
            for feed_url in _discover_feed_links(html_text, result.url):
                try:
                    feed_result = safe_get(feed_url, settings=settings, accept="application/rss+xml, application/atom+xml")
                    if feed_result.status < 400:
                        feed = _feed_candidate(feed_result.url, feed_result.body, confidence=0.9)
                        if feed:
                            candidates.append(feed)
                            break
                except FetchError:
                    continue
            if not any(candidate.type == "rss" for candidate in candidates):
                for feed_path in COMMON_FEED_PATHS:
                    guess = origin.rstrip("/") + feed_path
                    if guess == result.url:
                        continue
                    try:
                        feed_result = safe_get(guess, settings=settings, max_bytes=1024 * 1024, accept="application/rss+xml, application/atom+xml, application/xml")
                        if feed_result.status >= 400:
                            continue
                        feed = _feed_candidate(feed_result.url, feed_result.body, confidence=0.8)
                        if feed:
                            candidates.append(feed)
                            break
                    except FetchError:
                        continue
            if html_text and not candidates:
                html_candidate = _html_list_candidate(html_text, result.url)
                if html_candidate:
                    candidates.append(html_candidate)
            license_hint = _license_hint(html_text, result.url) if html_text else None
            if license_hint:
                for candidate in candidates:
                    candidate.notes.append(f"License hint: {license_hint}")

        sitemap = _sitemap_candidate(origin, settings)
        if sitemap:
            candidates.append(sitemap)

    if not candidates:
        warnings.append(
            "No supported structure found. Discovery One supports RSS/Atom, public JSON lists, "
            "CSS-described HTML lists, and sitemaps. Login, captcha, or anti-bot pages are out of scope."
        )

    deduped: list[Candidate] = []
    seen: set[tuple[str, str]] = set()
    for candidate in sorted(candidates, key=lambda c: c.confidence, reverse=True):
        key = (candidate.type, candidate.url)
        if key not in seen:
            seen.add(key)
            deduped.append(candidate)

    # A discovered feed/sitemap can live on a disallowed path even when the
    # page we probed is allowed. Drop those candidates instead of recommending
    # something the collector will refuse.
    if robots_text:
        token = _ua_token(settings)
        allowed_candidates: list[Candidate] = []
        for candidate in deduped:
            if _origin(candidate.url) == origin:
                candidate_path = urllib.parse.urlsplit(candidate.url).path or "/"
                if not is_allowed(robots_text, token, candidate_path):
                    warnings.append(f"robots.txt disallows candidate path: {candidate.url}")
                    continue
            allowed_candidates.append(candidate)
        deduped = allowed_candidates

    return {
        "url": url,
        "final_url": result.url,
        "http_status": result.status,
        "content_type": result.content_type,
        "robots": robots_status,
        "robots_rules_found": bool(robots_text.strip()),
        "license_hint": _license_hint(_text(result.body), result.url) if "html" in (result.content_type or "").lower() else None,
        "candidates": [candidate.to_dict() for candidate in deduped],
        "warnings": warnings,
        "next_steps": [
            "Run a trial on a candidate and review the first items.",
            "Confirm you have the right to aggregate this source (titles, excerpts, links only).",
            "Save the source; it stays disabled until you verify the trial output.",
        ],
    }
