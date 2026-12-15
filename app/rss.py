"""RSS 2.0 feed for the newest signals.

The feed is read-only and built from the same query as ``/api/signals``, so
every item carries the Chinese title/summary from the shared translation
cache and the same ordering. XML is assembled with ``xml.sax.saxutils`` (no
extra dependency); the HTTP route lives in ``app.api`` and only needs
:func:`build_feed` and :func:`feed_etag`.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone, tzinfo
from email.utils import format_datetime
from typing import Any
from urllib.parse import urlparse
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

from .config import Settings, get_settings
from .db import Database
from .query import search_signals

DEFAULT_LIMIT = 50
MAX_LIMIT = 100
FEED_TITLE = "大模型资讯平台"
FEED_DESCRIPTION = "聚合 100+ 信源的大模型资讯：模型发布与热度、榜单、时间线、论文与 AI 产品。"
FEED_PATH = "/rss.xml"
HOME_PATH = "/app/"
SUMMARY_LIMIT = 500

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
# XML 1.0 forbids most C0 control characters; drop them before escaping text.
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clamp_limit(value: Any) -> int:
    """Default 50, bounded to 1..100; anything unparseable uses the default."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(MAX_LIMIT, number))


def to_ms(value: Any) -> int:
    """Epoch milliseconds; rows stored as seconds (below 1e10) are scaled up."""
    try:
        stamp = int(value or 0)
    except (TypeError, ValueError):
        return 0
    if stamp <= 0:
        return 0
    return stamp if stamp > 10_000_000_000 else stamp * 1000


def safe_link(value: Any) -> str:
    """Only absolute http/https URLs are emitted as links."""
    url = str(value or "").strip()
    if not url:
        return ""
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return url


def _clean_text(value: Any) -> str:
    return _SPACE_RE.sub(" ", _CTRL_RE.sub("", str(value or ""))).strip()


def _plain_summary(value: Any, limit: int = SUMMARY_LIMIT) -> str:
    """Summary as plain text: tags stripped, entities resolved, then XML-escaped later."""
    plain = _clean_text(html.unescape(_TAG_RE.sub(" ", str(value or ""))))
    if len(plain) > limit:
        plain = plain[: limit - 1].rstrip() + "…"
    return plain


def _zone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name or "Asia/Shanghai")
    except Exception:  # unknown TZ name: fall back to UTC
        return timezone.utc


def rfc822(ms: int, tz_name: str = "Asia/Shanghai") -> str:
    """RFC 822 date, e.g. ``Tue, 15 Dec 2026 12:00:00 +0800``."""
    if not ms:
        return ""
    moment = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(_zone(tz_name))
    return format_datetime(moment)


def feed_etag(body: str) -> str:
    """Strong ETag matching the style of the API's ``cached_json`` helper."""
    return f'"{hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]}"'


def _source_urls(db: Database) -> dict[str, str]:
    urls: dict[str, str] = {}
    for row in db.query("SELECT source_id, url FROM sources"):
        link = safe_link(row.get("url"))
        if link:
            urls[str(row["source_id"])] = link
    return urls


def _categories(signal: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    type_label = _clean_text(signal.get("content_type_label") or signal.get("content_type"))
    if type_label:
        labels.append(type_label)
    for topic in signal.get("topics") or []:
        if isinstance(topic, dict):
            raw = topic.get("label_zh") or topic.get("label") or topic.get("id") or ""
        else:
            raw = topic
        label = _clean_text(raw)
        if label and label not in labels:
            labels.append(label)
    return labels


def _render_item(signal: dict[str, Any], *, tz_name: str, source_urls: dict[str, str]) -> str:
    url = safe_link(signal.get("url"))
    title = _clean_text(signal.get("title_zh") or signal.get("title"))
    summary = _plain_summary(signal.get("summary_zh") or signal.get("summary"))
    if not title and not summary:
        return ""
    guid = _clean_text(signal.get("signal_id")) or url
    lines = ["    <item>"]
    if title:
        lines.append(f"      <title>{escape(title)}</title>")
    if url:
        lines.append(f"      <link>{escape(url)}</link>")
    if guid:
        lines.append(f'      <guid isPermaLink="false">{escape(guid)}</guid>')
    pub_date = rfc822(to_ms(signal.get("published_at_ms")), tz_name)
    if pub_date:
        lines.append(f"      <pubDate>{escape(pub_date)}</pubDate>")
    if summary:
        lines.append(f"      <description>{escape(summary)}</description>")
    source = signal.get("source")
    if isinstance(source, dict):
        source_name = _clean_text(source.get("name"))
        source_id = str(source.get("id") or signal.get("source_id") or "")
    else:
        source_name = _clean_text(source or signal.get("source_id"))
        source_id = str(signal.get("source_id") or "")
    if source_name:
        lines.append(f"      <dc:creator>{escape(source_name)}</dc:creator>")
        source_url = source_urls.get(source_id, "")
        if source_url:
            lines.append(f"      <source url={quoteattr(source_url)}>{escape(source_name)}</source>")
    for label in _categories(signal):
        lines.append(f"      <category>{escape(label)}</category>")
    lines.append("    </item>")
    return "\n".join(lines)


def build_feed(
    db: Database,
    settings: Settings | None = None,
    *,
    limit: int | str | None = DEFAULT_LIMIT,
    site_url: str = "",
    self_path: str = FEED_PATH,
    home_path: str = HOME_PATH,
    title: str = FEED_TITLE,
    description: str = FEED_DESCRIPTION,
) -> str:
    """RSS 2.0 XML for the latest ``limit`` signals (newest first, Chinese titles)."""
    settings = settings or get_settings()
    count = clamp_limit(limit)
    result = search_signals(db, settings=settings, limit=count, compact=True)
    signals = result.get("signals") or []
    source_urls = _source_urls(db)
    tz_name = getattr(settings, "tz", "") or "Asia/Shanghai"

    base = safe_link(site_url).rstrip("/")
    home = f"{base}{home_path}" if base else ""
    self_url = f"{base}{self_path}" if base and self_path else ""

    stamps = [to_ms(signal.get("published_at_ms")) for signal in signals]
    stamps = [stamp for stamp in stamps if stamp]
    last_build = max(stamps) if stamps else int(datetime.now(timezone.utc).timestamp() * 1000)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/">',
        "  <channel>",
        f"    <title>{escape(_clean_text(title))}</title>",
    ]
    if home:
        lines.append(f"    <link>{escape(home)}</link>")
    lines.append(f"    <description>{escape(_clean_text(description))}</description>")
    lines.append("    <language>zh-CN</language>")
    lines.append(f"    <lastBuildDate>{escape(rfc822(last_build, tz_name))}</lastBuildDate>")
    lines.append("    <ttl>30</ttl>")
    if self_url:
        lines.append(
            f'    <atom:link href={quoteattr(self_url)} rel="self" type="application/rss+xml"/>'
        )
    for signal in signals:
        item = _render_item(signal, tz_name=tz_name, source_urls=source_urls)
        if item:
            lines.append(item)
    lines.append("  </channel>")
    lines.append("</rss>")
    return "\n".join(lines) + "\n"
