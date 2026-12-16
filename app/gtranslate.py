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

from . import glossary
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
# The first pattern covers model families as a whole, including Unicode
# hyphens (GPT\u20116.3) and hyphenated suffixes (Qwen-SVG, GPT-6.3-Astra).
_PROTECTED = [
    re.compile(
        r"\b(?:GPT(?:[\u2011\-\s]?\d+[A-Za-z]*(?:\.\d+)*)?"
        r"(?:(?:[\u2011\-]|\s)(?:[A-Z][A-Za-z0-9.]*|\d+[A-Za-z]*(?:\.\d+)*))*"
        r"|Claude(?:(?:\s+(?:Opus|Sonnet|Haiku|Code))"
        r"|(?:[\u2011\-\s]?\d+[A-Za-z]*(?:\.\d+)*)"
        r"|(?:[\u2011\-][A-Za-z0-9][\w.]*))*"
        r"|Gemini(?:(?:\s+[A-Z][\w.]*)"
        r"|(?:[\u2011\-\s]?\d+[A-Za-z]*(?:\.\d+)*)"
        r"|(?:[\u2011\-][A-Za-z0-9][\w.]*))*"
        r"|Qwen(?:\d+(?:\.\d+)*[A-Za-z]*)?"
        r"(?:[\u2011\-][A-Za-z0-9][\w.]*)*"
        r"(?:\s+\d+(?:\.\d+)*[A-Za-z]*)?"
        r"(?:\s+[A-Z][\w.]*)?"
        r"|(?:Llama|Mistral|DeepSeek|Grok|Kimi|GLM|MiniMax|Skywork)"
        r"(?:[\u2011\-\s]?\d+[A-Za-z]*(?:\.\d+)*)?"
        r"(?:[\u2011\-][A-Za-z0-9][\w.]*)*"
        r"(?:\s+(?:[A-Z][\w.]*|\d+[A-Za-z]*(?:\.\d+)*))*"
        r"|Seedream(?:\s*\d+(?:\.\d+)*)?|Seedance(?:\s*\d+(?:\.\d+)*)?"
        r"|MedGemma(?:\s*\d+)?|Gemma(?:\s*\d+)?|Nano Banana(?:\s*\d+)?)\b",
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
_TOKEN = glossary.TOKEN
_LATIN_ALNUM = re.compile(r"[A-Za-z0-9]")


def _protect_extra(text: str, terms: dict[str, str]) -> tuple[str, dict[str, str]]:
    """Apply the legacy ``_PROTECTED`` patterns on top of glossary keep rules."""
    for pattern in _PROTECTED:
        def _swap(match: re.Match[str]) -> str:
            token = _TOKEN.format(len(terms))
            terms[token] = match.group(0)
            return token

        text = pattern.sub(_swap, text)
    return text, terms


def _protect_terms(text: str) -> tuple[str, dict[str, str]]:
    """Protect ``keep`` terms (names only, no pinned Chinese)."""
    protected, terms = glossary.protect(text, actions=("keep",))
    return _protect_extra(protected, terms)


def _protect_for_target(
    text: str,
    *,
    target: str,
    preserve_terms: bool,
    scope: str | None,
) -> tuple[str, dict[str, str]]:
    if target.lower().startswith("zh"):
        # Chinese translations always protect glossary names and pin fixed
        # renderings, regardless of the caller's preserve_terms flag.
        protected, terms = glossary.protect(text, scope=scope, actions=("keep", "pin"))
        return _protect_extra(protected, terms)
    if preserve_terms:
        return _protect_terms(text)
    return text, {}


def _restore_terms(text: str, terms: dict[str, str]) -> str:
    """Put protected terms back without adding spaces around punctuation.

    The placeholder boundaries are kept as the translator returned them; a
    space is inserted only when the placeholder is glued to a Latin letter or
    digit (so ``xTOKEN`` never becomes ``xGPT-5``).
    """
    value = str(text or "")
    if terms:
        lookup = {token.upper(): original for token, original in terms.items()}
        tokens = sorted(terms, key=len, reverse=True)
        pattern = re.compile("|".join(re.escape(token) for token in tokens), re.I)

        def _swap(match: re.Match[str]) -> str:
            original = lookup.get(match.group(0).upper(), match.group(0))
            start, end = match.start(), match.end()
            left = value[start - 1] if start > 0 else ""
            right = value[end] if end < len(value) else ""
            prefix = " " if left and _LATIN_ALNUM.match(left) else ""
            suffix = " " if right and _LATIN_ALNUM.match(right) else ""
            return f"{prefix}{original}{suffix}"

        value = pattern.sub(_swap, value)
    value = re.sub(r"\s+", " ", value).strip()
    return glossary.cleanup(value)


def _needs_network(masked: str, terms: dict[str, str]) -> bool:
    """False when only protected placeholders/punctuation/digits are left.

    Sending a lone placeholder to Google is what produced ``D1术语0QXZ``
    garbage: the service translated the word TERM inside it. Such a text is
    already fully resolved by restoring the terms locally.
    """
    if not terms:
        return True
    remainder = masked
    for token in terms:
        remainder = remainder.replace(token, " ")
    return any(ch.isalpha() for ch in remainder)


def _guard_residue(source: str, value: str) -> str:
    """Never pass a translation that still carries a placeholder back out."""
    if glossary.RESIDUE.search(value or ""):
        return source
    return value


def _request(
    texts: list[str],
    target: str,
    *,
    preserve_terms: bool = False,
    scope: str | None = None,
) -> list[str] | None:
    """One batched call; None when the endpoint failed or answered oddly."""
    is_zh = target.lower().startswith("zh")
    protected = [
        (source, *_protect_for_target(source, target=target, preserve_terms=preserve_terms, scope=scope))
        for source in texts
    ]
    out: list[str] = [""] * len(texts)
    network: list[tuple[int, str, str, dict[str, str]]] = []
    for index, (source, masked, terms) in enumerate(protected):
        if _needs_network(masked, terms):
            network.append((index, source, masked, terms))
            continue
        value = _restore_terms(masked, terms)
        if is_zh:
            value = glossary.post_process(source, value, scope=scope)
        out[index] = _guard_residue(source, value)
    if not network:
        return out
    params: list[tuple[str, str]] = [("client", "gtx"), ("sl", "auto"), ("tl", target), ("dt", "t")]
    params.extend(("q", masked) for _, _, masked, _ in network)
    url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    if not isinstance(data, list) or len(data) != len(network):
        return None
    for (index, source, _masked, terms), item in zip(network, data, strict=False):
        raw = ""
        if isinstance(item, list) and item and isinstance(item[0], str):
            raw = item[0]
        elif isinstance(item, str):
            raw = item
        if not raw:
            out[index] = ""
            continue
        value = _restore_terms(raw, terms)
        if is_zh:
            value = glossary.post_process(source, value, scope=scope)
        out[index] = _guard_residue(source, value)
    return out


def translate_texts(
    texts: list[str],
    *,
    target: str = "zh-CN",
    workers: int = 3,
    preserve_terms: bool = False,
    scope: str | None = None,
) -> list[str]:
    """Translate ``texts`` in order; failed entries come back as empty strings.

    For Chinese targets the glossary protects names, pins fixed terms before
    the request and corrects the result afterwards. ``scope`` restricts rules
    that declare a scope (e.g. ``title``); ``None`` applies all of them.
    """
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
        got = _request(payload, target, preserve_terms=preserve_terms, scope=scope)
        if got is None:
            got = _request(payload, target, preserve_terms=preserve_terms, scope=scope)  # one retry: the endpoint rate-limits bursts
        return batch, got

    for batch, got in map_concurrent(_run, batches, workers):
        if not got:
            continue
        for index, translated in zip(batch, got, strict=False):
            value = str(translated or "").strip()
            if value:
                results[index] = value
    return results
