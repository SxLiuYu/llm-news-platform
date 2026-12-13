from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from scripts.snapshot_dev_boards import (
    SnapshotError,
    mirror_asset,
    normalize_asset_ref,
    patch_bundled_board_assets,
    snapshot_boards,
)


def test_snapshot_boards_rewrites_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payloads: dict[str, dict[str, Any]] = {
        "dashboard": {
            "generatedAt": "2026-12-13T08:00:00+08:00",
            "models": [
                {"logoSrc": "/api/assets/logo?domain=anthropic.com"},
            ],
        },
        "industry": {
            "generatedAt": "2026-12-13T09:00:00+08:00",
            "images": [
                {"src": "/api/assets/image?url=https%3A%2F%2Fexample.com%2Fa.png"},
            ],
        },
        "products": {"generatedAt": "2026-12-13T10:00:00+08:00"},
        "hardware": {"generatedAt": "2026-12-13T11:00:00+08:00"},
    }

    def fake_fetch_json(base: str, path: str, timeout: int) -> dict[str, Any]:
        name = path.rsplit("/", 1)[-1].removesuffix(".json")
        if path == "/api/products":
            name = "products"
        elif path == "/api/hardware":
            name = "hardware"
        return payloads[name]

    def fake_fetch_bytes(url: str, timeout: int) -> tuple[bytes, str]:
        if "domain=anthropic.com" in url:
            return b"<svg>anthropic</svg>", "image/svg+xml"
        if "domain=artificialanalysis.ai" in url:
            return b"aa", "image/png"
        if "domain=github.com" in url:
            return b"github", "image/svg+xml"
        if "domain=huggingface.co" in url:
            return b"hugging-face", "image/svg+xml"
        if "url=https%3A%2F%2Fexample.com%2Fa.png" in url:
            return b"image", "image/png"
        raise AssertionError(f"unexpected asset URL: {url}")

    monkeypatch.setattr("scripts.snapshot_dev_boards.fetch_json", fake_fetch_json)
    monkeypatch.setattr("scripts.snapshot_dev_boards.fetch_bytes", fake_fetch_bytes)

    snapshot_boards("https://dev.example", tmp_path, workers=1)

    dashboard = json.loads((tmp_path / "data/boards/dashboard.json").read_text())
    assert dashboard["models"][0]["logoSrc"] == "assets/board-logos/anthropic.com.svg"

    industry = json.loads((tmp_path / "data/boards/industry.json").read_text())
    digest = hashlib.sha256(b"https://example.com/a.png").hexdigest()
    assert industry["images"][0]["src"] == f"assets/board-media/{digest}.png"

    assert (tmp_path / "assets/board-logos/artificialanalysis.ai.png").is_file()
    assert (tmp_path / "assets/board-logos/github.com.svg").is_file()
    assert (tmp_path / "assets/board-logos/huggingface.co.svg").is_file()
    assert (tmp_path / f"assets/board-media/{digest}.png").read_bytes() == b"image"


def test_mirror_asset_falls_back_to_packaged_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = "https://recentfunding.com/logo/e/example"
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    media_dir = tmp_path / "board-media"
    media_dir.mkdir()
    (media_dir / f"{digest}.img").write_bytes(b"packaged-image")
    (media_dir / f"{digest}.type").write_text("image/webp", encoding="ascii")
    monkeypatch.setattr("scripts.snapshot_dev_boards.LOCAL_MEDIA", media_dir)

    def fail_fetch(url: str, timeout: int) -> tuple[bytes, str]:
        raise SnapshotError("network unavailable")

    monkeypatch.setattr("scripts.snapshot_dev_boards.fetch_bytes", fail_fetch)
    ref = f"/api/assets/image?url={quote(source, safe='')}"
    relative, kind = mirror_asset(ref, "https://dev.example", tmp_path, timeout=1)

    assert kind == "image"
    assert relative == f"assets/board-media/{digest}.webp"
    assert (tmp_path / relative).read_bytes() == b"packaged-image"


def test_patch_bundled_board_assets_replaces_literal_marks(tmp_path: Path) -> None:
    bundle = tmp_path / "assets" / "app.js"
    bundle.parent.mkdir(parents=True)
    bundle.write_text(
        'const a="/api/assets/logo?domain=github.com";'
        'const b="/api/assets/logo?domain=github.com";',
        encoding="utf-8",
    )
    patched_files, replacements = patch_bundled_board_assets(
        tmp_path,
        {"/api/assets/logo?domain=github.com": "assets/board-logos/github.com.svg"},
    )
    assert (patched_files, replacements) == (1, 2)
    assert bundle.read_text(encoding="utf-8") == (
        'const a="assets/board-logos/github.com.svg";'
        'const b="assets/board-logos/github.com.svg";'
    )


def test_normalize_asset_ref_rejects_unsafe_logo_domain() -> None:
    with pytest.raises(SnapshotError, match="invalid logo domain"):
        normalize_asset_ref("/api/assets/logo?domain=..%2Fevil")
