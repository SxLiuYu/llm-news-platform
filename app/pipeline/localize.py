"""Fill missing Chinese titles and summaries for the board.

The model budget only covers the newest signals of a run, and a fresh Pages
database starts from nothing every day; without this pass most English cards
keep an English title and an English deck. Google Translate covers the rest,
only fields that are actually missing are touched, and a failed call leaves the
stored text as it was.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from .. import glossary, gtranslate, translation_cache
from ..db import Database
from ..reader.platforms import clean_summary
from ..reader.translate import needs_zh
from ..util import load_json, now_ms, truncate

log = logging.getLogger("localize")

MAX_SUMMARY_CHARS = 1200
# Must match app.api.SUMMARY_MAX_CHARS / SUMMARY_MIN_CHARS so the boards get a
# cache hit for the exact summary snippet they render.
WARM_SUMMARY_CHARS = 600
WARM_SUMMARY_MIN_CHARS = 8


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
            scope="title",
        )
        for (signal_id, _), zh in zip(title_jobs, translated, strict=False):
            if not zh:
                continue
            analyses[signal_id]["title_zh"] = zh[:300]
            touched.add(signal_id)
            filled_titles += 1

    filled_summaries = 0
    if summary_jobs:
        translated = gtranslate.translate_texts(
            [text for _, text in summary_jobs],
            preserve_terms=True,
            scope="summary",
        )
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


def warm_translation_cache(db: Database, settings: Any, *, limit: int = 5000) -> dict[str, Any]:
    """Pre-fill the persistent translation cache for the 技术 / 时间线 boards.

    The boards read titles and one-line summaries from the signals table;
    translating them here keeps each request a pure cache lookup (stable ETag,
    no wait on Google). Texts that already carry ``analysis.title_zh`` /
    ``analysis.summary_zh`` are skipped: the endpoints prefer that stored text
    and never ask the cache for it. Product summaries are translated by the
    board refresh itself, right after this step.
    """
    if not getattr(settings, "google_translate", True):
        return {"titles": 0, "summaries": 0, "disabled": True}

    since = now_ms() - 90 * 86400000
    rows = db.query(
        """
        SELECT title, summary, analysis FROM signals
        WHERE title IS NOT NULL AND title != ''
          AND (content_type IN ('paper', 'article') OR published_at >= ?)
        ORDER BY published_at DESC
        LIMIT ?
        """,
        (since, limit),
    )
    titles: list[str] = []
    summaries: list[str] = []
    seen_titles: set[str] = set()
    seen_summaries: set[str] = set()
    for row in rows:
        analysis = load_json(row.get("analysis"), {})
        if not isinstance(analysis, dict):
            analysis = {}
        title = str(row.get("title") or "").strip()
        if title and title not in seen_titles:
            seen_titles.add(title)
            if not str(analysis.get("title_zh") or "").strip() and needs_zh(title):
                titles.append(title)
        summary = truncate(clean_summary(row.get("summary") or ""), WARM_SUMMARY_CHARS)
        if len(summary) < WARM_SUMMARY_MIN_CHARS or summary in seen_summaries:
            continue
        seen_summaries.add(summary)
        if not str(analysis.get("summary_zh") or "").strip() and needs_zh(summary):
            summaries.append(summary)
    if not titles and not summaries:
        return {"titles": 0, "summaries": 0}

    cache_path = settings.data_dir / "translate-cache.json"
    translated = translation_cache.translate_all(titles + summaries, path=cache_path)
    title_zh = translated[: len(titles)]
    summary_zh = translated[len(titles) :]
    # entries that came back unchanged are still settled in the cache; count
    # only the ones that actually gained Chinese text
    translated_ok = sum(
        1 for text, zh in zip(titles, title_zh, strict=False) if zh and zh != text
    )
    summaries_ok = sum(
        1 for text, zh in zip(summaries, summary_zh, strict=False) if zh and zh != text
    )
    return {
        "titles": len(titles),
        "translated": translated_ok,
        "summaries": len(summaries),
        "summaries_translated": summaries_ok,
    }


def post_process_stored_translations(db: Database, settings: Any = None) -> dict[str, Any]:
    """One-off, idempotent glossary correction for stored ``analysis`` Chinese.

    Reads ``title_zh`` / ``summary_zh`` from the signals table and applies the
    same post rules as the translation paths (using the English title/summary
    as the ``when_source`` guard). Only rows whose value actually changes are
    written; a broken row is logged and left untouched.
    """
    stats: dict[str, Any] = {
        "scanned": 0,
        "changed": 0,
        "titles_changed": 0,
        "summaries_changed": 0,
        "errors": 0,
    }
    examples: list[dict[str, Any]] = []
    rows = db.query(
        "SELECT signal_id, title, summary, analysis FROM signals "
        "WHERE analysis IS NOT NULL AND (analysis LIKE '%title_zh%' OR analysis LIKE '%summary_zh%')"
    )
    for row in rows:
        analysis = load_json(row.get("analysis"), {})
        if not isinstance(analysis, dict):
            continue
        title_zh = analysis.get("title_zh")
        summary_zh = analysis.get("summary_zh")
        if not isinstance(title_zh, str) and not isinstance(summary_zh, str):
            continue
        stats["scanned"] += 1
        try:
            updated = dict(analysis)
            fields: list[str] = []
            before: dict[str, str] = {}
            after: dict[str, str] = {}
            source_title = str(row.get("title") or "").strip()
            if isinstance(title_zh, str) and title_zh.strip():
                fixed = glossary.post_process(source_title, title_zh, scope="title")
                if fixed != title_zh:
                    updated["title_zh"] = fixed
                    fields.append("title_zh")
                    before["title_zh"] = title_zh
                    after["title_zh"] = fixed
                    stats["titles_changed"] += 1
            source_summary = clean_summary(row.get("summary") or "")
            if isinstance(summary_zh, str) and summary_zh.strip():
                fixed = glossary.post_process(source_summary, summary_zh, scope="summary")
                if fixed != summary_zh:
                    updated["summary_zh"] = fixed
                    fields.append("summary_zh")
                    before["summary_zh"] = summary_zh
                    after["summary_zh"] = fixed
                    stats["summaries_changed"] += 1
            if fields:
                db.update(
                    "signals",
                    {"signal_id": row["signal_id"]},
                    {"analysis": json.dumps(updated, ensure_ascii=False, separators=(",", ":"))},
                )
                stats["changed"] += 1
                if len(examples) < 10:
                    examples.append(
                        {
                            "signal_id": row["signal_id"],
                            "fields": fields,
                            "before": {key: value[:160] for key, value in before.items()},
                            "after": {key: value[:160] for key, value in after.items()},
                        }
                    )
        except Exception:  # noqa: BLE001 - one bad row must not abort the migration
            stats["errors"] += 1
            log.warning("post-process failed for signal %s", row.get("signal_id"), exc_info=True)
    if examples:
        stats["examples"] = examples
    return stats


def _main() -> int:
    from ..config import get_settings
    from ..db import init_database

    settings = get_settings()
    db = init_database(settings)
    stats = post_process_stored_translations(db, settings)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
