from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import glossary, gtranslate, translation_cache


def _values(source: str, **kwargs) -> list[str]:
    _protected, terms = glossary.protect(source, **kwargs)
    return list(terms.values())


def test_pin_agent_and_related_terms():
    assert "AI 智能体" in _values("A local AI agent that does things")
    assert any("智能体" in value for value in _values("agent harness"))
    assert "AI 智能体" in _values("AI agents don't need a better model")
    assert "智能体式" in _values("How We Built Agentic Retrieval for Patent Research")
    assert "多智能体" in _values("multi-agent systems")
    assert "智能体框架" in _values("Freehand: The Bitter Lesson Comes to Agent Harnesses")
    assert "多模态" in _values("P4Ms: Multistage and Multimodal Models")
    assert "全模态" in _values("Toward Fully Multimodal Natural Interaction")


def test_pin_introducing_one_take_and_scope():
    values = _values(
        "One-take Creation, Flexible Referencing: Introducing Seedance 2.5",
        scope="title",
    )
    assert "一镜到底" in values and "正式发布" in values and "Seedance 2.5" in values

    # title-only rules do not touch body text
    body_values = _values("Introducing Seedance 2.5", scope="body")
    assert "正式发布" not in body_values
    protected, _terms = glossary.protect("Introducing Seedance 2.5", scope="body")
    assert "Introducing" in protected


def test_proper_names_are_protected_whole():
    cases = {
        "Introducing GPT\u20116.3 Astra": "GPT\u20116.3 Astra",
        "GPT-6.3-Astra is here": "GPT-6.3-Astra",
        "Qwen-SVG renders vectors": "Qwen-SVG",
        "One shared Claude Code agent for marketing teams": "Claude Code",
        "Zyphra Releases ZAYA1.5-8B-Diffusion": "ZAYA1.5-8B-Diffusion",
    }
    for source, expected in cases.items():
        protected, terms = glossary.protect(source)
        assert expected in terms.values(), (source, terms)
        assert expected not in protected
    # the suffix must not be left outside the protected token
    protected, terms = glossary.protect("Qwen-SVG")
    assert protected == next(iter(terms))


def test_legacy_protected_patterns_cover_hyphen_variants():
    for text in ("GPT\u20116.3", "GPT-6.3-Astra", "Qwen-SVG"):
        assert any(pattern.fullmatch(text) for pattern in gtranslate._PROTECTED), text


def test_seed_brand_vs_random_seed():
    values = _values("Seed Audio-Visual Full-Duplex LLM Released")
    assert "Seed Audio-Visual" in values
    assert glossary.protect("random seed before training")[1] == {}

    source = "Seed Audio-Visual Full-Duplex LLM Released: Toward Fully Multimodal Natural Interaction"
    fixed = glossary.post_process(source, "种子视听全双工 LLM 发布：迈向全多模态自然交互")
    assert fixed == "Seed 视听全双工 LLM 发布：迈向全模态自然交互"
    # unrelated "seed" stays translated
    assert glossary.post_process("Set the random seed first", "先设置随机种子") == "先设置随机种子"


def test_typical_post_corrections():
    cases = [
        (
            "A local AI agent that does things on your computer",
            "在您的计算机上执行操作的本地 AI 代理",
            "在您的计算机上执行操作的本地 AI 智能体",
        ),
        (
            "How We Built Agentic Retrieval for Patent Research",
            "我们如何构建专利研究代理检索",
            "我们如何构建专利研究智能体式检索",
        ),
        (
            "P4Ms: Privacy Measurements for Multistage and Multimodal Models",
            "P4Ms：多阶段和多模式模型的隐私测量",
            "P4Ms：多阶段和多模态模型的隐私测量",
        ),
        (
            "Introducing MedGemma 2: Our most capable open model for health AI developers",
            "MedGemma 2 简介：我们为健康人工智能开发人员提供的最有能力的开放模型",
            "MedGemma 2 正式发布：我们为健康人工智能开发人员提供的最有能力的开放模型",
        ),
        (
            "Label-Free Corrections for Embedding Routers and Decision Models",
            "嵌入式路由器和决策模型的无标签校正",
            "嵌入路由和决策模型的无标签校正",
        ),
        (
            "ViewFly: Semantic Viewpoint Goal Planning for Zero-Shot Aerial Vision-and-Language Navigation",
            "ViewFly：零镜头空中视觉和语言导航的语义视点目标规划",
            "ViewFly：零样本空中视觉和语言导航的语义视点目标规划",
        ),
        (
            "From Pretext Tasks to Clinical Scores: Investigating Self-Supervised Representation Transfer",
            "从借口任务到临床分数：研究自我监督表示迁移",
            "从代理任务到临床分数：研究自监督表示迁移",
        ),
        (
            "Freehand: The Bitter Lesson Comes to Agent Harnesses",
            "写意：特工安全带的惨痛教训",
            "Freehand：智能体框架的惨痛教训",
        ),
        (
            "Doubao Phone Assistant to Take System-Level Agent Service Offline",
            "豆宝手机助手将在努比亚两款机型上下线系统级代理服务",
            "豆包手机助手将在努比亚两款机型上下线系统级智能体服务",
        ),
        (
            "Show HN: Fragment Shaders with GPT Astra 6.3",
            "显示 HN：使用 GPT Astra 6.3 的片段着色器",
            "Show HN：使用 GPT Astra 6.3 的片段着色器",
        ),
        (
            "GPT Crawler collects website text into knowledge files",
            "GPT 爬虫将网站文本收集到知识文件中",
            "GPT Crawler 将网站文本收集到知识文件中",
        ),
        (
            "AI Engineering Lab collects tutorials about LLMs, RAG, and real-world AI agents.",
            "AI 工程实验室收集了用于了解 LLMs 、 RAG 和现实世界 AI 代理的教程和示例项目。",
            "AI 工程实验室收集了用于了解 LLMs、RAG 和现实世界 AI 智能体的教程和示例项目。",
        ),
        (
            "The strongest uncensored AI your computer can run. Writes posts in your voice.",
            "您的计算机可以运行的最强大的未经审查的人工智能。用您的声音撰写帖子。",
            "您的计算机可以运行的最强大的未经审查的人工智能。用你的口吻撰写帖子。",
        ),
    ]
    for source, zh, expected in cases:
        assert glossary.post_process(source, zh, scope="title") == expected
        # idempotent: a second pass changes nothing
        assert glossary.post_process(source, expected, scope="title") == expected


def test_when_source_and_scope_guards():
    # no agent in the source: never rewrite ordinary 特工/代理/代理人
    assert glossary.post_process("A spy story", "特工故事") == "特工故事"
    assert glossary.post_process("An insurance company", "保险代理人") == "保险代理人"
    assert glossary.post_process("Random seed", "随机种子") == "随机种子"
    # guard present: corrected
    assert glossary.post_process("An AI agent", "特工") == "智能体"
    # Introducing only applies to titles
    assert glossary.post_process("Introducing X", "X 简介", scope="summary") == "X 简介"
    assert glossary.post_process("Introducing X", "X 简介", scope="title") == "X 正式发布"


def test_zero_width_and_cleanup():
    source = "The strongest AI lives in your Telegram"
    zh = "最强大的人工智能存\u200b\u200b在于您的 Telegram 中"
    assert glossary.post_process(source, zh) == "最强大的人工智能存在于您的 Telegram 中"
    assert glossary.cleanup("GPT -6.3 发布") == "GPT-6.3 发布"
    assert glossary.cleanup("LLMs 、 RAG") == "LLMs、RAG"


def test_restore_terms_keeps_boundaries_and_punctuation():
    terms = {"D1TERM0QXZ": "GPT\u20116.3", "D1TERM1QXZ": "Qwen-SVG"}
    assert (
        gtranslate._restore_terms("介绍 D1TERM0QXZ，使用 D1TERM1QXZ 模型", terms)
        == "介绍 GPT\u20116.3，使用 Qwen-SVG 模型"
    )
    assert (
        gtranslate._restore_terms(
            "D1TERM0QXZ 、 D1TERM1QXZ",
            {"D1TERM0QXZ": "LLMs", "D1TERM1QXZ": "RAG"},
        )
        == "LLMs、RAG"
    )
    assert gtranslate._restore_terms("SDK D1TERM0QXZ ，", {"D1TERM0QXZ": "API"}) == "SDK API，"
    # only Latin/digit neighbours get a separating space
    assert gtranslate._restore_terms("xD1TERM0QXZ", {"D1TERM0QXZ": "GPT-5"}) == "x GPT-5"
    assert gtranslate._restore_terms("使用D1TERM0QXZ。", {"D1TERM0QXZ": "GPT-5"}) == "使用GPT-5。"
    assert (
        gtranslate._restore_terms(
            "D1TERM0QXZD1TERM1QXZ",
            {"D1TERM0QXZ": "AI", "D1TERM1QXZ": "智能体"},
        )
        == "AI 智能体"
    )
    assert (
        gtranslate._restore_terms("介绍 D1TERM0QXZ", {"D1TERM0QXZ": "Claude Haiku 5.5"})
        == "介绍 Claude Haiku 5.5"
    )


def test_gtranslate_zh_protects_pins_and_post_processes(monkeypatch):
    seen: list[str] = []

    class _FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return json.dumps(self.payload).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=0):
        query = parse_qs(urlparse(request.full_url).query)
        texts = query.get("q", [])
        seen.extend(texts)
        # pretend Google kept the placeholders untouched and added Chinese around them
        return _FakeResponse([[f"{text} 模型"] for text in texts])

    monkeypatch.setattr(gtranslate.urllib.request, "urlopen", fake_urlopen)
    result = gtranslate.translate_texts(
        ["Introducing Seedream 5.5", "A local AI agent"],
        target="zh-CN",
        scope="title",
    )
    assert result == ["正式发布 Seedream 5.5", "A local AI 智能体模型"]
    assert all("Seedream" not in text and "Introducing" not in text for text in seen[:1])
    assert glossary.TOKEN.format(0) in seen[0]
    # non-Chinese targets keep their old behaviour (no pin / post rules)
    result_en = gtranslate.translate_texts(["agent"], target="en")
    assert result_en == ["agent 模型"]


def test_cache_hit_and_write_are_post_corrected(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    source = "A local AI agent that does things on your computer"
    cache_path.write_text(
        json.dumps({translation_cache.cache_key(source): "在您的计算机上执行操作的本地 AI 代理"}, ensure_ascii=False),
        encoding="utf-8",
    )

    def fail(*args, **kwargs):
        raise AssertionError("cache hit should not call Google")

    monkeypatch.setattr(gtranslate, "translate_texts", fail)
    assert translation_cache.translate_cached([source], path=cache_path) == [
        "在您的计算机上执行操作的本地 AI 智能体"
    ]

    # a fresh translation written by an older/other path is corrected before storing
    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: ["多模式模型" for _ in texts],
    )
    result = translation_cache.translate_all(["Multimodal model"], path=cache_path)
    assert result == ["多模态模型"]
    stored = json.loads(cache_path.read_text(encoding="utf-8"))
    assert stored[translation_cache.cache_key("Multimodal model")] == "多模态模型"


def test_hf_task_map():
    assert len(glossary.HF_TASK_ZH) == 33
    assert glossary.hf_task_zh("image-to-text") == "图像转文本"
    assert glossary.hf_task_zh("text-generation") == "文本生成"
    assert glossary.hf_task_zh("zero-shot-classification") == "零样本分类"
    assert glossary.hf_task_zh("unknown-task") == "unknown-task"
    assert glossary.hf_task_zh("") == ""
    assert glossary.hf_task_zh(None) == ""


def test_post_process_stored_translations_updates_db_idempotently(db):
    from app.pipeline.localize import post_process_stored_translations
    from app.util import now_ms

    analysis = {
        "title_zh": "Introducing MedGemma 2 简介",
        "summary_zh": "一个本地 AI 代理，支持多模式模型。",
        "other": "keep me",
    }
    db.insert(
        "signals",
        {
            "signal_id": "sig-glossary",
            "source_id": "source",
            "url": "https://example.com/a",
            "url_key": "u-glossary",
            "dedup_key": "d-glossary",
            "title": "Introducing MedGemma 2",
            "summary": "A local AI agent that supports multimodal models.",
            "content_type": "article",
            "published_at": now_ms(),
            "fetched_at": now_ms(),
            "relevance": 1.0,
            "analysis": json.dumps(analysis, ensure_ascii=False),
        },
    )
    first = post_process_stored_translations(db)
    assert first["scanned"] == 1
    assert first["changed"] == 1
    assert first["titles_changed"] == 1 and first["summaries_changed"] == 1
    row = db.query_one("SELECT analysis FROM signals WHERE signal_id='sig-glossary'")
    updated = json.loads(row["analysis"])
    assert updated["title_zh"] == "Introducing MedGemma 2 正式发布"
    assert updated["summary_zh"] == "一个本地 AI 智能体，支持多模态模型。"
    assert updated["other"] == "keep me"

    second = post_process_stored_translations(db)
    assert second["changed"] == 0
    assert second["titles_changed"] == 0 and second["summaries_changed"] == 0


def test_pure_protected_terms_do_not_call_google(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("a fully protected term should not reach Google")

    monkeypatch.setattr(gtranslate.urllib.request, "urlopen", fail)
    assert gtranslate.translate_texts(["Foundation Models", "AI Agents", "Anthropic"], target="zh-CN") == [
        "基础模型",
        "AI 智能体",
        "Anthropic",
    ]


def test_placeholder_residue_is_never_returned_or_cached(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "translate-cache.json"
    source = "Foundation Models"
    cache_path.write_text(
        json.dumps({translation_cache.cache_key(source): "D1术语0QXZ"}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: ["基础模型" for _ in texts],
    )
    assert translation_cache.translate_cached([source], path=cache_path, sync_limit=5) == ["基础模型"]
    stored = json.loads(cache_path.read_text(encoding="utf-8"))
    assert stored[translation_cache.cache_key(source)] == "基础模型"
