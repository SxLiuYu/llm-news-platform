"""Real board snapshots and their optional production upstream.

The collectors publish four independent payloads.  This module keeps those
payload shapes intact, decorates them with same-origin asset URLs for the web
app, and falls back to the packaged snapshot whenever the optional upstream is
not configured or unavailable.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from .config import Settings

log = logging.getLogger("boards")

BOARD_KINDS = ("dashboard", "industry", "software", "hardware")
SNAPSHOT_FILES = {
    "dashboard": "dashboard-latest.json",
    "industry": "industry-board-latest.json",
    "software": "ai-products-latest.json",
    "hardware": "ai-hardware-latest.json",
}
UPSTREAM_PATHS = {
    "dashboard": "/api/boards/dashboard",
    "industry": "/api/boards/industry",
    "software": "/api/products",
    "hardware": "/api/hardware",
}
PACKAGED_SNAPSHOTS = Path(__file__).with_name("board_snapshots")
FUNDING_LOGOS = Path(__file__).with_name("board_funding_logos.json")
MAX_UPSTREAM_BYTES = 8 * 1024 * 1024


class BoardError(RuntimeError):
    """A board cannot be loaded from any configured source."""


COLLECTION_KEYS = ("rows", "models", "items", "products")

# The benchmark rows are Hugging Face models; map their org to a shipped brand
# mark. Unknown orgs still get the Hugging Face source mark, never initials.
BENCHMARK_ORG_DOMAINS = {
    "zai-org": "z.ai",
    "qwen": "qwen.ai",
    "nvidia": "nvidia.com",
    "openai": "openai.com",
    "moonshotai": "moonshot.cn",
    "minimaxai": "minimaxi.com",
    "thinkingmachines": "thinkingmachines.ai",
    "deepseek-ai": "deepseek.com",
    "tencent": "tencent.com",
    "inclusionai": "inclusionai.org",
    "redhatai": "redhat.com",
    "xiaomimimo": "xiaomi.com",
    "meta-models": "meta.com",
    "poolside": "poolside.ai",
    "stepfun-ai": "stepfun.com",
    "upstage": "upstage.ai",
    "openpangu": "huawei.com",
    "allenai": "allenai.org",
    "skt": "sktelecom.com",
    "mistralai": "mistral.ai",
    "aleph-alpha": "aleph-alpha.com",
    "coherelabs": "cohere.com",
    "microsoft": "microsoft.com",
    "facebook": "meta.com",
    "openbmb": "openbmb.cn",
    "lgai-exaone": "lg.com",
    "google": "google.com",
}
DEFAULT_BOARD_LOGO = "huggingface.co"

# Artificial Analysis v5.0.2 no longer ships a standalone coding index in the
# leaderboard payload.  Its coding index is the mean of the two coding
# evaluations inside the Intelligence Index: FrontierCode-AA 2.0 and
# Terminal-Bench 4.1.  Values were read from the model pages on 2026-12-12;
# models without a coding evaluation (GPT-6 Astra) stay empty and are filtered
# out of the coding tab.
CODING_INDEX = {
    "https://artificialanalysis.ai/models/claude-fable-5-2": 55.2,
    "https://artificialanalysis.ai/models/gpt-6-2-astra-xhigh": 55.0,
    "https://artificialanalysis.ai/models/gemini-4-neon": 54.8,
    "https://artificialanalysis.ai/models/claude-sonnet-5-5": 53.5,
    "https://artificialanalysis.ai/models/gemini-4-carbon": 53.4,
    "https://artificialanalysis.ai/models/claude-opus-5-5": 53.0,
    "https://artificialanalysis.ai/models/gpt-6-2-sol": 52.2,
    "https://artificialanalysis.ai/models/gpt-6-1-terra": 49.3,
    "https://artificialanalysis.ai/models/gpt-6-1-sol": 48.6,
    "https://artificialanalysis.ai/models/gemini-4-hydrogen": 47.0,
    "https://artificialanalysis.ai/models/gemini-4-argon": 41.9,
}


@lru_cache(maxsize=1)
def _funding_logos() -> dict[str, str]:
    try:
        payload = json.loads(FUNDING_LOGOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    logos = payload.get("logos")
    if not isinstance(logos, dict):
        return {}
    return {
        str(key): str(value)
        for key, value in logos.items()
        if isinstance(value, str) and value
    }



def _collection(value: dict[str, Any]) -> bool:
    return any(isinstance(value.get(key), list) and value[key] for key in COLLECTION_KEYS)


def merge_board_snapshot(previous: Any, incoming: Any) -> Any:
    """Keep the last good block while allowing fresh successful blocks through."""
    if isinstance(incoming, list):
        if not incoming and previous:
            return copy.deepcopy(previous)
        if incoming and all(isinstance(item, dict) and "key" in item for item in incoming):
            old_items = previous if isinstance(previous, list) else []
            merged_items: list[Any] = []
            for item in incoming:
                old_item = next(
                    (candidate for candidate in old_items if candidate.get("key") == item.get("key")),
                    {},
                )
                merged_items.append(merge_board_snapshot(old_item, item))
            present = {item.get("key") for item in incoming}
            merged_items.extend(
                copy.deepcopy(item)
                for item in old_items
                if isinstance(item, dict) and item.get("key") not in present
            )
            return merged_items
        return copy.deepcopy(incoming)
    if not isinstance(incoming, dict):
        return copy.deepcopy(incoming)
    old = previous if isinstance(previous, dict) else {}
    if (
        isinstance(old.get("updatedAt"), str)
        and isinstance(incoming.get("updatedAt"), str)
        and old["updatedAt"] > incoming["updatedAt"]
    ):
        return copy.deepcopy(old)
    if incoming.get("error") and not _collection(incoming):
        return copy.deepcopy(old or incoming)
    result = copy.deepcopy(old)
    for key, value in incoming.items():
        if key == "error" and value and old.get("error") is None:
            result.setdefault("error", value)
            continue
        result[key] = merge_board_snapshot(old.get(key), value)
    return result


def _asset_logo(domain: Any) -> str:
    value = str(domain or "").strip().lower()
    return f"/api/assets/logo?domain={quote(value, safe='')}" if value else ""


def _asset_image(url: Any) -> str:
    value = str(url or "").strip()
    return f"/api/assets/image?url={quote(value, safe='')}" if value else ""


@lru_cache(maxsize=8)
def _read_cached(path: str, modified_ns: int) -> dict[str, Any]:
    del modified_ns
    with Path(path).open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise BoardError(f"board snapshot is not an object: {path}")
    return payload


def _snapshot_candidates(kind: str, settings: Settings) -> list[Path]:
    filename = SNAPSHOT_FILES[kind]
    paths: list[Path] = []
    override = os.getenv("BOARD_SNAPSHOT_DIR", "").strip()
    if override:
        paths.append(Path(override) / filename)
    paths.extend((settings.data_dir / "boards" / filename, PACKAGED_SNAPSHOTS / filename))
    return paths


def _read_snapshot(kind: str, settings: Settings) -> dict[str, Any]:
    tried: list[str] = []
    for path in _snapshot_candidates(kind, settings):
        tried.append(str(path))
        try:
            stat = path.stat()
        except OSError:
            continue
        return copy.deepcopy(_read_cached(str(path), stat.st_mtime_ns))
    raise BoardError(f"no snapshot for {kind}: {', '.join(tried)}")


def _read_upstream(kind: str) -> dict[str, Any] | None:
    base = os.getenv("BOARD_API_BASE", "").strip().rstrip("/")
    if not base:
        return None
    url = base + UPSTREAM_PATHS[kind]
    headers = {
        "Accept": "application/json",
        "User-Agent": "DiscoveryOneBoard/0.1",
        "Cache-Control": "no-cache",
    }
    token = os.getenv("BOARD_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    timeout = max(1, min(int(os.getenv("BOARD_API_TIMEOUT", "8")), 30))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_UPSTREAM_BYTES + 1)
            if len(payload) > MAX_UPSTREAM_BYTES:
                raise BoardError(f"upstream board exceeds {MAX_UPSTREAM_BYTES} bytes")
        value = json.loads(payload)
        if not isinstance(value, dict):
            raise BoardError("upstream board is not an object")
        return value
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, BoardError) as exc:
        log.warning("board upstream failed for %s: %s", kind, exc)
        return None


def _decorate_dashboard(payload: dict[str, Any], settings: Settings) -> None:
    leaderboard = payload.get("leaderboard") or {}
    groups = [leaderboard, *(leaderboard.get("buckets") or [])]
    for group in groups:
        for model in group.get("models") or []:
            if not isinstance(model, dict):
                continue
            if model.get("logoDomain"):
                model["logoSrc"] = _asset_logo(model["logoDomain"])
            if model.get("coding") is None:
                model["coding"] = CODING_INDEX.get(str(model.get("url") or ""))

    sections = (payload.get("hfTrending") or {}).get("sections") or []
    for section in sections:
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            item["logoSrc"] = _asset_logo(item.get("logoDomain") or DEFAULT_BOARD_LOGO)


def _decorate_industry(payload: dict[str, Any]) -> None:
    github = payload.get("github") or {}
    for period in github.get("periods") or []:
        for repo in period.get("rows") or []:
            if not isinstance(repo, dict):
                continue
            if repo.get("avatarUrl"):
                repo["avatarSrc"] = _asset_image(repo["avatarUrl"])
            else:
                repo["logoSrc"] = _asset_logo("github.com")

    for benchmark in payload.get("benchmarks") or []:
        for row in benchmark.get("rows") or []:
            if not isinstance(row, dict):
                continue
            org = str(row.get("modelId") or "").split("/")[0].lower()
            domain = BENCHMARK_ORG_DOMAINS.get(org)
            if domain:
                row["logoSrc"] = _asset_logo(domain)

    for section in (payload.get("hfNew") or {}).get("periods") or []:
        for period in section.get("periods") or []:
            for item in period.get("items") or []:
                if not isinstance(item, dict):
                    continue
                item["logoSrc"] = _asset_logo(item.get("logoDomain") or DEFAULT_BOARD_LOGO)

    funding_logos = _funding_logos()
    for item in (payload.get("funding") or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        source = funding_logos.get(str(item.get("profileUrl") or "")) or item.get(
            "logoUrl"
        )
        if source:
            item["logoSrc"] = _asset_image(source)
        elif item.get("website"):
            host = urlparse(str(item["website"])).hostname
            if host:
                item["logoSrc"] = _asset_logo(host)


# benchmark lists the pipeline fetches from Hugging Face; a baked copy of one
# of these is replaced by the live copy rather than shown next to it
LIVE_BENCHMARK_KEYS = {"swe", "hle"}


def _is_live_benchmark(row: dict[str, Any]) -> bool:
    return str(row.get("key") or "") in LIVE_BENCHMARK_KEYS


def _live_blocks(payload: dict[str, Any]) -> dict[str, Any]:
    """The blocks the collection pipeline refreshes into board.json.

    The packaged ``*-latest.json`` snapshots are baked at release time and never
    change afterwards. The worker rewrites ``board.json`` every run, so its
    benchmark lists are the ones that follow the sources. A block is only taken
    when it actually has rows: an upstream outage must not blank the snapshot.
    """
    taken: dict[str, Any] = {}
    livebench = payload.get("livebench") or {}
    if livebench.get("rows"):
        taken["livebench"] = livebench
    leaderboard = payload.get("leaderboard") or {}
    if leaderboard.get("models"):
        taken["leaderboard"] = leaderboard
    benchmarks = [row for row in payload.get("benchmarks") or [] if row.get("rows")]
    if benchmarks:
        taken["benchmarks"] = benchmarks
    github = payload.get("github") or {}
    if any(period.get("rows") for period in github.get("periods") or []):
        taken["github"] = github
    products = payload.get("products") or {}
    if products.get("products"):
        taken["products"] = products
    return taken


def _read_live_board(settings: Settings) -> dict[str, Any] | None:
    """board.json next to the app, i.e. what the worker last wrote."""
    from .databoard import load_board

    try:
        board = load_board(settings)
    except (OSError, ValueError):
        return None
    return board if isinstance(board, dict) else None


def decorate_board(kind: str, payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    if kind not in BOARD_KINDS:
        raise BoardError(f"unknown board: {kind}")
    value = copy.deepcopy(payload)
    live = _read_live_board(settings)
    live_blocks = _live_blocks(live or {})
    if kind == "industry":
        # live blocks replace their baked counterparts so the 榜单 page follows
        # the pipeline; anything the pipeline does not collect stays as baked
        for key in ("livebench", "benchmarks", "github"):
            block = live_blocks.get(key)
            if not block:
                continue
            if key == "benchmarks":
                merged = [row for row in value.get("benchmarks") or [] if not _is_live_benchmark(row)]
                value["benchmarks"] = merged + block
            else:
                value[key] = copy.deepcopy(block)
    if kind == "software":
        # The software board becomes the three live lists. The old weekly list
        # was reviewed by hand and nothing here can regenerate it, so it is not
        # kept beside the new one. The board's own explanatory fields survive.
        block = live_blocks.get("products")
        if block:
            value["products"] = copy.deepcopy(block["products"])
            value["groups"] = copy.deepcopy(block.get("groups") or [])
            value["sourceWeek"] = ""
            value["primarySource"] = {
                "name": block.get("source") or "",
                "url": block.get("sourceUrl") or "",
                "label": "实时采集",
            }
            value["generatedAt"] = block.get("generatedAt") or value.get("generatedAt")
            value["dataStore"] = "live"
            value["updateCadence"] = {"schedule": "随采集任务刷新", "frequency": "every 4 hours"}
            value["methodology"] = {
                "ordering": "三栏分别按发布时间、星标数、点赞数排列，各栏互不比较。",
                "discoveryRule": "来自公开来源的自动采集，未经人工审核：Product Hunt 的 AI 分类、GitHub 上带 ai 主题的新建仓库、Hugging Face 的热门在线应用。",
            }
            value["error"] = block.get("error") or ""
        else:
            # no live list yet: say when the baked one was made instead of
            # letting it read as current
            value["stale"] = True
    if kind == "hardware":
        # nothing public lists AI hardware, so this board stays the packaged
        # snapshot and the page is told how old it is
        value["stale"] = True
    if kind == "dashboard":
        # the AA list the pipeline fetched today replaces the baked copy, but
        # only once it has the same shape the baked one does (its two buckets
        # come from separate pages and are not collected here)
        board_leaderboard = live_blocks.get("leaderboard")
        baked = value.get("leaderboard") or {}
        if board_leaderboard and (baked.get("models") or board_leaderboard.get("models")):
            value["leaderboard"] = {
                **baked,
                **copy.deepcopy(board_leaderboard),
                "buckets": baked.get("buckets") or [],
            }
    if kind == "dashboard":
        _decorate_dashboard(value, settings)
    elif kind == "industry":
        _decorate_industry(value)
    elif kind == "software":
        for product in value.get("products") or []:
            if isinstance(product, dict):
                source = product.get("logo") or (product.get("productHunt") or {}).get("logo")
                if source:
                    product["imageSrc"] = _asset_image(source)
    elif kind == "hardware":
        for product in value.get("products") or []:
            if isinstance(product, dict) and product.get("image"):
                product["imageSrc"] = _asset_image(product["image"])
    return value


def get_board(kind: str, settings: Settings) -> dict[str, Any]:
    if kind not in BOARD_KINDS:
        raise BoardError(f"unknown board: {kind}")
    snapshot = _read_snapshot(kind, settings)
    upstream = _read_upstream(kind)
    payload = merge_board_snapshot(snapshot, upstream) if upstream is not None else snapshot
    return decorate_board(kind, payload, settings)
