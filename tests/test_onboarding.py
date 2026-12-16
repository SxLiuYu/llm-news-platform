from __future__ import annotations

import importlib
import json

import pytest

from app.collectors import RawItem
from app.fetch import FetchError, FetchResult
from app.onboarding import OnboardingError, probe, run_trial, save_candidate
from app.onboarding import agent as agent_module

BASE = "https://93.184.216.34"

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Demo</title>
<item><title>First item</title><link>https://example.com/a</link>
<description>Hello world</description><pubDate>Mon, 24 Nov 2026 08:00:00 GMT</pubDate></item>
<item><title>Second item</title><link>https://example.com/b</link>
<description>Again</description></item>
</channel></rss>"""

HTML_WITH_FEED = """<!doctype html><html><head>
<link rel="alternate" type="application/rss+xml" href="/feed.xml">
</head><body><h1>Site</h1></body></html>"""

HTML_LIST = """<!doctype html><html><body><main>
<article><h2><a href="/one">A reasonably long first title</a></h2><p>Summary one.</p></article>
<article><h2><a href="/two">A reasonably long second title</a></h2><p>Summary two.</p></article>
<article><h2><a href="/three">A reasonably long third title</a></h2><p>Summary three.</p></article>
</main></body></html>"""


def result(url: str, *, status: int = 200, body: bytes = b"", content_type: str = "text/html") -> FetchResult:
    return FetchResult(url=url, status=status, headers={"content-type": content_type}, body=body)


def test_probe_detects_feed_link(settings, monkeypatch):
    def fake_get(url, **kwargs):
        if url.endswith("/robots.txt"):
            return result(url, body=b"User-agent: *\nAllow: /", content_type="text/plain")
        if url.endswith("/feed.xml"):
            return result(url, body=RSS, content_type="application/rss+xml")
        if url.endswith("/sitemap.xml"):
            return result(url, status=404)
        return result(url, body=HTML_WITH_FEED.encode())

    monkeypatch.setattr(importlib.import_module("app.onboarding.probe"), "safe_get", fake_get)
    data = probe(BASE + "/", settings)
    assert data["robots"] == "allow"
    types = [candidate["type"] for candidate in data["candidates"]]
    assert "rss" in types
    rss = next(candidate for candidate in data["candidates"] if candidate["type"] == "rss")
    assert rss["sample"][0]["title"] == "First item"
    assert rss["confidence"] >= 0.8


def test_probe_detects_json_api(settings, monkeypatch):
    payload = json.dumps(
        {
            "items": [
                {"title": "One", "url": "https://example.com/1", "summary": "s", "created_at": "2026-01-01"},
                {"title": "Two", "url": "https://example.com/2", "summary": "s", "created_at": "2026-01-02"},
            ]
        }
    ).encode()

    def fake_get(url, **kwargs):
        if url.endswith("/robots.txt"):
            return result(url, status=404)
        if url.endswith("/sitemap.xml"):
            return result(url, status=404)
        return result(url, body=payload, content_type="application/json")

    monkeypatch.setattr(importlib.import_module("app.onboarding.probe"), "safe_get", fake_get)
    data = probe(BASE + "/api", settings)
    candidate = next(c for c in data["candidates"] if c["type"] == "jsonapi")
    assert candidate["config"]["title_field"] == "title"
    assert candidate["config"]["url_field"] == "url"
    assert candidate["config"]["items_path"] == "items"
    assert len(candidate["sample"]) == 2


def test_probe_detects_html_list(settings, monkeypatch):
    def fake_get(url, **kwargs):
        if url.endswith("/robots.txt"):
            return result(url, status=404)
        if url.endswith("/sitemap.xml") or "/feed" in url or url.endswith(".xml"):
            return result(url, status=404)
        return result(url, body=HTML_LIST.encode())

    monkeypatch.setattr(importlib.import_module("app.onboarding.probe"), "safe_get", fake_get)
    data = probe(BASE + "/news", settings)
    candidate = next(c for c in data["candidates"] if c["type"] == "html_list")
    assert candidate["config"]["item_selector"]
    assert candidate["config"]["link_selector"] == "a[href]"
    assert len(candidate["sample"]) >= 3


def test_probe_respects_robots_disallow(settings, monkeypatch):
    def fake_get(url, **kwargs):
        if url.endswith("/robots.txt"):
            return result(url, body=b"User-agent: *\nDisallow: /", content_type="text/plain")
        return result(url, body=HTML_WITH_FEED.encode())

    monkeypatch.setattr(importlib.import_module("app.onboarding.probe"), "safe_get", fake_get)
    data = probe(BASE + "/", settings)
    assert data["robots"] == "disallow"
    assert data["candidates"] == []
    assert any("robots.txt" in warning for warning in data["warnings"])


def test_probe_rejects_private_url(settings):
    with pytest.raises(FetchError):
        probe("http://127.0.0.1/", settings)


def test_trial_runs_collector(settings, monkeypatch):
    monkeypatch.setattr(
        agent_module,
        "collect",
        lambda source, settings: [
            RawItem(title="Trial item", url="https://example.com/x", summary="hi"),
        ],
    )
    data = run_trial({"type": "rss", "url": BASE + "/feed.xml", "config": {}}, settings)
    assert data["count"] == 1
    assert data["items"][0]["title"] == "Trial item"


def test_save_requires_license_confirmation(settings, db):
    with pytest.raises(OnboardingError) as exc:
        save_candidate(db, {"type": "rss", "url": BASE + "/feed.xml"}, settings)
    assert exc.value.code == "license_not_confirmed"


def test_save_is_disabled_by_default_and_unique(settings, db, monkeypatch):
    monkeypatch.setattr(agent_module, "is_allowed_url", lambda url, settings: True)
    candidate = {"type": "rss", "url": BASE + "/feed.xml", "config": {"max_items": 10}}
    first = save_candidate(db, candidate, settings, confirm_license=True)
    second = save_candidate(db, candidate, settings, confirm_license=True)
    assert first["source_id"] != second["source_id"]
    row = db.query_one("SELECT enabled, config FROM sources WHERE source_id=?", (first["source_id"],))
    assert row["enabled"] == 0
    assert json.loads(row["config"])["max_items"] == 10


def test_save_rejects_private_url(settings, db):
    with pytest.raises(FetchError):
        save_candidate(
            db,
            {"type": "rss", "url": "http://127.0.0.1/feed.xml"},
            settings,
            confirm_license=True,
        )


def test_save_rejects_robots_disallow(settings, db, monkeypatch):
    monkeypatch.setattr(agent_module, "is_allowed_url", lambda url, settings: False)
    with pytest.raises(OnboardingError) as exc:
        save_candidate(
            db,
            {"type": "rss", "url": BASE + "/feed.xml"},
            settings,
            confirm_license=True,
        )
    assert exc.value.code == "robots_disallow"


def test_probe_reads_robots_fresh_and_skips_the_cache(settings, monkeypatch):
    """Onboarding must not reuse the 24h cache: it decides whether a source may exist."""
    from app import robots

    calls: list[str] = []

    def fake_get(url, **kwargs):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return result(url, body=b"User-agent: *\nDisallow: /", content_type="text/plain")
        if url.endswith("/sitemap.xml"):
            return result(url, status=404)
        return result(url, body=HTML_WITH_FEED.encode())

    robots.clear_cache()
    robots.reset_stats()
    monkeypatch.setattr(importlib.import_module("app.onboarding.probe"), "safe_get", fake_get)

    # Seed the cache with a permissive copy of the same host's robots.txt.
    origin = BASE.rsplit("/", 1)[0]
    allow = result(BASE + "/robots.txt", body=b"User-agent: *\nAllow: /", content_type="text/plain")
    monkeypatch.setattr(robots, "safe_get", lambda url, **kwargs: allow)
    robots.robots_text(origin, settings)
    robots.reset_stats()  # the seed is not what this test measures

    data = probe(BASE + "/", settings)
    assert data["robots"] == "disallow", "probe must see the fresh robots.txt, not the cached allow"
    fetched = [url for url in calls if url.endswith("/robots.txt")]
    assert len(fetched) == 1, "robots.txt is fetched, not read from cache"
    assert robots.cache_stats()["misses"] == 0, "probe fetches are not counted as cache misses"

    robots.clear_cache()
    robots.reset_stats()
