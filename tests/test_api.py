from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.brief import build_daily
from tests.conftest import make_settings


@pytest.fixture()
def client(settings, seeded_db):
    return TestClient(create_app(settings, database=seeded_db))


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["counts"]["signals"] == 22
    assert data["demo_mode"] is False


def test_demo_loopback_writes_skip_token(tmp_path, seeded_db):
    settings = make_settings(tmp_path, demo_mode=True, admin_token="")
    local = TestClient(create_app(settings, database=seeded_db), client=("127.0.0.1", 51000))
    source_id = local.get("/api/sources").json()["sources"][0]["source_id"]
    assert local.post(f"/api/sources/{source_id}/platform", json={"platform": "paper"}).status_code == 200

    # the same auto-token app still refuses a non-loopback client without a token
    remote = TestClient(create_app(settings, database=seeded_db))
    assert remote.post(f"/api/sources/{source_id}/platform", json={"platform": "video"}).status_code == 401

    # an explicitly configured token is never bypassed, even from loopback
    explicit = make_settings(tmp_path, demo_mode=True, admin_token="chosen-token")
    guarded = TestClient(create_app(explicit, database=seeded_db), client=("127.0.0.1", 51000))
    assert guarded.post(f"/api/sources/{source_id}/platform", json={"platform": "video"}).status_code == 401


def test_skill_manifest(client):
    response = client.get("/api/skill/manifest")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "discovery-one"
    assert data["version"].startswith("skill-")
    assert data["scopes"] == ["daily:read", "sources:read", "push:send"]
    assert data["auth"]["write"] == "bearer ADMIN_TOKEN"
    names = [tool["name"] for tool in data["tools"]]
    assert "search_signals" in names
    assert "get_signal" in names
    paths = {(item["method"], item["path"]) for item in data["http"]}
    assert ("GET", "/api/daily") in paths
    assert ("POST", "/api/delivery/push") in paths


def test_channels_endpoint(client):
    response = client.get("/api/channels")
    channels = response.json()["channels"]
    assert {channel["channel_id"] for channel in channels} == {
        "jensen",
        "deepseek",
        "legal",
        "country",
        "agents",
        "embodied",
        "funding",
        "health",
    }
    legal = next(channel for channel in channels if channel["channel_id"] == "legal")
    assert legal["signal_count"] > 0


def test_signal_filters(client):
    legal = client.get("/api/signals", params={"channel": "legal", "limit": 50}).json()
    assert legal["total"] > 0
    assert all(
        any(item["channel_id"] == "legal" for item in signal["channels"])
        for signal in legal["signals"]
    )

    china = client.get("/api/signals", params={"region": "cn", "limit": 50}).json()
    assert any(signal["signal_id"] == "demo-006" for signal in china["signals"])
    assert all("cn" in signal["regions"] for signal in china["signals"])

    recent = client.get("/api/signals", params={"since": "1d", "limit": 50}).json()
    assert recent["total"] < legal["total"] + 20

    searched = client.get("/api/signals", params={"q": "harvey"}).json()
    assert any(signal["signal_id"] == "demo-005" for signal in searched["signals"])


def test_signal_detail_and_404(client):
    response = client.get("/api/signals/demo-003")
    assert response.status_code == 200
    data = response.json()
    assert "eu" in data["regions"]
    assert data["channels"]
    assert data["evidence"]

    assert client.get("/api/signals/nope").status_code == 404


def test_stats_group_by(client):
    region = client.get("/api/stats", params={"group_by": "region"}).json()
    keys = {item["key"] for item in region["items"]}
    assert {"eu", "cn", "us"} <= keys
    assert client.get("/api/stats", params={"group_by": "bogus"}).status_code == 400


def test_briefs_endpoint(client, seeded_db, settings):
    assert client.get("/api/briefs/latest").status_code == 404
    build_daily(seeded_db, settings)
    latest = client.get("/api/briefs/latest")
    assert latest.status_code == 200
    assert latest.json()["kind"] == "daily"


def test_admin_auth_is_enforced(settings, seeded_db):
    client = TestClient(create_app(settings, database=seeded_db))
    assert client.post("/api/onboarding/probe", json={"url": "https://example.com"}).status_code == 401
    wrong = client.post(
        "/api/onboarding/probe",
        json={"url": "https://example.com"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert wrong.status_code == 401


def test_admin_endpoints_disabled_without_token(tmp_path, seeded_db):
    settings = make_settings(tmp_path, admin_token="")
    client = TestClient(create_app(settings, database=seeded_db))
    response = client.post(
        "/api/onboarding/probe",
        json={"url": "https://example.com"},
        headers={"Authorization": "Bearer anything"},
    )
    assert response.status_code == 403
    assert "ADMIN_TOKEN" in response.json()["detail"]


def test_mcp_http_protocol(client):
    listed = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert {"search_signals", "get_signal", "list_channels", "stats"} <= names

    called = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "search_signals", "arguments": {"channel": "legal", "limit": 5}},
        },
    )
    assert called.status_code == 200
    payload = json.loads(called.json()["result"]["content"][0]["text"])
    assert payload["total"] > 0
    assert payload["signals"][0]["title"]

    unknown = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope"}},
    )
    assert unknown.json()["error"]["code"] == -32602

    notification = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notification.status_code == 202


def test_mcp_tool_paths_are_read_only_jsonrpc(client):
    """The per-tool paths expose the same read-only JSON-RPC surface as /mcp."""
    called = client.post(
        "/mcp/tools/stats",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"arguments": {}}},
    )
    assert called.status_code == 200
    assert called.json()["id"] == 1
    assert "result" in called.json()
    # a write method is still rejected; routing does not widen the tool surface
    bad = client.post(
        "/mcp/tools/not_a_tool",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"arguments": {}}},
    )
    assert bad.json()["error"]["code"] == -32602
    assert bad.json()["id"] == 2
