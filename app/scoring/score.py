"""Double-scored attention: the same model twice, and the sum is the arbitration.

Borrowed from AIHOT (MIT): two independent samples cancel each other's noise,
the published score is their mean, and a call that already ran is reused from
``signal_scores`` so a retry never pays twice.
"""

from __future__ import annotations

import logging
from typing import Any

from .. import llm
from ..config import Settings
from ..db import Database
from ..model_settings import effective as effective_model
from ..model_settings import models as model_choices
from ..util import format_ms, load_json, map_concurrent, now_ms, sha256
from . import rubric

log = logging.getLogger("scoring")

SCORED = "scored"
FAILED = "failed"
DEMO_MODEL = "demo-local"
DEMO_PROMPT_VERSION = "demo@1"

_DEMO_TYPES = {
    "paper": "research_paper",
    "video": "tutorial_explainer",
    "podcast": "opinion_analysis",
    "x": "opinion_analysis",
    "xhs": "tool_or_prompt",
}


def _clamp(value: Any) -> int | None:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return max(0, min(100, number))


def _source_of(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": row.get("source_id"),
        "name": row.get("src_name") or "",
        "type": row.get("src_type") or "",
        "config": load_json(row.get("src_config"), {}),
    }


def _call_attempt(
    settings: Settings,
    row: dict[str, Any],
    published: str,
    cat: str,
) -> tuple[dict[str, Any] | None, str]:
    """One scoring model call with fallbacks; (parsed, model) or (None, "")."""
    for model_name in model_choices(settings) or [""]:
        parsed = llm.complete_json(
            rubric.build_messages(row.get("title") or "", row.get("summary") or "", published, cat),
            settings,
            temperature=0.2,
            max_tokens=2048,
            timeout=120,
            model=model_name,
        )
        if parsed is not None:
            return parsed, model_name
    return None, ""


def score_signal(
    db: Database,
    settings: Settings,
    row: dict[str, Any],
    *,
    run_id: str,
    calls: int | None = None,
    prepared: dict[int, tuple[dict[str, Any] | None, str]] | None = None,
) -> dict[str, Any] | None:
    """Score one signal; returns None when every call failed.

    ``prepared`` carries attempt results fetched ahead of time (network only),
    so the pipeline can run the model calls concurrently and keep every
    database write in this thread.
    """
    if not effective_model(settings)["enabled"]:
        return None
    calls = max(1, int(calls or settings.scoring_calls))
    pv = rubric.prompt_version()
    prior = db.query(
        "SELECT attempt, total, content_type FROM signal_scores "
        "WHERE signal_id=? AND prompt_version=? ORDER BY attempt",
        (row["signal_id"], pv),
    )
    got = {int(item["attempt"]): item for item in prior}
    source = _source_of(row)
    cat = _cat_of(source, row.get("content_type") or "article")
    published = format_ms(int(row.get("published_at") or 0), settings.tz)
    content_type = ""
    totals: list[int] = []

    for attempt in range(1, calls + 1):
        if attempt in got:
            totals.append(int(got[attempt]["total"]))
            content_type = got[attempt].get("content_type") or content_type
            continue
        if prepared is not None:
            parsed, used_model = prepared.get(attempt, (None, ""))
        else:
            parsed, used_model = _call_attempt(settings, row, published, cat)
        total = _clamp((parsed or {}).get("attentionScore"))
        if total is None:
            continue
        ctype = str((parsed or {}).get("contentType") or "")
        if ctype not in rubric.TYPES:
            ctype = ""
        content_type = ctype or content_type
        db.insert(
            "signal_scores",
            {
                "score_id": sha256(f"{row['signal_id']}|{pv}|{attempt}|{run_id}")[:32],
                "signal_id": row["signal_id"],
                "run_id": run_id,
                "attempt": attempt,
                "axes": None,
                "content_type": ctype,
                "total": total,
                "model": used_model or settings.llm_model,
                "prompt_version": pv,
                "created_at": now_ms(),
            },
            ignore_duplicate=True,
        )
        totals.append(total)

    if not totals:
        db.update("signals", {"signal_id": row["signal_id"]}, {"score_status": FAILED})
        return None

    display = round(sum(totals) / len(totals), 1)
    db.update(
        "signals",
        {"signal_id": row["signal_id"]},
        {
            "score": display,
            "score_status": SCORED,
            "scored_at": now_ms(),
            "prompt_version": pv,
        },
    )
    return {
        "signal_id": row["signal_id"],
        "score": display,
        "content_type": content_type,
        "cat": cat,
        "attempts": totals,
    }


def _cat_of(source: dict[str, Any], content_type: str) -> str:
    from ..snapshot import _cat_for

    return _cat_for(source, content_type)


def score_pending(
    db: Database,
    settings: Settings,
    *,
    limit: int | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Score the day's newest unscored signals, newest/highest relevance first."""
    if not settings.scoring_enabled:
        return {"scored": 0, "failed": 0, "reason": "scoring_disabled"}
    if not effective_model(settings)["enabled"]:
        if settings.demo_mode:
            return _demo_score_pending(db, settings, limit=limit)
        return {"scored": 0, "failed": 0, "reason": "scoring_disabled"}

    budget = max(1, int(limit or settings.scoring_budget))
    run_id = run_id or sha256(f"{now_ms()}|{settings.llm_model}")[:16]
    since = now_ms() - 30 * 86400000
    pv = rubric.prompt_version()
    rows = db.query(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.tier AS src_tier, "
        "src.config AS src_config FROM signals s LEFT JOIN sources src "
        "ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? AND s.analysis IS NOT NULL AND s.analysis != '' "
        "AND (s.score_status IS NULL OR s.score_status = '' OR s.score_status = ? "
        # 重打 prompt 版本过期的信号
        "OR s.prompt_version != ? OR s.prompt_version IS NULL "
        # 强制重打 demo 信号以便切换到生产环境
        "OR s.prompt_version = ?) "
        "ORDER BY s.relevance DESC, s.published_at DESC LIMIT ?",
        (since, FAILED, pv, DEMO_PROMPT_VERSION, budget),
    )
    scored = failed = 0
    # phase 1: one model call per missing attempt, run concurrently (network only)
    jobs: list[tuple[int, int]] = []
    contexts: list[tuple[str, str]] = []
    for index, row in enumerate(rows):
        source = _source_of(row)
        cat = _cat_of(source, row.get("content_type") or "article")
        published = format_ms(int(row.get("published_at") or 0), settings.tz)
        contexts.append((published, cat))
        prior = {
            int(item["attempt"])
            for item in db.query(
                "SELECT attempt FROM signal_scores WHERE signal_id=? AND prompt_version=?",
                (row["signal_id"], pv),
            )
        }
        for attempt in range(1, max(1, int(settings.scoring_calls)) + 1):
            if attempt not in prior:
                jobs.append((index, attempt))

    results = map_concurrent(
        lambda job: _call_attempt(settings, rows[job[0]], contexts[job[0]][0], contexts[job[0]][1]),
        jobs,
        settings.llm_concurrency,
    )
    prepared: dict[int, dict[int, tuple[dict[str, Any] | None, str]]] = {}
    for (index, attempt), result in zip(jobs, results, strict=True):
        prepared.setdefault(index, {})[attempt] = result

    # phase 2: every database write stays on this thread
    for index, row in enumerate(rows):
        if score_signal(db, settings, row, run_id=run_id, prepared=prepared.get(index, {})):
            scored += 1
        else:
            failed += 1
    log.info("scored %s signals (%s failed, budget %s)", scored, failed, budget)
    return {
        "scored": scored,
        "failed": failed,
        "budget": budget,
        "model": settings.llm_model,
        "prompt_version": rubric.prompt_version(),
    }


def _demo_score_pending(
    db: Database,
    settings: Settings,
    *,
    limit: int | None = None,
) -> dict[str, Any]:
    """Deterministic local scores for DEMO_MODE without an LLM key.

    They are clearly marked (model ``demo-local``, prompt ``demo@1``) and are
    replaced by real scores as soon as a key is configured.
    """
    budget = max(1, int(limit or settings.scoring_budget))
    since = now_ms() - 30 * 86400000
    demo_run_id = f"demo-{now_ms()}"
    rows = db.query(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.tier AS src_tier, "
        "src.config AS src_config FROM signals s LEFT JOIN sources src "
        "ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? AND s.analysis IS NOT NULL AND s.analysis != '' "
        "AND (s.score_status IS NULL OR s.score_status = '' OR s.score_status = ?) "
        "ORDER BY s.published_at DESC LIMIT ?",
        (since, FAILED, budget),
    )
    scored = 0
    for row in rows:
        source = _source_of(row)
        cat = _cat_of(source, row.get("content_type") or "article")
        digest = int(sha256(row["signal_id"])[:8], 16)
        total = min(96, 55 + digest % 36 + int(round(float(row.get("relevance") or 0) * 8)))
        content_type = _DEMO_TYPES.get(cat, "industry_event")
        for attempt in (1, 2):
            db.insert(
                "signal_scores",
                {
                    "score_id": sha256(
                        f"{row['signal_id']}|{DEMO_PROMPT_VERSION}|{attempt}|{demo_run_id}"
                    )[:32],
                    "signal_id": row["signal_id"],
                    "run_id": demo_run_id,
                    "attempt": attempt,
                    "axes": None,
                    "content_type": content_type,
                    "total": total,
                    "model": DEMO_MODEL,
                    "prompt_version": DEMO_PROMPT_VERSION,
                    "created_at": now_ms(),
                },
                ignore_duplicate=True,
            )
        db.update(
            "signals",
            {"signal_id": row["signal_id"]},
            {
                "score": total,
                "score_status": SCORED,
                "scored_at": now_ms(),
                "prompt_version": DEMO_PROMPT_VERSION,
            },
        )
        scored += 1
    log.info("demo-scored %s signals (no LLM configured)", scored)
    return {
        "scored": scored,
        "failed": 0,
        "demo": True,
        "model": DEMO_MODEL,
        "prompt_version": DEMO_PROMPT_VERSION,
    }
