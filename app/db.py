"""Portable storage layer: SQLite by default, MySQL for production.

SQL is written with ``?`` placeholders. For MySQL they are rewritten to ``%s``.
Every write path avoids dialect-specific upserts so both engines behave the
same. Timestamps are integer milliseconds since the Unix epoch.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence
from urllib.parse import unquote, urlparse

from .config import ROOT
from .util import now_ms

SCHEMA_PATH = ROOT / "sql" / "schema.sql"
SCHEMA_VERSION = "5"

# Columns added after the first release: fresh databases get them from
# schema.sql, existing ones from these ALTERs.
MIGRATIONS = (
    ("signals", "score", "REAL"),
    ("signals", "score_status", "VARCHAR(20)"),
    ("signals", "scored_at", "BIGINT"),
    ("signals", "prompt_version", "VARCHAR(64)"),
    ("signals", "body", "TEXT"),
    ("signals", "view_meta", "TEXT"),
    ("signals", "extract_status", "VARCHAR(20)"),
    ("signals", "extracted_at", "BIGINT"),
    ("signals", "extract_rev", "INTEGER"),
    ("briefs", "payload", "TEXT"),
    ("channels", "sort_order", "INTEGER"),
)

INDEXES = (
    "CREATE UNIQUE INDEX ux_signals_url_key ON signals (url_key)",
    "CREATE UNIQUE INDEX ux_signals_dedup_key ON signals (dedup_key)",
    "CREATE INDEX ix_signals_published_at ON signals (published_at)",
    "CREATE INDEX ix_signals_source_id ON signals (source_id)",
    "CREATE INDEX ix_channel_entries_signal ON channel_entries (signal_id)",
    "CREATE INDEX ix_channel_rules_channel ON channel_rules (channel_id)",
    "CREATE INDEX ix_briefs_kind_day ON briefs (kind, day)",
    "CREATE INDEX ix_job_runs_job ON job_runs (job, started_at)",
    "CREATE INDEX ix_signal_scores_signal ON signal_scores (signal_id, prompt_version)",
    "CREATE INDEX ix_clusters_last_seen ON clusters (last_seen)",
    "CREATE INDEX ix_cluster_members_signal ON cluster_members (signal_id)",
    "CREATE INDEX ix_arena_votes_created ON arena_votes (created_at)",
)


class DatabaseError(RuntimeError):
    pass


def parse_db_url(url: str) -> tuple[str, dict[str, Any]]:
    """Return (backend, connection options) for a DB_URL."""
    parsed = urlparse(url)
    scheme = parsed.scheme.split("+", 1)[0]
    if scheme == "sqlite":
        # sqlite:///relative.db (three slashes, relative) or
        # sqlite:////absolute/path.db (four slashes, absolute).
        prefix = "sqlite://"
        rest = url[len(prefix):] if url.startswith(prefix) else ""
        if rest.startswith("/"):
            rest = rest[1:]
        rest = rest.split("?", 1)[0]
        if not rest:
            raise DatabaseError("sqlite DB_URL must include a file path")
        db_path = Path(rest).expanduser()
        if not db_path.is_absolute():
            db_path = ROOT / db_path
        return "sqlite", {"path": db_path}
    if scheme == "mysql":
        if not parsed.hostname:
            raise DatabaseError("mysql DB_URL must include a host")
        return "mysql", {
            "host": parsed.hostname,
            "port": parsed.port or 3306,
            "user": unquote(parsed.username or ""),
            "password": unquote(parsed.password or ""),
            "database": (parsed.path or "/").lstrip("/") or "discovery",
        }
    raise DatabaseError(f"unsupported DB_URL scheme: {parsed.scheme or '(none)'}")


def _translate(sql: str) -> str:
    return sql.replace("?", "%s")


# SQLite raises IntegrityError for every constraint, so the exception type
# alone says nothing about which one failed. Only these messages mean "the row
# is already there"; NOT NULL, CHECK and foreign-key violations must still raise.
_DUPLICATE_MARKERS = ("unique constraint failed", "primary key")


def _is_duplicate_error(exc: Exception) -> bool:
    """True only for a primary-key / unique-constraint collision.

    SQLite: match the message ("UNIQUE constraint failed: t.id", which also
    covers a PRIMARY KEY conflict). MySQL: match error 1062 (ER_DUP_ENTRY).
    Anything else -- NOT NULL, CHECK, foreign key -- returns False so the
    caller re-raises it.
    """
    if not isinstance(exc, sqlite3.IntegrityError):
        code = getattr(exc, "args", ())
        return bool(code) and code[0] == 1062
    text = str(exc).lower()
    return any(marker in text for marker in _DUPLICATE_MARKERS)


def _is_duplicate_column_error(exc: Exception) -> bool:
    """True only for ``ALTER TABLE ADD COLUMN`` on a column that already exists.

    SQLite says "duplicate column name: x"; MySQL uses error 1060 (ER_DUP_FIELDNAME).
    Deliberately narrower than ``_is_duplicate_error``: a duplicate *key* inside a
    migration is a real failure, not "column already exists".
    """
    args = getattr(exc, "args", ())
    if args and args[0] == 1060:
        return True
    return "duplicate column" in str(exc).lower()


def _applied_migrations(db: "Database") -> set[str]:
    rows = db.query(
        "SELECT key_name FROM schema_meta WHERE key_name LIKE 'migration:%'"
    )
    return {str(row["key_name"]).split(":", 1)[1] for row in rows}


def apply_migrations(db: "Database") -> list[str]:
    """Apply every MIGRATIONS entry that has not run yet, in order.

    Each entry is recorded in ``schema_meta`` as ``migration:<id>`` once it
    succeeds, so a re-run is a no-op and a failure stops the startup instead of
    being swallowed. A column that already exists (a database created before
    this bookkeeping, or by schema.sql) is recorded as applied without error,
    which keeps the first run on an old database working.
    """
    done = _applied_migrations(db)
    applied: list[str] = []
    for table, column, ddl in MIGRATIONS:
        migration_id = f"{table}.{column}"
        if migration_id in done:
            continue
        sql = f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"
        try:
            db.execute(sql)
        except Exception as exc:  # the column is already there
            if not _is_duplicate_column_error(exc):
                raise
        db.upsert(
            "schema_meta",
            {"key_name": f"migration:{migration_id}"},
            {"value_text": str(now_ms())},
        )
        applied.append(migration_id)
    return applied


class Database:
    def __init__(self, url: str):
        self.url = url
        self.backend, self.options = parse_db_url(url)
        if self.backend == "sqlite":
            self.options["path"].parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[Any]:
        if self.backend == "sqlite":
            conn = sqlite3.connect(
                self.options["path"], timeout=30, isolation_level=None
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            try:
                yield conn
            finally:
                conn.close()
        else:
            import pymysql
            from pymysql.cursors import DictCursor

            conn = pymysql.connect(
                host=self.options["host"],
                port=self.options["port"],
                user=self.options["user"],
                password=self.options["password"],
                database=self.options["database"],
                charset="utf8mb4",
                cursorclass=DictCursor,
                autocommit=True,
                connect_timeout=10,
                read_timeout=60,
                write_timeout=60,
            )
            try:
                yield conn
            finally:
                conn.close()

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if self.backend == "sqlite":
                cur = conn.execute(sql, tuple(params))
                return [dict(row) for row in cur.fetchall()]
            with conn.cursor() as cur:
                cur.execute(_translate(sql), tuple(params))
                return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self.connect() as conn:
            if self.backend == "sqlite":
                cur = conn.execute(sql, tuple(params))
                return cur.rowcount
            with conn.cursor() as cur:
                return cur.execute(_translate(sql), tuple(params))

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> int:
        if not rows:
            return 0
        with self.connect() as conn:
            if self.backend == "sqlite":
                cur = conn.executemany(sql, [tuple(r) for r in rows])
                return cur.rowcount
            with conn.cursor() as cur:
                return cur.executemany(_translate(sql), [tuple(r) for r in rows])

    def insert(
        self, table: str, values: dict[str, Any], *, ignore_duplicate: bool = False
    ) -> None:
        """Insert one row.

        ``ignore_duplicate`` turns a primary-key/unique collision into a no-op
        instead of an error, so a write replayed with the same key (an append-
        only row like ``signal_scores``) stays idempotent on both engines.
        """
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        sql = f"INSERT INTO {table} ({columns}) VALUES ({marks})"
        try:
            self.execute(sql, tuple(values.values()))
        except Exception as exc:
            if ignore_duplicate and _is_duplicate_error(exc):
                return
            raise

    def update(self, table: str, key: dict[str, Any], values: dict[str, Any]) -> int:
        if not values:
            return 0
        sets = ", ".join(f"{col}=?" for col in values)
        where = " AND ".join(f"{col}=?" for col in key)
        return self.execute(
            f"UPDATE {table} SET {sets} WHERE {where}",
            tuple(values.values()) + tuple(key.values()),
        )

    def upsert(self, table: str, key: dict[str, Any], values: dict[str, Any]) -> None:
        where = " AND ".join(f"{col}=?" for col in key)
        if self.query_one(f"SELECT 1 AS one FROM {table} WHERE {where}", tuple(key.values())):
            self.update(table, key, values)
        else:
            self.insert(table, {**key, **values})

    def init_schema(self) -> None:
        raw = SCHEMA_PATH.read_text(encoding="utf-8")
        lines = [line for line in raw.splitlines() if not line.strip().startswith("--")]
        statements = [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]
        with self.connect() as conn:
            for stmt in statements:
                sql = stmt if self.backend == "sqlite" else _translate(stmt)
                if self.backend == "sqlite":
                    conn.execute(sql)
                else:
                    with conn.cursor() as cur:
                        cur.execute(sql)
        apply_migrations(self)
        for index_sql in INDEXES:
            sql = index_sql if self.backend == "sqlite" else _translate(index_sql)
            try:
                with self.connect() as conn:
                    if self.backend == "sqlite":
                        conn.execute(sql)
                    else:
                        with conn.cursor() as cur:
                            cur.execute(sql)
            except Exception as exc:  # duplicate index on MySQL
                text = str(exc).lower()
                if "exists" not in text and "duplicate" not in text:
                    raise
        self.upsert(
            "schema_meta",
            {"key_name": "schema_version"},
            {"value_text": SCHEMA_VERSION},
        )

    def ping(self) -> bool:
        try:
            self.query_one("SELECT 1 AS one")
            return True
        except Exception:
            return False


def db_from_settings(settings: Any | None = None) -> Database:
    if settings is None:
        from .config import get_settings

        settings = get_settings()
    return Database(settings.db_url)


def init_database(settings: Any | None = None) -> Database:
    db = db_from_settings(settings)
    db.init_schema()
    return db
