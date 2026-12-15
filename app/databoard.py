"""Industry data board: independent snapshots for the workbench's data page.

Benchmark scores retain their publisher's units. Ecosystem rankings use one
declared metric per list; no cross-provider synthetic score is produced.
Everything here is read-only public data, refreshed by the daily pipeline and
served as one JSON document (``/api/board``).
"""

from __future__ import annotations

import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .config import Settings
from .util import load_json

TIMEOUT = 15
CN_TZ = timezone(timedelta(hours=8))


def _hf_api() -> str:
    """Hugging Face API base.

    ``huggingface.co`` is unreachable from some networks; set ``HF_ENDPOINT``
    to a mirror (e.g. ``https://hf-mirror.com``) to move the API calls there.
    The links shown on the board stay on huggingface.co.
    """
    base = (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
    return f"{base}/api"

HF_BENCHMARKS = (
    ("swe", "SWE-bench Verified", "SWE-bench/SWE-bench_Verified", "解决率 %"),
    ("hle", "Humanity's Last Exam", "cais/hle", "准确率 %"),
)
GITHUB_PERIODS = {"daily": "今日", "weekly": "本周", "monthly": "本月"}
FUNDING_INDUSTRIES = {"ai": "AI", "ai-agents": "AI 智能体"}

# AI 产业链标的：算力芯片、云与大模型、光模块、AI 服务器、国产替代。
# (代码, 市场, 品牌域名)
TICKERS: tuple[tuple[str, str, str], ...] = (
    ("usCEG", "美股", "constellationenergy.com"),
    ("usVST", "美股", "vistracorp.com"),
    ("usETN", "美股", "eaton.com"),
    ("usVRT", "美股", "vertiv.com"),
    ("usDELL", "美股", "dell.com"),
    ("usEQIX", "美股", "equinix.com"),
    ("usNVDA", "美股", "nvidia.com"),
    ("usAMD", "美股", "amd.com"),
    ("usAVGO", "美股", "broadcom.com"),
    ("usTSM", "美股", "tsmc.com"),
    ("usMU", "美股", "micron.com"),
    ("usARM", "美股", "arm.com"),
    ("usMRVL", "美股", "marvell.com"),
    ("usMSFT", "美股", "microsoft.com"),
    ("usGOOGL", "美股", "google.com"),
    ("usAMZN", "美股", "amazon.com"),
    ("usMETA", "美股", "meta.com"),
    ("usAAPL", "美股", "apple.com"),
    ("usORCL", "美股", "oracle.com"),
    ("usTSLA", "美股", "tesla.com"),
    ("usPLTR", "美股", "palantir.com"),
    ("usCRWV", "美股", "coreweave.com"),
    ("usSNOW", "美股", "snowflake.com"),
    ("sh688256", "A股", "cambricon.com"),
    ("sh600900", "A股", "cypc.com.cn"),
    ("sh601985", "A股", "cnnp.com.cn"),
    ("sz002837", "A股", "envicool.com"),
    ("sz002335", "A股", "kehua.com"),
    ("sh688836", "A股", "unitree.com"),
    ("sh688041", "A股", "haiguang.com"),
    ("sh688795", "A股", "mthreads.com"),
    ("sh688802", "A股", "metax-tech.com"),
    ("sh688981", "A股", "smics.com"),
    ("sz300308", "A股", "innolight.com"),
    ("sz300502", "A股", "eoptolink.com"),
    ("sz000977", "A股", "inspur.com"),
    ("sh601138", "A股", "fii-foxconn.com"),
    ("sz002230", "A股", "iflytek.com"),
    ("sh688111", "A股", "wps.cn"),
    ("sz300418", "A股", "kunlun.com"),
    ("sh601360", "A股", "360.cn"),
    ("hk02513", "港股", "z.ai"),
    ("hk00002", "港股", "clpgroup.com"),
    ("hk01816", "港股", "cgnpower.com"),
    ("hk00100", "港股", "minimaxi.com"),
    ("hk06082", "港股", "birentech.com"),
    ("hk09903", "港股", "iluvatar.com"),
)


def now_iso() -> str:
    return datetime.now(CN_TZ).isoformat(timespec="seconds")


def _get(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None,
         timeout: int = TIMEOUT) -> bytes:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Discovery-One/1.0 (+https://github.com/bruceyan1028/discovery-one)",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _get_json(url: str, **kwargs: Any) -> Any:
    return json.loads(_get(url, **kwargs))


def fetch_benchmark(key: str, name: str, dataset: str, metric: str) -> dict[str, Any]:
    board: dict[str, Any] = {
        "key": key,
        "name": name,
        "metric": metric,
        "sourceUrl": f"https://huggingface.co/datasets/{dataset}/embed/leaderboard",
        "updatedAt": "",
        "rows": [],
        "error": "",
    }
    try:
        data = _get_json(f"{_hf_api()}/datasets/{dataset}/leaderboard")
        if not isinstance(data, list):
            raise ValueError("榜单接口没有返回列表")
        for item in data:
            value = item.get("value")
            model_id = str(item.get("modelId") or "")
            if not model_id or not isinstance(value, (int, float)):
                continue
            board["rows"].append(
                {
                    "rank": item.get("rank"),
                    "name": model_id.split("/")[-1],
                    "modelId": model_id,
                    "value": value,
                    "verified": bool(item.get("verified")),
                    "url": (item.get("source") or {}).get("url") or f"https://huggingface.co/{model_id}",
                }
            )
            if len(board["rows"]) >= 100:
                break
        if not board["rows"]:
            raise ValueError("没有有效成绩")
        board["updatedAt"] = now_iso()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        board["error"] = str(exc)
    return board


def fetch_benchmark_sizes(boards: list[dict[str, Any]]) -> None:
    """Read total parameter counts from HF model metadata; unknown stays unknown."""
    ids = {row["modelId"] for board in boards for row in board.get("rows", [])}

    def read(model_id: str) -> tuple[str, float | None]:
        try:
            item = _get_json(f"{_hf_api()}/models/{model_id}", params={"expand[]": "safetensors"})
            total = (item.get("safetensors") or {}).get("total")
            return model_id, round(float(total) / 1e9, 2) if total is not None else None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return model_id, None

    with ThreadPoolExecutor(max_workers=8) as pool:
        sizes = dict(pool.map(read, sorted(ids)))
    for board in boards:
        for row in board.get("rows", []):
            row["paramsB"] = sizes.get(row["modelId"])


def parse_github_trending(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for article in soup.select("article.Box-row")[:12]:
        title = article.select_one("h2 a[href]")
        if not title:
            continue
        name = " ".join(title.get_text(" ", strip=True).split()).replace(" / ", "/")
        href = title.get("href") or ""
        description = article.select_one("p")
        stars = article.select_one("a[href$='/stargazers']")
        forks = article.select_one("a[href$='/forks']")
        today = article.select_one("span.d-inline-block.float-sm-right")
        language = article.select_one("[itemprop='programmingLanguage']")
        avatar = article.select_one("img.avatar")
        rows.append(
            {
                "name": name,
                "url": f"https://github.com{href}",
                "description": " ".join((description.get_text(" ", strip=True) if description else "").split()),
                "language": language.get_text(" ", strip=True) if language else "",
                "stars": _digits(stars.get_text(strip=True) if stars else ""),
                "forks": _digits(forks.get_text(strip=True) if forks else ""),
                "periodStars": _digits(today.get_text(" ", strip=True) if today else ""),
                "avatarUrl": avatar.get("src") or "",
            }
        )
    return rows


def _digits(text: str) -> int:
    match = re.search(r"([\d,]+)", text or "")
    return int(match.group(1).replace(",", "")) if match else 0


def fetch_github() -> dict[str, Any]:
    board: dict[str, Any] = {"sourceUrl": "https://github.com/trending", "updatedAt": "", "periods": [], "error": ""}
    for period, label in GITHUB_PERIODS.items():
        section: dict[str, Any] = {"key": period, "name": label, "metric": f"{label}新增 Stars", "rows": [], "error": ""}
        try:
            html = _get(board["sourceUrl"], params={"since": period}, headers={"User-Agent": "Mozilla/5.0"})
            section["rows"] = parse_github_trending(html.decode("utf-8", errors="replace"))
            if not section["rows"]:
                raise ValueError("GitHub Trending 未返回仓库")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            section["error"] = str(exc)
        board["periods"].append(section)
    if any(section["rows"] for section in board["periods"]):
        board["updatedAt"] = now_iso()
    else:
        board["error"] = "GitHub Trending 时间榜均不可用"
    return board


def fetch_hf_new() -> dict[str, Any]:
    """New releases by creation window; a separate measure from community trending."""
    board: dict[str, Any] = {
        "sourceUrl": "https://huggingface.co/models?sort=createdAt",
        "updatedAt": "",
        "periods": [],
        "error": "",
    }
    kinds = (("models", "Models", "models"), ("spaces", "Spaces", "spaces"), ("datasets", "Datasets", "datasets"))
    now = datetime.now(timezone.utc)
    for kind, label, path in kinds:
        section: dict[str, Any] = {"key": kind, "label": label, "periods": [], "error": ""}
        try:
            expand = ["author", "createdAt", "likes", "trendingScore"] + (["downloads"] if kind != "spaces" else [])
            data = _get_json(
                f"{_hf_api()}/{path}",
                params={"sort": "createdAt", "direction": "-1", "limit": 100, "expand[]": expand},
            )
            if not isinstance(data, list):
                raise ValueError("HF API 未返回列表")
            for days, key, name in ((1, "daily", "今日"), (7, "weekly", "本周"), (30, "monthly", "本月")):
                cutoff = now - timedelta(days=days)
                rows = []
                for item in data:
                    created = str(item.get("createdAt") or "")
                    try:
                        stamp = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    if stamp < cutoff:
                        continue
                    repo = str(item.get("id") or "")
                    if not repo:
                        continue
                    owner = str(item.get("author") or repo.split("/")[0])
                    prefix = "" if kind == "models" else f"/{path}"
                    rows.append(
                        {
                            "repo": repo,
                            "name": repo.split("/")[-1],
                            "owner": owner,
                            "url": f"https://huggingface.co{prefix}/{repo}",
                            "likes": item.get("likes"),
                            "downloads": item.get("downloads"),
                            "createdAt": created[:10],
                            "trending": item.get("trendingScore"),
                        }
                    )
                rows.sort(key=lambda row: (row["trending"] or 0, row["likes"] or 0), reverse=True)
                section["periods"].append({"key": key, "name": name, "items": rows[:10]})
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
            section["error"] = str(exc)
        board["periods"].append(section)
    if any(period["items"] for section in board["periods"] for period in section["periods"]):
        board["updatedAt"] = now_iso()
    else:
        board["error"] = "HF 新发布项目不可用"
    return board


def fetch_hf_trending(limit: int = 12) -> dict[str, Any]:
    """Community trending models — the board's model ranking when no AA key is set."""
    board: dict[str, Any] = {
        "sourceUrl": "https://huggingface.co/models?sort=trending",
        "metric": "社区热度",
        "updatedAt": "",
        "rows": [],
        "error": "",
    }
    try:
        data = _get_json(
            f"{_hf_api()}/models",
            params={
                "sort": "trendingScore",
                "direction": "-1",
                "limit": limit,
                "expand[]": ["author", "likes", "downloads", "trendingScore", "pipeline_tag", "createdAt"],
            },
        )
        for item in data if isinstance(data, list) else []:
            repo = str(item.get("id") or "")
            if not repo:
                continue
            board["rows"].append(
                {
                    "name": repo.split("/")[-1],
                    "modelId": repo,
                    "owner": str(item.get("author") or repo.split("/")[0]),
                    "task": str(item.get("pipeline_tag") or ""),
                    "likes": item.get("likes"),
                    "downloads": item.get("downloads"),
                    "trending": item.get("trendingScore"),
                    "url": f"https://huggingface.co/{repo}",
                }
            )
        if board["rows"]:
            board["updatedAt"] = now_iso()
        else:
            raise ValueError("HF 未返回模型")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        board["error"] = str(exc)
    return board


def fetch_funding(limit: int = 12) -> dict[str, Any]:
    """Recent Funding's publicly visible AI rounds (the API-key stream is opt-in)."""
    board: dict[str, Any] = {
        "sourceUrl": "https://recentfunding.com/",
        "provider": "Recent Funding 公开样本",
        "updatedAt": "",
        "items": [],
        "error": "",
    }
    try:
        html = _get("https://recentfunding.com/", headers={"User-Agent": "Discovery-One/1.0"}).decode(
            "utf-8", errors="replace"
        )
        soup = BeautifulSoup(html, "html.parser")
        rows = []
        for item in soup.select("ol.ssr-rows li"):
            company = item.select_one("a.ssr-co[href]")
            amount = item.select_one("a.ssr-amt[href]")
            if not company or not amount or not amount["href"].startswith("https://"):
                continue
            name = company.get_text(" ", strip=True)
            if not re.search(r"\bAI\b|robot|chip|semiconductor|intelligence|model", name, re.I):
                continue
            detail_url = "https://recentfunding.com" + company["href"]
            date, logo = "", ""
            try:
                page = BeautifulSoup(
                    _get(detail_url, headers={"User-Agent": "Discovery-One/1.0"}).decode("utf-8", "replace"),
                    "html.parser",
                )
                date_tag = page.select_one("time[datetime]")
                date = date_tag["datetime"][:10] if date_tag else ""
                for tag in page.select('script[type="application/ld+json"]'):
                    text = tag.string or ""
                    if '"@type":"Organization"' in text:
                        logo = str(json.loads(text).get("logo") or "")
                        break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                pass
            stage = item.select_one(".ssr-st")
            source = item.select_one(".ssr-src")
            rows.append(
                {
                    "company": name,
                    "date": date,
                    "eventType": "融资",
                    "status": "已宣布",
                    "round": stage.get_text(" ", strip=True) if stage else "",
                    "amountDisplay": amount.get_text(" ", strip=True),
                    "source": source.get_text(" ", strip=True) if source else "",
                    "url": amount["href"],
                    "logoUrl": logo,
                    "profileUrl": detail_url,
                }
            )
            if len(rows) >= limit:
                break
        board["items"] = rows
        board["updatedAt"] = now_iso() if rows else ""
        if not rows:
            board["error"] = "公开页面暂无 AI 融资样本"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        board["error"] = str(exc)
    return board


def fetch_market_history(codes: list[str] | None = None) -> dict[str, Any]:
    """Daily closes and same-day minute prices for the AI tickers (Tencent quotes)."""
    codes = codes or [code for code, _, _ in TICKERS]
    board: dict[str, Any] = {
        "sourceUrl": "https://gu.qq.com/",
        "source": "腾讯财经",
        "updatedAt": "",
        "series": {},
        "intraday": {},
        "errors": [],
    }

    def read_history(code: str) -> tuple[str, list[dict[str, Any]]]:
        try:
            payload = _get_json(
                "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
                params={"param": f"{code},day,,,260,qfq"},
            )
            item = (payload.get("data") or {}).get(code) or {}
            rows = item.get("qfqday") or item.get("day") or []
            points = []
            for row in rows:
                try:
                    points.append(
                        {
                            "date": str(row[0]),
                            "close": float(row[2]),
                            "volume": float(row[5]) if len(row) > 5 else 0.0,
                        }
                    )
                except (IndexError, TypeError, ValueError):
                    continue
            return code, points
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return code, []

    with ThreadPoolExecutor(max_workers=8) as pool:
        for code, points in pool.map(read_history, codes):
            if points:
                board["series"][code] = points

    def read_intraday(code: str) -> tuple[str, dict[str, Any]]:
        try:
            endpoint = "usMinute" if code.startswith("us") else "minute"
            payload = _get_json(f"https://web.ifzq.gtimg.cn/appstock/app/{endpoint}/query", params={"code": code})
            data = ((payload.get("data") or {}).get(code) or {}).get("data") or {}
            day = str(data.get("date") or "")
            if len(day) != 8 or not day.isdigit():
                return code, {}
            points = []
            for line in data.get("data") or []:
                parts = str(line).split()
                if len(parts) < 2 or not re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", parts[0]):
                    continue
                try:
                    price = float(parts[1])
                    if math.isfinite(price) and price > 0:
                        points.append({"time": f"{parts[0][:2]}:{parts[0][2:]}", "price": price})
                except ValueError:
                    continue
            if len(points) < 2:
                return code, {}
            tz = "America/New_York" if code.startswith("us") else "Asia/Hong_Kong" if code.startswith("hk") else "Asia/Shanghai"
            return code, {
                "date": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                "points": points,
                "timezone": tz,
                "source": "腾讯财经",
            }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            return code, {}

    with ThreadPoolExecutor(max_workers=8) as pool:
        board["intraday"] = {code: value for code, value in pool.map(read_intraday, codes) if value}
    if board["series"]:
        board["updatedAt"] = now_iso()
    return board


LIVEBENCH_BASE = "https://livebench.ai"
LIVEBENCH_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
LIVEBENCH_SUITES = (
    ("long_agentic", "长程智能体", "Long Agentic"),
    ("reasoning", "推理", "Reasoning"),
    ("coding", "编码", "Coding"),
    ("browser", "浏览器操作", "Browser"),
    ("data_analysis", "数据分析", "Data Analysis"),
    ("research", "研究", "Research"),
    ("design", "设计", "Design"),
)


def _livebench_text(path: str) -> str:
    request = urllib.request.Request(
        f"{LIVEBENCH_BASE}/{path.lstrip('/')}",
        headers={"User-Agent": LIVEBENCH_UA, "Accept": "*/*"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT + 20) as response:
        return response.read().decode("utf-8", errors="replace")


def _release_date(value: str) -> str:
    return f"{value[:4]}-{value[4:6]}-{value[6:]}" if len(value) == 8 else value


def _livebench_release() -> tuple[str, list[str]]:
    """The newest 2.0 release id and every release before it.

    LiveBench ships its results under ``data/<YYYYMMDD>/`` and lists every
    release in the site bundle. Each release is a fresh set of questions, so
    the release id is also the leaderboard's "questions updated on" date.
    """
    html = _livebench_text("")
    match = re.search(r"static/js/main\.[a-z0-9]+\.js", html)
    if not match:
        raise ValueError("LiveBench 页面里没有找到脚本")
    script = match.group(0)
    bundle = _livebench_text(script)
    releases = re.search(r"\b\w+=\[(\"20\d{6}\"(?:,\"20\d{6}\")*)\]", bundle)
    if not releases:
        raise ValueError("LiveBench 脚本里没有找到发布列表")
    ids = re.findall(r"\"(20\d{6})\"", releases.group(1))
    if not ids:
        raise ValueError("LiveBench 发布列表为空")
    return max(ids), ids


def fetch_livebench() -> dict[str, Any]:
    """LiveBench 2.0: a contamination-free benchmark whose questions change every release.

    Scores are the mean task score per suite (0-100) from one run, as the site
    publishes them in ``table.csv``. ``breakdown.json`` says which parts and
    how many tasks make up each suite, which is what lets the board show the
    questions themselves rotate.
    """
    board: dict[str, Any] = {
        "key": "livebench",
        "name": "LiveBench 2.0",
        "metric": "平均任务得分 %",
        "sourceUrl": f"{LIVEBENCH_BASE}/",
        "updatedAt": "",
        "release": "",
        "releases": [],
        "suites": [],
        "rows": [],
        "error": "",
    }
    import csv
    import io

    try:
        release, release_ids = _livebench_release()
        board["release"] = _release_date(release)
        rows = list(csv.DictReader(io.StringIO(_livebench_text(f"data/{release}/table.csv"))))
        if not rows:
            raise ValueError("table.csv 为空")
        categories = json.loads(_livebench_text(f"data/{release}/categories.json"))
        breakdown = json.loads(_livebench_text(f"data/{release}/breakdown.json"))
        weights = (categories or {}).get("_overall_weights") or {}
        for key, label, group in LIVEBENCH_SUITES:
            parts = (breakdown.get(group) or {}).get("parts") or []
            board["suites"].append(
                {
                    "key": key,
                    "label": label,
                    "name": group,
                    "weight": weights.get(group),
                    "tasks": sum(int(part.get("tasks") or 0) for part in parts),
                    "parts": [
                        {"name": part.get("name"), "gloss": part.get("gloss"), "tasks": part.get("tasks")}
                        for part in parts
                    ],
                }
            )
        for row in rows:
            model = str(row.get("model") or "").strip()
            if not model:
                continue
            scores = {key: row.get(key) for key, _, _ in LIVEBENCH_SUITES}
            try:
                overall = sum(
                    float(scores[key]) * float(weights.get(group) or 0)
                    for key, _, group in LIVEBENCH_SUITES
                    if scores[key] not in (None, "", "-")
                ) / sum(float(value) for value in weights.values() if value)
            except (TypeError, ValueError, ZeroDivisionError):
                overall = None
            board["rows"].append(
                {
                    "rank": None,
                    "name": model,
                    "modelId": model,
                    "value": round(overall, 1) if overall is not None else None,
                    "scores": scores,
                    "url": f"{LIVEBENCH_BASE}/",
                }
            )
        board["rows"] = [row for row in board["rows"] if row["value"] is not None]
        board["rows"].sort(key=lambda row: row["value"], reverse=True)
        for rank, row in enumerate(board["rows"], start=1):
            row["rank"] = rank
        if not board["rows"]:
            raise ValueError("没有有效成绩")
        # the release list is the board's own change log: one entry per
        # round of questions the benchmark has published
        board["releases"] = [_release_date(value) for value in release_ids]
        board["updatedAt"] = now_iso()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        board["error"] = str(exc)
    return board


def build_board(settings: Settings | None = None) -> dict[str, Any]:
    from .aaleaderboard import fetch_aa_leaderboard
    from .productboard import fetch_products

    benchmarks = [fetch_benchmark(*spec) for spec in HF_BENCHMARKS]
    fetch_benchmark_sizes(benchmarks)
    products = (
        fetch_products(
            cache_path=settings.data_dir / "translate-cache.json",
            translate=bool(getattr(settings, "google_translate", True)),
        )
        if settings is not None
        else fetch_products()
    )
    return {
        "generatedAt": now_iso(),
        "benchmarks": benchmarks,
        "livebench": fetch_livebench(),
        "leaderboard": fetch_aa_leaderboard(),
        "products": products,
        "github": fetch_github(),
        "hfNew": fetch_hf_new(),
        "hfTrending": fetch_hf_trending(),
        "funding": fetch_funding(),
        "market": fetch_market_history(),
        "tickers": [{"code": code, "market": market, "domain": domain} for code, market, domain in TICKERS],
    }


def keep_last_good(payload: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """A source that failed this run keeps its previous rows instead of blanking the card."""
    if not old:
        return payload
    merged = dict(payload)
    # LiveBench rotates its questions per release; a failed refresh keeps the
    # last release on the board and says so instead of blanking the card
    livebench = payload.get("livebench") or {}
    if not livebench.get("rows") and (old.get("livebench") or {}).get("rows"):
        merged["livebench"] = {**old["livebench"], "error": livebench.get("error") or "refresh failed"}
    leaderboard = payload.get("leaderboard") or {}
    if not leaderboard.get("models") and (old.get("leaderboard") or {}).get("models"):
        merged["leaderboard"] = {**old["leaderboard"], "error": leaderboard.get("error") or "refresh failed"}
    # the product list only falls back when all three of its sources came back
    # empty; one source failing leaves the other two on the board
    products = payload.get("products") or {}
    if not products.get("products") and (old.get("products") or {}).get("products"):
        merged["products"] = {**old["products"], "error": products.get("error") or "refresh failed"}
    old_benchmarks = {row.get("key"): row for row in old.get("benchmarks") or []}
    merged["benchmarks"] = [
        old_benchmarks.get(row["key"], row) if not row["rows"] and old_benchmarks.get(row["key"], {}).get("rows") else row
        for row in payload.get("benchmarks") or old.get("benchmarks") or []
    ]
    previous_github = old.get("github") or {}
    current_github = dict(payload.get("github") or previous_github)
    old_periods = {row.get("key"): row for row in previous_github.get("periods") or []}
    current_github["periods"] = [
        old_periods.get(row["key"], row) if not row["rows"] and old_periods.get(row["key"], {}).get("rows") else row
        for row in current_github.get("periods") or []
    ]
    merged["github"] = current_github
    if not (payload.get("hfTrending") or {}).get("rows") and (old.get("hfTrending") or {}).get("rows"):
        merged["hfTrending"] = old["hfTrending"]
    if not any(p.get("items") for s in (payload.get("hfNew") or {}).get("periods") or [] for p in s.get("periods") or []):
        if old.get("hfNew"):
            merged["hfNew"] = old["hfNew"]
    merged["market"] = {
        **(payload.get("market") or {}),
        "series": {**(old.get("market") or {}).get("series", {}), **(payload.get("market") or {}).get("series", {})},
        "intraday": {
            **(old.get("market") or {}).get("intraday", {}),
            **(payload.get("market") or {}).get("intraday", {}),
        },
    }
    if not (payload.get("funding") or {}).get("items") and (old.get("funding") or {}).get("items"):
        merged["funding"] = old["funding"]
    return merged


def _targets(settings: Settings) -> list[Path]:
    paths = [settings.data_dir / "board.json"]
    site = settings.site_dir
    paths.append(site / "data" / "board.json")
    if (site / "app" / "index.html").is_file() or (site / "app").is_dir():
        paths.append(site / "app" / "data" / "board.json")
    return paths


def refresh_into(settings: Settings, *, output: Path | None = None) -> dict[str, Any]:
    targets = [output] if output else _targets(settings)
    old = load_json(targets[0].read_text(encoding="utf-8"), None) if targets[0].is_file() else None
    if not isinstance(old, dict):
        old = None
    payload = keep_last_good(build_board(settings), old)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    written = []
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        written.append(str(path))
    return {
        "paths": written,
        "generatedAt": payload["generatedAt"],
        "benchmarkRows": sum(len(board.get("rows") or []) for board in payload.get("benchmarks") or []),
        "githubRows": sum(len(period.get("rows") or []) for period in (payload.get("github") or {}).get("periods") or []),
        "hfNewRows": sum(
            len(period.get("items") or [])
            for section in (payload.get("hfNew") or {}).get("periods") or []
            for period in section.get("periods") or []
        ),
        "fundingRows": len((payload.get("funding") or {}).get("items") or []),
        "marketSeries": len((payload.get("market") or {}).get("series") or {}),
    }


def load_board(settings: Settings) -> dict[str, Any] | None:
    for path in _targets(settings):
        if path.is_file():
            data = load_json(path.read_text(encoding="utf-8"), None)
            if isinstance(data, dict):
                return data
    return None
