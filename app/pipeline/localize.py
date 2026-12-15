"""Fill missing Chinese titles and summaries for the board.

The model budget only covers the newest signals of a run, and a fresh Pages
database starts from nothing every day; without this pass most English cards
keep an English title and an English deck. Google Translate covers the rest,
only fields that are actually missing are touched, and a failed call leaves the
stored text as it was.
"""

from __future__ import annotations

import json
from typing import Any

from .. import gtranslate, translation_cache
from ..db import Database
from ..reader.platforms import clean_summary
from ..reader.translate import needs_zh
from ..util import load_json, now_ms

MAX_SUMMARY_CHARS = 1200


def localize_pending(
    db: Database,
    settings: Any,
    *,
    days: int = 30,
    limit: int = 600,
) -> dict[str, Any]:
    if not getattr(settings, "google_translate", True):
        return {"titles": 0, "summaries": 0, "disabled": True}

    since = now_ms() - days * 86400000
    rows = db.query(
        "SELECT signal_id, title, summary, analysis FROM signals "
        "WHERE published_at >= ? ORDER BY published_at DESC LIMIT ?",
        (since, limit),
    )
    analyses: dict[str, dict[str, Any]] = {}
    title_jobs: list[tuple[str, str]] = []
    summary_jobs: list[tuple[str, str]] = []
    for row in rows:
        analysis = load_json(row.get("analysis"), {})
        if not isinstance(analysis, dict):
            analysis = {}
        analyses[row["signal_id"]] = analysis
        title = str(row.get("title") or "").strip()
        if title and not str(analysis.get("title_zh") or "").strip() and needs_zh(title):
            title_jobs.append((row["signal_id"], title))
        summary = clean_summary(row.get("summary") or "")
        if summary and not str(analysis.get("summary_zh") or "").strip() and needs_zh(summary):
            summary_jobs.append((row["signal_id"], summary[:MAX_SUMMARY_CHARS]))

    touched: set[str] = set()
    filled_titles = 0
    if title_jobs:
        translated = gtranslate.translate_texts(
            [text for _, text in title_jobs],
            preserve_terms=True,
        )
        for (signal_id, _), zh in zip(title_jobs, translated, strict=False):
            if not zh:
                continue
            analyses[signal_id]["title_zh"] = zh[:300]
            touched.add(signal_id)
            filled_titles += 1

    filled_summaries = 0
    if summary_jobs:
        translated = gtranslate.translate_texts([text for _, text in summary_jobs])
        for (signal_id, _), zh in zip(summary_jobs, translated, strict=False):
            if not zh:
                continue
            analyses[signal_id]["summary_zh"] = zh[:600]
            touched.add(signal_id)
            filled_summaries += 1

    for signal_id in touched:
        db.update(
            "signals",
            {"signal_id": signal_id},
            {"analysis": json.dumps(analyses[signal_id], ensure_ascii=False, separators=(",", ":"))},
        )
    return {"titles": filled_titles, "summaries": filled_summaries}


def warm_translation_cache(db: Database, settings: Any, *, limit: int = 800) -> dict[str, Any]:
    """Pre-fill the persistent translation cache for the 技术 / 时间线 boards.

    The boards read titles from the signals table; translating them here keeps
    each request a pure cache lookup (stable ETag, no wait on Google). Titles
    that already carry ``analysis.title_zh`` are skipped: the endpoints prefer
    that stored text and never ask the cache for it. Product summaries are
    translated by the board refresh itself, right after this step.
    """
    if not getattr(settings, "google_translate", True):
        return {"titles": 0, "disabled": True}

    since = now_ms() - 90 * 86400000
    rows = db.query(
        """
        SELECT title, analysis FROM signals
        WHERE title IS NOT NULL AND title != ''
          AND (content_type IN ('paper', 'article') OR published_at >= ?)
        ORDER BY published_at DESC
        LIMIT ?
        """,
        (since, limit),
    )
    titles: list[str] = []
    seen: set[str] = set()
    for row in rows:
        title = str(row.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        analysis = load_json(row.get("analysis"), {})
        if isinstance(analysis, dict) and str(analysis.get("title_zh") or "").strip():
            continue
        if needs_zh(title):
            titles.append(title)
    if not titles:
        return {"titles": 0}

    cache_path = settings.data_dir / "translate-cache.json"
    translated = translation_cache.translate_all(titles, path=cache_path)
    # entries that came back unchanged are still settled in the cache; count
    # only the ones that actually gained Chinese text
    translated_ok = sum(
        1 for text, zh in zip(titles, translated, strict=False) if zh and zh != text
    )
    return {"titles": len(titles), "translated": translated_ok}
