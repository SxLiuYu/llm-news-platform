from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import translation_cache
from app.api import create_app
from app.taxonomy import TOPIC_LABELS_ZH


@pytest.fixture()
def client(settings, seeded_db):
    return TestClient(create_app(settings, database=seeded_db))


def test_search_returns_chinese_fields_and_topic_labels(client, seeded_db):
    response = client.get("/api/signals", params={"q": "harvey", "compact": "true"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] >= 1
    signal = next(item for item in payload["signals"] if item["signal_id"] == "demo-005")
    assert signal["title_zh"] == signal["title"]
    assert "summary_zh" in signal
    assert signal["content_type_label"] == "文章"
    assert "analysis" not in signal  # compact keeps the search payload small

    detail = client.get("/api/signals/demo-003").json()
    regulation = next(topic for topic in detail["topics"] if topic["id"] == "regulation")
    assert regulation["label"] == "AI Governance"
    assert regulation["label_zh"] == TOPIC_LABELS_ZH["regulation"]


def test_search_pagination_and_content_type_filter(client):
    first = client.get("/api/signals", params={"q": "agent", "limit": 1, "offset": 0}).json()
    second = client.get("/api/signals", params={"q": "agent", "limit": 1, "offset": 1}).json()
    assert first["total"] >= 2
    assert len(first["signals"]) == 1
    assert first["offset"] == 0
    assert second["offset"] == 1
    assert first["signals"][0]["signal_id"] != second["signals"][0]["signal_id"]

    policies = client.get("/api/signals", params={"content_type": "policy", "limit": 50}).json()
    assert policies["total"] >= 1
    assert all(item["content_type"] == "policy" for item in policies["signals"])

    empty = client.get("/api/signals", params={"q": "zzzz-not-found-zzzz"}).json()
    assert empty["total"] == 0
    assert empty["signals"] == []


def test_stats_and_taxonomy_include_chinese_labels(client):
    taxonomy = client.get("/api/taxonomy").json()
    topics = {item["id"]: item for item in taxonomy["topics"]}
    assert topics["agents"]["label"] == "AI Agents"
    assert topics["agents"]["label_zh"] == "AI 智能体"
    assert topics["models"]["label_zh"] == "基础模型"

    content_types = client.get("/api/stats", params={"group_by": "content_type"}).json()
    labels = {item["key"]: item["label"] for item in content_types["items"]}
    assert labels["article"] == "文章"
    assert labels["policy"] == "政策"
    assert all(item["label_zh"] for item in content_types["items"])

    topic_stats = client.get("/api/stats", params={"group_by": "topic"}).json()
    regulation = next(item for item in topic_stats["items"] if item["key"] == "regulation")
    assert regulation["label_zh"] == "AI 治理与监管"


def test_search_prefers_stored_analysis_translation(settings, seeded_db):
    seeded_db.execute(
        "UPDATE signals SET analysis=? WHERE signal_id=?",
        (
            json.dumps({"title_zh": "哈维完成 E 轮融资", "summary_zh": "法律 AI 智能体公司拓展亚洲市场"}),
            "demo-005",
        ),
    )
    client = TestClient(create_app(settings, database=seeded_db))
    payload = client.get("/api/signals", params={"q": "harvey", "compact": "true"}).json()
    signal = next(item for item in payload["signals"] if item["signal_id"] == "demo-005")
    assert signal["title_zh"] == "哈维完成 E 轮融资"
    assert signal["summary_zh"] == "法律 AI 智能体公司拓展亚洲市场"


def test_search_reads_shared_translation_cache(settings, seeded_db, monkeypatch):
    import app.gtranslate as gtranslate

    monkeypatch.setattr(gtranslate, "translate_texts", lambda texts, **kwargs: list(texts))
    cached_settings = replace(settings, google_translate=True)
    cached_settings.ensure_dirs()
    row = seeded_db.query_one("SELECT title FROM signals WHERE signal_id='demo-005'")
    cache_path = cached_settings.data_dir / "translate-cache.json"
    cache_path.write_text(
        json.dumps({translation_cache.cache_key(row["title"]): "哈维融资 E 轮"}, ensure_ascii=False),
        encoding="utf-8",
    )
    client = TestClient(create_app(cached_settings, database=seeded_db))
    payload = client.get("/api/signals", params={"q": "harvey", "compact": "true"}).json()
    signal = next(item for item in payload["signals"] if item["signal_id"] == "demo-005")
    assert signal["title_zh"] == "哈维融资 E 轮"
