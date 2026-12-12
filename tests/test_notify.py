# 第 14 週：訊息通知與服務監控
import datetime as dt

import httpx
import pytest

from app import notify
from monitor import Monitor

OK = {"student_id": "112000123", "name": "王小明", "email": "ming@example.com"}


def notices(client):
    r = client.get("/notifications")
    assert r.status_code == 200
    return r.json()


# ---------- 報名 → 通知紀錄 ----------
def test_registration_creates_notification(client):
    assert client.post("/events/1/registrations", json=OK).status_code == 201
    n = notices(client)[0]
    assert n["kind"] == "registration" and n["status"] == "sent"         # console 通道一定成功
    assert "迎新茶會" in n["text"] and "王小明" in n["text"] and "3／40" in n["text"]


def test_notification_hides_personal_data(client):
    client.post("/events/1/registrations", json=OK)
    text = notices(client)[0]["text"]
    assert "112***123" in text
    assert "112000123" not in text and "ming@example.com" not in text    # 不放完整學號、Email


def test_form_signup_also_notifies(client):
    r = client.post("/events/1/signup", data={**OK, "agree": "true"}, follow_redirects=False)
    assert r.status_code == 303
    assert notices(client)[0]["kind"] == "registration"


def test_failed_registration_does_not_notify(client):
    client.post("/events/1/registrations", json=OK)
    before = len(notices(client))
    assert client.post("/events/1/registrations", json=OK).status_code == 409   # 重複報名
    assert client.post("/events/2/registrations", json={**OK, "student_id": "112000999"}).status_code == 409   # 額滿
    assert len(notices(client)) == before                                   # 失敗的動作不發通知


def test_full_event_notifies_once(client):
    eid = client.post("/events", json={"title": "小型讀書會", "date": "2026-12-20", "capacity": 1}).json()["id"]
    client.post(f"/events/{eid}/registrations", json=OK)
    kinds = [n["kind"] for n in notices(client)]
    assert kinds[:2] == ["full", "registration"]


def test_cancel_notifies(client):
    client.delete("/registrations/1")
    n = notices(client)[0]
    assert n["kind"] == "cancel" and "空出 1 個名額" in n["text"]


def test_same_event_key_only_once(engine):
    from sqlmodel import Session
    with Session(engine) as s:
        assert notify.create(s, "registration:99:created", "registration", "a") is not None
        assert notify.create(s, "registration:99:created", "registration", "a") is None   # 同一件事不重複


def test_link_uses_public_url(client, monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://club.onrender.com")
    client.post("/events/1/registrations", json=OK)
    assert "https://club.onrender.com/static/manage.html" in notices(client)[0]["text"]


# ---------- 權限 ----------
def test_notifications_need_login(anon):
    assert anon.get("/notifications").status_code == 401


def test_notifications_officer_only(student):
    assert student.get("/notifications").status_code == 403
    assert student.post("/notifications/test").status_code == 403


def test_send_test_notification(client):
    r = client.post("/notifications/test")
    assert r.status_code == 202
    assert notices(client)[0]["kind"] == "test" and notices(client)[0]["status"] == "sent"


def test_channels_never_show_secrets(client, monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "console,telegram")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:SECRET-TOKEN-abc")
    r = client.get("/notifications/channels")
    assert r.json()["telegram"] == {"enabled": True, "configured": False}   # 少了 chat_id
    assert "SECRET" not in r.text


# ---------- 通道（轉接頭）：用假的 httpx.post，不真的連網 ----------
class FakeResp:
    def __init__(self, code, text="{}"):
        self.status_code, self.text = code, text


@pytest.fixture
def telegram_on(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "telegram")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:SECRET-TOKEN-abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "987654")


def test_telegram_payload(monkeypatch, telegram_on):
    sent = {}

    def fake_post(url, json=None, **kw):
        sent.update(url=url, json=json, timeout=kw.get("timeout"))
        return FakeResp(200)
    monkeypatch.setattr(notify.httpx, "post", fake_post)
    assert notify.send_text("哈囉")["telegram"].startswith("✅")
    assert sent["url"].endswith("/bot123456:SECRET-TOKEN-abc/sendMessage")
    assert sent["json"]["chat_id"] == "987654" and sent["json"]["text"] == "哈囉"
    assert sent["timeout"]                                               # 一定要設逾時


def test_retry_then_give_up_and_hide_token(monkeypatch, telegram_on):
    calls = []

    def boom(url, **kw):
        calls.append(url)
        raise httpx.ConnectError(f"cannot connect {url}")
    monkeypatch.setattr(notify.httpx, "post", boom)
    result = notify.send_text("哈囉")["telegram"]
    assert len(calls) == 3                                               # 預設試 3 次
    assert result.startswith("❌") and "SECRET-TOKEN" not in result      # 錯誤訊息裡的金鑰被遮掉
    assert "<TELEGRAM_BOT_TOKEN>" in result


def test_failed_delivery_is_recorded_and_retryable(client, monkeypatch, telegram_on):
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(401, '{"description":"Unauthorized"}'))
    client.post("/events/1/registrations", json=OK)
    n = notices(client)[0]
    assert n["status"] == "failed" and "401" in n["result"]
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(200))
    assert client.post(f"/notifications/{n['id']}/retry").status_code == 202
    assert notices(client)[0]["status"] == "sent"
    assert client.post(f"/notifications/{n['id']}/retry").status_code == 409   # 成功的不重送


def test_notify_failure_does_not_break_registration(client, monkeypatch, telegram_on):
    def boom(url, **kw):
        raise httpx.ReadTimeout("timeout")
    monkeypatch.setattr(notify.httpx, "post", boom)
    assert client.post("/events/1/registrations", json=OK).status_code == 201   # 通知失敗，報名照樣成功


def test_missing_settings_are_reported(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "discord")
    assert "DISCORD_WEBHOOK_URL" in notify.send_text("x")["discord"]


def test_discord_and_line_payload(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "discord,line")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/1/abc")
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "line-token-xyz")
    monkeypatch.setenv("LINE_TO", "U1234")
    seen = []

    def fake_post(url, json=None, headers=None, **kw):
        seen.append((url, json, headers))
        return FakeResp(204 if "discord" in url else 200)
    monkeypatch.setattr(notify.httpx, "post", fake_post)
    r = notify.send_text("哈囉")
    assert r["discord"].startswith("✅") and r["line"].startswith("✅")
    assert seen[0][1]["content"] == "哈囉"
    assert seen[1][1] == {"to": "U1234", "messages": [{"type": "text", "text": "哈囉"}]}
    assert seen[1][2]["Authorization"] == "Bearer line-token-xyz"


# ---------- 健康檢查與故障演練 ----------
def test_health_maintenance_returns_503(anon, notify_env):
    assert anon.get("/health").status_code == 200
    notify_env.write_text("drill")
    r = anon.get("/health")
    assert r.status_code == 503 and r.json()["status"] == "maintenance"
    notify_env.unlink()
    assert anon.get("/health").status_code == 200


# ---------- 監控狀態機 ----------
def test_monitor_alerts_only_on_state_change():
    m, t = Monitor("club", fails=2), dt.datetime(2026, 12, 7, 10, 0, 0)
    step = lambda ok, minutes: m.step(ok, "HTTP 503", t + dt.timedelta(minutes=minutes))  # noqa: E731
    assert step(True, 0) is None
    assert step(False, 1) is None                       # 失敗 1 次：先不吵
    down = step(False, 2)
    assert down and "DOWN" in down                      # 連續 2 次：通知
    assert step(False, 3) is None                       # 還是掛著：不重複通知
    up = step(True, 7)
    assert up and "RECOVERY" in up and "5.0 分鐘" in up  # 恢復：通知＋中斷多久
    assert step(True, 8) is None


def test_monitor_single_blip_is_ignored():
    m, t = Monitor("club", fails=2), dt.datetime(2026, 12, 7)
    assert m.step(False, "ReadTimeout", t) is None
    assert m.step(True, "HTTP 200", t) is None          # 抖一下就好了：完全不通知
    assert m.state == "UP"


# ---------- Email：465 被切斷時改走 587 ----------
class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        self.port = port

    def starttls(self):
        pass

    def ehlo(self):
        return (250, b"ok")

    def auth_plain(self, challenge=None):
        return ""

    def auth(self, mechanism, authobject):
        # 和 Gmail 一樣：密碼錯回 535（真的 Gmail 回 535 後會關掉連線）
        if self.password != "abcdefghijklmnop":
            import smtplib
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    def send_message(self, msg):
        FakeSMTP.sent.append((self.port, msg["To"]))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _gmail_env(monkeypatch, pw="abcd efgh ijkl mnop"):
    for k, v in {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "465", "SMTP_USER": "me@gmail.com",
                 "SMTP_PASSWORD": pw, "MAIL_TO": "me@gmail.com"}.items():
        monkeypatch.setenv(k, v)


def test_email_falls_back_to_587(monkeypatch):
    import smtplib

    def ssl_closed(*a, **k):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
    monkeypatch.setattr(smtplib, "SMTP_SSL", ssl_closed)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    _gmail_env(monkeypatch)
    FakeSMTP.sent.clear()
    assert notify.send_email("🔔 測試通知\n內容") == "Email 已送出（埠 587）"   # 密碼中的空格也去掉了
    assert FakeSMTP.sent == [(587, "me@gmail.com")]


def test_email_wrong_password_not_retried_on_other_port(monkeypatch):
    import smtplib
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    _gmail_env(monkeypatch, pw="wrong")
    with pytest.raises(smtplib.SMTPAuthenticationError):
        notify.send_email("x")


def test_email_both_ports_blocked_gives_clear_message(monkeypatch):
    import smtplib

    def closed(*a, **k):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
    monkeypatch.setattr(smtplib, "SMTP_SSL", closed)
    monkeypatch.setattr(smtplib, "SMTP", closed)
    _gmail_env(monkeypatch)
    with pytest.raises(RuntimeError, match="埠 465.*埠 587"):
        notify.send_email("x")


# ---------- 通知中心：勾選要開的通道、單一通道測試 ----------
def test_choose_channels_by_checkbox(client, monkeypatch, telegram_on):
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(200))
    r = client.put("/notifications/channels", json={"enabled": ["console", "telegram"]})
    assert r.status_code == 200
    assert r.json()["console"]["enabled"] and r.json()["telegram"]["enabled"]
    client.post("/events/1/registrations", json=OK)
    assert "console" in notices(client)[0]["result"] and "telegram" in notices(client)[0]["result"]
    r = client.put("/notifications/channels", json={"enabled": []})     # 全部不勾 → 退回 console
    assert [k for k, v in r.json().items() if v["enabled"]] == ["console"]


def test_choose_unknown_channel_rejected(client):
    assert client.put("/notifications/channels", json={"enabled": ["wechat"]}).status_code == 422


def test_choose_channels_officer_only(student, anon):
    assert student.put("/notifications/channels", json={"enabled": ["console"]}).status_code == 403
    assert anon.put("/notifications/channels", json={"enabled": ["console"]}).status_code == 401


def test_test_single_channel_even_if_unchecked(client, monkeypatch, telegram_on):
    monkeypatch.setenv("NOTIFY_CHANNELS", "console")                      # telegram 沒勾
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(200))
    assert client.post("/notifications/test?channel=telegram").status_code == 202
    n = notices(client)[0]
    assert n["status"] == "sent" and n["result"].startswith("telegram") and "console" not in n["result"]
    assert client.post("/notifications/test?channel=wechat").status_code == 404


def test_test_unconfigured_channel_says_what_is_missing(client):
    client.post("/notifications/test?channel=discord")
    n = notices(client)[0]
    assert n["status"] == "failed" and "DISCORD_WEBHOOK_URL" in n["result"]


def test_retry_keeps_original_channel(client, monkeypatch, telegram_on):
    monkeypatch.setenv("NOTIFY_CHANNELS", "console")
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(401))
    client.post("/notifications/test?channel=telegram")
    n = notices(client)[0]
    assert n["status"] == "failed"
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: FakeResp(200))
    client.post(f"/notifications/{n['id']}/retry")
    n = notices(client)[0]
    assert n["status"] == "sent" and n["result"].startswith("telegram")   # 重送的還是 Telegram，不是 console
