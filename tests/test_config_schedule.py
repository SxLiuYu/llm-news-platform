from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.db import parse_db_url
from app.schedule import CronError, next_run, validate_cron


def test_sqlite_url_relative_and_absolute(tmp_path):
    backend, options = parse_db_url("sqlite:///data/x.db")
    assert backend == "sqlite"
    assert options["path"].is_absolute()
    # compare path parts, not a string suffix: Windows uses "\\" as the separator
    assert options["path"].parts[-2:] == ("data", "x.db")

    backend, options = parse_db_url(f"sqlite:///{tmp_path}/abs.db")
    assert backend == "sqlite"
    assert options["path"] == tmp_path / "abs.db"


def test_mysql_url():
    backend, options = parse_db_url("mysql://user:p%40ss@db.example:3307/discovery")
    assert backend == "mysql"
    assert options["host"] == "db.example"
    assert options["port"] == 3307
    assert options["user"] == "user"
    assert options["password"] == "p@ss"
    assert options["database"] == "discovery"


def test_cron_validation_and_next_run():
    fields = validate_cron("0 8 * * *")
    assert fields[0] == "0"
    with pytest.raises(CronError):
        validate_cron("0 8 *")
    tz = ZoneInfo("Asia/Shanghai")
    upcoming = next_run("0 8 * * *", "Asia/Shanghai", now=datetime(2026, 11, 24, 9, 0, tzinfo=tz))
    assert upcoming == datetime(2026, 11, 25, 8, 0, tzinfo=tz)
    sunday = next_run("0 8 * * 7", "Asia/Shanghai", now=datetime(2026, 11, 24, 9, 0, tzinfo=tz))
    assert sunday == datetime(2026, 11, 29, 8, 0, tzinfo=tz)
