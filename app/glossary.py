"""Chinese AI terminology rules shared by every translation path.

The rules live in ``glossary_zh.json`` (next to this module so they ship with
the package). They cover three jobs:

* ``keep``: product / model / company names that must stay in their original
  Latin form (protected with a placeholder before Google Translate sees them);
* ``pin``: technical terms with a fixed Chinese rendering (also protected, then
  restored as the pinned Chinese text so the machine translator cannot pick
  another wording);
* ``post``: corrections applied to an existing Chinese translation, usually
  guarded by ``when_source`` so a bare Chinese word is never rewritten outside
  its AI context. This is what repairs old cache entries and stored
  ``analysis.title_zh`` / ``summary_zh`` values.

``protect`` scans the source once (priority, then match length) and replaces
non-overlapping matches with placeholders. ``post_process`` scans the Chinese
text once for the same reason, then applies the shared text cleanup rules. Both
are idempotent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DATA_FILE = Path(__file__).with_name("glossary_zh.json")
# The old token ("D1TERM0QXZ") contained an English word and Google translated
# it to "D1术语0QXZ" when it was the whole query; the new form has no word-like
# part and must stay verbatim. Keep the two builders (protect / gtranslate)
# on this one template.
TOKEN = "ZXQ{}QZX"
RESIDUE = re.compile(r"(?:D1TERM\d+QXZ|D1术语\d+QXZ|ZXQ\d+QZX)")

_CJK = re.compile(r"[\u4e00-\u9fff]")


@dataclass(frozen=True)
class _Rule:
    id: str
    action: str
    priority: int
    order: int
    regex: re.Pattern[str]
    replacement: str
    mapping: dict[str, str]
    scopes: tuple[str, ...]
    when_source: re.Pattern[str] | None
    when_zh: re.Pattern[str] | None
    note: str


def _norm_key(text: str) -> str:
    return re.sub(r"[\s\u2011\-]+", " ", str(text or "").strip().lower())


def _compile_rule(raw: dict, order: int) -> _Rule | None:
    action = str(raw.get("action") or "").strip().lower()
    match = raw.get("match") or {}
    pattern = str(match.get("pattern") or "")
    if not pattern:
        return None
    if match.get("type") == "literal":
        body = re.escape(pattern)
    else:
        body = pattern
    if match.get("whole_word", True):
        body = rf"\b(?:{body})\b"
    else:
        body = rf"(?:{body})"
    flags = 0 if match.get("case_sensitive", True) else re.IGNORECASE
    try:
        regex = re.compile(body, flags)
    except re.error as exc:  # a broken rule must not break every translation
        raise ValueError(f"invalid glossary rule {raw.get('id')}: {exc}") from exc
    when_source = None
    if raw.get("when_source"):
        when_source = re.compile(str(raw["when_source"]), re.IGNORECASE)
    when_zh = None
    if raw.get("when_zh"):
        when_zh = re.compile(str(raw["when_zh"]), re.IGNORECASE)
    mapping = {str(k): str(v) for k, v in (raw.get("map") or {}).items()}
    scopes = tuple(str(s) for s in (raw.get("scope") or []))
    return _Rule(
        id=str(raw.get("id") or ""),
        action=action,
        priority=int(raw.get("priority") or 0),
        order=order,
        regex=regex,
        replacement=str(raw.get("zh") or ""),
        mapping=mapping,
        scopes=scopes,
        when_source=when_source,
        when_zh=when_zh,
        note=str(raw.get("note") or ""),
    )


def _load() -> tuple[tuple[_Rule, ...], tuple[tuple[re.Pattern[str], str], ...], dict[str, str], str]:
    raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    rules: list[_Rule] = []
    for index, item in enumerate(raw.get("rules") or []):
        if not isinstance(item, dict):
            continue
        rule = _compile_rule(item, index)
        if rule is not None:
            rules.append(rule)
    cleanup: list[tuple[re.Pattern[str], str]] = []
    for item in raw.get("text_cleanup") or []:
        pattern = str((item or {}).get("pattern") or "")
        if not pattern:
            continue
        cleanup.append((re.compile(pattern), str((item or {}).get("replace") or "")))
    hf_tasks = {
        str(key): str(value)
        for key, value in (raw.get("hf_task_map") or {}).items()
        if str(key).strip()
    }
    return tuple(rules), tuple(cleanup), hf_tasks, str(raw.get("version") or "")


_RULES, _CLEANUP, HF_TASK_ZH, VERSION = _load()


def rules() -> tuple[_Rule, ...]:
    """Compiled rules (read-only view for tests / diagnostics)."""
    return _RULES


def cleanup_rules() -> tuple[tuple[re.Pattern[str], str], ...]:
    return _CLEANUP


def hf_task_zh(task: str | None) -> str:
    """Chinese label for a Hugging Face pipeline tag; unknown tags stay as-is."""
    key = str(task or "").strip()
    if not key:
        return ""
    return HF_TASK_ZH.get(key, key)


def _scope_ok(rule: _Rule, scope: str | None) -> bool:
    if not rule.scopes or scope is None:
        return True
    return scope in rule.scopes


def _lookup(mapping: dict[str, str], matched: str) -> str:
    if not mapping:
        return ""
    if matched in mapping:
        return mapping[matched]
    normalized = _norm_key(matched)
    for key, value in mapping.items():
        if _norm_key(key) == normalized:
            return value
    return ""


def _resolve(candidates: list[tuple]) -> list[tuple]:
    """Keep non-overlapping candidates: priority desc, match length desc, rule order."""
    candidates.sort(key=lambda item: (-item[2], -item[3], item[4], item[0]))
    accepted: list[tuple] = []
    for candidate in candidates:
        start, end = candidate[0], candidate[1]
        if any(not (end <= other[0] or start >= other[1]) for other in accepted):
            continue
        accepted.append(candidate)
    return accepted


def protect(
    text: str,
    *,
    scope: str | None = None,
    actions: Iterable[str] = ("keep", "pin"),
) -> tuple[str, dict[str, str]]:
    """Replace ``keep``/``pin`` matches with placeholders.

    Returns ``(protected_text, {token: replacement})``; call ``_restore_terms``
    (or the equivalent helper) after translation. A single scan is used so a
    matched phrase is never re-matched by a shorter rule.
    """
    source = str(text or "")
    if not source:
        return source, {}
    allowed = {str(action).lower() for action in actions}
    candidates: list[tuple] = []
    for rule in _RULES:
        if rule.action not in allowed:
            continue
        if not _scope_ok(rule, scope):
            continue
        if rule.when_source is not None and not rule.when_source.search(source):
            continue
        if rule.when_zh is not None:
            continue
        for match in rule.regex.finditer(source):
            if match.start() == match.end():
                continue
            matched = match.group(0)
            candidates.append(
                (
                    match.start(),
                    match.end(),
                    rule.priority,
                    match.end() - match.start(),
                    rule.order,
                    rule,
                    matched,
                )
            )
    accepted = _resolve(candidates)
    if not accepted:
        return source, {}
    accepted.sort(key=lambda item: item[0])
    pieces: list[str] = []
    terms: dict[str, str] = {}
    cursor = 0
    for start, end, _priority, _length, _order, rule, matched in accepted:
        pieces.append(source[cursor:start])
        if rule.action == "keep":
            replacement = matched
        else:
            replacement = _lookup(rule.mapping, matched) or rule.replacement or matched
        token = TOKEN.format(len(terms))
        while token in source or token in terms:
            token += "Z"
        terms[token] = replacement
        pieces.append(token)
        cursor = end
    pieces.append(source[cursor:])
    return "".join(pieces), terms


def cleanup(text: str) -> str:
    """Apply the shared text cleanup rules (zero-width chars, CJK spacing)."""
    value = str(text or "")
    if not value:
        return value
    for pattern, replace in _CLEANUP:
        value = pattern.sub(replace, value)
    return value.strip()


def post_process(source: str, zh: str, *, scope: str | None = None) -> str:
    """Correct a Chinese translation in place; idempotent.

    ``source`` is the original English text used by ``when_source`` guards.
    When the translation is unchanged from the source (failed or deliberately
    kept verbatim) it is returned untouched.
    """
    value = str(zh or "")
    if not value:
        return value
    origin = str(source or "")
    if origin and value == origin:
        return value
    candidates: list[tuple] = []
    for rule in _RULES:
        if rule.action != "post":
            continue
        if not _scope_ok(rule, scope):
            continue
        if rule.when_source is not None:
            if not origin or not rule.when_source.search(origin):
                continue
        if rule.when_zh is not None and not rule.when_zh.search(value):
            continue
        for match in rule.regex.finditer(value):
            if match.start() == match.end():
                continue
            matched = match.group(0)
            candidates.append(
                (
                    match.start(),
                    match.end(),
                    rule.priority,
                    match.end() - match.start(),
                    rule.order,
                    rule,
                    matched,
                )
            )
    accepted = _resolve(candidates)
    if accepted:
        accepted.sort(key=lambda item: item[0])
        pieces: list[str] = []
        cursor = 0
        for start, end, _priority, _length, _order, rule, matched in accepted:
            pieces.append(value[cursor:start])
            pieces.append(_lookup(rule.mapping, matched) or rule.replacement)
            cursor = end
        pieces.append(value[cursor:])
        value = "".join(pieces)
    return cleanup(value)


# Backwards/forwards friendly aliases used in the research notes.
apply_pre = protect
apply_post = post_process
