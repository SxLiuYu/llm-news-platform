"""Regression tests for the Dec 2026 health audit fixes.

Coverage:
- prompt version upgrade triggers re-scoring, and the version covers the user-message template
- demo scoring uses distinct run_ids, and a replayed run reuses its score rows
- `Database.insert(ignore_duplicate=True)` is idempotent on a repeated key while
  NOT NULL / CHECK violations still raise
- robots cache stays bounded and reports hit/miss/eviction counters, exposed on /api/health
- insert failures that are not duplicate keys (NOT NULL / CHECK / duplicate entry) still raise
- prompt version covers the input template, and the message body stays inside its budget
- since parameter parsing handles seconds/milliseconds
- daily payload batches scored types, and its generation query count does not grow with items
- the OpenAPI spec lists every MCP tool and those documented paths are callable
"""

from __future__ import annotations

from app.db import init_database
from app.pipeline.seed import seed_demo
from app.query import _parse_since
from app.scoring import rubric, score
from app.util import now_ms
from tests.conftest import make_settings


def _stub_robots_fetch(monkeypatch) -> None:
    """Keep the robots cache tests offline: robots.txt is always a 404."""
    from app import robots
    from app.fetch import FetchResult

    def fake_get(url, **kwargs):
        return FetchResult(url=url, status=404, headers={"content-type": "text/plain"}, body=b"")

    monkeypatch.setattr(robots, "safe_get", fake_get)


def test_prompt_version_upgrade_triggers_rescore(tmp_path):
    """When prompt version changes, old scores are discarded and re-run."""
    from app import llm

    settings = make_settings(tmp_path, llm_base_url="http://llm", llm_model="test")
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    # Mark all signals as scored with old prompt version
    old_pv = "v1"
    current_pv = rubric.prompt_version()
    db.execute(
        "UPDATE signals SET prompt_version=?, score_status='scored', score=75 WHERE analysis IS NOT NULL",
        (old_pv,),
    )

    original_complete = llm.complete_json
    llm.complete_json = lambda *a, **k: {"attentionScore": 88, "contentType": "model_release"}
    try:
        result = score.score_pending(db, settings, limit=5)
        assert result["scored"] == 5, "should rescore signals with old prompt_version"

        rescored = db.query("SELECT prompt_version FROM signals WHERE score_status='scored' ORDER BY scored_at DESC LIMIT 5")
        for row in rescored:
            assert row["prompt_version"] == current_pv, "rescored signals should have current prompt_version"
    finally:
        llm.complete_json = original_complete


def test_demo_scoring_uses_distinct_run_ids(tmp_path):
    """Each demo scoring run gets a unique run_id to avoid score_id collisions."""
    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    score.score_pending(db, settings, limit=5)
    run_ids = {row["run_id"] for row in db.query("SELECT DISTINCT run_id FROM signal_scores")}
    assert len(run_ids) == 1
    assert list(run_ids)[0].startswith("demo-")

    score.score_pending(db, settings, limit=5)
    run_ids_after = {row["run_id"] for row in db.query("SELECT DISTINCT run_id FROM signal_scores")}
    assert len(run_ids_after) == 2, "second run should create a distinct run_id"


def test_robots_cache_stays_bounded(settings, monkeypatch):
    """The robots cache evicts old entries when it exceeds its configured bound."""
    from app import robots

    _stub_robots_fetch(monkeypatch)
    robots.clear_cache()
    robots.reset_stats()
    bound = robots.cache_stats()["max_entries"]
    for i in range(bound + 100):
        origin = f"https://site{i}.example"
        robots.robots_text(origin, settings)
    stats = robots.cache_stats()
    assert stats["entries"] == bound, "cache grew beyond limit"
    assert stats["evictions"] == 100, "the oldest 100 entries should be evicted"


def test_since_handles_seconds_and_milliseconds(settings):
    """_parse_since distinguishes epoch seconds (10 digits) from milliseconds (13 digits)."""
    sec_ts = "1700000000"  # 10 digits: epoch seconds
    ms_ts = "1700000000000"  # 13 digits: epoch milliseconds

    result_sec = _parse_since(sec_ts, settings)
    result_ms = _parse_since(ms_ts, settings)

    assert result_sec == 1700000000 * 1000, "10-digit timestamp should be treated as seconds"
    assert result_ms == 1700000000000, "13-digit timestamp should be treated as milliseconds"


def test_daily_payload_batches_scored_types(tmp_path):
    """build_daily_payload reads signal_scores in one batch, not per-signal."""
    from app.scoring import daily

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    score.score_pending(db, settings, limit=20)

    query_count = [0]
    original_query = db.query

    def counting_query(sql, *args):
        if "signal_scores" in sql:
            query_count[0] += 1
        return original_query(sql, *args)

    db.query = counting_query
    try:
        now = now_ms()
        daily.build_daily_payload(db, settings, now - 86400000, now)
        assert query_count[0] == 1, "should fetch all scored types in one query, not per-signal"
    finally:
        db.query = original_query


def test_insert_ignore_duplicate_is_idempotent(tmp_path):
    """Replaying a row with the same primary key is a no-op, not an error."""
    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    row = {
        "score_id": "dup-1",
        "signal_id": "sig-1",
        "run_id": "run-1",
        "attempt": 1,
        "axes": None,
        "content_type": "model_release",
        "total": 70,
        "model": "test",
        "prompt_version": "test@1",
        "created_at": now_ms(),
    }
    db.insert("signal_scores", row, ignore_duplicate=True)
    db.insert("signal_scores", {**row, "total": 99}, ignore_duplicate=True)
    rows = db.query("SELECT total FROM signal_scores WHERE score_id=?", ("dup-1",))
    assert len(rows) == 1, "a replay must not add a second row"
    assert rows[0]["total"] == 70, "the first write wins"


def test_insert_still_raises_without_ignore_duplicate(tmp_path):
    """The default stays strict, so real bugs are not swallowed."""
    import sqlite3

    import pytest

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    row = {"key_name": "dup_key", "value_text": "1"}
    db.insert("schema_meta", row)
    with pytest.raises(sqlite3.IntegrityError):
        db.insert("schema_meta", row)


def test_demo_scoring_replay_keeps_score_rows_unique(tmp_path, monkeypatch):
    """A demo run replayed with the same run_id reuses its rows instead of colliding."""
    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)

    # Pin the clock so both runs derive the same score_id for every attempt.
    fixed = now_ms()
    monkeypatch.setattr(score, "now_ms", lambda: fixed)

    score._demo_score_pending(db, settings, limit=3)
    first = db.query("SELECT COUNT(*) AS n FROM signal_scores")[0]["n"]
    db.execute("UPDATE signals SET score_status=NULL, score=NULL")
    score._demo_score_pending(db, settings, limit=3)
    after = db.query("SELECT COUNT(*) AS n FROM signal_scores")[0]["n"]

    assert first == 6, "3 signals x 2 attempts"
    assert after == first, "a replay with the same run_id must not add rows"
    dupes = db.query(
        "SELECT score_id, COUNT(*) AS n FROM signal_scores GROUP BY score_id HAVING n > 1"
    )
    assert not dupes, f"score_id must stay unique, got {dupes}"


def test_robots_cache_stats_track_hits_misses_and_ttl(settings, monkeypatch):
    """Hit rate is observable: a second lookup is a hit, an expired entry a miss."""
    from types import SimpleNamespace

    from app import robots

    _stub_robots_fetch(monkeypatch)
    clock = [1_000_000.0]
    monkeypatch.setattr(robots, "time", SimpleNamespace(time=lambda: clock[0]))
    robots.clear_cache()
    robots.reset_stats()
    origin = "https://stats.example"
    robots.robots_text(origin, settings)
    robots.robots_text(origin, settings)
    stats = robots.cache_stats()
    assert stats["misses"] == 1, "the first lookup populates the cache"
    assert stats["hits"] == 1, "the second lookup is served from the cache"
    assert stats["hit_rate"] == 0.5
    assert stats["entries"] == 1

    # advance the clock past the TTL: the next lookup must count as a miss again
    clock[0] += robots.CACHE_TTL_SECONDS
    robots.robots_text(origin, settings)
    stats = robots.cache_stats()
    assert stats["misses"] == 2
    assert stats["hits"] == 1

    robots.clear_cache()
    robots.reset_stats()


def test_robots_cache_stats_count_evictions(settings, monkeypatch):
    """Evictions are counted, so a cache that is too small is visible."""
    from app import robots

    _stub_robots_fetch(monkeypatch)
    robots.clear_cache()
    robots.reset_stats()
    for i in range(robots.CACHE_MAX + 3):
        robots.robots_text(f"https://evict{i}.example", settings)
    stats = robots.cache_stats()
    assert stats["evictions"] == 3
    assert stats["entries"] == robots.CACHE_MAX

    robots.clear_cache()
    robots.reset_stats()


def test_health_reports_robots_cache_stats(settings, seeded_db, monkeypatch):
    """GET /api/health carries the robots cache counters."""
    from fastapi.testclient import TestClient

    from app import robots
    from app.api import create_app

    _stub_robots_fetch(monkeypatch)
    robots.clear_cache()
    robots.reset_stats()
    robots.robots_text("https://health.example", settings)

    data = TestClient(create_app(settings, database=seeded_db)).get("/api/health").json()
    stats = data["robots_cache"]
    assert stats["misses"] == 1
    assert stats["hits"] == 0
    assert stats["entries"] == 1
    assert stats["max_entries"] == robots.CACHE_MAX
    assert set(stats) == {
        "hits",
        "misses",
        "evictions",
        "entries",
        "max_entries",
        "hit_rate",
        "scope",
    }
    assert stats["scope"] == "collection", "counters cover the cached path, not onboarding probes"

    robots.clear_cache()
    robots.reset_stats()


def test_insert_ignore_duplicate_still_raises_not_null(tmp_path):
    """NOT NULL violations are not duplicates and must never be swallowed."""
    import sqlite3

    import pytest

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        db.insert(
            "signal_scores",
            {
                "score_id": "nn-1",
                "signal_id": None,  # NOT NULL column
                "run_id": "run-1",
                "attempt": 1,
                "axes": None,
                "content_type": "model_release",
                "total": 70,
                "model": "test",
                "prompt_version": "test@1",
                "created_at": now_ms(),
            },
            ignore_duplicate=True,
        )
    assert db.query("SELECT COUNT(*) AS n FROM signal_scores")[0]["n"] == 0


def test_insert_ignore_duplicate_still_raises_check_violation(tmp_path):
    """A CHECK violation is not a duplicate either."""
    import sqlite3

    import pytest

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    db.execute(
        "CREATE TABLE IF NOT EXISTS _t_check (id TEXT PRIMARY KEY, n INTEGER CHECK(n > 0))"
    )
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.insert("_t_check", {"id": "a", "n": 0}, ignore_duplicate=True)


def test_is_duplicate_error_classification():
    """Only genuine duplicate-key errors are classified as duplicates."""
    import sqlite3

    from app.db import _is_duplicate_error

    assert _is_duplicate_error(sqlite3.IntegrityError("UNIQUE constraint failed: t.id"))
    assert _is_duplicate_error(sqlite3.IntegrityError("UNIQUE constraint failed: t.k"))
    assert _is_duplicate_error(
        sqlite3.IntegrityError("PRIMARY KEY constraint failed")
    )
    assert not _is_duplicate_error(sqlite3.IntegrityError("NOT NULL constraint failed: t.v"))
    assert not _is_duplicate_error(sqlite3.IntegrityError("CHECK constraint failed: n > 0"))
    assert not _is_duplicate_error(
        sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    )


def test_prompt_version_covers_the_input_template(monkeypatch):
    """Editing the user-message template must change the version, not just the system prompt."""
    from app.scoring import rubric

    base = rubric.prompt_version()
    assert base == rubric.prompt_version(), "an unchanged prompt keeps its version"

    # a field rename in the user message is a prompt change
    monkeypatch.setattr(rubric, "MATERIAL_TEMPLATE", rubric.MATERIAL_TEMPLATE.replace("标题：", "标题名："))
    assert rubric.prompt_version() != base

    # so is changing how much body the model sees
    monkeypatch.setattr(rubric, "MATERIAL_TEMPLATE", rubric.MATERIAL_TEMPLATE)
    monkeypatch.setattr(rubric, "MATERIAL_BODY_CHARS", 1000)
    assert rubric.prompt_version() != base


def test_build_messages_truncates_to_the_template_budget():
    """The message the model sees still caps the body at MATERIAL_BODY_CHARS."""
    from app.scoring import rubric

    messages = rubric.build_messages("T", "x" * 9000, "2026-01-01 00:00", "article")
    assert messages[0]["content"] == rubric.SCORING_PROMPT
    body = messages[1]["content"].split("正文（截断）：\n", 1)[1]
    assert len(body) == rubric.MATERIAL_BODY_CHARS


def test_daily_generation_queries_do_not_grow_with_items(tmp_path, monkeypatch):
    """A latency regression guard: building the daily payload must not do per-item queries.

    ``GET /api/daily`` serves one stored payload; the N+1 that made daily slow
    lived in ``build_daily_payload``, so this counts queries on the generation
    path. Wall-clock P95 depends on the machine; use scripts/bench-daily.py for
    the millisecond budget on both paths.
    """
    from app.scoring import daily

    settings = make_settings(tmp_path, demo_mode=True)
    db = init_database(settings)
    seed_demo(db, settings, refresh_signals=True, force_sources=True)
    score.score_pending(db, settings, limit=20)

    statements: list[str] = []
    original_query = db.query

    def counting_query(sql, *args):
        statements.append(sql)
        return original_query(sql, *args)

    monkeypatch.setattr(db, "query", counting_query)
    now = now_ms()
    payload = daily.build_daily_payload(db, settings, now - 86_400_000, now)
    assert payload["top"], "the generation path must actually read scored signals"
    signal_score_queries = [sql for sql in statements if "signal_scores" in sql]
    assert len(signal_score_queries) == 1, (
        "scored types must be read in one batch, not per signal; got "
        f"{len(signal_score_queries)} queries"
    )
    assert len(statements) <= 60, f"daily generation issued {len(statements)} queries"


def test_openapi_lists_every_mcp_tool(settings, seeded_db):
    """The docs are generated from tool_definitions(), so they cannot go stale."""
    from fastapi.testclient import TestClient

    from app.api import create_app, mcp_openapi
    from app.mcp_server import tool_definitions

    tools = tool_definitions()
    client = TestClient(create_app(settings, database=seeded_db))
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]

    for tool in tools:
        path = f"/mcp/tools/{tool['name']}"
        assert path in paths, f"{path} missing from OpenAPI"
        operation = paths[path]["post"]
        assert operation["x-mcp-tool"] == tool["name"]
        arguments = operation["requestBody"]["content"]["application/json"]["schema"][
            "properties"
        ]["params"]["properties"]["arguments"]
        assert arguments == (tool.get("inputSchema") or {"type": "object", "properties": {}})

    # a new tool shows up without touching the generator
    extra = mcp_openapi([{"name": "brand_new", "description": "d", "inputSchema": {"type": "object"}}])
    assert "brand_new" in str(extra)


def test_mcp_tool_path_is_callable(settings, seeded_db):
    """The documented /mcp/tools/<name> paths must be real endpoints, not 404s."""
    from fastapi.testclient import TestClient

    from app.api import create_app

    client = TestClient(create_app(settings, database=seeded_db))
    response = client.post(
        "/mcp/tools/stats",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"arguments": {}}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("id") == 1, "the JSON-RPC id must come back unchanged"
    assert "result" in body, f"the tool call should succeed: {body}"
