"""Explain cards: what is new, and which articles support it.

The boards used to show a headline and, when the feed happened to ship one, a
raw feed snippet. This module turns each article into a short, factual Chinese
gist (preferring the feed summary, falling back to the extracted body and the
original article when it has one), groups articles that describe the same
event, and synthesises one "what is new" conclusion with a reference list.
No model is required: the conclusion is extractive and every sentence keeps a
link back to the article it came from.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from . import translation_cache
from .db import Database
from .reader.platforms import clean_summary
from .reader.translate import needs_zh
from .util import load_json, truncate

log = logging.getLogger("explain")

MAX_GIST_CHARS = 156  # card conclusion ceiling; keeps the brief scannable
MAX_POINT_CHARS = 140
MAX_BODY_PARAGRAPHS = 6
MAX_FETCH_ITEMS = 60

_CJK = re.compile(r"[\u4e00-\u9fff]")
_META = re.compile(
    r"^(?:title|url source|published time|markdown content|authors?|description|"
    r"来源|作者|原标题|原作者|本文来自|责任编辑|编辑|校对|图源|图片来源|摄影|"
    r"发布日期|发布时间)\s*[:：｜|]|^\s*(?:来源|作者|编辑)\s*[｜|]",
    re.I,
)
_NOISE = re.compile(
    r"(点击.{0,8}(?:关注|查看|阅读|下载|订阅)|扫码|长按二维码|关注公众号|欢迎订阅|"
    r"原标题|免责声明|版权归|未经授权|禁止转载|转载请联系|投稿邮箱|商务合作|"
    r"read more|subscribe|newsletter|sign up|advertisement|sponsored|share this)",
    re.I,
)
_ACTION = re.compile(
    r"(发布|推出|上线|开源|更新|升级|迭代|收购|并购|融资|投资|获批|批准|宣布|公布|"
    r"显示|报告|计划|目标|训练|突破|超过|达到|增长|下降|裁员|诉讼|合作|联合|集成|"
    r"支持|新增|亮相|首度|首次|确认|披露|曝光|回应|否认|叫停|延期|实测|改版|整合|"
    r"launch|release|introduc|announc|unveil|raise|funding|acqui|update|"
    r"open[- ]sourc|train|achiev|report|partner|deal|expand)",
    re.I,
)
_QUESTION_START = re.compile(r"^(?:为什么|怎么|如何|是否|你知道吗|你是否|想象一下|别再|还在)")
_GENERIC_TOKENS = {
    "ai", "the", "and", "for", "with", "new", "model", "models", "update", "updates",
    "launch", "launches", "report", "news", "today", "from", "that", "this", "2025",
    "2026", "2027", "llm", "llms", "inc", "com", "www", "http", "https",
}
_BYLINE_ONLY = re.compile(r"^(?:作者|编辑|记者|编译|整理|撰文|校对)[\s｜|:：/\w\u4e00-\u9fff·-]{1,24}$")
_NAV_NOISE = re.compile(
    r"(Warning: This is a cached snapshot|账号设置|登录后参与讨论|资深作者|"
    r"用户中心|意见反馈|无障碍|客户端下载|友情链接|版权声明)",
    re.I,
)


def _clean(text: str) -> str:
    value = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))
    value = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", value)
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"\*\*|__", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _usable(text: str, title: str = "") -> bool:
    value = _clean(text)
    if len(value) < 18:
        return False
    if title and value.strip("。.!！ ") == _clean(title).strip("。.!！ "):
        return False
    if _META.match(value) or _NOISE.search(value) or _BYLINE_ONLY.match(value):
        return False
    if value.startswith(("作者｜", "作者|", "编辑｜", "编辑|")):
        return False
    return bool(re.search(r"[A-Za-z\u4e00-\u9fff]", value))


def _strip_byline(text: str) -> str:
    """Drop a leading ``作者｜X 编辑｜Y`` line some feeds prepend."""
    value = _clean(text)
    value = re.sub(r"^(?:作者|编辑|记者)\s*[｜|]\s*\S+(?:\s+(?:编辑|作者|校对)\s*[｜|]\s*\S+)*\s*", "", value)
    return value.strip()


def split_sentences(text: str) -> list[str]:
    value = _clean(text)
    if not value:
        return []
    parts = re.split(r"(?<=[。！？!?；;])\s*|(?<=[.!?])\s+", value)
    return [part.strip() for part in parts if part.strip()]


def _title_tokens(title: str) -> set[str]:
    text = (title or "").lower()
    latin = {word for word in re.findall(r"[a-z0-9][a-z0-9._-]{2,}", text)}
    chars = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    cjk = {chars[i : i + 2] for i in range(max(0, len(chars) - 1))}
    return latin | cjk


_TITLE_ECHO_SIMILARITY = 0.6


def _repeats_title(sentence: str, title: str) -> bool:
    """Drop candidate sentences that mostly restate the card's main headline."""
    value = re.sub(r"[^\w]+", "", _clean(sentence).lower())
    heading = re.sub(r"[^\w]+", "", _clean(title).lower())
    if not value or not heading:
        return False
    if heading in value:
        return True
    from .scoring.heat import similarity

    return similarity(_clean(sentence), _clean(title)) >= _TITLE_ECHO_SIMILARITY


def select_points(
    sentences: list[str],
    title: str = "",
    *,
    limit: int = 3,
) -> list[str]:
    """Pick the most informative sentences, keeping their original order."""
    from .scoring.heat import similarity

    tokens = _title_tokens(title)
    scored: list[tuple[float, int, str]] = []
    seen: list[str] = []
    for index, raw in enumerate(sentences):
        sentence = _clean(raw)
        if len(sentence) < 16 or len(sentence) > 240:
            continue
        if _repeats_title(sentence, title):
            continue
        if not _usable(sentence, title) and not (
            len(sentence) >= 18 and not _META.match(sentence) and not _NOISE.search(sentence)
        ):
            continue
        if any(similarity(sentence, prev) >= 0.62 for prev in seen):
            continue
        score = 0.0
        if len(sentence) >= 36:
            score += 1.0
        if len(sentence) >= 70:
            score += 0.4
        if re.search(r"\d", sentence):
            score += 1.4
        if re.search(r"(亿|万|美元|人民币|%|％|倍|吉瓦|GW|参数|token|上下文)", sentence, re.I):
            score += 0.8
        if _ACTION.search(sentence):
            score += 1.6
        overlap = sum(1 for token in tokens if token and token in sentence.lower())
        score += min(2.0, overlap * 0.35)
        if index == 0:
            score += 0.7
        if _QUESTION_START.match(sentence) or sentence.rstrip().endswith(("？", "?")):
            continue
        if sentence.startswith(("“", "「", "『")):
            score -= 0.4
        if len(re.findall(r"[A-Za-z\u4e00-\u9fff]", sentence)) < 8:
            continue
        if sentence.count("](") >= 1 or sentence.startswith(("*", "-", "·")):
            continue
        scored.append((score, index, sentence[:MAX_POINT_CHARS]))
        seen.append(sentence)
    if not scored:
        return []
    top = sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]
    return [sentence for _, _, sentence in sorted(top, key=lambda item: item[1])]


def join_sentences(points: list[str]) -> str:
    out = ""
    for raw in points:
        part = _clean(raw)
        if not part:
            continue
        if out and not re.search(r"[。！？!?；;：:）)】”\"']$", out):
            out += "；"
        out += part
    out = out.strip()
    if out and len(out) <= MAX_GIST_CHARS and not re.search(r"[。！？!?]$", out):
        out += "。"
    return truncate(out, MAX_GIST_CHARS)


def _blocks_paragraphs(blocks: Any) -> list[str]:
    if isinstance(blocks, str):
        blocks = load_json(blocks, [])
    if not isinstance(blocks, list):
        return []
    out: list[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            if isinstance(block, str):
                out.append(block)
            continue
        if block.get("t") not in ("p", "quote", "text", None):
            continue
        raw = str(block.get("text") or "").strip()
        stripped = raw.lstrip()
        if (
            not raw
            or _NAV_NOISE.search(raw[:200])
            or stripped.startswith(("*   [", "* [", "- [", "[", "!["))
            or (raw.count("](http") >= 2 and len(raw) < 600)
        ):
            continue
        text = str(block.get("text_zh") or "").strip()
        if not text or needs_zh(text):
            text = raw
        if not text:
            continue
        if _META.match(text) or _NOISE.search(text) or _BYLINE_ONLY.match(text):
            continue
        if len(text) < 18:
            continue
        out.append(text)
        if len(out) >= MAX_BODY_PARAGRAPHS:
            break
    return out


def _translate(texts: list[str], settings: Any) -> list[str]:
    if not texts:
        return []
    enabled = bool(getattr(settings, "google_translate", True))
    path = getattr(settings, "data_dir", None)
    if not path:
        return list(texts)
    try:
        return translation_cache.translate_all(
            texts, path=path / "translate-cache.json", enabled=enabled
        )
    except Exception:  # noqa: BLE001 - translation is best-effort; keep source text
        log.warning("explain translation failed", exc_info=True)
        return list(texts)


def _fetch_paragraphs(db: Database, settings: Any, row: dict[str, Any]) -> list[str]:
    url = str(row.get("url") or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return []
    if getattr(settings, "demo_mode", False):
        return []
    try:
        from .reader.extract import extract

        got = extract(url, settings, signal_id=str(row.get("signal_id") or ""))
    except Exception:  # noqa: BLE001 - a failed fetch just leaves the title fallback
        return []
    blocks = (got or {}).get("blocks") or []
    if not blocks:
        return []
    return _blocks_paragraphs(blocks)


def _summary_source(row: dict[str, Any], analysis: dict[str, Any], title: str) -> str:
    stored = str(analysis.get("summary_zh") or "").strip()
    if _usable(stored, title):
        return stored
    raw = _strip_byline(clean_summary(row.get("summary") or ""))
    if _usable(raw, title):
        return raw
    return ""


def enrich_signals(
    db: Database,
    settings: Any,
    rows: list[dict[str, Any]],
    *,
    fetch: bool = False,
) -> dict[str, Any]:
    """Fill ``analysis.title_zh``, ``gist_zh`` and ``points_zh`` for rows.

    ``rows`` are signal rows; each missing or English text is translated in
    one batch. With ``fetch=True`` articles that have neither a summary nor a
    stored body are downloaded and their first useful paragraphs are used.
    """
    plans: list[dict[str, Any]] = []
    title_jobs: list[str] = []
    text_jobs: list[str] = []
    fetched = 0

    for row in rows:
        title = _clean(row.get("title") or "")
        if not title:
            continue
        analysis = load_json(row.get("analysis"), {})
        if not isinstance(analysis, dict):
            analysis = {}
        plan: dict[str, Any] = {
            "row": row,
            "title": title,
            "analysis": analysis,
            "title_zh": str(analysis.get("title_zh") or "").strip(),
            "summary": _summary_source(row, analysis, title),
            "paragraphs": _blocks_paragraphs(row.get("body")),
            "fetched": False,
        }
        if plan["title_zh"] and not needs_zh(plan["title_zh"]):
            pass
        elif needs_zh(title):
            title_jobs.append(title)
        if not plan["summary"] and not plan["paragraphs"] and fetch and fetched < MAX_FETCH_ITEMS:
            paragraphs = _fetch_paragraphs(db, settings, row)
            if paragraphs:
                plan["paragraphs"] = paragraphs
                plan["fetched"] = True
                fetched += 1
        for text in [plan["summary"], *plan["paragraphs"]]:
            if text and needs_zh(text):
                text_jobs.append(text)
        plans.append(plan)

    unique_titles = list(dict.fromkeys(title_jobs))
    translated_titles = _translate(unique_titles, settings) if unique_titles else []
    title_map = dict(zip(unique_titles, translated_titles, strict=False))

    unique_texts = list(dict.fromkeys(text_jobs))
    translated_texts = _translate(unique_texts, settings) if unique_texts else []
    text_map = dict(zip(unique_texts, translated_texts, strict=False))

    stats = {
        "scanned": len(plans),
        "fetched": fetched,
        "titles": 0,
        "gists": 0,
        "points": 0,
    }
    for plan in plans:
        row = plan["row"]
        analysis = dict(plan["analysis"])
        title = plan["title"]
        title_zh = plan["title_zh"]
        if title_zh and not needs_zh(title_zh):
            pass
        elif needs_zh(title):
            candidate = str(title_map.get(title) or "").strip()
            if candidate and candidate != title and not needs_zh(candidate):
                title_zh = candidate[:300]
                analysis["title_zh"] = title_zh
                stats["titles"] += 1
        zh_sources: list[str] = []
        if plan["summary"]:
            summary = plan["summary"]
            if needs_zh(summary):
                summary = text_map.get(summary, summary)
            if summary and not needs_zh(summary):
                zh_sources.append(summary)
        for paragraph in plan["paragraphs"]:
            value = paragraph
            if needs_zh(value):
                value = text_map.get(value, value)
            if value and not needs_zh(value):
                zh_sources.append(value)
        sentences: list[str] = []
        for text in zh_sources:
            sentences.extend(split_sentences(text))
        points = select_points(sentences, title_zh or title)
        if not points and zh_sources:
            points = [truncate(_clean(zh_sources[0]), MAX_POINT_CHARS)]
        if not points:
            # last resort: the Chinese title is still a factual label, never blank
            fallback = title_zh or title
            points = [truncate(fallback, MAX_POINT_CHARS)] if fallback else []
        gist = join_sentences(points)
        changed = False
        if gist and analysis.get("gist_zh") != gist:
            analysis["gist_zh"] = gist
            analysis["points_zh"] = points
            stats["gists"] += 1
            stats["points"] += len(points)
            changed = True
        elif points and analysis.get("points_zh") != points:
            analysis["points_zh"] = points
            changed = True
        if changed or analysis != plan["analysis"]:
            db.update(
                "signals",
                {"signal_id": row["signal_id"]},
                {"analysis": json.dumps(analysis, ensure_ascii=False, separators=(",", ":"))},
            )
    return stats


_BRIEF_ITEM = re.compile(r"^- \*\*\[(.+?)\]\((.*)\)\*\* — (.*)$")


def brief_signal_rows(db: Database, markdown: str) -> list[dict[str, Any]]:
    urls: list[str] = []
    titles: list[str] = []
    for line in (markdown or "").splitlines():
        match = _BRIEF_ITEM.match(line.strip())
        if not match:
            continue
        title, url = match.group(1).strip(), match.group(2).strip()
        if title:
            titles.append(title)
        if url:
            urls.append(url)
    if not urls and not titles:
        return []
    rows: dict[str, dict[str, Any]] = {}
    for start in range(0, len(urls), 300):
        chunk = urls[start : start + 300]
        marks = ",".join("?" for _ in chunk)
        for row in db.query(f"SELECT * FROM signals WHERE url IN ({marks})", tuple(chunk)):
            rows[row["signal_id"]] = dict(row)
    for start in range(0, len(titles), 300):
        chunk = titles[start : start + 300]
        marks = ",".join("?" for _ in chunk)
        for row in db.query(f"SELECT * FROM signals WHERE title IN ({marks})", tuple(chunk)):
            rows.setdefault(row["signal_id"], dict(row))
    return list(rows.values())


def enrich_brief(db: Database, settings: Any, *, fetch: bool = True) -> dict[str, Any]:
    row = db.query_one(
        "SELECT markdown FROM briefs WHERE kind='daily' ORDER BY created_at DESC LIMIT 1"
    )
    if not row:
        return {"brief_items": 0, "gists": 0}
    rows = brief_signal_rows(db, str(row.get("markdown") or ""))
    stats = enrich_signals(db, settings, rows, fetch=fetch)
    stats["brief_items"] = len(rows)
    return stats


def enrich_recent(db: Database, settings: Any, *, days: int = 2, limit: int = 80) -> dict[str, Any]:
    """Worker hook: explain the newest signals before the brief is rendered."""
    from .util import now_ms

    since = now_ms() - days * 86400000
    rows = db.query(
        "SELECT * FROM signals WHERE published_at >= ? ORDER BY published_at DESC LIMIT ?",
        (since, limit),
    )
    return enrich_signals(db, settings, [dict(row) for row in rows], fetch=True)


def translate_missing_titles(db: Database, settings: Any, *, limit: int = 3000) -> dict[str, Any]:
    """Translate every English signal title still missing a stored Chinese one."""
    rows = db.query(
        "SELECT signal_id, title, analysis FROM signals "
        "ORDER BY published_at DESC LIMIT ?",
        (limit,),
    )
    jobs: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        title = _clean(row.get("title") or "")
        if not title or not needs_zh(title):
            continue
        analysis = load_json(row.get("analysis"), {})
        if isinstance(analysis, dict) and str(analysis.get("title_zh") or "").strip():
            continue
        jobs.setdefault(title, []).append(dict(row))
    titles = list(jobs)
    if not titles:
        return {"candidates": 0, "translated": 0}
    translated = _translate(titles, settings)
    changed = 0
    for title, zh in zip(titles, translated, strict=False):
        value = str(zh or "").strip()
        if not value or value == title or needs_zh(value):
            continue
        for row in jobs[title]:
            analysis = load_json(row.get("analysis"), {})
            if not isinstance(analysis, dict):
                analysis = {}
            analysis["title_zh"] = value[:300]
            db.update(
                "signals",
                {"signal_id": row["signal_id"]},
                {"analysis": json.dumps(analysis, ensure_ascii=False, separators=(",", ":"))},
            )
            changed += 1
    return {"candidates": len(titles), "translated": changed}


def _event_tokens(title: str) -> set[str]:
    value = _clean(title).lower()
    raw = set(re.findall(r"[a-z0-9][a-z0-9._-]{1,}", value))
    tokens: set[str] = set()
    for token in raw:
        tokens.add(token)
        for part in re.split(r"[._-]+", token):
            if len(part) >= 3:
                tokens.add(part)
    tokens = {token for token in tokens if token not in _GENERIC_TOKENS and len(token) >= 3}
    # Chinese bigrams give a fallback for headlines that share no Latin keyword
    chars = "".join(re.findall(r"[\u4e00-\u9fff]", value))
    return tokens | {chars[i : i + 2] for i in range(max(0, len(chars) - 1))}


def _same_news_event(left_title: str, right_title: str) -> bool:
    from .scoring.heat import same_event, similarity

    if not left_title or not right_title:
        return False
    if same_event(left_title, right_title) or similarity(left_title, right_title) >= 0.5:
        return True
    shared = _event_tokens(left_title) & _event_tokens(right_title)
    latin = {token for token in shared if re.search(r"[a-z]", token)}
    # Two shared distinctive Latin tokens (entity + product/version) are
    # enough: "DeepSeek 更新 Flash" and "DeepSeek V4.1-Flash 确认" are one event.
    if len(latin) >= 2:
        return True
    if any(re.search(r"\d", token) for token in latin) and latin:
        return True
    cjk = {token for token in shared if _CJK.search(token)}
    return len(cjk) >= 4


def _tier_label(tier: str) -> str:
    return {"official": "官方", "media": "媒体", "community": "社区"}.get(
        str(tier or "").lower(), "来源"
    )


def build_event_cards(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group same-event items and write one synthesized "what is new" per card.

    Each item is expected to carry ``title``, ``title_zh``, ``url``,
    ``source``, ``published_at``, ``gist_zh`` and optional ``points_zh``,
    ``entities``, ``topics``. The returned cards keep every member article in
    ``sources`` so the conclusion is always traceable.
    """
    from .scoring.heat import same_event, similarity

    groups: list[list[dict[str, Any]]] = []
    for item in items:
        title = str(item.get("title_zh") or item.get("title") or "")
        original = str(item.get("title") or title)
        target: list[dict[str, Any]] | None = None
        for group in groups:
            head = group[0]
            head_title = str(head.get("title") or "")
            head_zh = str(head.get("title_zh") or head_title)
            if (item.get("url") and item.get("url") == head.get("url")) or _same_news_event(
                original, head_title
            ) or _same_news_event(title, head_zh):
                target = group
                break
        if target is None:
            groups.append([item])
        else:
            target.append(item)

    cards: list[dict[str, Any]] = []
    for group in groups:
        members: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for item in group:
            url = str(item.get("url") or "")
            if url and url in seen_urls:
                continue
            if url:
                seen_urls.add(url)
            members.append(item)
        # prefer an article that actually has a gist as the primary link
        primary = next(
            (item for item in members if str(item.get("gist_zh") or "").strip()),
            members[0],
        )
        main_title = str(primary.get("title_zh") or primary.get("title") or "")
        candidate_points: list[str] = []
        for member in members:
            points = member.get("points_zh")
            if not isinstance(points, list) or not points:
                points = split_sentences(str(member.get("gist_zh") or ""))
            for point in points:
                text = _clean(str(point))
                if len(text) < 12:
                    continue
                if _repeats_title(text, main_title):
                    continue
                if any(similarity(text, prev) >= 0.6 for prev in candidate_points):
                    continue
                candidate_points.append(text)
        if len(candidate_points) > 2:
            candidate_points = select_points(candidate_points, main_title, limit=2)
        candidate_points = candidate_points[:2]
        if not candidate_points:
            # Only fall back to a real gist. Repeating the headline as body text
            # is worse than showing no conclusion at all.
            for member in members:
                fallback = _clean(str(member.get("gist_zh") or ""))
                if fallback and not _repeats_title(fallback, main_title):
                    candidate_points = [truncate(fallback, MAX_GIST_CHARS)]
                    break
        whats_new = join_sentences(candidate_points) if candidate_points else ""
        sources: list[dict[str, Any]] = []
        entity_names: list[str] = []
        topic_names: list[str] = []
        for member in members:
            title = str(member.get("title") or "")
            title_zh = str(member.get("title_zh") or title)
            gist = _clean(str(member.get("gist_zh") or ""))
            sources.append(
                {
                    "title": title,
                    "title_zh": title_zh,
                    "url": str(member.get("url") or ""),
                    "source": str(member.get("source") or ""),
                    "tier": _tier_label(str(member.get("source_tier") or "")),
                    "published_at": str(member.get("published_at") or ""),
                    "snippet": truncate(gist, 150),
                }
            )
            for entity in member.get("entities") or []:
                name = entity.get("name") if isinstance(entity, dict) else str(entity)
                if name and name not in entity_names:
                    entity_names.append(str(name))
            for topic in member.get("topics") or []:
                name = (
                    topic.get("label_zh") or topic.get("label") or topic.get("id")
                    if isinstance(topic, dict)
                    else str(topic)
                )
                if name and name not in topic_names:
                    topic_names.append(str(name))
        cards.append(
            {
                "id": str(primary.get("signal_id") or primary.get("url") or primary.get("title") or ""),
                "title": str(primary.get("title") or ""),
                "title_zh": str(primary.get("title_zh") or primary.get("title") or ""),
                "url": str(primary.get("url") or ""),
                "source": str(primary.get("source") or ""),
                "published_at": str(primary.get("published_at") or ""),
                "whats_new": whats_new,
                "points": candidate_points,
                "sources": sources,
                "source_count": len({s["source"] for s in sources if s["source"]}),
                "article_count": len(sources),
                "entities": entity_names[:8],
                "topics": topic_names[:5],
            }
        )
    return cards


def _main() -> int:
    import argparse

    from .config import get_settings
    from .db import init_database

    parser = argparse.ArgumentParser(description="Enrich brief and titles with explanation gists")
    parser.add_argument("--no-fetch", action="store_true", help="do not download article bodies")
    parser.add_argument("--titles", action="store_true", help="also translate all missing titles")
    parser.add_argument("--recent", type=int, default=0, help="enrich N newest signals instead of the brief")
    args = parser.parse_args()
    settings = get_settings()
    db = init_database(settings)
    out: dict[str, Any] = {}
    if args.recent:
        out["recent"] = enrich_recent(db, settings, limit=args.recent)
    else:
        out["brief"] = enrich_brief(db, settings, fetch=not args.no_fetch)
    if args.titles:
        out["titles"] = translate_missing_titles(db, settings)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
