#!/usr/bin/env python3
"""Snapshot the dev API's live boards and mirror their image assets."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

BOARD_ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("dashboard", "/api/boards/dashboard"),
    ("industry", "/api/boards/industry"),
    ("products", "/api/products"),
    ("hardware", "/api/hardware"),
)
FIXED_LOGO_DOMAINS = ("artificialanalysis.ai", "github.com", "huggingface.co")
DOMAIN_RE = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
MEDIA_SUFFIX = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}
MAX_ASSET_BYTES = 5 * 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_LOGOS = REPO_ROOT / "app" / "board_logos"
LOCAL_MEDIA = REPO_ROOT / "app" / "board_media"
LOGO_SUFFIX_MEDIA = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
}


class SnapshotError(RuntimeError):
    """A dev board or board asset could not be snapshotted."""


def _media_type(value: str | None) -> str:
    media = (value or "").split(";", 1)[0].strip().lower()
    if media not in MEDIA_SUFFIX:
        raise SnapshotError(f"unsupported board asset type: {media or 'unknown'}")
    return media


def _logo_ref(domain: str) -> str:
    return f"/api/assets/logo?domain={urllib.parse.quote(domain, safe='')}"


def _query_value(ref: str, key: str) -> str:
    parsed = urllib.parse.urlsplit(ref)
    values = urllib.parse.parse_qs(parsed.query, keep_blank_values=True).get(key, [])
    if len(values) != 1 or not values[0]:
        raise SnapshotError(f"invalid board asset reference: {ref}")
    return values[0]


def normalize_asset_ref(value: str) -> str:
    if value.startswith("/api/assets/logo?"):
        domain = _query_value(value, "domain").strip().lower().rstrip(".")
        if not DOMAIN_RE.fullmatch(domain) or ".." in domain:
            raise SnapshotError(f"invalid logo domain: {domain}")
        return _logo_ref(domain)
    if value.startswith("/api/assets/image?"):
        source = _query_value(value, "url")
        if not source:
            raise SnapshotError("empty image source")
        return f"/api/assets/image?url={urllib.parse.quote(source, safe='')}"
    raise SnapshotError(f"unsupported board asset reference: {value}")


def collect_asset_refs(value: Any) -> set[str]:
    refs: set[str] = set()
    if isinstance(value, dict):
        for child in value.values():
            refs.update(collect_asset_refs(child))
    elif isinstance(value, list):
        for child in value:
            refs.update(collect_asset_refs(child))
    elif isinstance(value, str) and value.startswith("/api/assets/"):
        refs.add(normalize_asset_ref(value))
    return refs


def rewrite_assets(value: Any, paths: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: rewrite_assets(child, paths) for key, child in value.items()}
    if isinstance(value, list):
        return [rewrite_assets(child, paths) for child in value]
    if isinstance(value, str) and value.startswith("/api/assets/"):
        return paths[normalize_asset_ref(value)]
    return value


def fetch_json(base: str, path: str, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        base + path,
        headers={"Accept": "application/json", "User-Agent": "DiscoveryOnePagesSnapshot/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"failed to fetch board {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SnapshotError(f"board payload is not an object: {path}")
    return payload


def fetch_bytes(url: str, timeout: int) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "image/*", "User-Agent": "DiscoveryOnePagesSnapshot/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            media = _media_type(response.headers.get("Content-Type"))
            payload = response.read(MAX_ASSET_BYTES + 1)
    except (OSError, SnapshotError) as exc:
        raise SnapshotError(f"failed to fetch board asset {url}: {exc}") from exc
    if not payload or len(payload) > MAX_ASSET_BYTES:
        raise SnapshotError(f"invalid board asset size: {url}")
    return payload, media


def _local_asset(ref: str) -> tuple[bytes, str] | None:
    if ref.startswith("/api/assets/logo?"):
        domain = _query_value(ref, "domain")
        for suffix, media in LOGO_SUFFIX_MEDIA.items():
            path = LOCAL_LOGOS / f"{domain}{suffix}"
            if path.is_file():
                return path.read_bytes(), media
        return None

    source = _query_value(ref, "url")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    image = LOCAL_MEDIA / f"{digest}.img"
    media_file = LOCAL_MEDIA / f"{digest}.type"
    if not image.is_file() or not media_file.is_file():
        return None
    return image.read_bytes(), _media_type(media_file.read_text(encoding="ascii").strip())


def mirror_asset(ref: str, base: str, site: Path, timeout: int) -> tuple[str, str]:
    try:
        payload, media = fetch_bytes(base + ref, timeout)
    except SnapshotError:
        local = _local_asset(ref)
        if local is None:
            raise
        payload, media = local
    suffix = MEDIA_SUFFIX[media]
    if ref.startswith("/api/assets/logo?"):
        domain = _query_value(ref, "domain")
        relative = Path("assets") / "board-logos" / f"{domain}{suffix}"
    else:
        source = _query_value(ref, "url")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        relative = Path("assets") / "board-media" / f"{digest}{suffix}"
    destination = site / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return relative.as_posix(), "logo" if ref.startswith("/api/assets/logo?") else "image"


def patch_bundled_board_assets(site: Path, paths: dict[str, str]) -> tuple[int, int]:
    """Replace literal dev API asset URLs in the downloaded JavaScript bundles."""

    patched_files = 0
    replacements = 0
    for path in site.rglob("*.js"):
        if not path.is_file():
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        patched = source
        # Longest references first so a prefixed URL cannot match a shorter one.
        for ref, relative in sorted(paths.items(), key=lambda item: len(item[0]), reverse=True):
            count = patched.count(ref)
            if count:
                patched = patched.replace(ref, relative)
                replacements += count
        if patched != source:
            path.write_text(patched, encoding="utf-8")
            patched_files += 1
    return patched_files, replacements


def snapshot_boards(base: str, site: Path, *, workers: int = 12, timeout: int = 180) -> None:
    base = base.rstrip("/")
    payloads = {name: fetch_json(base, path, timeout) for name, path in BOARD_ENDPOINTS}
    refs = {ref for payload in payloads.values() for ref in collect_asset_refs(payload)}
    refs.update(_logo_ref(domain) for domain in FIXED_LOGO_DOMAINS)

    paths: dict[str, str] = {}
    counts: Counter[str] = Counter()
    total_bytes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(mirror_asset, ref, base, site, timeout): ref
            for ref in sorted(refs)
        }
        for future in concurrent.futures.as_completed(futures):
            ref = futures[future]
            try:
                relative, kind = future.result()
            except Exception as exc:
                raise SnapshotError(f"failed to mirror {ref}: {exc}") from exc
            paths[ref] = relative
            counts[kind] += 1
            total_bytes += (site / relative).stat().st_size

    patched_files, patched_refs = patch_bundled_board_assets(site, paths)

    board_dir = site / "data" / "boards"
    board_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in payloads.items():
        destination = board_dir / f"{name}.json"
        destination.write_text(
            json.dumps(rewrite_assets(payload, paths), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    print(
        f"snapshotted {len(payloads)} boards; mirrored "
        f"{counts['logo']} logos and {counts['image']} images ({total_bytes} bytes); "
        f"patched {patched_files} bundles ({patched_refs} asset refs)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="dev site origin")
    parser.add_argument("--site", default="site", help="static site output directory")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    try:
        snapshot_boards(
            args.base.rstrip("/"),
            Path(args.site),
            workers=max(1, args.workers),
            timeout=max(1, args.timeout),
        )
    except SnapshotError as exc:
        print(f"error: {exc}", file=__import__("sys").stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
