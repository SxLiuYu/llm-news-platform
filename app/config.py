"""Configuration for Discovery One.

All secrets come from environment variables or a local ``.env`` file. Nothing
is hard-coded, and importing this module never performs network I/O.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(
    os.environ.get("DISCOVERY_ROOT")
    or Path(__file__).resolve().parents[1]
)


def load_dotenv(path: Path | None = None) -> None:
    """Load KEY=VALUE pairs from .env without overwriting real environment."""
    env_path = path or ROOT / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = _env(name, "1" if default else "0").lower()
    return raw in {"1", "true", "yes", "on"}


def _path(name: str, default: str) -> Path:
    raw = Path(_env(name, default)).expanduser()
    return raw if raw.is_absolute() else ROOT / raw


def _ports(name: str, default: str) -> tuple[int, ...]:
    ports: list[int] = []
    for part in _env(name, default).split(","):
        part = part.strip()
        if part.isdigit():
            ports.append(int(part))
    return tuple(ports) or (80, 443)


@dataclass(frozen=True)
class Settings:
    root: Path
    db_url: str
    demo_mode: bool
    admin_token: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    feishu_app_id: str
    feishu_app_secret: str
    feishu_chat_id: str
    site_dir: Path
    data_dir: Path
    sources_file: Path
    channels_file: Path
    data_file: Path
    jina_base_url: str
    jina_api_key: str
    jina_timeout: int
    x_api_base: str
    x_bearer_token: str
    x_timeout: int
    youtube_api_base: str
    youtube_api_key: str
    youtube_timeout: int
    browser_timeout_ms: int
    browser_wait_ms: int
    browser_headless: bool
    browser_executable_path: str
    tz: str
    daily_cron: str
    fetch_timeout: int
    fetch_max_bytes: int
    fetch_max_redirects: int
    fetch_user_agent: str
    fetch_allowed_ports: tuple[int, ...]
    webhook_url: str = ""
    webhook_timeout: int = 15
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_to: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    scoring_enabled: bool = True
    scoring_calls: int = 2
    scoring_budget: int = 200
    analyze_budget: int = 2000
    translate_budget: int = 120
    # free Google Translate fallback for titles, summaries and bodies that the
    # model budget could not reach (a stateless Pages run has no cache)
    google_translate: bool = True
    llm_concurrency: int = 6
    llm_fallback_model: str = ""
    auto_admin_token: bool = True
    papers_min_signal: int = 55
    # production keeps unaccepted preprints out through the quality floor, not a
    # hard "must have Hugging Face upvotes" gate; heat also fails on some hosts
    arxiv_require_heat: bool = False
    arxiv_max_per_day: int = 10
    x_min_chars: int = 30
    x_daily_cap_p0: int = 5
    x_daily_cap: int = 2
    collect_concurrency: int = 4
    reader_concurrency: int = 4
    # refresh the industry data board (benchmarks, trends, funding, quotes)
    # at the end of each pipeline run
    board_enabled: bool = True
    # the daily collector publishes its snapshot here; when set, the app serves
    # that document at /app/data/discovery-one.json (with the baked file as
    # fallback), so content updates need no rebuild
    snapshot_upstream: str = ""
    # Production collection chains ported onto the OSS collectors: Hacker News
    # uses the official Firebase API (no credential), Xiaohongshu is delivered
    # by UDA subscription batches through OBS (token + read-only object creds).
    uda_api_base: str = "https://uda.modelbest.co"
    uda_api_token: str = ""
    uda_subscription_prefix: str = "discovery-one-xhs-"
    uda_batch_bucket: str = "crawl-l0"
    uda_batch_lookback_days: int = 30
    uda_checksum_fallback: bool = False
    obs_endpoint: str = ""
    obs_region: str = "cn-north-4"
    obs_access_key_id: str = ""
    obs_secret_access_key: str = ""
    obs_security_token: str = ""
    # Read-only bridge to the production-schema database that the production
    # collector/jobs write in this environment (dev): titles, links and
    # summaries come across; body parsing stays in app.reader.
    mirror_db_url: str = ""
    # In dev the production database connection already exists as MYSQL_*;
    # building the DSN from it avoids duplicating the password in MIRROR_DB_URL.
    mirror_from_mysql: bool = False
    mirror_lookback_days: int = 7
    mirror_max_items: int = 1000
    arena_lmring_url: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            root=ROOT,
            db_url=_env("DB_URL", "sqlite:///data/discovery.db"),
            demo_mode=_bool("DEMO_MODE", True),
            admin_token=_env("ADMIN_TOKEN"),
            llm_base_url=_env("LLM_BASE_URL").rstrip("/"),
            llm_api_key=_env("LLM_API_KEY"),
            llm_model=_env("LLM_MODEL"),
            feishu_app_id=_env("FEISHU_APP_ID"),
            feishu_app_secret=_env("FEISHU_APP_SECRET"),
            feishu_chat_id=_env("FEISHU_CHAT_ID"),
            site_dir=_path("SITE_DIR", "site"),
            snapshot_upstream=_env("SNAPSHOT_UPSTREAM"),
            uda_api_base=_env("UDA_API_BASE", "https://uda.modelbest.co").rstrip("/"),
            uda_api_token=_env("UDA_API_TOKEN"),
            uda_subscription_prefix=_env("UDA_SUBSCRIPTION_PREFIX", "discovery-one-xhs-"),
            uda_batch_bucket=_env("UDA_BATCH_BUCKET", "crawl-l0"),
            uda_batch_lookback_days=_int("UDA_BATCH_LOOKBACK_DAYS", 30),
            uda_checksum_fallback=_bool("UDA_CHECKSUM_FALLBACK", False),
            obs_endpoint=_env("OBS_ENDPOINT").rstrip("/"),
            obs_region=_env("OBS_REGION", "cn-north-4"),
            obs_access_key_id=_env("OBS_ACCESS_KEY_ID"),
            obs_secret_access_key=_env("OBS_SECRET_ACCESS_KEY"),
            obs_security_token=_env("OBS_SECURITY_TOKEN"),
            mirror_db_url=_env("MIRROR_DB_URL"),
            mirror_from_mysql=_bool("MIRROR_FROM_MYSQL", False),
            mirror_lookback_days=_int("MIRROR_LOOKBACK_DAYS", 7),
            mirror_max_items=_int("MIRROR_MAX_ITEMS", 1000),
            arena_lmring_url=_env("ARENA_LMRING_URL").rstrip("/"),
            data_dir=_path("DATA_DIR", "data"),
            sources_file=_path("SOURCES_FILE", "seeds/sources.demo.json"),
            channels_file=_path("CHANNELS_FILE", "seeds/channels.demo.json"),
            data_file=_path("DATA_FILE", "seeds/data.demo.json"),
            jina_base_url=_env("JINA_BASE_URL", "https://r.jina.ai").rstrip("/"),
            jina_api_key=_env("JINA_API_KEY"),
            jina_timeout=_int("JINA_TIMEOUT", 30),
            x_api_base=_env("X_API_BASE", "https://api.x.com/2").rstrip("/"),
            x_bearer_token=_env("X_BEARER_TOKEN"),
            x_timeout=_int("X_TIMEOUT", 20),
            youtube_api_base=_env("YOUTUBE_API_BASE", "https://www.googleapis.com/youtube/v3").rstrip("/"),
            youtube_api_key=_env("YOUTUBE_API_KEY"),
            youtube_timeout=_int("YOUTUBE_TIMEOUT", 20),
            browser_timeout_ms=_int("BROWSER_TIMEOUT_MS", 20000),
            browser_wait_ms=_int("BROWSER_WAIT_MS", 2500),
            browser_headless=_bool("BROWSER_HEADLESS", True),
            browser_executable_path=_env("BROWSER_EXECUTABLE_PATH"),
            tz=_env("TZ", "Asia/Shanghai"),
            daily_cron=_env("DAILY_CRON", "0 8 * * *"),
            fetch_timeout=_int("FETCH_TIMEOUT_SECONDS", 15),
            fetch_max_bytes=_int("FETCH_MAX_BYTES", 2 * 1024 * 1024),
            fetch_max_redirects=_int("FETCH_MAX_REDIRECTS", 4),
            fetch_user_agent=_env(
                "FETCH_USER_AGENT",
                "DiscoveryOneBot/0.1 (+https://example.invalid/discovery-one)",
            ),
            fetch_allowed_ports=_ports("FETCH_ALLOWED_PORTS", "80,443"),
            webhook_url=_env("WEBHOOK_URL"),
            webhook_timeout=_int("WEBHOOK_TIMEOUT", 15),
            smtp_host=_env("SMTP_HOST"),
            smtp_port=_int("SMTP_PORT", 587),
            smtp_user=_env("SMTP_USER"),
            smtp_password=_env("SMTP_PASSWORD"),
            smtp_from=_env("SMTP_FROM"),
            smtp_to=_env("SMTP_TO"),
            smtp_starttls=_bool("SMTP_STARTTLS", True),
            smtp_ssl=_bool("SMTP_SSL", False),
            scoring_enabled=_bool("SCORING_ENABLED", True),
            scoring_calls=_int("SCORING_CALLS", 2),
            scoring_budget=_int("SCORING_BUDGET", 200),
            analyze_budget=_int("ANALYZE_BUDGET", 2000),
            translate_budget=_int("TRANSLATE_BUDGET", 120),
            google_translate=_bool("GOOGLE_TRANSLATE", True),
            llm_concurrency=_int("LLM_CONCURRENCY", 6),
            llm_fallback_model=_env("LLM_FALLBACK_MODEL"),
            auto_admin_token=_bool("ADMIN_TOKEN_AUTO", True),
            papers_min_signal=_int("PAPERS_MIN_SIGNAL", 55),
            arxiv_require_heat=_bool("ARXIV_REQUIRE_HEAT", False),
            arxiv_max_per_day=_int("ARXIV_MAX_PER_DAY", 10),
            x_min_chars=_int("X_MIN_CHARS", 30),
            x_daily_cap_p0=_int("X_DAILY_CAP_P0", 5),
            x_daily_cap=_int("X_DAILY_CAP", 2),
            collect_concurrency=_int("COLLECT_CONCURRENCY", 4),
            reader_concurrency=_int("READER_CONCURRENCY", 4),
            board_enabled=_bool("BOARD_ENABLED", True),
        )

    @property
    def llm_models(self) -> list[str]:
        """Primary models first (comma-separated LLM_MODEL), then the fallbacks."""
        models: list[str] = []
        for group in (self.llm_model, self.llm_fallback_model):
            for name in (group or "").split(","):
                name = name.strip()
                if name and name not in models:
                    models.append(name)
        return models

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)

    @property
    def feishu_enabled(self) -> bool:
        return bool(self.feishu_app_id and self.feishu_app_secret and self.feishu_chat_id)

    @property
    def webhook_enabled(self) -> bool:
        return bool(self.webhook_url)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_to and (self.smtp_from or self.smtp_user))

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.site_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv()
    settings = Settings.from_env()
    # keys saved in the 系统配置 panel overlay the environment
    from .dependencies import apply

    return apply(settings)


def reset_settings_cache() -> None:
    """Test helper: re-read environment on the next get_settings()."""
    get_settings.cache_clear()
