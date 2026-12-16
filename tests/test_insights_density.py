from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import gtranslate
from app.api import create_app
from app.channels import recompute_channels
from app.db import init_database
from app.pipeline.localize import warm_translation_cache
from app.pipeline.seed import seed_demo
from tests.conftest import make_settings


def _wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _insert(
    db,
    *,
    title: str,
    summary: str = "",
    content_type: str = "article",
    published_at: int | None = None,
    analysis: dict | None = None,
    topics: list[dict] | None = None,
) -> str:
    signal_id = uuid.uuid4().hex
    now = int(time.time() * 1000)
    db.insert(
        "signals",
        {
            "signal_id": signal_id,
            "source_id": "test-source",
            "url": f"https://example.com/{signal_id}",
            "url_key": f"url-{signal_id}",
            "dedup_key": f"dedup-{signal_id}",
            "title": title,
            "summary": summary,
            "content_type": content_type,
            "lang": "en",
            "regions": "",
            "published_at": published_at if published_at is not None else now,
            "fetched_at": now,
            "topics": json.dumps(topics or [], ensure_ascii=False),
            "entities": "[]",
            "evidence": "[]",
            "relevance": 0.9,
            "analysis": json.dumps(analysis or {}, ensure_ascii=False),
        },
    )
    return signal_id


def _fake_hf(monkeypatch, created: str) -> None:
    payload = [
        {
            "id": "org-or-owner/FakeModel-1",
            "createdAt": created,
            "likes": 500,
            "downloads": 1000,
            "trendingScore": 10,
            "pipeline_tag": "text-generation",
        }
    ]

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

    def fake_urlopen(request, timeout=20):
        url = getattr(request, "full_url", str(request))
        if url.endswith("/raw/main/README.md"):
            return FakeResponse(
                b"---\nlicense: mit\n---\n# FakeModel-1\n\n"
                b"A small fake model used to test the release timeline.\n"
            )
        if "huggingface.co" in url:
            return FakeResponse(json.dumps(payload).encode())
        raise OSError("unexpected network call in test")

    monkeypatch.setattr("app.api.urllib.request.urlopen", fake_urlopen)


def _client(tmp_path: Path, monkeypatch, *, google_translate: bool = True):
    settings = make_settings(tmp_path, google_translate=google_translate)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    recompute_channels(db)
    if google_translate:
        monkeypatch.setattr(
            gtranslate,
            "translate_texts",
            lambda texts, **kwargs: [f"中:{text}" for text in texts],
        )
    return settings, db, TestClient(create_app(settings, database=db))


def test_tech_returns_summaries_and_chinese_labels(tmp_path: Path, monkeypatch):
    _fake_hf(monkeypatch, time.strftime("%Y-%m-%d", time.gmtime()))
    settings, db, client = _client(tmp_path, monkeypatch)
    now = int(time.time() * 1000)
    _insert(
        db,
        title="Agent framework ships tool routing",
        summary="A short English deck explaining the framework.",
        published_at=now + 1000,
        analysis={"summary_zh": "已有中文摘要，不应再走翻译"},
        topics=[{"id": "agents", "label": "AI Agents"}],
    )
    _insert(
        db,
        title="Inference framework cuts GPU latency",
        summary="A new scheduler halves token latency on GPUs.",
        published_at=now + 900,
        topics=[{"id": "infra", "label": "AI Infrastructure"}],
    )
    _insert(
        db,
        title="GPU short deck is not a summary",
        summary="最新",
        published_at=now + 800,
    )
    _insert(
        db,
        title="A compact paper about vision",
        summary="Video Question Answering 8.1x",
        content_type="paper",
        published_at=now + 700,
    )

    first = client.get("/api/insights/tech?limit=200").json()
    assert first["papers"] and first["articles"]
    assert first["limit"] == 200
    assert first["totals"]["papers"] >= len(first["papers"])
    assert first["totals"]["articles"] >= len(first["articles"])

    by_title = {item["title"]: item for item in first["papers"] + first["articles"]}
    stored = by_title["Agent framework ships tool routing"]
    assert stored["summary"].startswith("A short English deck")
    assert stored["summary_zh"] == "已有中文摘要，不应再走翻译"
    assert stored["content_type_label"] == "文章"
    assert stored["topics"][0]["label_zh"] == "AI 智能体"

    other = by_title["Inference framework cuts GPU latency"]
    assert other["summary_zh"] == other["summary"] or other["summary_zh"].startswith("中:")

    short = by_title["GPU short deck is not a summary"]
    assert short["summary"] == "" and short["summary_zh"] == ""

    paper = by_title["A compact paper about vision"]
    assert paper["summary"] == "Video Question Answering 8.1x"
    assert paper["content_type_label"] == "论文"

    cache_path = settings.data_dir / "translate-cache.json"
    assert _wait_for(
        lambda: cache_path.exists()
        and "中:A new scheduler halves token latency on GPUs."
        in cache_path.read_text(encoding="utf-8")
    )
    second = client.get("/api/insights/tech?limit=200").json()
    second_by_title = {item["title"]: item for item in second["articles"]}
    assert second_by_title["Inference framework cuts GPU latency"]["summary_zh"].startswith("中:")


def test_tech_denoise_and_limit(tmp_path: Path, monkeypatch):
    _fake_hf(monkeypatch, time.strftime("%Y-%m-%d", time.gmtime()))
    settings, db, client = _client(tmp_path, monkeypatch)
    now = int(time.time() * 1000)
    noisy = [
        "司法部：实干担当抓好中央经济工作会议部署任务落实",
        "A hawkish Fed, 3 central banks, and 1 fragile Bitcoin bounce",
        "某智能体大会报名开启",
        "【钛晨报】某大模型发布：豆包手机智能体服务下线",
    ]
    for index, title in enumerate(noisy):
        _insert(db, title=title, summary="noise", published_at=now + 500 + index)
    good = [
        "某实验室开源推理框架 v2",
        "GPUs are getting faster for every workload",
    ]
    for index, title in enumerate(good):
        _insert(db, title=title, summary="real tech", published_at=now + 100 + index)
    # duplicate title must be counted once
    _insert(db, title=good[0], summary="duplicate", published_at=now + 50)

    limited = client.get("/api/insights/tech?limit=1").json()
    assert len(limited["articles"]) == 1
    assert len(limited["papers"]) == 1
    assert limited["totals"]["articles"] > 1
    assert limited["totals"]["papers"] >= 1

    everything = client.get("/api/insights/tech?limit=200").json()
    titles = [item["title"] for item in everything["articles"]]
    assert all(title not in titles for title in noisy)
    assert good[0] in titles and titles.count(good[0]) == 1
    assert good[1] in titles

    assert client.get("/api/insights/tech?limit=201").status_code == 422


def test_timeline_summaries_limit_and_noise(tmp_path: Path, monkeypatch):
    now_ms = int(time.time() * 1000)
    _fake_hf(monkeypatch, time.strftime("%Y-%m-%d", time.gmtime(now_ms / 1000)))
    settings, db, client = _client(tmp_path, monkeypatch)
    _insert(
        db,
        title="OpenAI Releases GPT-6.3 Astra",
        summary="A new frontier model with stronger reasoning.",
        published_at=now_ms + 5000,
        analysis={},
        topics=[{"id": "models", "label": "Foundation Models"}],
    )
    _insert(
        db,
        title="Qwen Releases Qwen4-35B",
        summary="New open weights for local inference.",
        published_at=now_ms + 4000,
        analysis={"summary_zh": "新的开放权重模型"},
        topics=[{"id": "models", "label": "Foundation Models"}],
    )
    _insert(
        db,
        title="T早报｜苹果AI功能向中国用户推出；DeepSeek迭代新版本",
        summary="digest noise",
        published_at=now_ms + 6000,
    )

    full = client.get("/api/insights/timeline").json()
    assert full["days"] == 60
    assert full["limit"] == 60
    assert full["count"] == len(full["items"]) or full["count"] >= len(full["items"])
    news = [item for item in full["items"] if item["kind"] == "news"]
    titles = [item["title"] for item in news]
    assert "OpenAI Releases GPT-6.3 Astra" in titles
    assert "Qwen Releases Qwen4-35B" in titles
    assert all("T早报" not in title for title in titles)

    qwen = next(item for item in news if item["title"] == "Qwen Releases Qwen4-35B")
    assert qwen["summary"] == "New open weights for local inference."
    assert qwen["summary_zh"] == "新的开放权重模型"
    assert qwen["topics"][0]["label_zh"] == "基础模型"
    assert qwen["content_type_label"]
    assert news[0].get("title_zh")

    hf_items = [item for item in full["items"] if item["kind"] == "hf"]
    assert hf_items
    assert set(hf_items[0]) == {"date", "title", "url", "source", "kind", "detail", "summary"}
    assert "GPT" not in hf_items[0]["detail"]
    assert hf_items[0]["summary"] == "A small fake model used to test the release timeline."

    limited = client.get("/api/insights/timeline?limit=2").json()
    assert len(limited["items"]) == 2
    assert limited["count"] == full["count"]
    assert limited["limit"] == 2

    cache_path = settings.data_dir / "translate-cache.json"
    assert _wait_for(
        lambda: cache_path.exists()
        and "中:A new frontier model with stronger reasoning."
        in cache_path.read_text(encoding="utf-8")
    )
    second = client.get("/api/insights/timeline").json()
    openai = next(
        item
        for item in second["items"]
        if item["kind"] == "news" and item["title"] == "OpenAI Releases GPT-6.3 Astra"
    )
    assert openai["summary_zh"].startswith("中:")

    assert client.get("/api/insights/timeline?limit=201").status_code == 422


def test_warm_translation_cache_includes_summaries(tmp_path: Path, monkeypatch):
    settings = make_settings(tmp_path, google_translate=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    seen: list[str] = []

    def fake_translate_all(texts, *, path, enabled=True):
        seen.extend(texts)
        return [f"中:{text}" for text in texts]

    monkeypatch.setattr("app.pipeline.localize.translation_cache.translate_all", fake_translate_all)
    result = warm_translation_cache(db, settings)
    assert result["titles"] > 0
    assert result["summaries"] > 0
    assert result["summaries_translated"] == result["summaries"]
    # summaries are the cleaned snippets, truncated to the board's limit
    assert any(
        text.startswith("OpenAI releases an agent framework") for text in seen
    )
