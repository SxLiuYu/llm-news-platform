"""robots.txt support shared by onboarding and collection.

`is_allowed` is a small parser for one question: may our bot fetch this path?
`is_allowed_url` adds a cached robots.txt fetch through the SSRF-safe client.

Collection respects robots.txt by default. There is no per-source override:
if a site disallows crawling, it is not a supported source.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from typing import Iterable
from urllib.parse import urlsplit

from .config import Settings
from .fetch import FetchError, safe_get

_CACHE_TTL_SECONDS = 86400
# Bounded LRU cache: a long-running worker that sees many hosts must not grow
# its robots cache without limit.
_CACHE_MAX = 1024
_CACHE: OrderedDict[str, tuple[float, str | None]] = OrderedDict()
# Lookup counters since process start: a high miss rate means the TTL or the
# cache bound is too small for the number of hosts a worker visits. Exposed on
# /api/health so a long-running deployment can watch it without a metrics stack.
#
# Scope: these count CACHED lookups only -- collection, doctor and the save-time
# robots check, which all go through ``is_allowed_url``. Onboarding *probe*
# deliberately reads robots.txt fresh on every run (see ``probe.py``), so those
# fetches are not cached and not counted here.
_STATS = {"hits": 0, "misses": 0, "evictions": 0}


def _cache_get(origin: str, now: float) -> tuple[bool, str | None]:
    entry = _CACHE.get(origin)
    if entry is None:
        _STATS["misses"] += 1
        return False, None
    stamp, text = entry
    if now - stamp >= _CACHE_TTL_SECONDS:
        _CACHE.pop(origin, None)
        _STATS["misses"] += 1
        return False, None
    _CACHE.move_to_end(origin)
    _STATS["hits"] += 1
    return True, text


def _cache_put(origin: str, now: float, text: str | None) -> None:
    _CACHE[origin] = (now, text)
    _CACHE.move_to_end(origin)
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
        _STATS["evictions"] += 1


def _compile(pattern: str) -> re.Pattern[str]:
    if not pattern:
        return re.compile(r"^$")
    escaped = re.escape(pattern).replace(r"\*", ".*")
    if escaped.endswith(r"\$"):
        escaped = escaped[:-2] + "$"
    else:
        escaped += ".*"
    return re.compile("^" + escaped, re.I)


def _matches(rules: Iterable[tuple[str, str]], path: str) -> bool | None:
    best_len = -1
    best_allow: bool | None = None
    for kind, pattern in rules:
        if not pattern:
            continue
        if _compile(pattern).match(path):
            length = len(pattern)
            allow = kind == "allow"
            if length > best_len or (length == best_len and allow):
                best_len = length
                best_allow = allow
    return best_allow


def is_allowed(text: str, user_agent: str, path: str = "/") -> bool:
    groups: dict[str, list[tuple[str, str]]] = {}
    current: list[str] = []
    last_was_user_agent = False
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            agent = value.lower()
            if not last_was_user_agent:
                current = []
            current.append(agent)
            groups.setdefault(agent, [])
            last_was_user_agent = True
        elif key in {"allow", "disallow"} and current:
            for agent in current:
                groups.setdefault(agent, []).append((key, value))
            last_was_user_agent = False
        else:
            last_was_user_agent = False

    ua = (user_agent or "").lower()
    specific = [rules for agent, rules in groups.items() if agent != "*" and agent and agent in ua]
    if specific:
        rules: list[tuple[str, str]] = []
        for group in specific:
            rules.extend(group)
    else:
        rules = groups.get("*", [])
    decision = _matches(rules, path or "/")
    return True if decision is None else decision


def first_disallowed_path(text: str, user_agent: str, path: str = "/") -> str | None:
    return None if is_allowed(text, user_agent, path) else path


def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}", parts.path or "/"


def robots_text(origin: str, settings: Settings) -> str | None:
    """Return robots.txt text, "" when absent, or None when it could not be read."""
    now = time.time()
    found, cached = _cache_get(origin, now)
    if found:
        return cached
    try:
        result = safe_get(
            origin.rstrip("/") + "/robots.txt",
            settings=settings,
            max_bytes=65536,
            accept="text/plain",
        )
        text = result.text if result.status < 400 else ""
    except FetchError:
        text = None
    _cache_put(origin, now, text)
    return text


def is_allowed_url(url: str, settings: Settings, user_agent: str | None = None) -> bool:
    origin, path = _origin(url)
    text = robots_text(origin, settings)
    if text is None:
        # robots.txt unreachable: do not invent a permission problem. The
        # actual fetch will fail on its own if the site is unreachable.
        return True
    token = (user_agent or settings.fetch_user_agent).split("/", 1)[0].lower()
    return is_allowed(text, token, path)


def cache_stats() -> dict[str, int | float]:
    """Cache counters since process start (hits, misses, evictions, size, hit rate).

    ``scope`` names what is measured: the cached path (collection, doctor, the
    save-time robots check), not the onboarding probe, which fetches robots.txt
    fresh on purpose.
    """
    hits, misses = _STATS["hits"], _STATS["misses"]
    lookups = hits + misses
    return {
        "hits": hits,
        "misses": misses,
        "evictions": _STATS["evictions"],
        "entries": len(_CACHE),
        "max_entries": _CACHE_MAX,
        "hit_rate": round(hits / lookups, 4) if lookups else 0.0,
        "scope": "collection",
    }


def reset_stats() -> None:
    """Zero the counters. Tests call this between cases; nothing in the server does."""
    for key in _STATS:
        _STATS[key] = 0


def clear_cache() -> None:
    _CACHE.clear()
