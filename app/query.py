"""Read-side queries shared by the REST API and the MCP server."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from . import translation_cache
from .config import Settings, get_settings
from .db import Database
from .taxonomy import topic_label_zh
from .util import format_ms, load_json, now_ms, truncate

MAX_LIMIT = 200
DEFAULT_LIMIT = 40

# Chinese captions for the content_type column; unknown values fall back to the raw key.
CONTENT_TYPE_LABELS_ZH = {
    "article": "文章",
    "paper": "论文",
    "podcast": "播客",
    "policy": "政策",
    "news": "资讯",
    "social": "社交",
    "video": "视频",
    "product": "产品",
}


def content_type_label_zh(value: Any) -> str:
    key = str(value or "").strip().lower()
    return CONTENT_TYPE_LABELS_ZH.get(key, key or "其他")


def _fill_signal_zh(entries: list[dict[str, Any]], settings: Settings) -> None:
    """Attach ``title_zh`` / ``summary_zh``: stored analysis first, then the shared cache.

    Unknown text comes back as the source and is queued for a background
    translation, so a search request never waits on Google.
    """
    if not entries:
        return
    enabled = bool(getattr(settings, "google_translate", True))
    path = settings.data_dir / "translate-cache.json"
    fields = ("title", "summary")
    wanted: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        for field in fields:
            text = str(entry.get(field) or "").strip()
            zh_key = f"{field}_zh"
            if not text:
                entry[zh_key] = ""
                continue
            if str(entry.get(zh_key) or "").strip():
                continue
            if text not in seen:
                seen.add(text)
                wanted.append(text)
    if not wanted:
        return
    translated = translation_cache.translate_cached(wanted, path=path, enabled=enabled)
    by_text = dict(zip(wanted, translated, strict=False))
    for entry in entries:
        for field in fields:
            text = str(entry.get(field) or "").strip()
            zh_key = f"{field}_zh"
            if text and not str(entry.get(zh_key) or "").strip():
                entry[zh_key] = by_text.get(text) or text
            elif not text:
                entry[zh_key] = ""


def _region_list(raw: Any) -> list[str]:
    return [r for r in str(raw or "").split(",") if r]


def _source_map(db: Database) -> dict[str, dict[str, Any]]:
    rows = db.query("SELECT source_id, name, tier, url, license FROM sources")
    return {row["source_id"]: dict(row) for row in rows}


def _channel_map(db: Database) -> dict[str, dict[str, Any]]:
    rows = db.query("SELECT channel_id, name, description, regions FROM channels")
    return {row["channel_id"]: dict(row) for row in rows}


def _memberships(db: Database, signal_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not signal_ids:
        return {}
    marks = ",".join("?" for _ in signal_ids)
    rows = db.query(
        f"SELECT ce.signal_id, ce.channel_id, ce.matched_via, c.name "
        f"FROM channel_entries ce JOIN channels c ON c.channel_id=ce.channel_id "
        f"WHERE ce.signal_id IN ({marks})",
        tuple(signal_ids),
    )
    result: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(row["signal_id"], []).append(
            {
                "channel_id": row["channel_id"],
                "name": row["name"],
                "matched_via": load_json(row["matched_via"], []),
            }
        )
    return result


def signal_to_dict(
    row: dict[str, Any],
    *,
    settings: Settings,
    sources: dict[str, dict[str, Any]] | None = None,
    memberships: list[dict[str, Any]] | None = None,
    compact: bool = False,
) -> dict[str, Any]:
    source = (sources or {}).get(row["source_id"], {})
    summary = row.get("summary") or ""
    analysis = load_json(row.get("analysis"), {})
    if not isinstance(analysis, dict):
        analysis = {}
    topics = load_json(row.get("topics"), [])
    for topic in topics:
        if isinstance(topic, dict) and topic.get("id"):
            topic["label_zh"] = topic_label_zh(str(topic["id"]), topic.get("label"))
    content_type = row.get("content_type") or "article"
    data: dict[str, Any] = {
        "signal_id": row["signal_id"],
        "title": row["title"],
        "title_zh": str(analysis.get("title_zh") or "").strip(),
        "summary": truncate(summary, 280) if compact else summary,
        "summary_zh": str(analysis.get("summary_zh") or "").strip(),
        "gist_zh": str(analysis.get("gist_zh") or "").strip(),
        "points_zh": analysis.get("points_zh") if isinstance(analysis.get("points_zh"), list) else [],
        "url": row.get("url") or "",
        "source": {
            "id": row["source_id"],
            "name": source.get("name") or row["source_id"],
            "tier": source.get("tier") or "",
        },
        "content_type": content_type,
        "content_type_label": content_type_label_zh(content_type),
        "lang": row.get("lang") or "",
        "regions": _region_list(row.get("regions")),
        "topics": topics,
        "entities": load_json(row.get("entities"), []),
        "relevance": float(row.get("relevance") or 0.0),
        "published_at": format_ms(int(row.get("published_at") or 0), settings.tz),
        "published_at_ms": int(row.get("published_at") or 0),
        "channels": memberships or [],
    }
    if not compact:
        data["evidence"] = load_json(row.get("evidence"), [])
        data["analysis"] = analysis
    return data


def _parse_since(value: str | int | None, settings: Settings) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if text.isdigit():
        number = int(text)
        if number > 1e12:  # epoch milliseconds
            return number
        if number > 1e9:  # epoch seconds
            return number * 1000
        return now_ms() - number * 86400000  # a window in days
    if text.endswith("h") and text[:-1].isdigit():
        return now_ms() - int(text[:-1]) * 3600000
    if text.endswith("d") and text[:-1].isdigit():
        return now_ms() - int(text[:-1]) * 86400000
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None


def search_signals(
    db: Database,
    *,
    settings: Settings | None = None,
    channel: str | None = None,
    region: str | None = None,
    content_type: str | None = None,
    topic: str | None = None,
    entity: str | None = None,
    query: str | None = None,
    since: str | int | None = None,
    until: str | int | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
    compact: bool = False,
    order: str = "desc",
) -> dict[str, Any]:
    settings = settings or get_settings()
    limit = max(1, min(MAX_LIMIT, int(limit or DEFAULT_LIMIT)))
    offset = max(0, int(offset or 0))

    where = ["1=1"]
    params: list[Any] = []
    join = ""
    if channel:
        join = " JOIN channel_entries ce ON ce.signal_id=s.signal_id AND ce.channel_id=?"
        params.append(channel)
    if region:
        where.append("s.regions LIKE ?")
        params.append(f"%,{region.strip().lower()},%")
    if content_type:
        where.append("s.content_type=?")
        params.append(content_type)
    if topic:
        where.append("s.topics LIKE ?")
        params.append(f'%"{topic}"%')
    if entity:
        where.append("s.entities LIKE ?")
        params.append(f'%"{entity}"%')
    if query:
        where.append("(LOWER(s.title) LIKE ? OR LOWER(s.summary) LIKE ?)")
        needle = f"%{query.strip().lower()}%"
        params.extend([needle, needle])
    since_ms = _parse_since(since, settings)
    if since_ms:
        where.append("s.published_at >= ?")
        params.append(since_ms)
    until_ms = _parse_since(until, settings)
    if until_ms:
        where.append("s.published_at <= ?")
        params.append(until_ms)

    direction = "DESC" if order.lower() != "asc" else "ASC"
    clause = " AND ".join(where)
    total_row = db.query_one(f"SELECT COUNT(*) AS n FROM signals s{join} WHERE {clause}", tuple(params))
    total = int(total_row["n"]) if total_row else 0
    rows = db.query(
        f"SELECT s.* FROM signals s{join} WHERE {clause} "
        f"ORDER BY s.published_at / 60000 {direction}, s.signal_id LIMIT ? OFFSET ?",
        tuple(params) + (limit, offset),
    )
    sources = _source_map(db)
    memberships = _memberships(db, [row["signal_id"] for row in rows])
    signals = [
        signal_to_dict(
            row,
            settings=settings,
            sources=sources,
            memberships=memberships.get(row["signal_id"], []),
            compact=compact,
        )
        for row in rows
    ]
    _fill_signal_zh(signals, settings)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "signals": signals,
    }


def get_signal(db: Database, signal_id: str, *, settings: Settings | None = None) -> dict[str, Any] | None:
    settings = settings or get_settings()
    row = db.query_one("SELECT * FROM signals WHERE signal_id=?", (signal_id,))
    if not row:
        return None
    sources = _source_map(db)
    memberships = _memberships(db, [signal_id]).get(signal_id, [])
    return signal_to_dict(row, settings=settings, sources=sources, memberships=memberships)


def list_channels(db: Database) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT * FROM channels ORDER BY COALESCE(sort_order, 1000), channel_id"
    )
    counts = {
        row["channel_id"]: int(row["n"])
        for row in db.query("SELECT channel_id, COUNT(*) AS n FROM channel_entries GROUP BY channel_id")
    }
    return [
        {
            "channel_id": row["channel_id"],
            "name": row["name"],
            "description": row["description"] or "",
            "status": row["status"],
            "regions": [r for r in (row["regions"] or "").split(",") if r],
            "sort_order": row.get("sort_order"),
            "signal_count": counts.get(row["channel_id"], 0),
        }
        for row in rows
    ]


def get_channel(
    db: Database,
    channel_id: str,
    *,
    settings: Settings | None = None,
    limit: int = 40,
    offset: int = 0,
) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM channels WHERE channel_id=?", (channel_id,))
    if not row:
        return None
    result = search_signals(
        db,
        settings=settings,
        channel=channel_id,
        limit=limit,
        offset=offset,
        compact=True,
    )
    return {
        "channel_id": row["channel_id"],
        "name": row["name"],
        "description": row["description"] or "",
        "status": row["status"],
        "regions": [r for r in (row["regions"] or "").split(",") if r],
        "total": result["total"],
        "signals": result["signals"],
    }


def export_channels(db: Database) -> list[dict[str, Any]]:
    """Return channel definitions in the seed/editor shape."""
    rows = db.query(
        "SELECT * FROM channels ORDER BY COALESCE(sort_order, 1000), channel_id"
    )
    mounts: dict[str, list[dict[str, Any]]] = {}
    for row in db.query("SELECT channel_id, source_id, note FROM channel_sources ORDER BY source_id"):
        mounts.setdefault(row["channel_id"], []).append(
            {"source_id": row["source_id"], "note": row["note"] or ""}
        )
    rules: dict[str, list[dict[str, Any]]] = {}
    for row in db.query("SELECT * FROM channel_rules ORDER BY priority, rule_id"):
        raw = load_json(row["conditions"], {})
        if isinstance(raw, dict) and "conditions" in raw and (
            "sourceIds" in raw or "requireInclude" in raw
        ):
            conditions = raw.get("conditions")
            source_ids = list(raw.get("sourceIds") or [])
            require_include = list(raw.get("requireInclude") or [])
        else:
            conditions = raw
            source_ids = []
            require_include = []
        rule = {
            "rule_id": row["rule_id"],
            "name": row["name"] or "",
            "mode": (row["mode"] or "include").lower(),
            "priority": int(row["priority"]),
            "conditions": conditions,
        }
        if source_ids:
            rule["sourceIds"] = source_ids
        if require_include:
            rule["requireInclude"] = require_include
        rules.setdefault(row["channel_id"], []).append(rule)
    return [
        {
            "channel_id": row["channel_id"],
            "name": row["name"],
            "description": row["description"] or "",
            "status": row["status"] or "active",
            "regions": [r for r in (row["regions"] or "").split(",") if r],
            "sort_order": row.get("sort_order"),
            "dedicated_sources": mounts.get(row["channel_id"], []),
            "rules": rules.get(row["channel_id"], []),
        }
        for row in rows
    ]


def list_sources(db: Database) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM sources ORDER BY source_id")
    return [
        {
            "source_id": row["source_id"],
            "name": row["name"],
            "type": row["type"],
            "url": row["url"],
            "tier": row["tier"],
            "enabled": bool(row["enabled"]),
            "license": row["license"] or "",
            "notes": row["notes"] or "",
            "config": load_json(row["config"], {}),
            "last_fetched_at": format_ms(int(row["last_fetched_at"] or 0)),
            "last_status": row["last_status"] or "",
            "last_error": row["last_error"] or "",
            "updated_at": format_ms(int(row["updated_at"] or 0)),
        }
        for row in rows
    ]


def stats(db: Database, *, group_by: str = "channel") -> dict[str, Any]:
    group_by = (group_by or "channel").lower()
    if group_by == "channel":
        rows = db.query(
            "SELECT c.channel_id, c.name, COUNT(ce.signal_id) AS n "
            "FROM channels c LEFT JOIN channel_entries ce ON ce.channel_id=c.channel_id "
            "GROUP BY c.channel_id, c.name ORDER BY n DESC"
        )
        return {"group_by": "channel", "items": [dict(row) for row in rows]}
    if group_by == "content_type":
        rows = db.query(
            "SELECT content_type AS key, COUNT(*) AS n FROM signals GROUP BY content_type ORDER BY n DESC"
        )
        return {
            "group_by": "content_type",
            "items": [
                {
                    "key": row["key"],
                    "label": content_type_label_zh(row["key"]),
                    "label_zh": content_type_label_zh(row["key"]),
                    "n": row["n"],
                }
                for row in rows
            ],
        }
    if group_by == "region":
        return {"group_by": "region", "items": _count_json_column(db, "regions", comma=True)}
    if group_by == "topic":
        items = _count_json_column(db, "topics")
        for item in items:
            item["label_zh"] = topic_label_zh(str(item["key"]), item.get("label"))
        return {"group_by": "topic", "items": items}
    if group_by == "entity":
        return {"group_by": "entity", "items": _count_json_column(db, "entities")}
    raise ValueError(f"unsupported group_by: {group_by}")


def _count_json_column(db: Database, column: str, *, comma: bool = False) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    labels: dict[str, str] = {}
    for row in db.query(f"SELECT {column} AS raw FROM signals"):
        raw = row["raw"] or ""
        if comma:
            values = [v for v in raw.split(",") if v]
        else:
            values = []
            for item in load_json(raw, []):
                if isinstance(item, dict) and item.get("id"):
                    values.append(str(item["id"]))
                    labels[str(item["id"])] = str(item.get("label") or item.get("name") or item["id"])
        for value in values:
            counts[value] = counts.get(value, 0) + 1
    return [
        {"key": key, "label": labels.get(key, key), "n": count}
        for key, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)
    ]


def latest_brief(db: Database, kind: str = "daily") -> dict[str, Any] | None:
    row = db.query_one(
        "SELECT brief_id, kind, day, title, markdown, html_path, created_at "
        "FROM briefs WHERE kind=? ORDER BY created_at DESC LIMIT 1",
        (kind,),
    )
    return dict(row) if row else None


def list_briefs(db: Database, kind: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    if kind:
        rows = db.query(
            "SELECT brief_id, kind, day, title, html_path, created_at FROM briefs "
            "WHERE kind=? ORDER BY created_at DESC LIMIT ?",
            (kind, limit),
        )
    else:
        rows = db.query(
            "SELECT brief_id, kind, day, title, html_path, created_at FROM briefs "
            "ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
    return [dict(row) for row in rows]


def entity_overview(db: Database, entity_id: str, *, settings: Settings | None = None, limit: int = 10) -> dict[str, Any]:
    settings = settings or get_settings()
    result = search_signals(
        db, settings=settings, entity=entity_id, limit=limit, compact=True
    )
    return {
        "entity_id": entity_id,
        "signal_count": result["total"],
        "latest": result["signals"],
    }


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
