"""Rule-based taxonomy: topics, entities, regions, evidence, relevance.

The engine is deterministic and needs no model. An optional LLM enrichment
step lives in :mod:`app.llm` and is merged by the pipeline when configured.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import ROOT
from ..util import load_json, word_in


# Chinese display labels for the taxonomy topics. Product, company and model
# names are never translated; only the topic captions shown in the UI are.
TOPIC_LABELS_ZH = {
    "agents": "AI 智能体",
    "models": "基础模型",
    "infra": "AI 基础设施",
    "regulation": "AI 治理与监管",
    "embodied": "具身智能",
    "funding": "融资与并购",
    "media": "生成式媒体",
    "health": "医疗健康 AI",
}


def topic_label_zh(topic_id: str, fallback: str | None = None) -> str:
    key = str(topic_id or "")
    return TOPIC_LABELS_ZH.get(key) or fallback or key


@dataclass
class Taxonomy:
    topics: list[dict[str, Any]] = field(default_factory=list)
    entities: list[dict[str, Any]] = field(default_factory=list)
    regions: dict[str, list[str]] = field(default_factory=dict)

    def topic_label(self, topic_id: str) -> str:
        for topic in self.topics:
            if topic["id"] == topic_id:
                return topic.get("label", topic_id)
        return topic_id

    def entity_name(self, entity_id: str) -> str:
        for entity in self.entities:
            if entity["id"] == entity_id:
                return entity.get("name", entity_id)
        return entity_id


def taxonomy_path() -> Path:
    raw = os.environ.get("TAXONOMY_PATH", "").strip()
    return Path(raw) if raw else ROOT / "seeds" / "taxonomy.demo.json"


def region_aliases_path() -> Path:
    raw = os.environ.get("REGION_ALIASES_PATH", "").strip()
    return Path(raw) if raw else ROOT / "seeds" / "region_aliases.json"


def load_taxonomy(path: Path | None = None) -> Taxonomy:
    data = load_json((path or taxonomy_path()).read_text(encoding="utf-8"), {})
    regions: dict[str, list[str]] = {}
    aliases_file = region_aliases_path()
    if aliases_file.is_file():
        regions = load_json(aliases_file.read_text(encoding="utf-8"), {})
    return Taxonomy(
        topics=list(data.get("topics") or []),
        entities=list(data.get("entities") or []),
        regions={str(k).lower(): [str(a) for a in v] for k, v in regions.items()},
    )


def _snippet(text: str, term: str, radius: int = 70) -> str:
    match = re.search(re.escape(term), text, re.I)
    if not match:
        return ""
    start = max(0, match.start() - radius)
    end = min(len(text), match.end() + radius)
    prefix = "…" if start else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


def _match_text(title: str, summary: str) -> str:
    return f"{title}\n{summary}".strip()


def tag_text(
    title: str,
    summary: str,
    taxonomy: Taxonomy,
    *,
    max_evidence: int = 6,
) -> dict[str, Any]:
    text = _match_text(title, summary)
    lowered = text.lower()
    title_lower = (title or "").lower()

    topics: list[dict[str, str]] = []
    entities: list[dict[str, str]] = []
    regions: list[str] = []
    evidence: list[dict[str, str]] = []
    title_hits = 0

    for topic in taxonomy.topics:
        terms = [str(t) for t in topic.get("terms") or []]
        hit = next((term for term in terms if word_in(lowered, term.lower())), None)
        if hit:
            topics.append({"id": str(topic["id"]), "label": topic.get("label", topic["id"])})
            if word_in(title_lower, hit.lower()):
                title_hits += 1
            snippet = _snippet(text, hit)
            if snippet:
                evidence.append({"kind": "topic", "id": str(topic["id"]), "term": hit, "snippet": snippet, "field": "title" if word_in(title_lower, hit.lower()) else "summary"})

    for entity in taxonomy.entities:
        aliases = [str(a) for a in [entity.get("name", "")] + list(entity.get("aliases") or []) if a]
        hit = next((alias for alias in aliases if word_in(lowered, alias.lower())), None)
        if hit:
            entities.append({"id": str(entity["id"]), "name": entity.get("name", entity["id"])})
            if word_in(title_lower, hit.lower()):
                title_hits += 1
            snippet = _snippet(text, hit)
            if snippet:
                evidence.append({"kind": "entity", "id": str(entity["id"]), "term": hit, "snippet": snippet, "field": "title" if word_in(title_lower, hit.lower()) else "summary"})

    for code, aliases in taxonomy.regions.items():
        if any(word_in(lowered, alias.lower()) for alias in aliases):
            regions.append(code)

    relevance = 0.0
    if topics or entities:
        relevance = 0.1
        relevance += min(0.4, 0.12 * len(topics))
        relevance += min(0.3, 0.1 * len(entities))
        relevance += min(0.15, 0.05 * title_hits)
        relevance = min(0.95, round(relevance, 2))

    return {
        "topics": topics[:8],
        "entities": entities[:8],
        "regions": sorted(set(regions)),
        "evidence": evidence[:max_evidence],
        "relevance": relevance,
        "lang": detect_lang(text),
    }


def detect_lang(text: str) -> str:
    sample = text[:400]
    cjk = sum(1 for ch in sample if "一" <= ch <= "鿿")
    return "zh" if sample and cjk / max(1, len(sample)) > 0.2 else "en"


def taxonomy_summary(taxonomy: Taxonomy) -> dict[str, Any]:
    return {
        "topics": [
            {
                "id": t["id"],
                "label": t.get("label", t["id"]),
                "label_zh": topic_label_zh(str(t["id"]), t.get("label")),
            }
            for t in taxonomy.topics
        ],
        "entities": [{"id": e["id"], "name": e.get("name", e["id"])} for e in taxonomy.entities],
        "regions": sorted(taxonomy.regions),
    }


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
