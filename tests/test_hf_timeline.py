"""Model-introduction extraction for the release timeline.

HF entries on the 模型 timeline get a short intro from the model card README's
first prose paragraph; these tests pin what counts as an introduction.
"""

from __future__ import annotations

from app.api import HF_INTRO_MAX_CHARS, _readme_intro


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
