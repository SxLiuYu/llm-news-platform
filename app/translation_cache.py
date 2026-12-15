"""Persistent English-to-Chinese cache for board titles and summaries.

The 技术 / 时间线 / 产品 boards read the same English titles and one-line
summaries on every request. Translating them inline would make a response wait
on Google and let a failed call change the payload (and its ETag); a stateless
build would also start from nothing every day. Translations therefore live in
``<data_dir>/translate-cache.json`` keyed by the hash of the normalized source
text: a request answers from the cache right away and queues anything missing
for a background thread. The pipeline fills the same cache before refreshing
the boards, so steady-state requests are pure lookups and never wait on a
translation call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

from . import glossary, gtranslate
from .reader.translate import needs_zh

log = logging.getLogger("zhcache")

# Request paths do not wait on Google by default; the worker fills the cache
# and misses are queued for the background thread. A positive limit lets a
# caller translate one small batch inline instead.
DEFAULT_SYNC_LIMIT = 0
_BACKGROUND_BATCH = 40

_lock = threading.RLock()
_caches: dict[str, dict[str, str]] = {}
_mtimes: dict[str, float] = {}
_pending: dict[str, dict[str, str]] = {}
_threads: dict[str, threading.Thread] = {}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def cache_key(text: str) -> str:
    return hashlib.sha1(normalize(text).encode("utf-8")).hexdigest()


def _read_disk(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(key): value
        for key, value in data.items()
        if isinstance(value, str) and value and not glossary.RESIDUE.search(value)
    }


def _cache(path: Path, *, reload: bool = False) -> dict[str, str]:
    """The cache for ``path``; reloaded whenever another process wrote it."""
    name = str(path)
    with _lock:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = -1.0
        current = _caches.get(name)
        if current is None or reload or _mtimes.get(name) != mtime:
            current = _read_disk(path)
            _caches[name] = current
            _mtimes[name] = mtime
        return current


def _store(path: Path, updates: dict[str, str]) -> None:
    """Merge into the file so two processes sharing it keep both sides."""
    if not updates:
        return
    name = str(path)
    with _lock:
        merged = _read_disk(path)
        merged.update(updates)
        _caches[name] = merged
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(merged, ensure_ascii=False, sort_keys=True), encoding="utf-8")
            os.replace(tmp, path)
            _mtimes[name] = path.stat().st_mtime
        except OSError:
            log.warning("cannot write translation cache %s", path, exc_info=True)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def _translate_batch(path: Path, texts: list[str]) -> dict[str, str]:
    """Translate ``texts`` and store the results; failed entries stay uncached."""
    translated = gtranslate.translate_texts(texts, preserve_terms=True)
    updates: dict[str, str] = {}
    for text, zh in zip(texts, translated, strict=False):
        value = normalize(zh)
        if value and not glossary.RESIDUE.search(value):
            # a source kept verbatim (product names, mixed titles) counts as settled;
            # glossary post rules also repair entries translated by an older build
            updates[cache_key(text)] = normalize(glossary.post_process(text, value))
    if updates:
        _store(path, updates)
    return updates


def _drain(path: Path) -> None:
    name = str(path)
    while True:
        with _lock:
            queue = _pending.get(name) or {}
            batch = dict(list(queue.items())[:_BACKGROUND_BATCH])
            for key in batch:
                queue.pop(key, None)
            if not batch:
                _threads.pop(name, None)
                return
        try:
            _translate_batch(path, list(batch.values()))
        except Exception:  # noqa: BLE001 - a background thread must never die loudly
            log.warning("background translation failed", exc_info=True)
            time.sleep(2)


def _schedule(path: Path, texts: list[str]) -> None:
    if not texts:
        return
    name = str(path)
    with _lock:
        queue = _pending.setdefault(name, {})
        for text in texts:
            queue[cache_key(text)] = text
        thread = _threads.get(name)
        if thread is None or not thread.is_alive():
            thread = threading.Thread(
                target=_drain,
                args=(path,),
                name=f"zhcache-{path.name}",
                daemon=True,
            )
            _threads[name] = thread
            thread.start()


def _resolve(
    texts: list[str],
    *,
    path: Path,
    enabled: bool,
    sync_limit: int,
    background: bool,
) -> list[str]:
    sources = [str(text or "").strip() for text in texts]
    if not enabled or not sources:
        return sources
    cache = _cache(path)
    results: list[str] = []
    misses: list[str] = []
    seen: set[str] = set()
    for text in sources:
        if not text:
            results.append("")
            continue
        hit = cache.get(cache_key(text))
        if hit and glossary.RESIDUE.search(hit):
            hit = ""
        if hit:
            # idempotent post correction so entries written before a glossary
            # rule existed still benefit without rewriting the cache file
            results.append(glossary.post_process(text, hit))
            continue
        results.append(text)
        if needs_zh(text) and text not in seen:
            seen.add(text)
            misses.append(text)
    if not misses:
        return results
    updates: dict[str, str] = {}
    inline = misses[: max(0, sync_limit)]
    if inline:
        try:
            updates = _translate_batch(path, inline)
        except Exception:  # noqa: BLE001 - a failed call leaves the source title
            log.warning("translation failed for %s", path, exc_info=True)
    if updates:
        results = [
            updates.get(cache_key(text), value)
            for text, value in zip(sources, results, strict=False)
        ]
    leftover = [text for text in misses if cache_key(text) not in updates]
    if background and leftover:
        _schedule(path, leftover)
    return results


def translate_cached(
    texts: list[str],
    *,
    path: Path | str,
    enabled: bool = True,
    sync_limit: int = DEFAULT_SYNC_LIMIT,
    background: bool = True,
) -> list[str]:
    """Chinese for each text; unknown or failed entries come back as the source.

    Cache hits return immediately; misses are queued for a background thread
    (up to ``sync_limit`` of them are translated before returning if set).
    """
    return _resolve(
        texts,
        path=Path(path),
        enabled=enabled,
        sync_limit=sync_limit,
        background=background,
    )


def translate_all(
    texts: list[str],
    *,
    path: Path | str,
    enabled: bool = True,
) -> list[str]:
    """Translate every missing entry now (worker / board refresh), no background."""
    return _resolve(
        texts,
        path=Path(path),
        enabled=enabled,
        sync_limit=len(texts),
        background=False,
    )
