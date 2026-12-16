"""The migration runner: recorded once, ordered, and never silently swallowed."""

from __future__ import annotations

import sqlite3

import pytest

from app import db as db_module
from app.db import MIGRATIONS, apply_migrations, init_database
from tests.conftest import make_settings


def test_fresh_database_records_every_migration(tmp_path):
    db = init_database(make_settings(tmp_path))
    recorded = {
        str(row["key_name"]).split(":", 1)[1]
        for row in db.query("SELECT key_name FROM schema_meta WHERE key_name LIKE 'migration:%'")
    }
    assert recorded == {f"{table}.{column}" for table, column, _ in MIGRATIONS}


def test_second_run_applies_nothing(tmp_path):
    db = init_database(make_settings(tmp_path))
    assert apply_migrations(db) == [], "an applied migration must not run again"


def test_existing_columns_are_adopted_without_error(tmp_path):
    """A database created before the bookkeeping still starts: the ALTER fails
    with 'duplicate column', which is recorded as applied rather than raised."""
    db = init_database(make_settings(tmp_path))
    db.execute("DELETE FROM schema_meta WHERE key_name LIKE 'migration:%'")
    applied = apply_migrations(db)
    assert len(applied) == len(MIGRATIONS)


def test_a_real_failure_stops_the_startup(tmp_path, monkeypatch):
    """Any error that is not 'column already exists' must propagate."""
    db = init_database(make_settings(tmp_path))
    db.execute("DELETE FROM schema_meta WHERE key_name LIKE 'migration:%'")

    broken = MIGRATIONS + (("no_such_table", "x", "TEXT"),)
    monkeypatch.setattr(db_module, "MIGRATIONS", broken)
    with pytest.raises(Exception, match="no_such_table|no such table"):
        apply_migrations(db)


def test_a_duplicate_message_that_is_not_a_duplicate_column_raises(tmp_path, monkeypatch):
    """A MySQL-style duplicate *entry* error must not be read as 'column exists'."""
    db = init_database(make_settings(tmp_path))
    db.execute("DELETE FROM schema_meta WHERE key_name LIKE 'migration:%'")

    def boom(sql, *args):
        raise sqlite3.OperationalError("Duplicate entry '1' for key 'PRIMARY'")

    monkeypatch.setattr(db, "execute", boom)
    with pytest.raises(sqlite3.OperationalError):
        apply_migrations(db)
