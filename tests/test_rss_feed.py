"""Tests for the /rss.xml output (app.rss): valid RSS 2.0, escaping, dates, limits.

The feed route is not wired into app/api.py yet, so these tests call the
module directly plus a small FastAPI app that mirrors the integration snippet.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

from fastapi import FastAPI, Query, Request, Response
from fastapi.testclient import TestClient

from app import rss

ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
RFC822_RE = re.compile(
    r"^[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} [+-]\d{4}$"
)


def _channel(body: str) -> ET.Element:
    root = ET.fromstring(body)
    assert root.tag == "rss"
    assert root.attrib.get("version") == "2.0"
    channel = root.find("channel")
    assert channel is not None
    return channel


def _items(body: str) -> dict[str, ET.Element]:
    return {
        item.findtext("guid") or "": item for item in _channel(body).findall("item")
    }


def _insert_signal(db, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "signal_id": "test-001",
        "source_id": "openai-news",
        "url": "https://example.com/test/1",
        "url_key": "test:url:1",
        "dedup_key": "test:dedup:1",
        "title": "Test signal",
        "summary": "Test summary",
        "content_type": "article",
        "lang": "en",
        "regions": "",
        "published_at": 1_800_000_000_000,
        "fetched_at": 1_800_000_000_000,
        "topics": "[]",
        "entities": "[]",
        "evidence": "[]",
        "relevance": 0.5,
    }
    row.update(overrides)
    db.insert("signals", row)
    return row


def test_feed_is_valid_rss2_with_items(seeded_db, settings):
    body = rss.build_feed(
        seeded_db,
        settings,
        limit=50,
        site_url="http://127.0.0.1:8090",
    )
    channel = _channel(body)
    assert channel.findtext("title") == rss.FEED_TITLE
    assert channel.findtext("language") == "zh-CN"
    assert channel.findtext("link") == "http://127.0.0.1:8090/app/"
    assert channel.findtext("description")
    atom = channel.find(f"{ATOM}link")
    assert atom is not None
    assert atom.attrib["href"] == "http://127.0.0.1:8090/rss.xml"
    assert atom.attrib["rel"] == "self"

    items = channel.findall("item")
    assert len(items) == 22
    for item in items:
        assert item.findtext("title")
        guid = item.findtext("guid")
        assert guid
        guid_node = item.find("guid")
        assert guid_node is not None
        assert guid_node.attrib.get("isPermaLink") == "false"
        link = item.findtext("link") or ""
        assert link.startswith("https://")
        assert item.findtext("description")
        assert item.findtext("pubDate")
        assert item.findtext(f"{DC}creator")
        assert item.find("category") is not None


def test_feed_prefers_chinese_title_and_summary(seeded_db, settings):
    analysis = {
        "title_zh": "OpenAI 发布企业级智能体框架",
        "summary_zh": "新框架增加了工具调用护栏、审计日志与策略层。",
    }
    seeded_db.execute(
        "UPDATE signals SET analysis=? WHERE signal_id=?",
        (json.dumps(analysis, ensure_ascii=False), "demo-001"),
    )
    body = rss.build_feed(seeded_db, settings, limit=50)
    item = _items(body)["demo-001"]
    assert item.findtext("title") == "OpenAI 发布企业级智能体框架"
    assert item.findtext("description") == "新框架增加了工具调用护栏、审计日志与策略层。"

    source_row = seeded_db.query_one(
        "SELECT name, url FROM sources WHERE source_id=?", ("openai-news",)
    )
    assert item.findtext(f"{DC}creator") == source_row["name"]
    source_el = item.find("source")
    assert source_el is not None
    assert source_el.attrib["url"] == source_row["url"]
    assert source_el.text == source_row["name"]


def test_feed_escapes_xml_and_plain_description(seeded_db, settings):
    title = 'A & B <C> "D" \'E\''
    _insert_signal(
        seeded_db,
        signal_id="escape-001",
        url="https://example.com/q?a=1&b=2",
        url_key="escape:url",
        dedup_key="escape:dedup",
        title=title,
        summary="<p>Hello &amp; <b>world</b> &lt;tag&gt;</p>",
        published_at=1_900_000_000_000,
    )
    body = rss.build_feed(seeded_db, settings, limit=100)
    assert "A &amp; B &lt;C&gt;" in body
    item = _items(body)["escape-001"]
    assert item.findtext("title") == title
    assert item.findtext("link") == "https://example.com/q?a=1&b=2"
    assert item.findtext("description") == "Hello & world <tag>"


def test_feed_categories_include_type_and_chinese_topics(seeded_db, settings):
    topics = [{"id": "agents", "label": "AI Agents"}]
    seeded_db.execute(
        "UPDATE signals SET topics=? WHERE signal_id=?",
        (json.dumps(topics, ensure_ascii=False), "demo-001"),
    )
    item = _items(rss.build_feed(seeded_db, settings, limit=50))["demo-001"]
    labels = [node.text for node in item.findall("category")]
    assert labels[0] == "文章"
    assert "AI 智能体" in labels


def test_feed_limit_and_clamping(seeded_db, settings):
    assert len(_channel(rss.build_feed(seeded_db, settings, limit=3)).findall("item")) == 3
    assert len(_channel(rss.build_feed(seeded_db, settings, limit=0)).findall("item")) == 1
    assert len(_channel(rss.build_feed(seeded_db, settings, limit="bad")).findall("item")) == 22
    assert rss.clamp_limit(500) == 100
    assert rss.clamp_limit(-5) == 1
    assert rss.clamp_limit(50) == 50
    assert rss.clamp_limit(None) == 50
    assert rss.clamp_limit("7") == 7


def test_feed_caps_at_100_items(seeded_db, settings):
    rows = []
    for index in range(110):
        rows.append(
            (
                f"bulk-{index:03d}",
                "openai-news",
                f"https://example.com/bulk/{index}",
                f"bulk:url:{index}",
                f"bulk:dedup:{index}",
                f"Bulk signal {index}",
                "Bulk summary",
                "article",
                "en",
                "",
                1_850_000_000_000 + index * 60_000,
                1_850_000_000_000,
                "[]",
                "[]",
                "[]",
                0.5,
            )
        )
    seeded_db.executemany(
        "INSERT INTO signals (signal_id, source_id, url, url_key, dedup_key, title, summary, "
        "content_type, lang, regions, published_at, fetched_at, topics, entities, evidence, "
        "relevance) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    items = _channel(rss.build_feed(seeded_db, settings, limit=500)).findall("item")
    assert len(items) == 100


def test_feed_pubdate_handles_seconds_and_milliseconds(seeded_db, settings):
    _insert_signal(
        seeded_db,
        signal_id="sec-001",
        url="https://example.com/sec",
        url_key="sec:url",
        dedup_key="sec:dedup",
        published_at=1_700_000_000,
    )
    _insert_signal(
        seeded_db,
        signal_id="ms-001",
        url="https://example.com/ms",
        url_key="ms:url",
        dedup_key="ms:dedup",
        published_at=1_700_000_000_000,
    )
    items = _items(rss.build_feed(seeded_db, settings, limit=100))
    for guid in ("sec-001", "ms-001"):
        raw = items[guid].findtext("pubDate")
        assert raw and RFC822_RE.match(raw), raw
        parsed = parsedate_to_datetime(raw)
        assert parsed.tzinfo is not None
        assert int(parsed.timestamp()) == 1_700_000_000
    assert items["sec-001"].findtext("pubDate") == items["ms-001"].findtext("pubDate")


def test_feed_only_emits_http_links(seeded_db, settings):
    bad_urls = [
        "javascript:alert(1)",
        "ftp://example.com/a",
        "data:text/html,hi",
        "/relative/path",
    ]
    for index, bad in enumerate(bad_urls):
        _insert_signal(
            seeded_db,
            signal_id=f"bad-{index}",
            url=bad,
            url_key=f"bad:url:{index}",
            dedup_key=f"bad:dedup:{index}",
            title=f"Bad link {index}",
        )
    body = rss.build_feed(seeded_db, settings, limit=100)
    for bad in bad_urls:
        assert bad not in body
    items = _items(body)
    for index in range(len(bad_urls)):
        item = items[f"bad-{index}"]
        assert item.find("link") is None
        assert item.findtext("title") == f"Bad link {index}"


def test_feed_with_no_signals_is_still_valid(db, settings):
    body = rss.build_feed(db, settings, site_url="http://localhost:8090")
    channel = _channel(body)
    assert channel.findall("item") == []
    assert channel.findtext("title") == rss.FEED_TITLE
    parsed = parsedate_to_datetime(channel.findtext("lastBuildDate"))
    assert parsed.tzinfo is not None


def test_feed_etag_is_stable_and_content_addressed(seeded_db, settings):
    body = rss.build_feed(seeded_db, settings, limit=10)
    etag = rss.feed_etag(body)
    assert etag.startswith('"') and etag.endswith('"')
    assert etag == rss.feed_etag(body)
    assert etag != rss.feed_etag(body + " ")


def _route_app(db, settings) -> FastAPI:
    """Mirror of the snippet to add to app/api.py (kept in sync with the report)."""
    app = FastAPI()

    @app.api_route("/rss.xml", methods=["GET", "HEAD"])
    def rss_feed(
        request: Request,
        limit: int = Query(default=50, ge=1, le=100),
    ) -> Response:
        body = rss.build_feed(
            db,
            settings,
            limit=limit,
            site_url=str(request.base_url).rstrip("/"),
        )
        etag = rss.feed_etag(body)
        headers = {"ETag": etag, "Cache-Control": "public, max-age=600"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type="application/rss+xml; charset=utf-8",
                headers=headers,
            )
        return Response(
            content=body.encode("utf-8"),
            media_type="application/rss+xml; charset=utf-8",
            headers=headers,
        )

    return app


def test_route_snippet_etag_304_and_head(seeded_db, settings):
    seeded_db.execute(
        "UPDATE signals SET analysis=? WHERE signal_id=?",
        (json.dumps({"title_zh": "中文标题测试"}, ensure_ascii=False), "demo-001"),
    )
    client = TestClient(_route_app(seeded_db, settings))

    response = client.get("/rss.xml?limit=5")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/rss+xml; charset=utf-8"
    assert response.headers["cache-control"] == "public, max-age=600"
    etag = response.headers["etag"]
    assert etag == rss.feed_etag(response.text)
    items = _channel(response.text).findall("item")
    assert len(items) == 5
    assert any(item.findtext("title") == "中文标题测试" for item in items)

    cached = client.get("/rss.xml?limit=5", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    assert cached.content == b""

    head = client.head("/rss.xml?limit=5")
    assert head.status_code == 200
    assert head.headers["content-type"] == "application/rss+xml; charset=utf-8"
    assert head.headers["etag"] == etag
    assert head.content == b""

    assert client.get("/rss.xml?limit=101").status_code == 422
