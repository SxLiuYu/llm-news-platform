"""Background worker: collect → analyze → channels → brief → optional delivery."""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .brief import build_daily, build_weekly
from .channels import recompute_channels
from .config import Settings, get_settings
from .db import Database, init_database
from .delivery.digest import build_digest
from .delivery.email import send_digest as send_email_digest
from .delivery.errors import DeliveryError
from .delivery.feishu import send_daily
from .delivery.webhook import send_digest as send_webhook_digest
from .papers import qualify as qualify_papers
from .pipeline.collect import collect_all
from .pipeline.localize import localize_pending, warm_translation_cache
from .pipeline.seed import seed_demo
from .pipeline.tagging import analyze_pending
from .reader.view import extract_pending, translate_pending
from .relevance import recompute as recompute_relevance
from .schedule import next_run
from .scoring.score import score_pending
from .snapshot import write_snapshot
from .util import now_ms, truncate_bytes

log = logging.getLogger("worker")


def _record_job(db: Database, started: int, status: str, stats: dict[str, Any]) -> None:
    try:
        db.insert(
            "job_runs",
            {
                "run_id": uuid.uuid4().hex,
                "job": "pipeline",
                "started_at": started,
                "finished_at": now_ms(),
                "status": status,
                "stats": truncate_bytes(json.dumps(stats, ensure_ascii=False, default=str), 60000),
            },
        )
    except Exception:
        log.exception("failed to record job run")


def run_pipeline(
    db: Database,
    settings: Settings,
    *,
    collect_network: bool | None = None,
    refresh_demo: bool = False,
    weekly: bool | None = None,
) -> dict[str, Any]:
    started = now_ms()
    stats: dict[str, Any] = {}
    try:
        if refresh_demo:
            stats["seed"] = seed_demo(db, settings, refresh_signals=True)
        elif settings.demo_mode:
            # re-date the synthetic signals on every run so the 24h digest never goes stale
            stats["seed"] = seed_demo(db, settings, refresh_signals=True)

        # Production collection runs in the production-schema database; mirror
        # its recent items in before analysis so the same run scores and reads them.
        if settings.mirror_db_url and not settings.demo_mode:
            try:
                from .pipeline.mirror import mirror_prod_signals

                stats["mirror"] = mirror_prod_signals(db, settings)
            except Exception as exc:  # noqa: BLE001 - an upstream outage must not fail the pipeline
                log.exception("production signal mirror failed")
                stats["mirror_error"] = f"{type(exc).__name__}: {exc}"

        should_collect = collect_network if collect_network is not None else not settings.demo_mode
        if should_collect:
            stats["collect"] = collect_all(db, settings)
            # 小红书 is delivered by UDA batches rather than a page collector;
            # ingest it with the same run so both chains share one cadence.
            try:
                from .pipeline.uda_xhs import ingest_uda_xhs

                stats["uda_xhs"] = ingest_uda_xhs(db, settings)
            except Exception as exc:  # noqa: BLE001 - UDA outage must not fail the pipeline
                log.exception("UDA XHS ingest failed")
                stats["uda_xhs_error"] = f"{type(exc).__name__}: {exc}"
        else:
            log.info("collection skipped (demo mode or --no-collect)")

        stats["analyze"] = analyze_pending(db, settings)
        # model enrichment only covers the newest signals; fill the rest of the
        # titles and summaries so cards and decks are Chinese too
        stats["localize"] = localize_pending(db, settings)
        # pre-fill the persistent title cache so the boards never wait on a
        # translation call (product summaries are translated at board refresh)
        stats["zhcache"] = warm_translation_cache(db, settings)
        # the last two days pass the relevance gate so mixed feeds stay clean
        stats["relevance"] = recompute_relevance(db, settings, days=2)
        stats["papers"] = qualify_papers(db, settings, days=2)
        stats["scoring"] = score_pending(db, settings)
        stats["reader"] = extract_pending(db, settings)
        # cached bodies from earlier runs may precede the translation pass
        stats["translate"] = translate_pending(db, settings)
        stats["channels"] = recompute_channels(db)
        stats["daily"] = build_daily(db, settings)
        if weekly is True or (weekly is None and datetime.now(ZoneInfo(settings.tz)).weekday() == 0):
            stats["weekly"] = build_weekly(db, settings)
        stats["snapshot"] = write_snapshot(db, settings)
        if settings.board_enabled:
            try:
                from .databoard import refresh_into

                stats["board"] = refresh_into(settings)
            except Exception as exc:  # noqa: BLE001 - a data board outage must not fail the run
                log.warning("data board refresh failed: %s", exc)
                stats["board_error"] = str(exc)

        if settings.feishu_enabled:
            try:
                stats["feishu"] = send_daily(db, settings)
            except DeliveryError as exc:
                stats["feishu_error"] = str(exc)
                log.warning("Feishu delivery failed: %s", exc)

        if settings.webhook_enabled or settings.email_enabled:
            digest = build_digest(db, settings)
            if settings.webhook_enabled:
                try:
                    stats["webhook"] = send_webhook_digest(settings, digest)
                except DeliveryError as exc:
                    stats["webhook_error"] = str(exc)
                    log.warning("Webhook delivery failed: %s", exc)
            if settings.email_enabled:
                try:
                    stats["email"] = send_email_digest(settings, digest)
                except DeliveryError as exc:
                    stats["email_error"] = str(exc)
                    log.warning("Email delivery failed: %s", exc)

        _record_job(db, started, "ok", stats)
        log.info("pipeline done in %.1fs", (now_ms() - started) / 1000)
        return stats
    except Exception as exc:
        _record_job(db, started, "error", {"error": f"{type(exc).__name__}: {exc}"})
        raise


def run_loop(settings: Settings | None = None, db: Database | None = None) -> None:
    settings = settings or get_settings()
    db = db or init_database(settings)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    log.info("worker loop starting; DAILY_CRON=%s TZ=%s", settings.daily_cron, settings.tz)
    while True:
        for attempt in range(1, 4):
            try:
                run_pipeline(db, settings)
                break
            except Exception:
                log.exception("pipeline run failed (attempt %s/3)", attempt)
                if attempt < 3:
                    time.sleep(min(60, 5 * 2 ** (attempt - 1)))
        target = next_run(settings.daily_cron, settings.tz)
        log.info("next run at %s", target.isoformat())
        while True:
            remaining = (target - datetime.now(target.tzinfo)).total_seconds()
            if remaining <= 0:
                break
            time.sleep(min(30.0, remaining))


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Discovery One worker")
    parser.add_argument("--loop", action="store_true", help="run forever on DAILY_CRON")
    parser.add_argument("--once", action="store_true", help="run one cycle (default)")
    parser.add_argument("--collect", dest="collect", action="store_true", default=None, help="force network collection")
    parser.add_argument("--no-collect", dest="collect", action="store_false", help="skip collection")
    parser.add_argument("--refresh-demo", action="store_true", help="re-date synthetic demo signals first")
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.loop:
        run_loop(settings)
        return 0
    db = init_database(settings)
    stats = run_pipeline(db, settings, collect_network=args.collect, refresh_demo=args.refresh_demo)
    print(json.dumps(stats, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
