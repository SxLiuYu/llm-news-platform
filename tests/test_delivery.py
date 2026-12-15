from __future__ import annotations

import json
from dataclasses import replace

from app.delivery.digest import build_digest, render_html, render_markdown
from app.delivery.email import send_digest as send_email
from app.delivery.webhook import send_digest as send_webhook


def test_digest_contains_items(seeded_db, settings):
    digest = build_digest(seeded_db, settings, limit=5)
    assert digest["count"] > 0
    assert len(digest["items"]) <= 5
    assert "Discovery One" in digest["title"]
    assert digest["items"][0]["title"]
    assert "Discovery One" in render_markdown(digest)
    assert "<html>" in render_html(digest)


def test_webhook_dry_run(seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    result = send_webhook(settings, build_digest(seeded_db, settings, limit=3), dry_run=True)
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["host"] == "hooks.example.test"
    assert result["payload"]["event"] == "discovery_one.daily"
    assert result["payload"]["text"]


def test_webhook_posts_payload(monkeypatch, seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    seen = {}

    class Response:
        status = 204

        def read(self, _size=-1):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        seen["request"] = request
        seen["timeout"] = timeout
        return Response()

    import app.delivery.webhook as webhook

    monkeypatch.setattr(webhook.urllib.request, "urlopen", fake_urlopen)
    result = send_webhook(settings, build_digest(seeded_db, settings, limit=2))
    assert result["ok"] is True
    assert result["status"] == 204
    assert seen["request"].method == "POST"
    assert b"discovery_one.daily" in seen["request"].data


def test_email_dry_run(seeded_db, settings):
    settings = replace(
        settings,
        smtp_host="smtp.example.test",
        smtp_to="a@example.test, b@example.test",
        smtp_from="bot@example.test",
    )
    result = send_email(settings, build_digest(seeded_db, settings, limit=2), dry_run=True)
    assert result["ok"] is True
    assert result["to"] == ["a@example.test", "b@example.test"]
    assert "Discovery One" in result["subject"]
    assert "只含标题" in result["text"]


def test_email_sends_message(monkeypatch, seeded_db, settings):
    settings = replace(
        settings,
        smtp_host="smtp.example.test",
        smtp_to="a@example.test",
        smtp_from="bot@example.test",
        smtp_starttls=False,
    )
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"] = host
            sent["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return None

        def starttls(self):
            sent["starttls"] = True

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, message):
            sent["message"] = message

    import app.delivery.email as email

    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    result = send_email(settings, build_digest(seeded_db, settings, limit=2))
    assert result["ok"] is True
    assert sent["host"] == "smtp.example.test"
    assert sent["message"]["To"] == "a@example.test"


def test_webhook_token_becomes_bearer(monkeypatch, seeded_db, settings):
    settings = replace(settings, webhook_url="https://hooks.example.test/discovery")
    seen = {}

    class Response:
        status = 200

        def read(self, _size=-1):
            return b"ok"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        seen["request"] = request
        return Response()

    import app.delivery.webhook as webhook

    monkeypatch.setattr(webhook.urllib.request, "urlopen", fake_urlopen)
    send_webhook(settings, build_digest(seeded_db, settings, limit=2), token="sk_live_123")
    assert seen["request"].get_header("Authorization") == "Bearer sk_live_123"

    seen.clear()
    send_webhook(settings, build_digest(seeded_db, settings, limit=2))
    assert seen["request"].get_header("Authorization") is None


def test_feishu_config_from_panel(seeded_db, settings):
    from app.delivery import panel

    panel.save_config(
        seeded_db,
        "feishu",
        True,
        {"app_id": "cli_a1", "app_secret": "sec_a1", "chat_id": "oc_group"},
    )
    scoped = panel._settings_for(seeded_db, settings, "feishu")
    assert scoped.feishu_app_id == "cli_a1"
    assert scoped.feishu_chat_id == "oc_group"
    # the enablement property follows the panel config, not the process env
    assert scoped.feishu_enabled is True


def test_dingtalk_signature(monkeypatch, seeded_db, settings):
    from app.delivery import panel

    captured = {}

    class Response:
        status = 200

        def read(self, _size=-1):
            return b'{"errcode":0}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return Response()

    monkeypatch.setattr(panel.urllib.request, "urlopen", fake_urlopen)
    panel.save_config(
        seeded_db, "dingtalk", True, {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t", "secret": "SECabc"}
    )
    result = panel.send(seeded_db, settings, "dingtalk", "test")
    assert result["status"] == "ok"
    assert "timestamp=" in captured["url"] and "sign=" in captured["url"]
    assert captured["url"].startswith("https://oapi.dingtalk.com/robot/send?access_token=t&timestamp=")

    # without a secret the URL goes out unsigned (clear it in the row directly:
    # save_config keeps a stored secret when the field is omitted)
    panel.save_config(seeded_db, "dingtalk", True, {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t2"})
    seeded_db.update(
        "delivery_config",
        {"channel": "dingtalk"},
        {"config": '{"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t2"}'},
    )
    captured.clear()
    assert panel.send(seeded_db, settings, "dingtalk", "test")["status"] == "ok"
    assert "sign=" not in captured["url"]


def test_dingtalk_errcode_is_logged_as_failure(monkeypatch, seeded_db, settings):
    from app.delivery import panel

    class Response:
        status = 200

        def read(self, _size=-1):
            return b'{"errcode":310000,"errmsg":"keywords not in content"}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(panel.urllib.request, "urlopen", lambda request, timeout: Response())
    panel.save_config(
        seeded_db, "dingtalk", True, {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=t"}
    )
    result = panel.send(seeded_db, settings, "dingtalk", "test")
    assert result["status"] == "failed"
    assert "310000" in result["detail"]
    assert panel.last_result(seeded_db, "dingtalk")["status"] == "failed"


def test_feishu_panel_send_offline(monkeypatch, seeded_db, settings):
    from app.delivery import feishu, panel

    calls = []

    def fake_post_json(url, payload, *, token="", timeout=20):
        calls.append({"url": url, "payload": payload, "token": token})
        if url == feishu.TOKEN_URL:
            return {"code": 0, "tenant_access_token": "t-123"}
        return {"code": 0, "data": {"message_id": "om_1"}}

    monkeypatch.setattr(feishu, "_post_json", fake_post_json)
    panel.save_config(
        seeded_db,
        "feishu",
        True,
        {"app_id": "cli_a1", "app_secret": "sec_a1", "chat_id": "oc_group"},
    )
    result = panel.send(seeded_db, settings, "feishu", "test")
    assert result["status"] == "ok"
    assert calls[0]["url"] == feishu.TOKEN_URL
    assert calls[0]["payload"] == {"app_id": "cli_a1", "app_secret": "sec_a1"}
    assert calls[1]["url"].endswith("receive_id_type=chat_id")
    assert calls[1]["token"] == "t-123"
    assert calls[1]["payload"]["receive_id"] == "oc_group"
    assert calls[1]["payload"]["msg_type"] == "interactive"
    assert "Discovery One" in calls[1]["payload"]["content"]
    log = panel.last_result(seeded_db, "feishu")
    assert log["status"] == "ok" and log["kind"] == "test"
    view = {item["id"]: item for item in panel.panel_view(seeded_db)}
    assert view["feishu"]["config"]["app_secret"]
    assert "sec_a1" not in str(view["feishu"])
    # an empty app_secret keeps the stored secret, like the other secret fields
    panel.save_config(seeded_db, "feishu", None, {"app_secret": "", "chat_id": "oc_group2"})
    stored = panel.get_config(seeded_db, "feishu")["config"]
    assert stored["app_secret"] == "sec_a1" and stored["chat_id"] == "oc_group2"


def test_feishu_failure_is_logged(monkeypatch, seeded_db, settings):
    from app.delivery import feishu, panel

    monkeypatch.setattr(
        feishu,
        "_post_json",
        lambda url, payload, *, token="", timeout=20: {"code": 99991663, "msg": "bad app"},
    )
    panel.save_config(seeded_db, "feishu", True, {"app_id": "a", "app_secret": "b", "chat_id": "c"})
    result = panel.send(seeded_db, settings, "feishu", "test")
    assert result["status"] == "failed"
    assert "99991663" in result["detail"]
    log = panel.last_result(seeded_db, "feishu")
    assert log["status"] == "failed" and "99991663" in log["detail"]


def test_email_panel_send_offline(monkeypatch, seeded_db, settings):
    from app.delivery import email as email_delivery
    from app.delivery import panel

    settings = replace(settings, smtp_starttls=False)
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"] = host
            sent["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return None

        def login(self, user, password):
            sent["login"] = (user, password)

        def send_message(self, message):
            sent["message"] = message

    monkeypatch.setattr(email_delivery.smtplib, "SMTP", FakeSMTP)
    panel.save_config(
        seeded_db,
        "email",
        True,
        {
            "smtp_host": "smtp.example.test",
            "smtp_port": "25",
            "smtp_user": "bot@example.test",
            "smtp_password": "pw",
            "smtp_from": "bot@example.test",
            "smtp_to": "a@example.test",
        },
    )
    result = panel.send(seeded_db, settings, "email", "test")
    assert result["status"] == "ok"
    assert sent["host"] == "smtp.example.test" and sent["port"] == 25
    assert sent["login"] == ("bot@example.test", "pw")
    assert sent["message"]["To"] == "a@example.test"
    assert "Discovery One" in sent["message"]["Subject"]


def test_email_bad_port_is_logged_not_raised(seeded_db, settings):
    from app.delivery import panel

    panel.save_config(
        seeded_db,
        "email",
        True,
        {"smtp_host": "h", "smtp_port": "abc", "smtp_from": "f@x", "smtp_to": "t@x"},
    )
    result = panel.send(seeded_db, settings, "email", "test")
    assert result["status"] == "failed"
    assert "smtp_port" in result["detail"]


def _webhook_response(body: bytes = b'{"ok":true}'):
    class Response:
        status = 200

        def read(self, _size=-1):
            return body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return Response()


def test_daily_send_uses_db_config_and_logs(monkeypatch, seeded_db, settings):
    from app.delivery import panel, webhook

    seen = []

    def fake_urlopen(request, timeout):
        seen.append(
            {
                "url": request.full_url,
                "data": json.loads(request.data.decode("utf-8")),
                "timeout": timeout,
                "auth": request.get_header("Authorization"),
            }
        )
        return _webhook_response()

    monkeypatch.setattr(webhook.urllib.request, "urlopen", fake_urlopen)
    panel.save_config(
        seeded_db, "webhook", True, {"endpoint": "https://hooks.example.test/daily", "token": "tok-123"}
    )
    results = panel.send_enabled(seeded_db, settings, "daily")
    assert [r["channel"] for r in results] == ["webhook"]
    assert results[0]["status"] == "ok"
    assert seen[0]["url"] == "https://hooks.example.test/daily"
    assert seen[0]["data"]["event"] == "discovery_one.daily"
    assert seen[0]["timeout"] == settings.webhook_timeout
    assert seen[0]["auth"] == "Bearer tok-123"
    log = panel.logs(seeded_db, 5)[0]
    assert log["channel"] == "webhook" and log["kind"] == "daily" and log["status"] == "ok"
    assert "tok-123" not in log["detail"]


def test_disabled_panel_row_blocks_env_channel(monkeypatch, seeded_db, settings):
    from app.delivery import panel, webhook

    settings = replace(settings, webhook_url="https://hooks.example.test/env")
    called = []
    monkeypatch.setattr(
        webhook.urllib.request, "urlopen", lambda request, timeout: called.append(request)
    )
    panel.save_config(seeded_db, "webhook", False, {"endpoint": "https://hooks.example.test/panel"})
    assert panel.configured_channels(seeded_db, settings) == []
    assert panel.send_enabled(seeded_db, settings, "daily") == []
    assert panel.push_enabled(seeded_db, settings) == []
    assert called == []


def test_env_only_channel_still_sends(monkeypatch, seeded_db, settings):
    from app.delivery import panel, webhook

    settings = replace(settings, webhook_url="https://hooks.example.test/env")
    monkeypatch.setattr(
        webhook.urllib.request, "urlopen", lambda request, timeout: _webhook_response()
    )
    results = panel.send_enabled(seeded_db, settings, "daily")
    assert [r["channel"] for r in results] == ["webhook"]
    assert results[0]["status"] == "ok"
    # manual push follows the panel only, so an env-only channel is not pushed
    assert panel.push_enabled(seeded_db, settings) == []


def test_worker_sends_db_enabled_channel(monkeypatch, seeded_db, settings):
    from app import worker
    from app.delivery import panel, webhook

    noop = lambda *args, **kwargs: {}  # noqa: E731
    for name in (
        "build_daily",
        "build_weekly",
        "recompute_channels",
        "write_snapshot",
        "analyze_pending",
        "localize_pending",
        "warm_translation_cache",
        "recompute_relevance",
        "qualify_papers",
        "score_pending",
        "extract_pending",
        "translate_pending",
    ):
        monkeypatch.setattr(worker, name, noop)
    monkeypatch.setattr(
        webhook.urllib.request, "urlopen", lambda request, timeout: _webhook_response()
    )
    settings = replace(settings, board_enabled=False, demo_mode=False, mirror_db_url="")
    panel.save_config(seeded_db, "webhook", True, {"endpoint": "https://hooks.example.test/worker"})
    stats = worker.run_pipeline(seeded_db, settings, collect_network=False, weekly=False)
    assert stats["webhook"]["status"] == "ok"
    assert "webhook_error" not in stats
    assert panel.logs(seeded_db, 5)[0]["kind"] == "daily"
    assert panel.logs(seeded_db, 5)[0]["status"] == "ok"
