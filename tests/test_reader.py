from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import create_app
from app.reader.extract import html_to_blocks, summary_blocks
from app.reader.view import build_view, ensure_view
from app.util import now_ms
from tests.conftest import make_settings

SAMPLE = (
    "<html><body><nav>menu</nav><article><h1>Title</h1>"
    "<p>First paragraph long enough to keep in the blocks list.</p>"
    "<script>bad()</script><h2>Section</h2>"
    "<p>Second paragraph long enough to keep as well.</p></article></body></html>"
)


def _row(db):
    return db.query_one(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.config AS src_config "
        "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
        "ORDER BY s.published_at DESC LIMIT 1"
    )


def test_html_to_blocks_strips_chrome():
    blocks = html_to_blocks(SAMPLE)
    texts = [block["text"] for block in blocks]
    assert any("First paragraph" in text for text in texts)
    assert all("menu" not in text for text in texts)
    assert any(block["t"] == "h" for block in blocks)


def test_summary_blocks_split_sentences():
    blocks = summary_blocks("第一句足够长可以成为段落内容。第二句也足够长可以成为段落内容。")
    assert len(blocks) == 2
    assert blocks[0]["t"] == "p"


def test_build_view_shapes(seeded_db, settings):
    row = _row(seeded_db)
    blocks = [
        {"t": "p", "text": "A paragraph long enough to keep."},
        {"t": "h", "text": "Heading"},
        {"t": "p", "text": "Another paragraph long enough to keep."},
    ]
    essay = build_view(row, blocks, cat="article", source={"name": "OpenAI News", "config": {}}, settings=settings)
    assert essay["kind"] == "essay"
    assert essay["toc"] and essay["toc"][0]["label"] == "Heading"
    assert essay["blocks"][0]["t"] == "p"

    paper = build_view(row, blocks, cat="paper", source={"name": "arXiv"}, settings=settings)
    assert paper["kind"] == "paper"
    assert paper["body"]

    thread = build_view(row, blocks, cat="x", source={"name": "@karpathy"}, settings=settings)
    assert thread["kind"] == "thread"
    assert thread["tweets"] and thread["tweets"][0]["text"]

    video = build_view(row, blocks, cat="video", source={"name": "YouTube"}, settings=settings)
    assert video["kind"] == "video" and video["ai"]["points"]

    podcast = build_view(row, blocks, cat="podcast", source={"name": "Latent Space"}, settings=settings)
    assert podcast["kind"] == "podcast" and podcast["transcript"] == []

    note = build_view(row, blocks, cat="xhs", source={"name": "胶片日记"}, settings=settings)
    assert note["kind"] == "note" and note["caption"]

    hn = build_view(row, blocks, cat="hn", source={"name": "news.ycombinator.com"}, settings=settings)
    assert hn["kind"] == "hn" and hn["body"]


def test_video_view_carries_embed_data(settings):
    import json

    source = {"name": "NVIDIA YouTube", "config": {}}
    row = {
        "signal_id": "v1",
        "title": "A new video",
        "url": "https://www.youtube.com/watch?v=3GC2Km67WVk",
        "summary": "",
        "analysis": json.dumps({"video_id": "3GC2Km67WVk", "duration": 754}),
        "published_at": now_ms(),
        "topics": "[]",
    }
    view = build_view(row, [], cat="video", source=source, settings=settings)
    assert view["videoId"] == "3GC2Km67WVk"
    assert view["poster"] == "https://i.ytimg.com/vi/3GC2Km67WVk/hqdefault.jpg"
    assert view["duration"] == 754

    # views cached before the collector stored extras still get an id from the URL
    view = build_view(dict(row, analysis="{}"), [], cat="video", source=source, settings=settings)
    assert view["videoId"] == "3GC2Km67WVk"
    assert view["poster"].endswith("/3GC2Km67WVk/hqdefault.jpg")


def test_ensure_view_demo_synthesizes_and_caches(seeded_db, tmp_path):
    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    view = ensure_view(seeded_db, settings, row["signal_id"])
    assert view and view["kind"]
    stored = seeded_db.query_one(
        "SELECT view_meta, extract_status FROM signals WHERE signal_id=?",
        (row["signal_id"],),
    )
    assert stored["view_meta"]
    assert stored["extract_status"] == "summary"
    assert ensure_view(seeded_db, settings, row["signal_id"]) == view


def test_api_view_endpoint(seeded_db, tmp_path):
    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    client = TestClient(create_app(settings, database=seeded_db))
    response = client.get(f"/api/signals/{row['signal_id']}/view")
    assert response.status_code == 200
    assert response.json()["view"]["kind"]


def test_snapshot_carries_the_view(seeded_db, tmp_path):
    from app.snapshot import build_snapshot

    settings = make_settings(tmp_path, demo_mode=True)
    row = _row(seeded_db)
    ensure_view(seeded_db, settings, row["signal_id"])
    snapshot = build_snapshot(seeded_db, settings)
    articles = {item["id"]: item for item in snapshot["articles"]}
    assert articles[row["signal_id"]]["view"]["kind"]


def test_translate_blocks_fills_chinese_and_skips_chinese(monkeypatch, tmp_path):
    from app import llm
    from app.reader.translate import translate_blocks
    from tests.conftest import make_settings

    settings = make_settings(tmp_path, llm_base_url="http://llm.local", llm_model="first,second")

    calls = {"models": []}

    def fake(messages, settings, *, model=None, **kwargs):
        calls["models"].append(model)
        if model == "first":
            return None  # the first candidate fails; the second answers
        return {"translations": {"0": "第一段中文", "1": "第三段中文"}}

    monkeypatch.setattr(llm, "complete_json", fake)
    blocks = [
        {"t": "p", "text": "First English paragraph about AI"},
        {"t": "p", "text": "这段本来就是中文，不需要翻译"},
        {"t": "p", "text": "Third English paragraph"},
    ]
    assert translate_blocks(blocks, settings) is True
    assert blocks[0]["text_zh"] == "第一段中文"
    assert "text_zh" not in blocks[1]
    assert blocks[2]["text_zh"] == "第三段中文"
    assert calls["models"][0] == "first" and calls["models"][-1] == "second"


def test_translate_blocks_noop_without_model(tmp_path):
    from app.reader.translate import translate_blocks
    from tests.conftest import make_settings

    settings = make_settings(tmp_path, llm_base_url="", llm_model="")
    blocks = [{"t": "p", "text": "English text"}]
    assert translate_blocks(blocks, settings) is False
    assert "text_zh" not in blocks[0]


def test_html_to_blocks_drops_related_lists_and_footers():
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body><article>"
        "<h2>标题</h2><p>这是一段足够长的真实正文内容，用来测试抽取器是否保留它。</p>"
        '<div class="related-articles"><a>相关文章一</a><a>相关文章二</a></div>'
        "<ul><li><a>推荐阅读：某个链接标题</a></li></ul>"
        "<p>雷峰网原创文章，未经授权禁止转载。详情见 转载须知 。</p>"
        "</article></body></html>"
    )
    texts = [b["text"] for b in html_to_blocks(html)]
    assert texts[0] == "标题"
    assert any("真实正文内容" in t for t in texts)
    assert all("相关文章" not in t and "推荐阅读" not in t for t in texts)
    assert all("未经授权" not in t for t in texts)


def test_html_to_blocks_keeps_content_images():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>标题</h2>"
        "<p>真实正文内容足够长的一段文字，用于确认抽取结果保留。</p>"
        '<figure><img data-src="/img/fig1.jpg" alt="示意图"><figcaption>图一：结构示意</figcaption></figure>'
        '<p><img src="https://cdn.example.com/icon-menu.png"></p>'
        "</article>"
    )
    blocks = html_to_blocks(html, base="https://example.com/post/1")
    imgs = [b for b in blocks if b["t"] == "img"]
    assert imgs == [
        {"t": "img", "src": "https://example.com/img/fig1.jpg", "alt": "示意图", "caption": "图一：结构示意"}
    ]


def test_html_to_blocks_filters_qr_ads_and_trailing_images():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>标题</h2>"
        "<p>真实正文内容足够长的一段文字，用于确认抽取结果保留，这里有六十个字以上的正文内容用于测试尾部图片过滤规则是否生效，确保结尾的二维码被移除掉。</p>"
        '<figure><img src="/img/content.jpg" alt="示意图"><figcaption>图一</figcaption></figure>'
        '<p><img src="https://cdn.example.com/qrcode-wechat.png"></p>'
        '<figure><img src="/img/footer-qr.jpg" alt="扫码关注公众号"></figure>'
        '<p><img src="/img/tail-ad.jpg"></p>'
        '<p><img src="/img/ad-banner.jpg" width="970" height="90"></p>'
        "</article>"
    )
    imgs = [b for b in html_to_blocks(html, base="https://example.com/post/1") if b["t"] == "img"]
    assert [b["src"] for b in imgs] == ["https://example.com/img/content.jpg"]


def test_clean_summary_strips_feed_chrome():
    from app.reader.platforms import clean_summary

    raw = (
        "arXiv:2612.04890v1 Announce Type: new Abstract: Modern systems rely on <b>scaling</b> "
        "model capacity. The post RoBlock appeared first on MarkTechPost."
    )
    cleaned = clean_summary(raw)
    assert cleaned.startswith("Modern systems rely on scaling")
    assert "Announce Type" not in cleaned and "<b>" not in cleaned and "appeared first" not in cleaned


def test_paper_body_that_repeats_the_abstract_is_dropped():
    from app.reader.platforms import body_policy

    abstract = "Modern recommender systems rely on scaling model capacity to improve performance."
    blocks = [{"t": "p", "text": abstract}]
    assert body_policy("paper", abstract, blocks) == []
    assert body_policy("paper", abstract, [{"t": "p", "text": "A genuinely different section about experiments."}])


def test_arxiv_pdf_url_rewrites_abs_and_pdf_links():
    from app.reader.pdf import arxiv_pdf_url

    assert arxiv_pdf_url("https://arxiv.org/abs/2612.04890") == "https://arxiv.org/pdf/2612.04890.pdf"
    assert arxiv_pdf_url("https://www.arxiv.org/pdf/2612.04890v2.pdf") == "https://arxiv.org/pdf/2612.04890.pdf"
    assert arxiv_pdf_url("https://example.com/abs/1") is None


def test_arxiv_html_math_tables_and_figures():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><h2>Introduction</h2>"
        "<p>正文段落足够长，用于确认文本块被保留下来。</p>"
        "<p>Inline math: <math><semantics><annotation encoding=\"application/x-tex\">x^{(l)}=Xv</annotation></semantics></math>.</p>"
        '<table class="ltx_equation ltx_eqn_table"><tr><td><math><semantics><annotation encoding="application/x-tex">q_i=\\sigma_i\\lambda_i</annotation></semantics></math></td></tr></table>'
        '<table><tr><th>Model</th><th>AUC</th></tr><tr><td>RoBlock</td><td>0.81</td></tr></table>'
        '<figure><img src="2612.04890v1/x.png" width="320" height="200"><figcaption>Figure 1: demo</figcaption></figure>'
        "</article>"
    )
    blocks = html_to_blocks(html, base="https://arxiv.org/html/2612.04890")
    kinds = [b["t"] for b in blocks]
    assert "h" in kinds
    eqs = [b["text"] for b in blocks if b["t"] == "eq"]
    assert any("q_i=" in text for text in eqs)
    tables = [b for b in blocks if b["t"] == "table"]
    assert tables and tables[0]["head"][:2] == ["Model", "AUC"]
    imgs = [b for b in blocks if b["t"] == "img"]
    assert imgs and imgs[0]["src"].startswith("https://arxiv.org/html/2612.04890v1/")


def test_pick_pending_respects_floors_and_fairness():
    from app.reader.view import _pick_pending

    def row(sid, content_type, relevance, source_type="rss"):
        return {
            "signal_id": sid,
            "source_id": f"src-{sid}",
            "src_name": sid,
            "src_type": source_type,
            "src_config": "{}",
            "content_type": content_type,
            "relevance": relevance,
        }

    rows = [
        row("paper-1", "paper", 0.9),
        row("paper-2", "paper", 0.9),
        row("article-1", "article", 0.9),
        row("article-low", "article", 0.01),
    ]
    picked = _pick_pending(rows, 2)
    assert picked == ["article-1", "paper-1"]

    # the low-relevance row never wins a slot, even with budget left over
    assert "article-low" not in _pick_pending(rows, 10)


def test_extract_pending_prefetches_pages_before_writing(db, settings, monkeypatch):
    from app.reader import view as view_mod

    now = now_ms()
    db.insert(
        "sources",
        {
            "source_id": "prefetch-src",
            "name": "Prefetch Source",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": "{}",
            "last_fetched_at": now,
            "last_status": "ok",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )
    db.insert(
        "signals",
        {
            "signal_id": "prefetch-1",
            "source_id": "prefetch-src",
            "url": "https://example.com/post",
            "url_key": "u-prefetch-1",
            "dedup_key": "d-prefetch-1",
            "title": "A prefetched story",
            "summary": "Short summary.",
            "content_type": "article",
            "lang": "en",
            "regions": "",
            "published_at": now,
            "fetched_at": now,
            "topics": "[]",
            "entities": "[]",
            "evidence": "[]",
            "relevance": 0.9,
            "analysis": "{}",
        },
    )

    calls: list[str] = []

    def fake_extract(url, settings, signal_id=None, feed_url="", source_config=None):
        calls.append(signal_id or "")
        return {"blocks": [{"t": "p", "text": "Hello body paragraph."}], "via": "html"}

    monkeypatch.setattr(view_mod, "extract", fake_extract)
    stats = view_mod.extract_pending(db, settings, limit=10)
    assert stats["extracted"] == 1
    assert calls == ["prefetch-1"], "the page is fetched once, in the prefetch pass"
    row = db.query_one("SELECT body, view_meta, extract_status FROM signals")
    assert row["extract_status"] == "ok"
    assert "Hello body paragraph." in row["body"]
    assert row["view_meta"]


def test_layout_wrapper_class_does_not_remove_the_article():
    """A WordPress "right-sidebar" wrapper describes the layout, not a sidebar."""
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body>"
        '<div class="mobile-menu-container off-canvas s-dark">'
        '<div class="spc-newsletter"><p>Get the best South African technology news delivered to your e-mail inbox every morning.</p></div>'
        "</div>"
        '<div class="main ts-contain cf right-sidebar">'
        '<div class="post-content cf entry-content">'
        "<p>At the end of November the sky fell, or so social media had it. Word spread that an AI lab had cracked encryption.</p>"
        "<p>Encryption is not broken. It will be fine. What is not fine is the way the labs handled the claim.</p>"
        "</div>"
        '<div class="sidebar widget"><a>Related story one</a><a>Related story two</a></div>'
        "</div>"
        '<div class="cmplz-cookiebanner"><p>TechCentral uses cookies to enhance its offerings. Consenting to these technologies allows us to serve you better.</p></div>'
        "</body></html>"
    )
    texts = [b.get("text") or "" for b in html_to_blocks(html)]
    joined = " ".join(texts)
    assert "sky fell" in joined and "Encryption is not broken" in joined
    assert "e-mail inbox" not in joined
    assert "cookies to enhance" not in joined
    assert "Related story" not in joined


def test_first_article_card_is_not_mistaken_for_the_story():
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body>"
        '<article class="l-post grid-post"><h2><a>Should WhatsApp be regulated like a telco?</a></h2></article>'
        '<article class="l-post grid-post"><h2><a>What MTN really wants from Telkom</a></h2></article>'
        '<div class="main right-sidebar"><div class="post-content">'
        "<p>The real story starts here and runs long enough to count as prose for the extractor.</p>"
        "<p>A second real paragraph keeps the body above the teaser threshold used by the reader.</p>"
        "</div></div>"
        "</body></html>"
    )
    texts = [b.get("text") or "" for b in html_to_blocks(html)]
    joined = " ".join(texts)
    assert "real story starts here" in joined
    assert "Should WhatsApp" not in joined


def test_content_selector_picks_the_configured_container():
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body>"
        '<div class="teaser"><p>A teaser paragraph long enough to look like prose but not the story at all.</p></div>'
        '<div class="story"><p>The configured story paragraph is the one the reader should keep here.</p></div>'
        '<div class="story other"><p>Another story block that the selector must not merge into the body.</p></div>'
        "</body></html>"
    )
    blocks = html_to_blocks(html, root_selector="div.story")
    joined = " ".join(b.get("text") or "" for b in blocks)
    assert "configured story paragraph" in joined
    assert "teaser paragraph" not in joined


def test_content_selector_falls_back_when_it_no_longer_matches():
    from app.reader.extract import html_to_blocks

    html = (
        "<html><body><article>"
        "<p>The page was redesigned but the seed still carries the old content selector value.</p>"
        "<p>A second paragraph keeps the generic extraction over the reader's minimum length.</p>"
        "</article></body></html>"
    )
    blocks = html_to_blocks(html, root_selector="div.gone")
    assert any("redesigned" in (b.get("text") or "") for b in blocks)


def test_extract_uses_the_source_content_selector(monkeypatch, tmp_path):
    from app.reader import extract as extract_mod
    from app.reader import pdf as pdf_mod

    html = (
        "<html><body>"
        '<div class="cookie"><p>We use cookies on this website and you should accept them to continue.</p></div>'
        '<div class="article"><p>The body behind the cookie dialog is what the reader needs to show.</p>'
        "<p>A second paragraph makes the selector result long enough to be kept as the body.</p></div>"
        "</body></html>"
    )
    monkeypatch.setattr(extract_mod, "fetch_html", lambda url, settings: html)
    monkeypatch.setattr(extract_mod, "jina_blocks", lambda url, settings: [])
    monkeypatch.setattr(pdf_mod, "arxiv_pdf_url", lambda url: None)
    monkeypatch.setattr(pdf_mod, "extract_pdf_blocks", lambda *args, **kwargs: [])

    settings = make_settings(tmp_path)
    got = extract_mod.extract(
        "https://example.com/post", settings, source_config={"content_selector": "div.article"}
    )
    assert got is not None
    joined = " ".join(b.get("text") or "" for b in got["blocks"])
    assert "body behind the cookie dialog" in joined
    assert "We use cookies" not in joined


def test_ensure_view_reextracts_bodies_from_an_older_rule_set(db, settings, monkeypatch):
    from app.reader import view as view_mod

    now = now_ms()
    db.insert(
        "sources",
        {
            "source_id": "stale-src",
            "name": "Stale Source",
            "type": "rss",
            "url": "https://example.com/feed",
            "tier": "media",
            "enabled": 1,
            "license": "",
            "notes": "",
            "config": '{"content_type": "article", "content_selector": "div.post-content"}',
            "last_fetched_at": now,
            "last_status": "ok",
            "last_error": "",
            "created_at": now,
            "updated_at": now,
        },
    )
    db.insert(
        "signals",
        {
            "signal_id": "stale-1",
            "source_id": "stale-src",
            "url": "https://example.com/post",
            "url_key": "u-stale-1",
            "dedup_key": "d-stale-1",
            "title": "An old body",
            "summary": "Short summary.",
            "content_type": "article",
            "lang": "en",
            "regions": "",
            "published_at": now,
            "fetched_at": now,
            "topics": "[]",
            "entities": "[]",
            "evidence": "[]",
            "relevance": 0.9,
            "analysis": "{}",
            "body": '[{"t": "p", "text": "Cookie banner only."}]',
            "view_meta": '{"kind": "essay", "blocks": []}',
            "extract_status": "ok",
            "extracted_at": now,
        },
    )
    seen: dict[str, object] = {}

    def fake_extract(url, settings, signal_id=None, feed_url="", source_config=None):
        seen["config"] = source_config
        return {"blocks": [{"t": "p", "text": "Fresh body paragraph from the selector."}], "via": "html"}

    monkeypatch.setattr(view_mod, "extract", fake_extract)
    view = view_mod.ensure_view(db, settings, "stale-1")
    assert seen["config"] == {"content_type": "article", "content_selector": "div.post-content"}
    assert view is not None
    assert any("Fresh body paragraph" in (b.get("text") or "") for b in view["blocks"])
    row = db.query_one("SELECT body, extract_rev FROM signals WHERE signal_id='stale-1'")
    assert row["extract_rev"] == view_mod.EXTRACT_REV
    assert "Fresh body paragraph" in row["body"]


def test_byline_and_credit_blocks_are_dropped_but_prose_stays():
    from app.reader.extract import html_to_blocks

    html = (
        "<article>"
        "<p>ธันวาคม 8, 2026 | By Techsauce Team</p>"
        "<p>Photo: FIDE / Michal Walusza</p>"
        "<p>By Seizo Onoe, Director of the ITU Telecommunication Standardization Bureau</p>"
        "<p>By 2026, most enterprises will run agents in production, and the board wants proof.</p>"
        "<p>Published research shows that retrieval helps long-document question answering.</p>"
        "<p>The real story begins here and runs long enough to be kept as the article body.</p>"
        "</article>"
    )
    texts = [b.get("text") or "" for b in html_to_blocks(html)]
    joined = " ".join(texts)
    assert "Techsauce Team" not in joined
    assert "Photo: FIDE" not in joined
    assert "By Seizo Onoe" not in joined
    assert "By 2026, most enterprises" in joined
    assert "Published research shows" in joined
    assert "The real story begins here" in joined


def test_div_paragraphs_are_extracted():
    from app.reader.extract import html_to_blocks

    html = (
        "<article><div class='prose'>"
        "<div class='mb-4'>今天，我们上线并开源 GLM-5.4，这是 GLM-5 系列的首个原生多模态模型。</div>"
        "<div class='mb-4'>GLM-5.4 同时进行了多项架构升级，在保持精准长上下文能力的同时降低服务成本。</div>"
        "<div class='flex gap-2'><a href='/x'>Read the model card</a></div>"
        "</div></article>"
    )
    texts = [b.get("text") or "" for b in html_to_blocks(html)]
    joined = " ".join(texts)
    assert "今天，我们上线并开源 GLM-5.4" in joined
    assert "多项架构升级" in joined
    assert "Read the model card" not in joined


def test_drop_cap_span_does_not_split_the_first_word():
    from app.reader.extract import html_to_blocks

    html = (
        '<article><p><span class="custom-dropcap-red">B</span>y the end of 2025, Chinese judgments '
        "had won recognition and enforcement in three broad sets of jurisdictions.</p></article>"
    )
    text = html_to_blocks(html)[0]["text"]
    assert text.startswith("By the end of 2025")


def test_essay_ai_summary_falls_back_to_the_summary(seeded_db, settings):
    row = _row(seeded_db)
    analysis = {"summary_zh": "模型发布了新版本。它在推理和工具调用上更强。价格保持不变。"}
    row = {**row, "analysis": __import__("json").dumps(analysis, ensure_ascii=False)}
    blocks = [{"t": "p", "text": "A paragraph long enough to keep the body."}]
    view = build_view(row, blocks, cat="article", source={"name": "OpenAI News", "config": {}}, settings=settings)
    assert view["ai"]["points"]
    assert view["ai"]["points"][0].startswith("模型发布了新版本")


def test_translate_blocks_falls_back_to_google(monkeypatch, tmp_path):
    from app import gtranslate
    from app.reader.translate import translate_blocks

    settings = make_settings(tmp_path, llm_base_url="", llm_model="", google_translate=True)
    monkeypatch.setattr(gtranslate, "translate_texts", lambda texts, **kwargs: [f"译：{t}" for t in texts])
    blocks = [
        {"t": "p", "text": "First English paragraph about AI"},
        {"t": "p", "text": "这段本来就是中文，不需要翻译"},
    ]
    assert translate_blocks(blocks, settings) is True
    assert blocks[0]["text_zh"] == "译：First English paragraph about AI"
    assert "text_zh" not in blocks[1]


def test_google_title_translation_preserves_model_names():
    from app import gtranslate

    protected, terms = gtranslate._protect_terms("Introducing Claude Haiku 5.5")
    assert "Claude Haiku 5.5" not in protected
    token = next(iter(terms))
    assert gtranslate._restore_terms(f"介绍 {token}", terms) == "介绍 Claude Haiku 5.5"


def test_translate_pending_rebuilds_cached_views(db, settings, monkeypatch):
    import json
    from dataclasses import replace

    from app import gtranslate
    from app.reader.view import _row_with_source, translate_pending
    from app.util import now_ms

    monkeypatch.setattr(gtranslate, "translate_texts", lambda texts, **kwargs: [f"译：{t}" for t in texts])
    blocks = [
        {"t": "p", "text": "A long English paragraph that needs a translation."},
        {"t": "p", "text": "Another English paragraph for the same article."},
    ]
    db.insert(
        "signals",
        {
            "signal_id": "sig-translate",
            "source_id": "source",
            "url": "https://example.com/a",
            "url_key": "u1",
            "dedup_key": "d1",
            "title": "An English title",
            "summary": "An English summary.",
            "content_type": "article",
            "published_at": now_ms(),
            "fetched_at": now_ms(),
            "relevance": 1.0,
            "body": json.dumps(blocks, ensure_ascii=False),
        },
    )
    signal_settings = replace(settings, google_translate=True)
    result = translate_pending(db, signal_settings, days=1)
    assert result["translated"] >= 1
    saved = _row_with_source(db, "sig-translate")
    body = json.loads(saved["body"])
    assert body[0]["text_zh"].startswith("译：")


def test_localize_fills_missing_title_and_summary(db, settings, monkeypatch):
    import json
    from dataclasses import replace

    from app import gtranslate
    from app.pipeline.localize import localize_pending
    from app.util import now_ms

    monkeypatch.setattr(
        gtranslate,
        "translate_texts",
        lambda texts, **kwargs: [f"译：{t}" for t in texts],
    )
    db.insert(
        "signals",
        {
            "signal_id": "sig-localize",
            "source_id": "source",
            "url": "https://example.com/a",
            "url_key": "u1",
            "dedup_key": "d1",
            "title": "OpenAI ships a new model",
            "summary": "The model is faster and cheaper.",
            "content_type": "article",
            "published_at": now_ms(),
            "fetched_at": now_ms(),
            "relevance": 1.0,
            "analysis": json.dumps({}, ensure_ascii=False),
        },
    )
    result = localize_pending(db, replace(settings, google_translate=True), days=1)
    assert result["titles"] >= 1 and result["summaries"] >= 1
    row = db.query_one("SELECT analysis FROM signals WHERE signal_id='sig-localize'")
    analysis = json.loads(row["analysis"])
    assert analysis["title_zh"].startswith("译：")
    assert analysis["summary_zh"].startswith("译：")
