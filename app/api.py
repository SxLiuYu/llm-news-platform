"""REST API (FastAPI) plus the HTTP MCP endpoint."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__, arena, model_settings, translation_cache
from .assets import AssetError, get_image, get_logo
from .boards import BoardError, get_board
from .channels import recompute_channels
from .config import Settings, get_settings
from .databoard import load_board
from .db import Database, init_database
from .fetch import FetchError, validate_url
from .glossary import hf_task_zh
from .mcp_server import handle_payload
from .onboarding import OnboardingError, ProbeError, probe, run_trial, save_candidate
from .onboarding.agent import record_probe
from .pipeline.seed import seed_if_empty
from .query import (
    content_type_label_zh,
    get_channel,
    get_signal,
    latest_brief,
    list_briefs,
    list_channels,
    list_sources,
    search_signals,
    stats,
)
from .reader.platforms import clean_summary
from .robots import cache_stats as robots_cache_stats
from .taxonomy import load_taxonomy, taxonomy_summary, topic_label_zh
from .util import load_json, truncate

log = logging.getLogger("api")


def _task_zh(task: str | None) -> str:
    """Chinese label for a Hugging Face pipeline tag; model names stay as-is."""
    key = str(task or "").strip()
    if not key:
        return "新模型"
    return hf_task_zh(key) or key


# Board cards show one or two lines; keep payloads small and drop one-liner
# navigation leftovers ("最新", "Read more") that are not real summaries.
SUMMARY_MAX_CHARS = 600
SUMMARY_MIN_CHARS = 8


def _entry_summary(raw: Any) -> str:
    """Feed-cleaned summary snippet; empty when the feed has none (never invented)."""
    text = truncate(clean_summary(str(raw or "")), SUMMARY_MAX_CHARS)
    return text if len(text) >= SUMMARY_MIN_CHARS else ""


HF_INTRO_MAX_CHARS = 240
HF_INTRO_MIN_CHARS = 20


def _clean_readme_paragraph(text: str, limit: int = HF_INTRO_MAX_CHARS) -> str:
    """Strip markdown decoration from one README paragraph and bound its length."""
    plain = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    plain = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", plain)
    plain = plain.replace("**", "").replace("`", "")
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) < HF_INTRO_MIN_CHARS:
        return ""
    if len(re.findall(r"[A-Za-z\u4e00-\u9fff]", plain)) < HF_INTRO_MIN_CHARS:
        return ""
    return truncate(plain, limit)


def _readme_intro(markdown: str, limit: int = HF_INTRO_MAX_CHARS) -> str:
    """First prose paragraph of a model card README, as plain text.

    Model cards open with YAML front matter, HTML blocks, badges, a title and
    sometimes a table of links; none of that is an introduction. Skip those
    lines and return the first paragraph that reads like a sentence.
    """
    text = (markdown or "").lstrip("\ufeff")
    front = re.match(r"\A---\s*\n.*?\n---\s*(?:\n|\Z)", text, re.S)
    if front:
        text = text[front.end() :]
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    skip_prefixes = ("#", "<", "!", "|", ">", "```", "---", "***", "===", "- ", "* ", "+ ", "[!")
    paragraph: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.match(r"^\d+\.\s", line):
            if paragraph:
                intro = _clean_readme_paragraph(" ".join(paragraph), limit)
                if intro:
                    return intro
                paragraph = []
            continue
        if line.startswith(skip_prefixes):
            if paragraph:
                intro = _clean_readme_paragraph(" ".join(paragraph), limit)
                if intro:
                    return intro
                paragraph = []
            continue
        paragraph.append(line)
    if paragraph:
        return _clean_readme_paragraph(" ".join(paragraph), limit)
    return ""


# repo -> (expires_at, intro): model cards change rarely, so a 6 h TTL keeps
# the timeline fast; an empty result (no README / no prose) is retried after
# 10 min instead of hammering HF on every page load.
_HF_DESC_CACHE: dict[str, tuple[float, str]] = {}
_HF_DESC_TTL = 6 * 3600
_HF_DESC_RETRY = 600
_HF_DESC_MAX = 256
_HF_DESC_LOCK = threading.Lock()


def _hf_readme_intro(repo: str, *, now: float | None = None) -> str:
    """First prose paragraph of a model card README, cached per repo."""
    now = time.time() if now is None else now
    with _HF_DESC_LOCK:
        cached = _HF_DESC_CACHE.get(repo)
        if cached and now < cached[0]:
            return cached[1]
    endpoint = (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
    request = urllib.request.Request(
        f"{endpoint}/{repo}/raw/main/README.md",
        headers={"User-Agent": "Discovery-One/1.0"},
    )
    intro = ""
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            intro = _readme_intro(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.debug("HF README unavailable for %s: %s", repo, exc)
    with _HF_DESC_LOCK:
        if len(_HF_DESC_CACHE) >= _HF_DESC_MAX and repo not in _HF_DESC_CACHE:
            oldest = min(_HF_DESC_CACHE, key=lambda key: _HF_DESC_CACHE[key][0])
            _HF_DESC_CACHE.pop(oldest, None)
        _HF_DESC_CACHE[repo] = (now + (_HF_DESC_TTL if intro else _HF_DESC_RETRY), intro)
    return intro


def _fill_hf_intros(entries: list[dict[str, Any]]) -> None:
    """Attach a README intro to HF entries, fetched in parallel on cache misses."""
    if not entries:
        return
    repos = [str(entry.get("title") or "") for entry in entries]
    workers = min(8, len(entries))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        intros = list(pool.map(_hf_readme_intro, repos))
    for entry, intro in zip(entries, intros, strict=True):
        entry["summary"] = intro


def _topics_zh(raw: Any) -> list[dict[str, Any]]:
    """Stored topics with the Chinese display label the boards render."""
    topics = load_json(raw, [])
    if not isinstance(topics, list):
        return []
    out: list[dict[str, Any]] = []
    for topic in topics:
        if not isinstance(topic, dict) or not topic.get("id"):
            continue
        item = dict(topic)
        item["label_zh"] = topic_label_zh(str(topic["id"]), topic.get("label"))
        out.append(item)
    return out


class ProbeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class TrialRequest(BaseModel):
    candidate: dict[str, Any]


class SaveRequest(BaseModel):
    candidate: dict[str, Any]
    name: str | None = None
    tier: str = "community"
    confirm_license: bool = False
    enabled: bool = False


class ModelSettingsBody(BaseModel):
    provider: str = ""
    base_url: str = ""
    model: str = ""
    # omitted keeps the stored key (so the page can edit the rest without it)
    api_key: str | None = None


class EnabledBody(BaseModel):
    enabled: bool


class PlatformBody(BaseModel):
    # one of the snapshot's platform groups, or null/"" to go back to the automatic guess
    platform: str | None = None


class SourcesBulkBody(BaseModel):
    enabled: bool
    source_ids: list[str] = Field(default_factory=list)
    platform: str | None = None


class DependenciesBody(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class DeliveryConfigBody(BaseModel):
    enabled: bool | None = None
    # secret fields left empty keep the stored value
    config: dict[str, Any] = Field(default_factory=dict)


class ArenaChatBody(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=8000)
    temperature: float = 0.7
    max_tokens: int = Field(default=1024, ge=16, le=4096)


class ArenaBattleBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    model_a: str = Field(min_length=1, max_length=200)
    model_b: str = Field(min_length=1, max_length=200)
    temperature: float = 0.7
    max_tokens: int = Field(default=1024, ge=16, le=4096)


class ArenaVoteBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    model_x: str = Field(min_length=1, max_length=200)
    model_y: str = Field(min_length=1, max_length=200)
    winner: str = Field(pattern="^(x|y|tie)$")


def _ensure_memberships(db: Database, settings: Settings) -> None:
    signals = db.query_one("SELECT COUNT(*) AS n FROM signals")
    entries = db.query_one("SELECT COUNT(*) AS n FROM channel_entries")
    if signals and int(signals["n"]) > 0 and (not entries or int(entries["n"]) == 0):
        recompute_channels(db)


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    return host in {"127.0.0.1", "::1", "localhost"} or host.startswith("::ffff:127.")


def mcp_openapi(tools: list[dict[str, Any]]) -> dict[str, Any]:
    """OpenAPI 3 fragment describing the MCP tools, derived from tool_definitions().

    Each MCP tool becomes one path carrying its JSON-RPC request body, so a
    client generator or the docs page can show the same list the server serves.
    Built from the tool list rather than a hand-written copy, so adding a tool
    cannot leave the spec behind.
    """
    paths: dict[str, Any] = {}
    for tool in tools:
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        paths[f"/mcp/tools/{name}"] = {
            "post": {
                "tags": ["MCP"],
                "summary": name,
                "description": str(tool.get("description") or ""),
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "jsonrpc": {"type": "string", "enum": ["2.0"]},
                                    "id": {},
                                    "method": {"type": "string", "enum": ["tools/call"]},
                                    "params": {
                                        "type": "object",
                                        "properties": {
                                            "name": {"type": "string", "enum": [name]},
                                            "arguments": schema,
                                        },
                                        "required": ["name"],
                                    },
                                },
                                "required": ["jsonrpc", "method", "params"],
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "JSON-RPC result"}},
                "x-mcp-tool": name,
            }
        }
    return paths


def _ts_type(schema: Any) -> str:
    """Translate the small JSON Schema subset our MCP tools use into TypeScript."""
    if not isinstance(schema, dict):
        return "unknown"
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        return " | ".join(json.dumps(value) for value in enum)
    kind = schema.get("type")
    if kind == "string":
        return "string"
    if kind in {"integer", "number"}:
        return "number"
    if kind == "boolean":
        return "boolean"
    if kind == "array":
        return f"Array<{_ts_type(schema.get('items') or {})}>"
    if kind == "object":
        props = schema.get("properties") or {}
        if not props:
            return "Record<string, unknown>"
        required = set(schema.get("required") or [])
        fields = []
        for key, value in props.items():
            optional = "" if key in required else "?"
            fields.append(f"{json.dumps(key)}{optional}: {_ts_type(value)}")
        return "{ " + "; ".join(fields) + " }"
    return "unknown"


def mcp_typescript(tools: list[dict[str, Any]]) -> str:
    """TypeScript declarations for the MCP tools, derived from tool_definitions().

    Same single source as ``mcp_openapi()``, so the frontend can import typed
    tool names and arguments without a hand-written copy going stale.
    """
    names: list[str] = []
    arguments: list[str] = []
    for tool in tools:
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        names.append(name)
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        arguments.append(f"  {json.dumps(name)}: {_ts_type(schema)};")
    lines = [
        "// Generated from app.mcp_server.tool_definitions() by scripts/gen-mcp-types.py.",
        "// Do not edit by hand; run `python scripts/gen-mcp-types.py` after changing a tool.",
        "",
        "export type McpToolName = " + " | ".join(json.dumps(name) for name in names) + ";",
        "",
        "export interface McpToolArguments {",
        *arguments,
        "}",
        "",
        "export interface McpToolDefinition {",
        "  name: McpToolName;",
        "  description: string;",
        "  inputSchema: Record<string, unknown>;",
        "}",
        "",
        "export type McpToolCall = {",
        "  [K in McpToolName]: {",
        '    jsonrpc: "2.0";',
        "    id: string | number;",
        '    method: "tools/call";',
        "    params: { name: K; arguments: McpToolArguments[K] };",
        "  };",
        "}[McpToolName];",
        "",
    ]
    return "\n".join(lines)


def _install_openapi(app: Any, tools: list[dict[str, Any]]) -> None:
    """Serve /openapi.json with one extra path per MCP tool.

    Wraps FastAPI's own schema builder instead of reading or writing its
    private ``openapi_schema`` cache. Each call returns a fresh mapping, so
    repeated requests cannot accumulate duplicate updates.
    """
    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema = base_openapi()
        paths = {**schema.get("paths", {}), **mcp_openapi(tools)}
        return {**schema, "paths": paths}

    app.openapi = openapi


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    admin_token = settings.admin_token
    auto_admin = False
    if settings.auto_admin_token and settings.demo_mode and not admin_token:
        from .admin_token import load_or_create

        admin_token = load_or_create(settings)
        auto_admin = bool(admin_token)
    db = database or init_database(settings)
    if database is None and settings.demo_mode:
        if seed_if_empty(db, settings):
            recompute_channels(db)
        else:
            _ensure_memberships(db, settings)

    app = FastAPI(
        title="Discovery One API",
        version=__version__,
        description=(
            "Read-only signal API with structured filters (channel, region, content type, "
            "topic, entity, time). Titles, summaries and links only. "
            "Write endpoints for source onboarding require ADMIN_TOKEN."
        ),
    )
    app.state.db = db
    app.state.settings = settings
    from .mcp_server import tool_definitions as _tool_definitions

    _install_openapi(app, _tool_definitions())

    @app.middleware("http")
    async def _revalidate_html(request: Request, call_next):
        # the workbench shell must never be served from a stale browser cache:
        # a rebuilt site/app changes the asset hashes, but index.html keeps its name
        response = await call_next(request)
        if str(response.headers.get("content-type", "")).startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # the workbench snapshot is megabytes of JSON: compress it so a slow link
    # (or an SSH tunnel) does not dominate the first paint
    from fastapi.middleware.gzip import GZipMiddleware

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    def require_admin(request: Request, authorization: str | None = Header(default=None)) -> None:
        # a local demo install is single-user: writes from the loopback interface
        # skip the token (the token still guards docker/LAN and real deployments)
        if auto_admin and _is_loopback(request.client.host if request.client else None):
            return
        token = admin_token
        if not token:
            raise HTTPException(
                status_code=403,
                detail="admin endpoints are disabled: set ADMIN_TOKEN in .env to enable source onboarding",
            )
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")
        supplied = authorization.split(" ", 1)[1].strip()
        if not hmac.compare_digest(supplied, token):
            raise HTTPException(status_code=401, detail="invalid admin token")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        counts = {}
        for table in ("signals", "sources", "channels", "channel_entries", "briefs"):
            row = db.query_one(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = int(row["n"]) if row else 0
        return {
            "status": "ok",
            "version": __version__,
            "demo_mode": settings.demo_mode,
            "db_backend": db.backend,
            "llm_enabled": model_settings.effective(settings)["enabled"],
            "feishu_enabled": settings.feishu_enabled,
            "webhook_enabled": settings.webhook_enabled,
            "email_enabled": settings.email_enabled,
            "admin_enabled": bool(admin_token),
            "counts": counts,
            "robots_cache": robots_cache_stats(),
        }

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/site-manifest")
    def site_manifest() -> dict[str, list[str]]:
        """List the built workbench files so mirrors can copy the site exactly."""
        files: list[str] = []
        app_dir = settings.site_dir / "app"
        if app_dir.is_dir():
            for path in sorted(app_dir.rglob("*")):
                if path.is_file():
                    files.append(path.relative_to(app_dir).as_posix())
        return {"files": files}

    @app.get("/api/taxonomy")
    def taxonomy() -> dict[str, Any]:
        return taxonomy_summary(load_taxonomy())

    @app.get("/api/subscriptions")
    def subscriptions_state() -> dict[str, Any]:
        from . import subscriptions

        return subscriptions.state(db)

    @app.get("/api/skill/manifest")
    def skill_manifest_view() -> dict[str, Any]:
        from .snapshot import skill_manifest

        return skill_manifest()

    @app.post("/api/sources/bulk", dependencies=[Depends(require_admin)])
    def sources_bulk(body: SourcesBulkBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_sources(
                db, body.enabled, source_ids=body.source_ids or None, platform=body.platform
            )
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sources/{source_id}/toggle", dependencies=[Depends(require_admin)])
    def source_toggle(source_id: str, body: EnabledBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_source(db, source_id, body.enabled)
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sources/{source_id}/platform", dependencies=[Depends(require_admin)])
    def source_platform(source_id: str, body: PlatformBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_platform(db, source_id, body.platform)
        except subscriptions.SubscriptionError as exc:
            row = db.query_one("SELECT source_id FROM sources WHERE source_id=?", (source_id,))
            raise HTTPException(status_code=400 if row else 404, detail=str(exc)) from exc

    @app.post("/api/channels/{channel_id}/subscribe", dependencies=[Depends(require_admin)])
    def channel_subscribe(channel_id: str, body: EnabledBody) -> dict[str, Any]:
        from . import subscriptions

        try:
            return subscriptions.set_channel(db, channel_id, body.enabled)
        except subscriptions.SubscriptionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/delivery")
    def delivery_panel() -> dict[str, Any]:
        from .delivery import panel

        return {"channels": panel.panel_view(db)}

    @app.get("/api/delivery/logs")
    def delivery_logs(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
        from .delivery import panel

        return {"logs": panel.logs(db, limit)}

    @app.post("/api/delivery/push", dependencies=[Depends(require_admin)])
    def delivery_push() -> dict[str, Any]:
        from .delivery import panel

        return {"results": panel.push_enabled(db, settings)}

    @app.post("/api/delivery/{channel}/config", dependencies=[Depends(require_admin)])
    def delivery_save(channel: str, body: DeliveryConfigBody) -> dict[str, Any]:
        from .delivery import panel
        from .delivery.errors import DeliveryError

        try:
            panel.save_config(db, channel, body.enabled, body.config)
        except DeliveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"channels": panel.panel_view(db)}

    @app.post("/api/delivery/{channel}/test", dependencies=[Depends(require_admin)])
    def delivery_test(channel: str) -> dict[str, Any]:
        from .delivery import panel
        from .delivery.errors import DeliveryError

        try:
            return panel.send(db, settings, channel, "test")
        except DeliveryError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/settings/dependencies")
    def dependencies_view() -> dict[str, Any]:
        from . import dependencies

        return dependencies.masked(settings)

    @app.post("/api/settings/dependencies", dependencies=[Depends(require_admin)])
    def dependencies_save(body: DependenciesBody) -> dict[str, Any]:
        from . import dependencies
        from .config import reset_settings_cache

        dependencies.save(settings, body.values)
        reset_settings_cache()
        return dependencies.masked(settings)

    @app.get("/api/settings/model")
    def model_settings_view() -> dict[str, Any]:
        return model_settings.masked(settings)

    @app.post("/api/settings/model", dependencies=[Depends(require_admin)])
    def model_settings_save(body: ModelSettingsBody) -> dict[str, Any]:
        current = model_settings.load(settings)
        key = body.api_key if body.api_key is not None else current.get("api_key", "")
        model_settings.save(
            settings,
            {
                "provider": body.provider,
                "base_url": body.base_url,
                "model": body.model,
                "api_key": key,
            },
        )
        return model_settings.masked(settings)

    @app.post("/api/settings/model/test", dependencies=[Depends(require_admin)])
    def model_settings_test() -> dict[str, Any]:
        from . import llm

        eff = model_settings.effective(settings)
        if not eff["enabled"]:
            raise HTTPException(status_code=400, detail="no model configured")
        parsed = llm.complete_json(
            [
                {"role": "system", "content": 'Reply with JSON {"ok": true}.'},
                {"role": "user", "content": "ping"},
            ],
            settings,
            temperature=0,
            max_tokens=64,
            timeout=30,
        )
        if parsed is None:
            raise HTTPException(status_code=502, detail="model endpoint did not answer")
        return {"ok": True, "model": eff["model"]}

    @app.get("/api/arena/models")
    def arena_models() -> dict[str, Any]:
        eff = model_settings.effective(settings)
        return {
            "enabled": eff["enabled"],
            "base_url": eff["base_url"],
            "models": model_settings.models(settings),
            "lmring_url": settings.arena_lmring_url,
        }

    @app.post("/api/arena/chat", dependencies=[Depends(require_admin)])
    def arena_chat(body: ArenaChatBody) -> dict[str, Any]:
        try:
            return arena.chat_once(
                settings,
                body.model,
                body.prompt,
                temperature=body.temperature,
                max_tokens=body.max_tokens,
            )
        except arena.ArenaError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/arena/battle", dependencies=[Depends(require_admin)])
    def arena_battle(body: ArenaBattleBody) -> dict[str, Any]:
        try:
            return arena.battle(
                settings,
                body.prompt,
                body.model_a,
                body.model_b,
                temperature=body.temperature,
                max_tokens=body.max_tokens,
            )
        except arena.ArenaError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/arena/vote", dependencies=[Depends(require_admin)])
    def arena_vote(body: ArenaVoteBody) -> dict[str, Any]:
        vote_id = arena.record_vote(
            db, body.prompt, body.model_x, body.model_y, body.winner
        )
        return {"vote_id": vote_id}

    @app.get("/api/arena/leaderboard")
    def arena_leaderboard() -> dict[str, Any]:
        row = db.query_one("SELECT COUNT(*) AS n FROM arena_votes")
        return {
            "leaderboard": arena.leaderboard(db),
            "total": int(row["n"]) if row else 0,
        }

    @app.get("/api/channels")
    def channels() -> dict[str, Any]:
        return {"channels": list_channels(db)}

    @app.get("/api/channels/{channel_id}")
    def channel_detail(
        channel_id: str,
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        result = get_channel(db, channel_id, settings=settings, limit=limit, offset=offset)
        if not result:
            raise HTTPException(status_code=404, detail="channel not found")
        return result

    @app.get("/api/signals")
    def signals(
        channel: str | None = None,
        region: str | None = None,
        content_type: str | None = None,
        topic: str | None = None,
        entity: str | None = None,
        q: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        compact: bool = False,
    ) -> dict[str, Any]:
        return search_signals(
            db,
            settings=settings,
            channel=channel,
            region=region,
            content_type=content_type,
            topic=topic,
            entity=entity,
            query=q,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
            compact=compact,
        )

    @app.get("/api/signals/{signal_id}")
    def signal_detail(signal_id: str) -> dict[str, Any]:
        result = get_signal(db, signal_id, settings=settings)
        if not result:
            raise HTTPException(status_code=404, detail="signal not found")
        return result

    @app.get("/api/signals/{signal_id}/view")
    def signal_view(signal_id: str) -> dict[str, Any]:
        from .reader.view import ensure_view

        view = ensure_view(db, settings, signal_id)
        if not view:
            raise HTTPException(status_code=404, detail="signal not found")
        return {"signal_id": signal_id, "view": view}

    @app.get("/api/pipeline/live")
    def pipeline_live() -> dict[str, Any]:
        """Live collection figures read from the environment's MySQL database.

        In dev the production collectors write ``ai_signal_dev`` while the
        workbench serves a baked snapshot; this lets the sidebar's pipeline
        card follow a running job between snapshot rebuilds. Environments
        without ``MYSQL_*`` (or without a collection database) answer
        ``live: false`` and the workbench keeps the snapshot figures.
        """
        import os

        host = os.environ.get("MYSQL_HOST")
        if not host:
            return {"live": False}

        import pymysql

        try:
            conn = pymysql.connect(
                host=host,
                port=int(os.environ.get("MYSQL_PORT") or 3306),
                user=os.environ.get("MYSQL_USER") or "",
                password=os.environ.get("MYSQL_PASSWORD") or "",
                database=os.environ.get("MYSQL_DATABASE") or "",
                cursorclass=pymysql.cursors.DictCursor,
                connect_timeout=3,
                read_timeout=5,
            )
        except Exception as exc:  # noqa: BLE001 - the card must not break the page
            return {"live": False, "error": f"{type(exc).__name__}"}

        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS n, MAX(created_at) AS last, "
                    "COALESCE(SUM(created_at >= CURDATE()), 0) AS today FROM signals"
                )
                sig = cur.fetchone() or {}
                cur.execute("SELECT COUNT(*) AS n FROM sources")
                src = cur.fetchone() or {}
                cur.execute(
                    "SELECT job, period, status, stage, started_at, finished_at, updated_at "
                    "FROM job_runs ORDER BY updated_at DESC LIMIT 3"
                )
                jobs = []
                for row in cur.fetchall():
                    jobs.append(
                        {
                            key: value.isoformat() if hasattr(value, "isoformat") else value
                            for key, value in row.items()
                        }
                    )
        except Exception as exc:  # noqa: BLE001 - same: degrade to snapshot figures
            return {"live": False, "error": f"{type(exc).__name__}"}
        finally:
            conn.close()

        last = sig.get("last")
        return {
            "live": True,
            "signals": int(sig.get("n") or 0),
            "signals_today": int(sig.get("today") or 0),
            "sources": int(src.get("n") or 0),
            "last_write": last.isoformat() if hasattr(last, "isoformat") else last,
            "running": any(str(job.get("status")) == "running" for job in jobs),
            "jobs": jobs,
        }

    @app.get("/api/board")
    def daily_board(date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict[str, Any]:
        """The 日报 board computed from the collection database.

        The baked snapshot's daily board freezes at image build time; in dev the
        collector keeps writing analyzed items into MySQL's 条目表, so the board
        (热点/词云/评分榜) is computed here from a day's collected items. The day
        defaults to the newest one with items. Answers ``live: false`` wherever
        no collection database is configured.
        """
        from .livefeed import daily_board as live_daily_board

        board = live_daily_board(date)
        return board if board is not None else {"live": False}

    @app.get("/api/stats")
    def aggregated(group_by: str = "channel") -> dict[str, Any]:
        try:
            return stats(db, group_by=group_by)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sources")
    def sources() -> dict[str, Any]:
        from .snapshot import _platform

        items = []
        for source in list_sources(db):
            config = source.get("config") or {}
            override = str(config.get("platform") or "").strip()
            unpinned = {**source, "config": {k: v for k, v in config.items() if k != "platform"}}
            items.append(
                {
                    **source,
                    "platform": _platform(source),
                    "platform_auto": _platform(unpinned),
                    "platform_override": override or None,
                }
            )
        return {"sources": items}

    @app.get("/api/briefs")
    def briefs(kind: str | None = None, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {"briefs": list_briefs(db, kind, limit)}

    @app.api_route("/api/briefs/latest", methods=["GET", "HEAD"])
    def brief_latest(request: Request, kind: str = "daily") -> Response:
        row = latest_brief(db, kind)
        if not row:
            raise HTTPException(status_code=404, detail=f"no {kind} brief yet")
        # Additive fields for the 今日要闻 board: the Markdown stays the source
        # of truth, sections/subtitle just save the client from re-parsing it
        # (and attach title_zh from stored analysis / the translation cache).
        subtitle, sections = _brief_sections(str(row.get("markdown") or ""))
        row["subtitle"] = subtitle
        row["sections"] = sections
        return cached_json(row, request)

    @app.api_route("/api/daily", methods=["GET", "HEAD"])
    def daily_latest(request: Request) -> Response:
        row = db.query_one(
            "SELECT day, payload FROM briefs WHERE kind='daily' AND payload IS NOT NULL "
            "ORDER BY day DESC LIMIT 1"
        )
        if not row:
            raise HTTPException(status_code=404, detail="no daily payload yet")
        return cached_json(_enrich_daily(json.loads(row["payload"])), request)

    @app.api_route("/api/daily/{day}", methods=["GET", "HEAD"])
    def daily_by_day(request: Request, day: str) -> Response:
        row = db.query_one(
            "SELECT day, payload FROM briefs WHERE kind='daily' AND day=?",
            (day,),
        )
        if not row or not row.get("payload"):
            raise HTTPException(status_code=404, detail=f"no daily payload for {day}")
        return cached_json(_enrich_daily(json.loads(row["payload"])), request)

    @app.get("/api/stocks")
    def stocks(market: str = Query(default="us", pattern="^(us|cn|hk)$")) -> dict[str, Any]:
        from .stocks import market_quotes

        try:
            return market_quotes(market)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/audio")
    def audio(url: str = Query(min_length=8, max_length=2000)) -> dict[str, Any]:
        from .audio import resolve

        return resolve(url, settings)

    @app.get("/api/boards/{kind}")
    def board_payload(kind: str, request: Request) -> Response:
        try:
            return cached_json(get_board(kind, settings), request)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/products")
    def product_board(request: Request) -> Response:
        try:
            return cached_json(get_board("software", settings), request)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/hardware")
    def hardware_board(request: Request) -> Response:
        try:
            return cached_json(get_board("hardware", settings), request)
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def cached_json(payload: Any, request: Request, ttl: int = 600) -> Response:
        """JSON with an ETag: a client that already holds this payload gets 304.

        This is what keeps the local cache cheap to refresh: unchanged data
        costs one header round trip, and only a changed payload is sent again.
        """
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
        headers = {"ETag": etag, "Cache-Control": f"public, max-age={ttl}"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(content=body, media_type="application/json", headers=headers)

    def cached_asset(payload: bytes, media_type: str) -> Response:
        digest = hashlib.sha256(payload).hexdigest()
        return Response(
            content=payload,
            media_type=media_type,
            headers={
                "Cache-Control": "public, max-age=604800, stale-while-revalidate=86400",
                "ETag": f'"{digest}"',
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            },
        )

    @app.get("/api/assets/logo")
    def logo_asset(domain: str = Query(min_length=3, max_length=253)) -> Response:
        try:
            payload, media_type = get_logo(domain, settings)
        except AssetError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return cached_asset(payload, media_type)

    @app.get("/api/assets/image")
    @app.get("/api/product-media")
    def image_asset(url: str = Query(min_length=8, max_length=2000)) -> Response:
        try:
            payload, media_type = get_image(url, settings)
        except AssetError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return cached_asset(payload, media_type)

    # Compatibility endpoints for older static clients. They now derive from
    # the same real board payloads instead of returning synthetic samples.
    @app.get("/api/insights/models")
    def insights_models() -> dict[str, Any]:
        payload = get_board("dashboard", settings)
        models = (payload.get("leaderboard") or {}).get("models") or []
        return {"models": models}

    @app.get("/api/insights/repos")
    def insights_repos() -> dict[str, Any]:
        payload = get_board("industry", settings)
        periods = (payload.get("github") or {}).get("periods") or []
        repos = periods[0].get("rows", []) if periods else []
        return {"repos": repos}

    @app.get("/api/insights/funding")
    def insights_funding() -> dict[str, Any]:
        payload = get_board("industry", settings)
        return {"events": (payload.get("funding") or {}).get("items") or []}

    @app.get("/api/insights/products")
    def insights_products() -> dict[str, Any]:
        payload = get_board("software", settings)
        return {"products": payload.get("products") or []}

    # Release timeline: model launches found in the signal feed, merged with
    # Hugging Face models that are both new and trending. The signals table
    # carries no model field, so a title only counts when it has a release
    # verb and a model-ish token and no opinion/interview phrasing; otherwise
    # "某总裁呼吁加速立法" and "发布会回顾" slip in.
    _hf_recent_cache: dict[str, Any] = {"at": 0.0, "rows": []}
    zh_cache_path = settings.data_dir / "translate-cache.json"
    google_translate = bool(getattr(settings, "google_translate", True))

    def _fill_text_zh(entries: list[dict[str, Any]], source_key: str, zh_key: str) -> None:
        """Attach ``<field>_zh``: the stored analysis first, then the shared cache.

        Misses come back as the source text and are queued for a background
        translation, so a request never waits on Google and the ETag only moves
        when the cache actually gains Chinese text.
        """
        wanted: list[str] = []
        seen: set[str] = set()
        for entry in entries:
            text = str(entry.get(source_key) or "").strip()
            if not text or str(entry.get(zh_key) or "").strip():
                continue
            if text not in seen:
                seen.add(text)
                wanted.append(text)
        if not wanted:
            return
        translated = translation_cache.translate_cached(
            wanted, path=zh_cache_path, enabled=google_translate
        )
        by_text = dict(zip(wanted, translated, strict=False))
        for entry in entries:
            if str(entry.get(zh_key) or "").strip():
                continue
            text = str(entry.get(source_key) or "").strip()
            entry[zh_key] = (by_text.get(text) or text) if text else ""

    def _fill_title_zh(entries: list[dict[str, Any]]) -> None:
        _fill_text_zh(entries, "title", "title_zh")

    def _fill_summary_zh(entries: list[dict[str, Any]]) -> None:
        _fill_text_zh(entries, "summary", "summary_zh")

    def _titles_zh(titles: list[str]) -> dict[str, str]:
        """Chinese titles from stored analysis first, then the shared cache."""
        wanted = sorted({title for title in titles if title})
        out: dict[str, str] = {}
        for start in range(0, len(wanted), 400):
            chunk = wanted[start : start + 400]
            marks = ",".join("?" for _ in chunk)
            rows = db.query(
                f"SELECT title, analysis FROM signals WHERE title IN ({marks})", tuple(chunk)
            )
            for item in rows:
                analysis = load_json(item.get("analysis"), {})
                zh = str(analysis.get("title_zh") or "").strip() if isinstance(analysis, dict) else ""
                if zh and zh != item["title"]:
                    out[str(item["title"])] = zh
        missing = [title for title in wanted if title not in out]
        if missing:
            translated = translation_cache.translate_cached(
                missing, path=zh_cache_path, enabled=google_translate
            )
            for title, zh in zip(missing, translated, strict=False):
                text = str(zh or "").strip()
                if text and text != title:
                    out[title] = text
        return out

    def _brief_sections(markdown: str) -> tuple[str, list[dict[str, Any]]]:
        """Split a brief's Markdown into subtitle + sections with title_zh.

        The stored Markdown is the source of truth; this only re-groups its
        ``##`` sections and ``- **[title](url)** — source · time`` items so the
        board can show Chinese titles without re-running the brief pipeline.
        """
        subtitle = ""
        sections: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        item: dict[str, Any] | None = None
        for raw in markdown.splitlines():
            line = raw.rstrip()
            if line.startswith("> ") and not subtitle and not sections:
                subtitle = line[2:].strip()
                continue
            if line.startswith("## "):
                current = {"name": line[3:].strip(), "items": []}
                sections.append(current)
                item = None
                continue
            if line.startswith("- **["):
                match = re.match(r"^- \*\*\[(.+?)\]\((.*)\)\*\* — (.*)$", line)
                if match and current is not None:
                    title, url, meta = match.groups()
                    source, _, published = meta.partition(" · ")
                    item = {
                        "title": title.strip(),
                        "url": url.strip(),
                        "source": source.strip(),
                        "published_at": published.strip(),
                        "summary": "",
                    }
                    current["items"].append(item)
                continue
            if current is not None and item is not None and raw.startswith("  ") and line.strip():
                summary = line.strip()
                item["summary"] = f"{item['summary']} {summary}".strip()
                continue
            if not line.strip() or line.startswith("---"):
                item = None
        if sections:
            titles = [entry["title"] for section in sections for entry in section["items"]]
            zh_by_title = _titles_zh(titles)
            entries = [entry for section in sections for entry in section["items"]]
            urls = sorted({entry.get("url") or "" for entry in entries if entry.get("url")})
            row_by_url: dict[str, dict[str, Any]] = {}
            row_by_title: dict[str, dict[str, Any]] = {}
            for start in range(0, len(urls), 300):
                chunk = urls[start : start + 300]
                marks = ",".join("?" for _ in chunk)
                for row in db.query(
                    "SELECT s.signal_id, s.title, s.url, s.source_id, s.published_at, s.summary, "
                    "s.entities, s.topics, s.analysis, src.name AS src_name, src.tier AS src_tier "
                    "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
                    f"WHERE s.url IN ({marks})",
                    tuple(chunk),
                ):
                    item = dict(row)
                    row_by_url[str(item.get("url") or "")] = item
                    row_by_title.setdefault(str(item.get("title") or ""), item)
            for entry in entries:
                entry["title_zh"] = zh_by_title.get(entry["title"]) or entry["title"]
                row = row_by_url.get(str(entry.get("url") or "")) or row_by_title.get(
                    str(entry.get("title") or "")
                )
                if not row:
                    entry["gist_zh"] = entry.get("summary_zh") or entry.get("summary") or ""
                    continue
                analysis = load_json(row.get("analysis"), {})
                if not isinstance(analysis, dict):
                    analysis = {}
                stored_title = str(analysis.get("title_zh") or "").strip()
                if stored_title and stored_title != entry["title"]:
                    entry["title_zh"] = stored_title
                entry["signal_id"] = row.get("signal_id")
                entry["source"] = entry.get("source") or row.get("src_name") or ""
                entry["source_tier"] = row.get("src_tier") or ""
                entry["entities"] = load_json(row.get("entities"), [])
                entry["topics"] = _topics_zh(row.get("topics"))
                points = analysis.get("points_zh")
                entry["points_zh"] = points if isinstance(points, list) else []
                entry["gist_zh"] = (
                    str(analysis.get("gist_zh") or "").strip()
                    or str(analysis.get("summary_zh") or "").strip()
                    or entry.get("summary") or ""
                )
            _fill_summary_zh(entries)
            for entry in entries:
                if not entry.get("gist_zh"):
                    entry["gist_zh"] = entry.get("summary_zh") or entry.get("summary") or ""
            from . import explain as _explain

            for section in sections:
                section["cards"] = _explain.build_event_cards(section["items"])
        return subtitle, sections

    def _enrich_daily(payload: dict[str, Any]) -> dict[str, Any]:
        """Attach signal titles/links and Chinese labels to a daily payload.

        ``hot`` and ``top`` entries only carry signal ids; the board needs a
        title and link to make a card. ``keywords`` already has term_zh, but
        older payloads were built with translation off, so fill misses too.
        """
        hot = payload.get("hot") if isinstance(payload.get("hot"), list) else []
        top = payload.get("top") if isinstance(payload.get("top"), list) else []
        entries = [entry for entry in [*hot, *top] if isinstance(entry, dict)]
        ids = sorted({str(entry.get("id")) for entry in entries if entry.get("id")})
        info: dict[str, dict[str, Any]] = {}
        for start in range(0, len(ids), 400):
            chunk = ids[start : start + 400]
            marks = ",".join("?" for _ in chunk)
            for row in db.query(
                "SELECT s.signal_id, s.title, s.url, s.analysis, src.name AS src_name "
                "FROM signals s LEFT JOIN sources src ON src.source_id = s.source_id "
                f"WHERE s.signal_id IN ({marks})",
                tuple(chunk),
            ):
                info[str(row["signal_id"])] = dict(row)
        if info:
            zh = _titles_zh([str(row.get("title") or "") for row in info.values()])
            for row in info.values():
                row["title_zh"] = zh.get(str(row.get("title") or "")) or str(row.get("title") or "")
        for entry in entries:
            row = info.get(str(entry.get("id")))
            if not row:
                continue
            if not entry.get("title"):
                entry["title"] = row.get("title") or ""
            entry["title_zh"] = row.get("title_zh") or entry.get("title") or ""
            if not entry.get("url"):
                entry["url"] = row.get("url") or ""
            if not entry.get("source"):
                entry["source"] = row.get("src_name") or ""
        keywords = payload.get("keywords") if isinstance(payload.get("keywords"), list) else []
        pending = [
            str(entry.get("term") or "")
            for entry in keywords
            if isinstance(entry, dict)
            and not str(entry.get("term_zh") or "").strip()
            and str(entry.get("term") or "")
            and re.search(r"[A-Za-z]", str(entry.get("term") or ""))
        ]
        if pending:
            translated = translation_cache.translate_cached(
                pending, path=zh_cache_path, enabled=google_translate
            )
            by_term = dict(zip(pending, translated, strict=False))
            for entry in keywords:
                if not isinstance(entry, dict) or str(entry.get("term_zh") or "").strip():
                    continue
                term = str(entry.get("term") or "")
                text = str(by_term.get(term) or "").strip()
                if text and text != term:
                    entry["term_zh"] = text
        return payload

    def _hf_recent_models() -> list[dict[str, Any]]:
        """Top trending HF repos with their creation date (30 min cache).

        HF's createdAt feed is dominated by zero-signal uploads, so the
        trending list filtered by date is the honest way to get releases.
        """
        if time.time() - float(_hf_recent_cache["at"]) < 1800:
            return _hf_recent_cache["rows"]  # type: ignore[return-value]
        endpoint = (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
        fields = ["author", "createdAt", "likes", "downloads", "trendingScore", "pipeline_tag"]
        query = urllib.parse.urlencode(
            [("sort", "trendingScore"), ("direction", "-1"), ("limit", "100")]
            + [("expand[]", field) for field in fields]
        )
        request = urllib.request.Request(
            f"{endpoint}/api/models?{query}",
            headers={"User-Agent": "Discovery-One/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            # HF is slow at times (8-35 s measured); keep serving the last good
            # list rather than an empty board, and retry on the next request
            log.warning("HF recent models unavailable: %s", exc)
            return _hf_recent_cache["rows"]  # type: ignore[return-value]
        rows: list[dict[str, Any]] = []
        for item in data if isinstance(data, list) else []:
            repo = str(item.get("id") or "")
            created = str(item.get("createdAt") or "")
            if not repo or not created:
                continue
            rows.append(
                {
                    "repo": repo,
                    "createdAt": created[:10],
                    "likes": int(item.get("likes") or 0),
                    "downloads": int(item.get("downloads") or 0),
                    "trending": float(item.get("trendingScore") or 0),
                    "task": str(item.get("pipeline_tag") or ""),
                }
            )
        _hf_recent_cache.update(at=time.time(), rows=rows)
        return rows

    def _warm_hf() -> None:
        """Fill the HF cache at startup so the first 模型 / 时间线 open is fast."""
        try:
            _hf_recent_models()
        except Exception:  # noqa: BLE001 - warm-up must never take the API down
            log.warning("HF warm-up failed", exc_info=True)

    threading.Thread(target=_warm_hf, daemon=True).start()

    @app.get("/api/insights/timeline")
    def insights_timeline(
        request: Request,
        days: int = Query(default=60, ge=1, le=365),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> Response:
        release_re = re.compile(
            r"(发布|推出|上线|开源|公布|亮相|登场|is live|goes live|now live|now available|"
            r"open.?sourc|release|launch|introduc|unveil|announc|ships?)",
            re.I,
        )
        model_re = re.compile(
            r"(模型|大模型|LLM|(?<![A-Za-z0-9])"
            r"(?:GPT|Claude|Gemini|GLM|Kimi|Qwen|DeepSeek|Llama|Mistral|Grok|MiMo|MiniMax|"
            r"Sora|Veo|MedGemma|Gemma|Phi|Seedance|Seedream|Wan|Opus|Sonnet|Haiku|o[1-9])"
            r"(?![A-Za-z0-9]))",
            re.I,
        )
        noise_re = re.compile(
            r"([？?]|如何|为何|为什么|是否|会不会|解读|盘点|综述|榜单|排行|评测|对比|教程|指南|"
            r"呼吁|警告|担忧|认为|表示|称|发布会|财报|股价|融资|裁员|立法|监管|"
            r"复盘|观察|思考|谁在|partnership|explorer|hackathon|kaggle|likely|"
            r"早报|晨报|晚报|夜读|午报|早知道|一周要闻)",
            re.I,
        )
        family_re = re.compile(
            r"(?<![A-Za-z0-9])(GPT|Claude|Gemini|GLM|Kimi|Qwen|DeepSeek|Llama|Mistral|Grok|"
            r"MiMo|MiniMax|Sora|Veo|MedGemma|Gemma|Phi|Seedance|Seedream|ZAYA|Nano Banana|Fable|Opus|"
            r"Sonnet|Haiku)(?![A-Za-z0-9])",
            re.I,
        )
        cutoff = int(time.time()) - days * 86400
        cutoff_date = datetime.fromtimestamp(cutoff, tz=timezone.utc).strftime("%Y-%m-%d")
        rows = db.query(
            """
            SELECT s.title, s.url, s.published_at, s.content_type, s.summary,
                   s.topics, s.analysis, COALESCE(src.name, s.source_id) AS source
            FROM signals s
            LEFT JOIN sources src ON src.source_id = s.source_id
            WHERE s.published_at >= ?
            ORDER BY s.published_at DESC
            LIMIT 1200
            """,
            (cutoff,),
        )
        items: list[dict[str, Any]] = []
        seen_days: dict[str, list[int]] = {}
        # oldest first: the earliest story of a launch is the announcement,
        # the later ones are coverage
        for row in reversed(rows):
            title = str(row.get("title") or "").strip()
            if not title or noise_re.search(title):
                continue
            if not release_re.search(title) or not model_re.search(title):
                continue
            stamp = int(row["published_at"])
            # a few feeds hand in milliseconds; seconds stay as-is
            if stamp > 10_000_000_000:
                stamp //= 1000
            date = datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d")
            family = family_re.search(title)
            # Several outlets cover one launch, and the official post usually
            # lands a day or two before the coverage. Key on model family plus
            # its version, then drop any later story within a week of the
            # earliest one, so the timeline reads as events, not articles.
            if family:
                version = re.search(r"\d+(?:\.\d+)?", title[family.end() : family.end() + 16])
                key = f"{family.group(1).lower()}:{version.group(0) if version else date}"
            else:
                key = re.sub(r"[\W_]+", "", title.lower())[:48]
            day = int(datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            if any(abs(day - other) <= 7 * 86400 for other in seen_days.get(key, ())):
                continue
            seen_days.setdefault(key, []).append(day)
            analysis = load_json(row.get("analysis"), {})
            if not isinstance(analysis, dict):
                analysis = {}
            stored_zh = str(analysis.get("title_zh") or "").strip()
            summary = _entry_summary(row.get("summary"))
            stored_gist_zh = str(analysis.get("gist_zh") or "").strip()
            stored_summary_zh = (
                stored_gist_zh or str(analysis.get("summary_zh") or "").strip()
            )
            content_type = str(row.get("content_type") or "article")
            items.append(
                {
                    "date": date,
                    "title": title,
                    "title_zh": stored_zh,
                    "summary": summary,
                    "summary_zh": truncate(stored_summary_zh, SUMMARY_MAX_CHARS) if stored_summary_zh else "",
                    "gist_zh": truncate(stored_gist_zh, SUMMARY_MAX_CHARS) if stored_gist_zh else "",
                    "url": row.get("url") or "",
                    "source": row.get("source") or "",
                    "kind": "news",
                    "detail": "",
                    "content_type": content_type,
                    "content_type_label": content_type_label_zh(content_type),
                    "topics": _topics_zh(row.get("topics")),
                }
            )
        try:
            hf_rows = _hf_recent_models()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            log.warning("HF recent models unavailable: %s", exc)
            hf_rows = []
        # Quantisations, merges and finetunes inherit the base model's likes,
        # so they drown out actual releases; keep first-party repos only.
        derivative_re = re.compile(
            r"(gguf|awq|gptq|exl2|bnb|qlora|lora|abliterated|uncensored|heretic|distill|"
            r"comfy|quant|basalt|strata|unbound|dealign|gsq|rco|mtp|fp8|fp16|bf16|swift)",
            re.I,
        )
        hf_items: list[dict[str, Any]] = []
        for item in hf_rows:
            created = item.get("createdAt") or ""
            repo = str(item.get("repo") or "")
            if created < cutoff_date or int(item.get("likes") or 0) < 100:
                continue
            if derivative_re.search(repo):
                continue
            hf_items.append(
                {
                    "date": created,
                    "title": repo,
                    "url": f"https://huggingface.co/{repo}",
                    "source": "Hugging Face",
                    "kind": "hf",
                    "detail": (
                        f"{_task_zh(item.get('task'))} · ♥ {item.get('likes')}"
                        f" · ↓ {item.get('downloads')}"
                    ),
                }
            )
        # at most two HF releases per day, otherwise one busy day fills the list
        per_day: dict[str, int] = {}
        picked: list[dict[str, Any]] = []
        for item in sorted(hf_items, key=lambda it: it["date"], reverse=True):
            if per_day.get(item["date"], 0) >= 2:
                continue
            per_day[item["date"]] = per_day.get(item["date"], 0) + 1
            picked.append(item)
            if len(picked) >= 30:
                break
        items.extend(picked)
        board = load_board(settings) or {}
        items.sort(key=lambda it: (it.get("date") or "", it.get("kind") != "hf"), reverse=True)
        top = items[:limit]
        _fill_hf_intros([item for item in top if item["kind"] == "hf"])
        # HF entries are repository names and stay as published; news headlines
        # get a Chinese title while the original remains in ``title``
        news_top = [item for item in top if item["kind"] == "news"]
        _fill_title_zh(news_top)
        _fill_summary_zh(news_top)
        return cached_json(
            {
                "items": top,
                "count": len(items),
                "days": days,
                "limit": limit,
                "generated_at": board.get("generatedAt") or "",
            },
            request,
        )

    # not /api/insights/models: that path is the older AA leaderboard shim
    @app.get("/api/insights/hf-models")
    def insights_hf_models(request: Request, days: int = Query(default=60, ge=1, le=365)) -> Response:
        """Hugging Face's trending models, split into newest releases and hottest.

        The trending list is the only HF feed with signal: the createdAt feed is
        mostly zero-like uploads. Derivative repos (quantisations, merges) are
        dropped from the newest list because they inherit the base model's likes.
        """
        try:
            rows = _hf_recent_models()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            log.warning("HF recent models unavailable: %s", exc)
            rows = []
        derivative_re = re.compile(
            r"(gguf|awq|gptq|exl2|bnb|qlora|lora|abliterated|uncensored|heretic|distill|"
            r"comfy|quant|basalt|strata|unbound|dealign|gsq|rco|mtp|fp8|fp16|bf16|swift)",
            re.I,
        )
        cutoff_date = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).strftime("%Y-%m-%d")

        def entry(row: dict[str, Any]) -> dict[str, Any]:
            repo = str(row.get("repo") or "")
            return {
                "repo": repo,
                "name": repo.split("/")[-1],
                "owner": repo.split("/")[0],
                "url": f"https://huggingface.co/{repo}",
                "createdAt": row.get("createdAt") or "",
                "likes": row.get("likes") or 0,
                "downloads": row.get("downloads") or 0,
                "trending": row.get("trending") or 0,
                "task": row.get("task") or "",
                "task_zh": _task_zh(row.get("task")),
            }

        fresh = [
            row
            for row in rows
            if (row.get("createdAt") or "") >= cutoff_date
            and not derivative_re.search(str(row.get("repo") or ""))
        ]
        fresh.sort(key=lambda row: (row.get("createdAt") or "", row.get("likes") or 0), reverse=True)
        return cached_json(
            {
                "fresh": [entry(row) for row in fresh[:40]],
                "trending": [entry(row) for row in rows[:20]],
                "days": days,
                "source_url": "https://huggingface.co/models?sort=trending",
                # the cache's own timestamp: stable while the list is unchanged,
                # so the ETag (and the client's copy) only moves on new data
                "generated_at": (
                    datetime.fromtimestamp(float(_hf_recent_cache["at"]), tz=timezone.utc).isoformat(
                        timespec="seconds"
                    )
                    if rows
                    else ""
                ),
            },
            request,
        )

    @app.get("/api/insights/tech")
    def insights_tech(request: Request, limit: int = Query(default=60, ge=1, le=200)) -> Response:
        """Papers and technical articles for the 技术 board.

        paperswithcode task pages come in as content_type='paper' but are not
        papers, so they are dropped by URL. Technical articles are article
        signals whose title carries a technical term; English terms need ASCII
        word boundaries ("fragile" and "leverage" are not RAG), digests and
        event/ad blurbs are dropped, and duplicate titles are counted once.
        """
        tech_re = re.compile(
            r"(训练|推理|微调|量化|蒸馏|架构|框架|算力|芯片|开源|智能体|多模态|"
            r"上下文|注意力|向量|评测|基准|数据集|"
            r"(?<![A-Za-z])(?:GPUs?|MoE|RAG|Transformers?|Agents?|Agentic|"
            r"Benchmarks?|Benchmarking|LLMs?)(?![A-Za-z]))",
            re.I,
        )
        tech_noise_re = re.compile(
            r"(早知道|早报|晨报|晚报|夜读|午报|周报|一周要闻|精选[｜|]|"
            r"报名|招募|购票|门票|优惠券|限时优惠|折扣|抽奖|有奖|招聘|诚聘|内推|"
            r"招商|展位|赞助|webinar|register now|tickets?|coupons?|discount|"
            r"sponsored|hiring)",
            re.I,
        )
        rows = db.query(
            """
            SELECT s.title, s.url, s.published_at, s.content_type, s.summary,
                   s.topics, s.analysis, COALESCE(src.name, s.source_id) AS source
            FROM signals s
            LEFT JOIN sources src ON src.source_id = s.source_id
            WHERE s.content_type IN ('paper', 'article')
              AND s.url NOT LIKE '%paperswithcode%'
            ORDER BY s.published_at DESC
            LIMIT 1500
            """
        )

        def build_entry(row: dict[str, Any]) -> dict[str, Any]:
            stamp = int(row["published_at"])
            if stamp > 10_000_000_000:
                stamp //= 1000
            analysis = load_json(row.get("analysis"), {})
            if not isinstance(analysis, dict):
                analysis = {}
            title = str(row.get("title") or "").strip()
            stored_zh = str(analysis.get("title_zh") or "").strip()
            summary = _entry_summary(row.get("summary"))
            stored_gist_zh = str(analysis.get("gist_zh") or "").strip()
            stored_summary_zh = (
                stored_gist_zh or str(analysis.get("summary_zh") or "").strip()
            )
            content_type = str(row.get("content_type") or "article")
            return {
                "date": datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d"),
                "title": title,
                "title_zh": stored_zh,
                "summary": summary,
                "summary_zh": truncate(stored_summary_zh, SUMMARY_MAX_CHARS) if stored_summary_zh else "",
                "gist_zh": truncate(stored_gist_zh, SUMMARY_MAX_CHARS) if stored_gist_zh else "",
                "url": row.get("url") or "",
                "source": row.get("source") or "",
                "content_type": content_type,
                "content_type_label": content_type_label_zh(content_type),
                "topics": _topics_zh(row.get("topics")),
            }

        papers: list[dict[str, Any]] = []
        articles: list[dict[str, Any]] = []
        paper_total = 0
        article_total = 0
        seen_papers: set[str] = set()
        seen_articles: set[str] = set()
        for row in rows:
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            key = re.sub(r"\s+", " ", title.lower())
            if row.get("content_type") == "paper":
                if key in seen_papers:
                    continue
                seen_papers.add(key)
                paper_total += 1
                if len(papers) < limit:
                    papers.append(build_entry(row))
            elif tech_re.search(title) and not tech_noise_re.search(title):
                if re.fullmatch(r"[A-Za-z0-9_.-]+\s*/\s*[A-Za-z0-9_.-]+", title):
                    continue
                if key in seen_articles:
                    continue
                seen_articles.add(key)
                article_total += 1
                if len(articles) < limit:
                    articles.append(build_entry(row))
        _fill_title_zh(papers + articles)
        _fill_summary_zh(papers + articles)
        return cached_json(
            {
                "papers": papers,
                "articles": articles,
                "totals": {"papers": paper_total, "articles": article_total},
                "limit": limit,
                "generated_at": max(
                    (entry["date"] for entry in papers + articles), default=""
                ),
            },
            request,
        )

    @app.post("/api/onboarding/probe", dependencies=[Depends(require_admin)])
    def onboarding_probe(body: ProbeRequest) -> dict[str, Any]:
        try:
            result = probe(body.url, settings)
        except (ProbeError, FetchError) as exc:
            code = getattr(exc, "code", "probe_failed")
            record_probe(db, body.url, {"error": code, "message": str(exc)}, status="error")
            raise HTTPException(status_code=400, detail={"error": code, "message": str(exc)}) from exc
        except Exception as exc:
            log.exception("probe failed unexpectedly")
            record_probe(db, body.url, {"error": "probe_failed", "message": str(exc)}, status="error")
            raise HTTPException(
                status_code=500,
                detail={"error": "probe_failed", "message": f"{type(exc).__name__}: {exc}"[:300]},
            ) from exc
        record_probe(db, body.url, result)
        return result

    @app.post("/api/onboarding/trial", dependencies=[Depends(require_admin)])
    def onboarding_trial(body: TrialRequest) -> dict[str, Any]:
        try:
            return run_trial(body.candidate, settings)
        except OnboardingError as exc:
            raise HTTPException(status_code=400, detail={"error": exc.code, "message": str(exc)}) from exc

    @app.post("/api/onboarding/sources", dependencies=[Depends(require_admin)])
    def onboarding_save(body: SaveRequest) -> dict[str, Any]:
        try:
            return save_candidate(
                db,
                body.candidate,
                settings,
                name=body.name,
                tier=body.tier,
                confirm_license=body.confirm_license,
                enabled=body.enabled,
            )
        except (OnboardingError, FetchError) as exc:
            code = getattr(exc, "code", "save_failed")
            raise HTTPException(status_code=400, detail={"error": code, "message": str(exc)}) from exc

    async def _mcp_jsonrpc(request: Request, tool: str | None = None) -> Response:
        """Shared handler for POST /mcp and the per-tool /mcp/tools/<name> paths.

        Threat model: both expose the same read-only JSON-RPC surface (no write
        tools, no auth change); the path segment only fills ``params.name`` when
        the caller omitted it. An unknown tool is still rejected by
        ``handle_payload``, not by routing.
        """
        try:
            payload = await request.json()
        except ValueError:
            return JSONResponse(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
                status_code=400,
            )
        if tool is not None and isinstance(payload, dict) and isinstance(payload.get("params"), dict):
            payload["params"].setdefault("name", tool)
        result = handle_payload(payload, db, settings)
        if result is None:
            return Response(status_code=202)
        return JSONResponse(result)

    @app.post("/mcp")
    async def mcp(request: Request) -> Response:
        return await _mcp_jsonrpc(request)

    # The OpenAPI fragment documents one path per MCP tool. They are real
    # endpoints, not just documentation: same JSON-RPC body as /mcp, with the
    # tool name filled in from the path when the caller leaves it out.
    @app.post("/mcp/tools/{tool}", include_in_schema=False)
    async def mcp_tool(tool: str, request: Request) -> Response:
        return await _mcp_jsonrpc(request, tool)

    # Serve the built workbench from the same origin as /api, so its write
    # endpoints work without a proxy (the site dir only hosts the workbench).
    data_cache: dict[str, dict[str, Any]] = {}

    def serve_data(name: str) -> Response:
        """A published data document; a daily upstream wins over the baked file.

        The daily collector (GitHub Pages) publishes the newest snapshot and
        board there, so content updates need no image rebuild.
        """
        import time
        import urllib.error
        import urllib.request

        cached = data_cache.setdefault(name, {"at": 0.0, "data": b""})
        upstream = settings.snapshot_upstream
        if upstream and (time.time() - float(cached["at"]) > 600 or not cached["data"]):
            try:
                request = urllib.request.Request(
                    f"{upstream.rstrip('/')}/data/{name}.json",
                    headers={"User-Agent": settings.fetch_user_agent, "Cache-Control": "no-cache"},
                )
                with urllib.request.urlopen(request, timeout=15) as response:
                    payload = response.read()
                if payload:
                    cached["at"] = time.time()
                    cached["data"] = payload
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                pass
        if cached["data"]:
            return Response(
                content=cached["data"],
                media_type="application/json",
                headers={"Cache-Control": "public, max-age=300"},
            )
        baked = settings.site_dir / "app" / "data" / f"{name}.json"
        if baked.is_file():
            return Response(
                content=baked.read_bytes(),
                media_type="application/json",
                headers={"Cache-Control": "public, max-age=300"},
            )
        raise HTTPException(status_code=404, detail=f"{name} not found")

    live_cache: dict[str, dict[str, Any]] = {}

    @app.get("/data/discovery-one.json")
    @app.get("/app/data/discovery-one.json")
    def snapshot_data(request: Request, static: bool = False) -> Response:
        """The workbench snapshot, with the collection's newest records merged in.

        The baked file freezes at image build time; where the collection
        database is configured (dev), its recent records and the day's brief
        replace the stale feeds, so 平台聚合 and 日报 follow the collection.
        ``?static=1`` additionally bakes reader payloads and market series so
        the mirrored GitHub Pages site behaves like the app without its API.
        """
        import time

        from .livefeed import merge_snapshot

        key = "static" if static else "live"
        entry = live_cache.setdefault(key, {"at": 0.0, "data": b""})
        ttl = 300 if static else 120
        if time.time() - float(entry["at"]) > ttl or not entry["data"]:
            entry["at"] = time.time()
            baked = settings.site_dir / "app" / "data" / "discovery-one.json"
            base = None
            if baked.is_file():
                try:
                    base = json.loads(baked.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    base = None
            merged = merge_snapshot(base, static=static)
            if merged is not None:
                entry["data"] = json.dumps(merged, ensure_ascii=False, separators=(",", ":")).encode()
        if entry["data"]:
            etag = f'"{hashlib.sha256(entry["data"]).hexdigest()[:32]}"'
            headers = {"ETag": etag, "Cache-Control": f"public, max-age={ttl}"}
            if request.headers.get("if-none-match") == etag:
                return Response(status_code=304, headers=headers)
            return Response(content=entry["data"], media_type="application/json", headers=headers)
        return serve_data("discovery-one")

    @app.get("/api/snapshot-meta")
    def snapshot_meta(request: Request) -> Response:
        """The snapshot without its stories, built from the live database.

        Since the menu change no board reads the story list (the reader is
        gone), so the app only needs sources, channels, delivery and counts:
        tens of KB instead of the baked file's megabytes, and fresh.
        """
        import time as _time
        from zoneinfo import ZoneInfo

        from .snapshot import (
            SCHEMA,
            VERSION,
            _channels,
            _delivery,
            _source_groups,
            mcp_tools,
            skill_manifest,
        )

        entry = live_cache.setdefault("meta", {"at": 0.0, "data": b""})
        if _time.time() - float(entry["at"]) > 120 or not entry["data"]:
            now = int(_time.time() * 1000)
            manifest = skill_manifest()
            meta = {
                "schema": SCHEMA,
                "version": VERSION,
                "generated_at": datetime.now(ZoneInfo(settings.tz)).isoformat(timespec="seconds"),
                "snapshot_date": datetime.now(ZoneInfo(settings.tz)).strftime("%Y-%m-%d"),
                "counts": {
                    "signals": int(db.query_one("SELECT COUNT(*) AS n FROM signals")["n"]),
                    "sources": int(db.query_one("SELECT COUNT(*) AS n FROM sources")["n"]),
                    "channels": int(db.query_one("SELECT COUNT(*) AS n FROM channels")["n"]),
                },
                "channels": _channels(db, settings, now, set()),
                "sources": _source_groups(db, settings, now),
                "delivery": _delivery(db, settings),
                "mcp": {"endpoint": "/mcp", "tools": mcp_tools()},
                "skill": {
                    "name": manifest["name"],
                    "version": manifest["version"],
                    "endpoint": manifest["endpoint"],
                    "scopes": manifest["scopes"],
                    "manifest": "/api/skill/manifest",
                },
            }
            entry["data"] = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode()
            entry["at"] = _time.time()
        etag = f'"{hashlib.sha256(entry["data"]).hexdigest()[:32]}"'
        headers = {"ETag": etag, "Cache-Control": "public, max-age=120"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(content=entry["data"], media_type="application/json", headers=headers)

    @app.get("/data/live-view/{record_id}")
    def live_view_data(record_id: str) -> Response:
        """A collected record's reader payload, built from its analysis and full text.

        The merged snapshot carries the live items as cards; the Reader asks
        for this the first time one is opened, so the snapshot itself stays
        small instead of packing every article's body into it.
        """
        from .livefeed import live_view

        view = live_view(record_id)
        if not view:
            raise HTTPException(status_code=404, detail="record not found")
        return Response(
            content=json.dumps({"id": record_id, "view": view}, ensure_ascii=False, separators=(",", ":")),
            media_type="application/json",
            headers={"Cache-Control": "private, max-age=300"},
        )

    @app.get("/data/board.json")
    @app.get("/app/data/board.json")
    @app.get("/api/industry-board")
    def board_data() -> Response:
        return serve_data("board")

    @app.api_route("/rss.xml", methods=["GET", "HEAD"])
    def rss_feed(request: Request, limit: int = Query(default=50, ge=1, le=100)) -> Response:
        from . import rss

        body = rss.build_feed(db, settings, limit=limit, site_url=str(request.base_url).rstrip("/"))
        etag = rss.feed_etag(body)
        headers = {"ETag": etag, "Cache-Control": "public, max-age=600"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type="application/rss+xml; charset=utf-8",
                headers=headers,
            )
        return Response(
            content=body.encode("utf-8"),
            media_type="application/rss+xml; charset=utf-8",
            headers=headers,
        )

    index = settings.site_dir / "app" / "index.html"
    if index.is_file():
        from fastapi.staticfiles import StaticFiles

        @app.get("/")
        def root_index():
            from fastapi.responses import RedirectResponse

            return RedirectResponse(url="/app/", status_code=307)

        @app.get("/app")
        def app_index():
            from fastapi.responses import RedirectResponse

            return RedirectResponse(url="/app/", status_code=307)

        app.mount("/", StaticFiles(directory=str(settings.site_dir), html=True), name="site")

    return app


def run_api(host: str = "127.0.0.1", port: int = 8080, *, settings: Settings | None = None, worker: bool = False) -> None:
    import os
    import threading

    import uvicorn

    settings = settings or get_settings()
    app = create_app(settings)
    in_process = worker or os.environ.get("WORKER_IN_PROCESS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if in_process:
        from .worker import run_loop

        threading.Thread(
            target=run_loop,
            args=(settings,),
            name="pipeline-worker",
            daemon=True,
        ).start()

    uvicorn.run(app, host=host, port=port, log_level="info")


def validate_for_api(url: str, settings: Settings) -> None:
    """Exposed for tests: the same SSRF gate the onboarding endpoints use."""
    validate_url(url, allowed_ports=settings.fetch_allowed_ports)
