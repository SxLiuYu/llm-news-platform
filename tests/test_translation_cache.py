from __future__ import annotations

import json
import time
from pathlib import Path

from app import gtranslate, translation_cache


def _wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_translate_cached_reads_cache_and_preserves_terms(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    calls: list[tuple[list[str], bool]] = []

    def fake_translate(texts, *, target="zh-CN", workers=3, preserve_terms=False):
        calls.append((list(texts), preserve_terms))
        return [f"中:{text}" for text in texts]

    monkeypatch.setattr(gtranslate, "translate_texts", fake_translate)
    first = translation_cache.translate_cached(
        ["Local LLMs get faster", "已经中文的标题"],
        path=cache_path,
        sync_limit=5,
    )
    assert first == ["中:Local LLMs get faster", "已经中文的标题"]
    assert calls == [(["Local LLMs get faster"], True)]

    second = translation_cache.translate_cached(
        ["Local LLMs get faster", "已经中文的标题"],
        path=cache_path,
        sync_limit=5,
    )
    assert second == first
    assert len(calls) == 1
    stored = json.loads(cache_path.read_text(encoding="utf-8"))
    assert stored[translation_cache.cache_key("Local LLMs get faster")] == "中:Local LLMs get faster"


def test_translate_all_is_blocking_and_merges_with_disk(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    cache_path.write_text(
        json.dumps({translation_cache.cache_key("Existing title"): "已有译文"}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: [f"中:{text}" for text in texts],
    )
    result = translation_cache.translate_all(
        ["Existing title", "New title"], path=cache_path
    )
    assert result == ["已有译文", "中:New title"]
    stored = json.loads(cache_path.read_text(encoding="utf-8"))
    assert stored[translation_cache.cache_key("Existing title")] == "已有译文"
    assert stored[translation_cache.cache_key("New title")] == "中:New title"


def test_disabled_and_failed_calls_keep_the_source(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    calls = 0

    def failing(texts, **kwargs):
        nonlocal calls
        calls += 1
        return ["" for _ in texts]

    monkeypatch.setattr(gtranslate, "translate_texts", failing)
    assert translation_cache.translate_cached(
        ["English title"], path=cache_path, enabled=False
    ) == ["English title"]
    assert calls == 0
    assert not cache_path.exists()

    # a failed call leaves the source title and nothing cached
    assert translation_cache.translate_all(["English title"], path=cache_path) == ["English title"]
    assert calls == 1
    assert not cache_path.exists()


def test_background_thread_fills_misses_after_return(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: [f"中:{text}" for text in texts],
    )
    quick = translation_cache.translate_cached(
        ["Queued headline"], path=cache_path, sync_limit=0
    )
    assert quick == ["Queued headline"]
    assert _wait_for(lambda: cache_path.exists())
    assert _wait_for(
        lambda: json.loads(cache_path.read_text(encoding="utf-8")).get(
            translation_cache.cache_key("Queued headline")
        )
        == "中:Queued headline"
    )
    assert translation_cache.translate_cached(
        ["Queued headline"], path=cache_path, sync_limit=0
    ) == ["中:Queued headline"]


def test_tech_and_timeline_boards_return_chinese_titles(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import create_app
    from app.channels import recompute_channels
    from app.db import init_database
    from app.pipeline.seed import seed_demo
    from tests.conftest import make_settings

    settings = make_settings(tmp_path, google_translate=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    recompute_channels(db)
    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: [f"中:{text}" for text in texts],
    )
    client = TestClient(create_app(settings, database=db))
    cache_path = settings.data_dir / "translate-cache.json"

    # requests never wait on Google: the first call returns the source title
    # and queues the translation; the next call after the cache fills sees it
    first = client.get("/api/insights/tech").json()
    assert first["articles"]
    assert first["articles"][0]["title_zh"] == first["articles"][0]["title"]
    assert _wait_for(
        lambda: cache_path.exists()
        and translation_cache.cache_key(first["articles"][0]["title"])
        in json.loads(cache_path.read_text(encoding="utf-8"))
    )
    second = client.get("/api/insights/tech").json()
    translated = [
        entry
        for entry in second["papers"] + second["articles"]
        if entry["title_zh"].startswith("中:")
    ]
    assert translated

    timeline = client.get("/api/insights/timeline").json()
    news = [item for item in timeline["items"] if item["kind"] == "news"]
    assert news
    assert all(item.get("title_zh") for item in news)
