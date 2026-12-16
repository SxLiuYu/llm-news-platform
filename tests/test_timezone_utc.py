"""The container runs with TZ=UTC; every date must follow settings.tz anyway.

A worker whose local time is UTC used to be able to label the daily brief and
the snapshot with the previous day (see the Dec 2026 audit). These tests pin
the process timezone to UTC and check that the configured zone still wins.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent


def _run_utc(code: str) -> str:
    """Run code in a child process with TZ=UTC and no inherited TZ."""
    env = {k: v for k, v in os.environ.items() if k != "TZ"}
    env["TZ"] = "UTC"
    env["PYTHONPATH"] = str(ROOT)
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_next_run_uses_settings_zone_under_tz_utc():
    """Without an explicit ``now``, next_run still schedules in settings.tz under TZ=UTC."""
    code = (
        "from datetime import datetime\n"
        "from app.schedule import next_run\n"
        "started = datetime.now().astimezone()\n"
        "nxt = next_run('0 8 * * *', 'Asia/Shanghai')\n"
        "print(started.isoformat())\n"
        "print(nxt.isoformat())\n"
    )
    started_text, nxt_text = _run_utc(code).splitlines()
    started = datetime.fromisoformat(started_text)
    nxt = datetime.fromisoformat(nxt_text)
    assert started.utcoffset() == timedelta(0), "the child must actually run in UTC"
    assert nxt.utcoffset() == timedelta(hours=8), "next_run must return a Shanghai-aware time"
    assert (nxt.hour, nxt.minute, nxt.second) == (8, 0, 0)
    # 08:00 Shanghai is 00:00 UTC, not 08:00 UTC
    assert nxt.astimezone(ZoneInfo("UTC")).hour == 0
    assert timedelta(0) < nxt - started <= timedelta(hours=25)


def test_day_key_uses_settings_zone_under_tz_utc():
    """Under TZ=UTC, day_key still follows the zone it is given, not the system."""
    # 2026-11-24 17:00 UTC == 2026-11-25 01:00 Asia/Shanghai
    stamp_ms = int(
        datetime(2026, 11, 24, 17, 0, tzinfo=ZoneInfo("UTC")).timestamp() * 1000
    )
    code = (
        "from app.brief import day_key\n"
        f"stamp_ms = {stamp_ms}\n"
        "print(day_key(stamp_ms, 'Asia/Shanghai'))\n"
        "print(day_key(stamp_ms, 'UTC'))\n"
    )
    shanghai, utc = _run_utc(code).splitlines()
    assert shanghai == "2026-11-25"
    assert utc == "2026-11-24"


def test_snapshot_date_follows_settings_tz_under_tz_utc(tmp_path):
    """With TZ=UTC in the environment, a Shanghai-configured instance still
    labels its snapshot with the Shanghai date."""
    db_path = (tmp_path / "tz.db").as_posix()
    # Freeze "now" at 2026-11-24 17:00 UTC == 2026-11-25 01:00 Asia/Shanghai, so
    # a system-timezone fallback would produce a different day and be caught.
    code = f"""
import json, pathlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from tests.conftest import make_settings
from app import snapshot
from app.db import init_database

FROZEN = datetime(2026, 11, 24, 17, 0, tzinfo=timezone.utc)


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FROZEN.astimezone(tz) if tz else FROZEN.replace(tzinfo=None)


snapshot.datetime = FrozenDatetime
s = make_settings(pathlib.Path({str(tmp_path)!r}), db_url='sqlite:///{db_path}', tz='Asia/Shanghai')
db = init_database(s)
# a brief without a date forces the fallback to the configured zone
db.execute("INSERT INTO briefs (brief_id, kind, day, title, markdown, created_at, payload) "
           "VALUES ('b1', 'daily', '2026-01-01', 'x', '# x', 0, ?)",
           (json.dumps({{'hot': [], 'top': []}}),))
expected = FROZEN.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')
system = FROZEN.replace(tzinfo=None).strftime('%Y-%m-%d')
daily = snapshot._daily(db, s, [], 0)
print(daily.get('date'), expected, system)
"""
    out = _run_utc(code).split()
    assert len(out) == 3, out
    snapshot_date, shanghai_date, system_date = out
    assert shanghai_date == "2026-11-25" and system_date == "2026-11-24", out
    assert snapshot_date == shanghai_date, (
        f"snapshot date {snapshot_date} must be the configured-zone date {shanghai_date}"
    )
