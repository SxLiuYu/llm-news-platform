"""The daily payload: hot events, the day's words and the scored top list."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .. import llm
from ..config import Settings
from ..db import Database
from ..model_settings import effective as effective_model
from ..model_settings import models as model_choices
from ..papers import FLOOR as PAPER_FLOOR
from ..relevance import FLOOR as RELEVANCE_FLOOR
from ..snapshot import _cat_for, _logo, _mark, _tone
from ..util import day_key, load_json
from . import heat, rubric


def build_daily_payload(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    *,
    date: str | None = None,
) -> dict[str, Any]:
    from ..channels import dedicated_source_map

    # channel-only sources never reach the public daily surfaces
    dedicated = set(dedicated_source_map(db))
    return {
        "date": date or day_key(start, settings.tz),
        "demo": bool(settings.demo_mode and not effective_model(settings)["enabled"]),
        "hot": heat.hot_clusters(db, settings, limit=5, min_participants=1, exclude_sources=dedicated),
        "keywords": _keywords(db, settings, start, end, exclude=dedicated),
        "top": _top(db, settings, start, end, exclude=dedicated),
        "stocks": [],
    }


SIMILARITY = 0.55  # the same story, different outlets (title pass); the LLM pass merges the rest


def _source_pill(row: dict[str, Any]) -> dict[str, Any]:
    source = {
        "source_id": row["source_id"],
        "name": row.get("src_name") or "",
        "type": row.get("src_type") or "",
        "config": load_json(row.get("src_config"), {}),
    }
    name = row.get("src_name") or row["source_id"]
    return {"name": name, "mark": _mark(name), "tone": _tone(name), "logo": _logo(source)}


def _pre_groups(cands: list[tuple[dict[str, Any], dict[str, Any], str]]) -> list[list[tuple[dict[str, Any], dict[str, Any], str]]]:
    """Cheap pass: the same url, or a title similarity above the threshold."""
    groups: list[list[tuple[dict[str, Any], dict[str, Any], str]]] = []
    for cand in cands:
        row = cand[0]
        title = row.get("title") or ""
        key = row.get("url_key") or ""
        for group in groups:
            head = group[0][0]
            if (key and key == (head.get("url_key") or "")) or heat.same_event(
                head.get("title") or "", title
            ):
                group.append(cand)
                break
        else:
            groups.append([cand])
    return groups


def _valid_groups(parsed: Any, count: int) -> list[list[int]] | None:
    if not isinstance(parsed, dict):
        return None
    groups = parsed.get("groups")
    if not isinstance(groups, list) or not groups:
        return None
    seen: list[int] = []
    for group in groups:
        if not isinstance(group, list) or not group:
            return None
        for idx in group:
            if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0 or idx >= count:
                return None
            seen.append(idx)
    return groups if sorted(seen) == list(range(count)) else None


def _llm_groups(picks: list[dict[str, str]], settings: Settings) -> list[list[int]] | None:
    """The second pass, in AIHOT's spirit: the model groups one representative
    per cheap cluster into events; a failure just keeps the cheap clusters."""
    if len(picks) < 2 or not effective_model(settings)["enabled"]:
        return None
    lines = [f'{i}. {pick["title"][:120]} —— {pick["source"]}' for i, pick in enumerate(picks)]
    messages = [
        {
            "role": "system",
            "content": (
                "你是新闻事件去重器。把描述同一个具体事件、发布或公告的条目归为一组；"
                "只是同一个话题但事件不同的不要合并。只输出 JSON。"
            ),
        },
        {
            "role": "user",
            "content": "条目：\n" + "\n".join(lines) + '\n\n返回 {"groups": [[0,3],[1],[2]]}：覆盖全部下标，每组只出现一次。',
        },
    ]
    for model_name in model_choices(settings):
        try:
            parsed = llm.complete_json(
                messages, settings, temperature=0, max_tokens=400, timeout=60, model=model_name
            )
        except Exception:
            continue
        groups = _valid_groups(parsed, len(picks))
        if groups:
            return groups
    return None


def _top(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    limit: int = 10,
    *,
    exclude: set[str] | None = None,
) -> list[dict[str, Any]]:
    """The day's highest-scored *events*: duplicates from different outlets merge."""
    exclude_sql = ""
    params: list[Any] = [start, end]
    if exclude:
        marks = ",".join("?" for _ in exclude)
        exclude_sql = f" AND s.source_id NOT IN ({marks})"
        params.extend(sorted(exclude))
    rows = db.query(
        "SELECT s.*, src.name AS src_name, src.type AS src_type, src.tier AS src_tier, "
        "src.config AS src_config FROM signals s LEFT JOIN sources src "
        "ON src.source_id = s.source_id "
        "WHERE s.published_at >= ? AND s.published_at < ? AND s.score IS NOT NULL"
        + exclude_sql
        + " ORDER BY s.score DESC, s.published_at DESC LIMIT 200",
        tuple(params),
    )
    cands: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    # batch the score content types once instead of one query per signal
    scored_types: dict[str, str] = {}
    signal_ids = [row["signal_id"] for row in rows[:60]]
    if signal_ids:
        marks = ",".join("?" for _ in signal_ids)
        for item in db.query(
            f"SELECT signal_id, content_type FROM signal_scores "
            f"WHERE signal_id IN ({marks}) ORDER BY created_at ASC",
            tuple(signal_ids),
        ):
            if item.get("content_type"):
                scored_types[item["signal_id"]] = item["content_type"]
    for row in rows:
        source = {
            "source_id": row["source_id"],
            "name": row.get("src_name") or "",
            "type": row.get("src_type") or "",
            "config": load_json(row.get("src_config"), {}),
        }
        cat = _cat_for(source, row.get("content_type") or "article")
        if not rubric.passes(row["score"], row.get("src_tier") or "", cat):
            continue
        # the board's relevance gate: a row the workbench never lists has nothing to open,
        # so it must not take a rank in the top list either
        floor = PAPER_FLOOR if cat == "paper" else RELEVANCE_FLOOR
        if float(row.get("relevance") or 0) < floor:
            continue
        cands.append((row, source, scored_types.get(row["signal_id"], "")))
        if len(cands) >= 60:
            break

    groups = _pre_groups(cands)
    if len(groups) > 1:
        picks = [
            {"title": group[0][0].get("title") or "", "source": group[0][0].get("src_name") or ""}
            for group in groups
        ]
        merged = _llm_groups(picks, settings)
        if merged:
            groups = [sum((groups[idx] for idx in cluster), []) for cluster in merged]

    out = []
    for group in groups:
        best = max(group, key=lambda cand: float(cand[0].get("score") or 0))
        row, _source, content_type = best
        pills, seen = [], set()
        for member in sorted((cand[0] for cand in group), key=lambda item: -float(item.get("score") or 0)):
            key = heat.participant_key(member)
            if key in seen:
                continue
            seen.add(key)
            pills.append(_source_pill(member))
            if len(pills) >= 5:
                break
        out.append(
            {
                "id": row["signal_id"],
                "score": int(float(row["score"])),
                "why": rubric.why_for(content_type, row["score"]),
                "sources": pills,
            }
        )
    out.sort(key=lambda item: item["score"], reverse=True)
    return out[:limit]


_KEYWORD_CACHE = "keyword_zh.json"


def _keyword_translations(terms: list[str], settings: Settings) -> dict[str, str]:
    """Chinese labels for the cloud terms, translated once and cached on disk."""
    path = Path(settings.data_dir) / _KEYWORD_CACHE
    cache: dict[str, str] = {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            cache = {str(k): str(v) for k, v in loaded.items() if v}
    except (OSError, ValueError):
        cache = {}
    pending = [t for t in terms if t and t not in cache and re.search(r"[A-Za-z]", t)]
    if not pending or not effective_model(settings)["enabled"]:
        return cache
    lines = [f"{i}. {term}" for i, term in enumerate(pending)]
    messages = [
        {
            "role": "system",
            "content": (
                "Translate these topic and company names into natural Chinese as used in AI "
                "industry news (NVIDIA -> 英伟达, Meta -> Meta). Keep product names in their "
                'usual form. Return strict JSON {"terms": {"0": "中文", "1": "..."}} covering every index.'
            ),
        },
        {"role": "user", "content": "\n".join(lines)},
    ]
    for model_name in model_choices(settings):
        parsed = llm.complete_json(
            messages, settings, temperature=0, max_tokens=800, timeout=60, model=model_name
        )
        raw = (parsed or {}).get("terms")
        if isinstance(raw, dict):
            for idx, term in enumerate(pending):
                zh = str(raw.get(str(idx)) or "").strip()
                if zh:
                    cache[term] = zh[:60]
            break
    try:
        path.write_text(json.dumps(cache, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except OSError:
        pass
    return cache


def _keywords(
    db: Database,
    settings: Settings,
    start: int,
    end: int,
    limit: int = 18,
    *,
    exclude: set[str] | None = None,
) -> list[dict[str, Any]]:
    exclude_sql = ""
    params: list[Any] = [start - 86400000, end]
    if exclude:
        marks = ",".join("?" for _ in exclude)
        exclude_sql = f" AND source_id NOT IN ({marks})"
        params.extend(sorted(exclude))
    rows = db.query(
        "SELECT topics, entities, published_at FROM signals "
        "WHERE published_at >= ? AND published_at < ?" + exclude_sql,
        tuple(params),
    )
    counts: dict[str, list[int]] = {}
    for row in rows:
        today = int(row["published_at"]) >= start
        for key in ("topics", "entities"):
            for item in load_json(row.get(key), []):
                if isinstance(item, dict):
                    term = str(item.get("label") or item.get("name") or item.get("id") or "").strip()
                else:
                    term = str(item or "").strip()
                if not term:
                    continue
                bucket = counts.setdefault(term, [0, 0])
                bucket[0 if today else 1] += 1
    if not counts:
        return []
    scale = max(sum(value) for value in counts.values()) or 1
    out = [
        {
            "term": term,
            "heat": round(100 * value[0] / scale) if value[0] else 0,
            "delta": round(100 * (value[0] - value[1]) / scale),
            # raw counts so the board can show how many tagged signals stand
            # behind a number instead of only the normalized bars
            "count": value[0],
            "prev": value[1],
        }
        for term, value in counts.items()
    ]
    out.sort(key=lambda item: (item["heat"], item["delta"]), reverse=True)
    top = out[:limit]
    translations = _keyword_translations([item["term"] for item in top], settings)
    for item in top:
        item["term_zh"] = translations.get(item["term"], "")
    return top
