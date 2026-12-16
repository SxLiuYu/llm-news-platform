"""New AI products from three public lists, none of which needs a key.

The board's old product list was a hand-reviewed weekly snapshot that no code
in this repository could regenerate. These collectors replace it with what can
be read reliably from the open web:

- Product Hunt's AI category feed: what launched most recently.
- GitHub Search: repositories created or pushed in the last week, by stars.
- Hugging Face Spaces: hosted AI apps that can be tried in the browser.

Each item carries a ``group`` so the board can show the three apart. They are
different kinds of thing, so nothing here merges them into one ranking.
"""

from __future__ import annotations

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import translation_cache

PRODUCT_HUNT_FEED = "https://www.producthunt.com/feed?category=artificial-intelligence"
GITHUB_SEARCH = "https://api.github.com/search/repositories"
HUGGINGFACE_SPACES = "https://huggingface.co/api/spaces"
UA = "Discovery-One/1.0 (+https://github.com/bruceyan1028/discovery-one)"
ATOM = "{http://www.w3.org/2005/Atom}"

GROUPS = (
    ("launches", "最新发布", "Product Hunt"),
    ("projects", "热门项目", "GitHub"),
    ("spaces", "在线试用", "Hugging Face"),
)

# GitHub's search rejects "topic:a OR topic:b" and returns nothing for the
# bracketed form, so one broad topic is used; "ai" is the topic AI repositories
# most often carry (1,673 repositories created in a week, checked 2026-12-15)
AI_TOPIC = "topic:ai"
# Product Hunt also posts new releases of long-lived products. A title that
# ends in a version number with at least two parts ("Editor 2.39.0") is a
# release, not a launch; a product named "PixVerse V7" does not match.
RELEASE_TITLE = re.compile(r"\bv?\d+\.\d+(\.\d+)*\s*$", re.I)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get(url: str, *, accept: str = "*/*", timeout: int = 30) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return response.status, body.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, str(exc)


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def _entry(group: str, *, name: str, url: str, summary: str, company: str, tags: list[str], published: str, extra: dict[str, Any]) -> dict[str, Any]:
    provider = dict((key, label) for key, _, label in GROUPS)[group]
    entry = {
        # stable across runs and safe as a React key or a CSS id
        "id": f"{group}-{re.sub(r'[^A-Za-z0-9]+', '-', url).strip('-')[-80:]}",
        "group": group,
        "name": name,
        "url": url,
        "summary": summary,
        "company": company,
        "category": provider,
        "tags": tags[:5],
        "publishedAt": published,
        "status": {"launches": "最新发布", "projects": "本周热门", "spaces": "可在线试用"}[group],
        "sources": [
            {
                "name": provider,
                "url": url,
                "typeLabel": {"launches": "产品发布", "projects": "开源项目", "spaces": "在线应用"}[group],
                "note": extra.get("note", ""),
            }
        ],
    }
    entry.update(extra.get("fields", {}))
    return entry


def fetch_product_hunt(limit: int = 30, days: int = 30) -> dict[str, Any]:
    """Products recently posted to Product Hunt's AI category."""
    board: dict[str, Any] = {"source": "Product Hunt", "updatedAt": "", "items": [], "error": ""}
    status, body = _get(PRODUCT_HUNT_FEED, accept="application/atom+xml, application/xml")
    if status != 200:
        board["error"] = f"HTTP {status or 'unreachable'}"
        return board
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        board["error"] = f"feed cannot be parsed: {exc}"
        return board
    cutoff = time.time() - days * 86400
    for node in root.findall(f"{ATOM}entry"):
        link = node.find(f"{ATOM}link")
        published = node.findtext(f"{ATOM}published") or ""
        try:
            stamp = datetime.fromisoformat(published).timestamp()
        except ValueError:
            continue
        if stamp < cutoff:
            continue
        title = _clean(node.findtext(f"{ATOM}title"))
        if not title or RELEASE_TITLE.search(title):
            continue
        url = link.get("href") if link is not None else ""
        if not url:
            continue
        content = _clean(node.findtext(f"{ATOM}content"))
        # the feed puts the tagline first, then the maker and a discussion link
        tagline = re.split(r"\bDiscussion\b", content)[0].strip(" -–|")
        author = node.find(f"{ATOM}author")
        maker = _clean(author.findtext(f"{ATOM}name")) if author is not None else ""
        board["items"].append(
            _entry(
                "launches",
                name=title,
                url=url,
                summary=tagline[:300],
                company=maker,
                tags=[],
                published=published[:10],
                extra={"note": f"发布于 {published[:10]}"},
            )
        )
        if len(board["items"]) >= limit:
            break
    # the feed mixes posts by update time; the board reads better newest first
    board["items"].sort(key=lambda item: item["publishedAt"], reverse=True)
    if board["items"]:
        board["updatedAt"] = _now_iso()
    else:
        board["error"] = "feed has no recent launches"
    return board


def fetch_github_projects(limit: int = 20, days: int = 7) -> dict[str, Any]:
    """Repositories created in the last week with the most stars."""
    board: dict[str, Any] = {"source": "GitHub", "updatedAt": "", "items": [], "error": ""}
    since = datetime.now(timezone.utc).strftime("%Y-%m-%d") if days <= 0 else time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
    query = urllib.parse.urlencode({"q": f"created:>{since} {AI_TOPIC}", "sort": "stars", "order": "desc", "per_page": min(limit, 30)})
    status, body = _get(f"{GITHUB_SEARCH}?{query}", accept="application/vnd.github+json")
    if status != 200:
        detail = body[:120] if status else body
        board["error"] = f"HTTP {status or 'unreachable'}: {detail}"
        return board
    try:
        data = json.loads(body)
    except ValueError as exc:
        board["error"] = f"response cannot be parsed: {exc}"
        return board
    for repo in data.get("items") or []:
        if len(board["items"]) >= limit:
            break
        stars = int(repo.get("stargazers_count") or 0)
        owner = (repo.get("owner") or {}).get("login", "") if isinstance(repo.get("owner"), dict) else ""
        # a brand-new repository with a handful of stars is not a notable project
        if stars < 50:
            continue
        full_name = str(repo.get("full_name") or "")
        board["items"].append(
            _entry(
                "projects",
                name=full_name,
                url=repo.get("html_url") or f"https://github.com/{full_name}",
                summary=_clean(repo.get("description")) or "（仓库没有填写简介）",
                company=owner,
                tags=[str(topic) for topic in (repo.get("topics") or [])[:5]],
                published=(repo.get("created_at") or "")[:10],
                extra={"note": f"★ {stars:,} · 建于 {(repo.get('created_at') or '')[:10]}", "fields": {"stars": stars, "language": repo.get("language") or ""}},
            )
        )
    if board["items"]:
        board["updatedAt"] = _now_iso()
    else:
        board["error"] = "no new AI repository with at least 50 stars this week"
    return board


def fetch_huggingface_spaces(limit: int = 20, days: int = 90) -> dict[str, Any]:
    """Trending Hugging Face Spaces: AI apps that run in the browser."""
    board: dict[str, Any] = {"source": "Hugging Face", "updatedAt": "", "items": [], "error": ""}
    query = urllib.parse.urlencode(
        [("sort", "trendingScore"), ("direction", "-1"), ("limit", "60")]
        + [("expand[]", field) for field in ("likes", "createdAt", "cardData")]
    )
    status, body = _get(f"{HUGGINGFACE_SPACES}?{query}", accept="application/json")
    if status != 200:
        board["error"] = f"HTTP {status or 'unreachable'}"
        return board
    try:
        rows = json.loads(body)
    except ValueError as exc:
        board["error"] = f"response cannot be parsed: {exc}"
        return board
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
    for row in rows if isinstance(rows, list) else []:
        if len(board["items"]) >= limit:
            break
        space_id = str(row.get("id") or "")
        created = str(row.get("createdAt") or "")[:10]
        likes = int(row.get("likes") or 0)
        if not space_id or created < cutoff or likes < 20:
            continue
        repo = space_id.split("/")[-1]
        owner = space_id.split("/")[0]
        card = row.get("cardData") if isinstance(row.get("cardData"), dict) else {}
        summary = _clean(card.get("subtitle")) or f"{owner} 发布的在线应用，可直接在浏览器里使用。"
        board["items"].append(
            _entry(
                "spaces",
                name=repo,
                url=f"https://huggingface.co/spaces/{space_id}",
                summary=summary,
                company=owner,
                tags=[str(tag) for tag in (card.get("tags") or [])[:5]],
                published=created,
                extra={"note": f"♥ {likes:,} · 建于 {created}", "fields": {"likes": likes}},
            )
        )
    if board["items"]:
        board["updatedAt"] = _now_iso()
    else:
        board["error"] = "no recently created Space with at least 20 likes"
    return board


def fetch_products(
    *,
    cache_path: Path | None = None,
    translate: bool = True,
) -> dict[str, Any]:
    """The three lists in one block for board.json.

    A list that fails keeps its own error and does not affect the others; the
    caller keeps the previous block only when all three come back empty.
    Product names stay as published; the one-line summaries get a Chinese
    ``summary_zh`` beside the original ``summary``.
    """
    groups = [fetch_product_hunt(), fetch_github_projects(), fetch_huggingface_spaces()]
    items = [item for group in groups for item in group["items"]]
    summaries = [str(item.get("summary") or "") for item in items]
    if cache_path is not None and translate:
        translated = translation_cache.translate_all(summaries, path=cache_path)
    else:
        translated = summaries
    for item, zh in zip(items, translated, strict=False):
        item["summary_zh"] = zh or item.get("summary") or ""
    return {
        "source": "Product Hunt / GitHub / Hugging Face",
        "sourceUrl": PRODUCT_HUNT_FEED,
        "updatedAt": _now_iso() if items else "",
        "generatedAt": _now_iso(),
        "groups": [
            {"key": key, "label": label, "provider": provider, "updatedAt": group["updatedAt"], "error": group["error"], "count": len(group["items"])}
            for (key, label, provider), group in zip(GROUPS, groups, strict=False)
        ],
        "products": items,
        "error": "" if items else "; ".join(group["error"] for group in groups if group["error"]),
    }
