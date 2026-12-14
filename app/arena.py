"""对战试用场: blind model battles, a single-model playground and a local vote board.

Calls go to the same OpenAI-compatible endpoint the pipeline uses (the one
saved in 设置 or ``LLM_BASE_URL``), with a plain chat payload instead of the
JSON scoring mode. Battles run both sides in parallel and come back shuffled
so the reader can judge the answer before the model name.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .config import Settings
from .db import Database
from .model_settings import effective

PROMPT_MAX = 8000


class ArenaError(RuntimeError):
    """One failed model call; the message names the model that broke."""


def chat_once(
    settings: Settings,
    model: str,
    prompt: str,
    *,
    temperature: float = 0.7,
    max_tokens: int = 1024,
    timeout: int = 120,
) -> dict[str, Any]:
    """One plain chat completion; raises ArenaError on any failure."""
    eff = effective(settings)
    if not eff["enabled"]:
        raise ArenaError("尚未配置模型端点，请先到「设置」填好地址与模型")
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"Content-Type": "application/json"}
    if eff["api_key"]:
        headers["Authorization"] = f"Bearer {eff['api_key']}"
    request = urllib.request.Request(
        f"{eff['base_url']}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8", errors="replace"))
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise ArenaError(f"{model} 调用失败：{exc}") from exc
    return {
        "model": model,
        "text": str(text),
        "ms": int((time.time() - started) * 1000),
    }


def battle(
    settings: Settings,
    prompt: str,
    model_a: str,
    model_b: str,
    *,
    temperature: float = 0.7,
    max_tokens: int = 1024,
) -> dict[str, Any]:
    """Two blind rounds in parallel; the sides come back shuffled as 模型 X/Y."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                chat_once, settings, name, prompt,
                temperature=temperature, max_tokens=max_tokens,
            )
            for name in (model_a, model_b)
        ]
        results = [f.result() for f in futures]
    order = [0, 1]
    random.shuffle(order)
    sides = [
        {
            "label": "模型 X" if i == 0 else "模型 Y",
            "model": results[j]["model"],
            "text": results[j]["text"],
            "ms": results[j]["ms"],
        }
        for i, j in enumerate(order)
    ]
    return {"prompt": prompt, "sides": sides}


def record_vote(db: Database, prompt: str, model_x: str, model_y: str, winner: str) -> str:
    """Store one verdict (winner: x / y / tie); returns the vote id."""
    vote_id = uuid.uuid4().hex
    db.insert(
        "arena_votes",
        {
            "vote_id": vote_id,
            "prompt": prompt[:PROMPT_MAX],
            "model_x": model_x,
            "model_y": model_y,
            "winner": winner,
            "created_at": int(time.time() * 1000),
        },
    )
    return vote_id


def leaderboard(db: Database) -> list[dict[str, Any]]:
    """Per-model win/loss/tie counts from the latest votes."""
    rows = db.query("SELECT model_x, model_y, winner FROM arena_votes ORDER BY created_at DESC LIMIT 500")
    stats: dict[str, dict[str, int]] = {}
    for row in rows:
        x, y = str(row["model_x"]), str(row["model_y"])
        winner = str(row["winner"])
        for name in (x, y):
            entry = stats.setdefault(name, {"games": 0, "wins": 0, "ties": 0, "losses": 0})
            entry["games"] += 1
        if winner == "tie":
            stats[x]["ties"] += 1
            stats[y]["ties"] += 1
        elif winner == "x":
            stats[x]["wins"] += 1
            stats[y]["losses"] += 1
        else:
            stats[y]["wins"] += 1
            stats[x]["losses"] += 1
    board: list[dict[str, Any]] = []
    for name, entry in stats.items():
        decided = entry["wins"] + entry["losses"]
        board.append(
            {
                "model": name,
                **entry,
                "win_rate": round(entry["wins"] / decided, 3) if decided else 0.0,
            }
        )
    board.sort(key=lambda r: (-r["win_rate"], -r["games"], r["model"]))
    return board
