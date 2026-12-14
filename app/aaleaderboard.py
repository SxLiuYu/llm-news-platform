"""The Artificial Analysis leaderboard, read from the table it renders for every visitor.

Its v5 API needs a paid key, but the leaderboard page itself is server-rendered
with one ``<tr>`` per model, so the rows are public. The questions behind AA's
index are fixed, which is why this list sits under LiveBench on the board as a
reference ranking.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request
from typing import Any

from .databoard import now_iso

AA_BASE = "https://artificialanalysis.ai"
AA_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
AA_MAX_ROWS = 60
# AA's own logo file name -> the domain the app's logo proxy knows.
# The keys are the file names under artificialanalysis.ai/img/logos/.
AA_DOMAINS = {
    "anthropic": "anthropic.com",
    "openai": "openai.com",
    "google": "google.com",
    "google-deepmind": "google.com",
    "meta": "meta.com",
    "alibaba": "qwen.ai",
    "kimi": "moonshot.cn",
    "zai": "z.ai",
    "minimax": "minimaxi.com",
    "deepseek": "deepseek.com",
    "mistral": "mistral.ai",
    "spacexai": "x.ai",
    "microsoft": "microsoft.com",
    "xiaomi": "xiaomi.com",
    "tencent-hy": "tencent.com",
    "nvidia": "nvidia.com",
    "amazon": "amazon.com",
    "cohere": "cohere.com",
    "perplexity": "perplexity.ai",
    "inclusionai": "inclusionai.org",
    "stepfun": "stepfun.com",
    "baidu": "baidu.com",
    "ibm": "ibm.com",
    "ai21": "ai21.ai",
    "reka": "reka.ai",
    "arcee": "arcee.ai",
    "ifm": "ifm.ai",
    "upstage": "upstage.ai",
    "naver": "navercorp.com",
    "sktelecom": "sktelecom.com",
    "korea-telecom": "kt.com",
    "china-mobile": "chinamobileltd.com",
    "lg": "lg.com",
    "ai2": "allenai.org",
    "nousresearch": "nousresearch.com",
    "liquidai": "liquid.ai",
    "inceptionlabs": "inceptionlabs.ai",
    "prime-intellect": "primeintellect.ai",
    "cognition": "cognition.ai",
    "thinking-machines": "thinkingmachines.ai",
    "longcat": "meituan.com",
    "openbmb": "openbmb.cn",
    "tii": "tii.ae",
    "swiss-ai-initiative": "swiss-ai.org",
    "berkeley": "berkeley.edu",
    "ucla": "ucla.edu",
    "sarvam": "sarvam.ai",
    "kwaikat": "kuaishou.com",
    "reflection": "reflection.ai",
    "deepcogito": "deepcogito.com",
    "servicenow": "servicenow.com",
    "vercel": "vercel.com",
    "zapier": "zapier.com",
}


def _aa_get(path: str) -> str:
    request = urllib.request.Request(
        f"{AA_BASE}/{path.lstrip('/')}",
        headers={"User-Agent": AA_UA, "Accept": "text/html", "Accept-Language": "en"},
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode("utf-8", errors="replace")


def _aa_cell(cell: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cell)).strip()


def _aa_number(text: str) -> float | None:
    match = re.search(r"-?\d+(?:,\d{3})*(?:\.\d+)?", text or "")
    return float(match.group(0).replace(",", "")) if match else None


def fetch_aa_leaderboard() -> dict[str, Any]:
    """One entry per model row of the leaderboard table."""
    board: dict[str, Any] = {
        "source": "Artificial Analysis",
        "sourceUrl": f"{AA_BASE}/leaderboards/models",
        "metric": "智能指数",
        "updatedAt": "",
        "error": "",
        "models": [],
    }
    try:
        html = _aa_get("leaderboards/models")
        for row in re.findall(r"<tr[^>]*>.*?</tr>", html, flags=re.S):
            href = re.search(r'href="(/models/[^"/]+)', row)
            if not href:
                continue
            cells = [_aa_cell(cell) for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.S)]
            # model, intelligence index, cost per task, time per task, first token, context
            if len(cells) < 6 or _aa_number(cells[1]) is None:
                continue
            slug = href.group(1).rsplit("/", 1)[-1]
            creator = (re.search(r'alt="([^"]+)"', row) or [None, ""])[1]
            # the mark is either the plain file or Next's optimised URL
            # (/_next/image?url=%2Fimg%2Flogos%2Fkimi.jpg), so read the name
            # from whichever form the row carries
            logo = re.search(r"/img/logos/([a-z0-9-]+)\.", row) or re.search(
                r"logos%2F([a-z0-9-]+)\.", row
            )
            board["models"].append(
                {
                    "rank": len(board["models"]) + 1,
                    "slug": slug,
                    "name": cells[0],
                    "variant": cells[0],
                    "tag": "",
                    "creator": creator,
                    "logoDomain": AA_DOMAINS.get((logo.group(1) if logo else "").lower(), ""),
                    "url": f"{AA_BASE}/models/{slug}",
                    "intelligence": _aa_number(cells[1]),
                    "coding": None,
                    "math": None,
                    "price": _aa_number(cells[2]),
                    "speed": _aa_number(cells[3]),
                    "latency": _aa_number(cells[4]),
                    "context": cells[5],
                }
            )
            if len(board["models"]) >= AA_MAX_ROWS:
                break
        if not board["models"]:
            raise ValueError("AA 页面里没有解析到榜单行")
        board["updatedAt"] = now_iso()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        board["error"] = str(exc)
    return board
