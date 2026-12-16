"""Model-introduction extraction for the release timeline.

HF entries on the 模型 timeline get a short intro from the model card README's
first prose paragraph; these tests pin what counts as an introduction.
"""

from __future__ import annotations

from app.api import (
    _HF_DESC_RETRY,
    _HF_DESC_TTL,
    HF_INTRO_MAX_CHARS,
    _fill_hf_intros,
    _hf_readme_intro,
    _readme_intro,
)


def test_intro_skips_front_matter_badges_html_and_headings():
    markdown = """---
license: apache-2.0
library_name: transformers
---

<!-- comment -->
<div align="center">
  <img src="logo.png">
</div>

[![License](https://img.shields.io/badge/license-MIT-blue)](https://example.com)
# DeepSeek-V4.1-Flash

![demo](demo.png)

**DeepSeek-V4.1-Flash** is a [lightweight](https://example.com) model card with an intro line.

## Usage

Run the code below.
"""
    assert _readme_intro(markdown) == (
        "DeepSeek-V4.1-Flash is a lightweight model card with an intro line."
    )


def test_intro_returns_empty_when_there_is_no_prose():
    markdown = (
        "---\nlicense: mit\n---\n# Model\n\n"
        "![image](x.png)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
        "- a list item that is not a paragraph\n"
    )
    assert _readme_intro(markdown) == ""


def test_intro_truncates_long_paragraphs():
    long = "This model " + "really " * 80 + "shines."
    intro = _readme_intro("# Model\n\n" + long + "\n")
    assert intro
    assert len(intro) <= HF_INTRO_MAX_CHARS


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None


def test_hf_readme_intro_caches_success_and_retries_errors(monkeypatch):
    calls: list[str] = []

    def fake_urlopen(request, timeout=5):
        calls.append(request.full_url)
        if "Missing-Model" in request.full_url:
            raise OSError("offline")
        return _FakeResponse(
            b"# Cached-Model\n\nA concise introduction paragraph for the cached model card.\n"
        )

    monkeypatch.setattr("app.api.urllib.request.urlopen", fake_urlopen)
    repo = "test-org/Cached-Model"
    first = _hf_readme_intro(repo, now=1_000.0)
    assert first == "A concise introduction paragraph for the cached model card."
    assert len(calls) == 1
    assert _hf_readme_intro(repo, now=1_000.0 + _HF_DESC_TTL - 1) == first
    assert len(calls) == 1, "a hit inside the TTL does not refetch"
    assert _hf_readme_intro(repo, now=1_000.0 + _HF_DESC_TTL) == first
    assert len(calls) == 2, "the entry expires after the TTL"

    missing = "test-org/Missing-Model"
    assert _hf_readme_intro(missing, now=2_000.0) == ""
    assert len(calls) == 3
    assert _hf_readme_intro(missing, now=2_000.0 + _HF_DESC_RETRY - 1) == ""
    assert len(calls) == 3, "an empty result waits before retrying"
    assert _hf_readme_intro(missing, now=2_000.0 + _HF_DESC_RETRY) == ""
    assert len(calls) == 4


def test_fill_hf_intros_parallel_updates_every_entry(monkeypatch):
    def fake_urlopen(request, timeout=5):
        return _FakeResponse(b"# Model\n\nA short introduction paragraph for this model.\n")

    monkeypatch.setattr("app.api.urllib.request.urlopen", fake_urlopen)
    entries = [{"title": f"test-org/Parallel-Model-{i}"} for i in range(24)]
    _fill_hf_intros(entries)
    assert all(entry["summary"].startswith("A short introduction") for entry in entries)
