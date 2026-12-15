"""Google Translate fallback (the free ``gtx`` endpoint) for the daily build.

The model budget is bounded and a stateless Pages run starts from a fresh
database, so titles, summaries and article paragraphs regularly outnumber what
the LLM can translate. This module fills that gap without a key: text is
batched through ``translate.googleapis.com/translate_a/t`` (the same endpoint
browser widgets use), failures leave the original text untouched, and nothing
here is on a path where a wrong answer would be worse than no answer.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from .util import map_concurrent

log = logging.getLogger("gtranslate")

ENDPOINT = "https://translate.googleapis.com/translate_a/t"
USER_AGENT = "Mozilla/5.0 (compatible; DiscoveryOne/1.0; +https://github.com/bruceyan1028/discovery-one)"
MAX_BATCH_ITEMS = 20
MAX_BATCH_CHARS = 1800
MAX_ITEM_CHARS = 4000
TIMEOUT = 15

# Google's generic translator turns product names into literal Chinese (Claude
# Haiku once came back as "克劳德俳句"). Keep the names that readers and search
# engines rely on in their original Latin form while translating the rest.
_PROTECTED = [
    re.compile(
        r"\b(?:Claude|GPT|Gemini|Qwen|Llama|Mistral|DeepSeek|Grok|Kimi|GLM|MiniMax|Skywork)"
        r"(?:[-\s]?(?:Opus|Sonnet|Haiku|Pro|Max|Flash|Luna|Sol|Turbo))?"
        r"(?:[-\s]?\d+(?:\.\d+)?(?:[-\w.]*)?)?\b",
        re.I,
    ),
    re.compile(
        r"\b(?:OpenAI|Anthropic|Google DeepMind|DeepMind|Mistral AI|Hugging Face|"
        r"Meta AI|Microsoft|NVIDIA|Apple|Amazon|Tesla|Alibaba|Baidu|Tencent)\b",
        re.I,
    ),
    re.compile(r"\b(?:SkyAudio|Opus|Sonnet|Haiku|Qwen|Llama|Gemini|GPT)\b", re.I),
    # Technical abbreviations: left alone they are translated as ordinary
    # words ("local LLMs" once came back as "本地法学硕士", master of laws)
    re.compile(r"\b(?:LLMs?|SLMs?|VLMs?|MLLMs?|RAG|MoE|LoRA|API|SDK|CLI|GUI|SSD|GPU|CPU|TPU|NPU)\b"),
    # Benchmark and dataset names that carry a version number
    re.compile(r"\b(?:SWE-bench|LiveBench|Terminal-Bench|Humanity's Last Exam|MMLU|GPQA|HLE)\b(?:\s*[\d.]+)?", re.I),
]
_TOKEN = "D1TERM{}QXZ"


def _protect_terms(text: str) -> tuple[str, dict[str, str]]:
    terms: dict[str, str] = {}
    value = text
    for pattern in _PROTECTED:
        def _swap(match: re.Match[str]) -> str:
            token = _TOKEN.format(len(terms))
            terms[token] = match.group(0)
            return token

        value = pattern.sub(_swap, value)
    return value, terms


def _restore_terms(text: str, terms: dict[str, str]) -> str:
    value = text
    for token, original in terms.items():
        value = re.sub(rf"\s*{re.escape(token)}\s*", f" {original} ", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip()


def _request(texts: list[str], target: str, *, preserve_terms: bool = False) -> list[str] | None:
    """One batched call; None when the endpoint failed or answered oddly."""
    protected = [_protect_terms(text) for text in texts] if preserve_terms else [(text, {}) for text in texts]
    params: list[tuple[str, str]] = [("client", "gtx"), ("sl", "auto"), ("tl", target), ("dt", "t")]
    params.extend(("q", text) for text, _ in protected)
    url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    if not isinstance(data, list) or len(data) != len(texts):
        return None
    out: list[str] = []
    for item, (_, terms) in zip(data, protected, strict=False):
        if isinstance(item, list) and item and isinstance(item[0], str):
            out.append(_restore_terms(item[0], terms))
        else:
            out.append("")
    return out


def translate_texts(
    texts: list[str],
    *,
    target: str = "zh-CN",
    workers: int = 3,
    preserve_terms: bool = False,
) -> list[str]:
    """Translate ``texts`` in order; failed entries come back as empty strings."""
    items = [str(text or "").strip()[:MAX_ITEM_CHARS] for text in texts]
    if not items:
        return []

    batches: list[list[int]] = []
    current: list[int] = []
    size = 0
    for index, text in enumerate(items):
        if not text:
            continue
        if current and (size + len(text) > MAX_BATCH_CHARS or len(current) >= MAX_BATCH_ITEMS):
            batches.append(current)
            current, size = [], 0
        current.append(index)
        size += len(text)
    if current:
        batches.append(current)

    results = [""] * len(items)

    def _run(batch: list[int]) -> tuple[list[int], list[str] | None]:
        payload = [items[index] for index in batch]
        got = _request(payload, target, preserve_terms=preserve_terms)
        if got is None:
            got = _request(payload, target, preserve_terms=preserve_terms)  # one retry: the endpoint rate-limits bursts
        return batch, got

    for batch, got in map_concurrent(_run, batches, workers):
        if not got:
            continue
        for index, translated in zip(batch, got, strict=False):
            value = str(translated or "").strip()
            if value:
                results[index] = value
    return results
