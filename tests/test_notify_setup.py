# notify_setup.py gmail：用假的 SMTP，不真的連網、不真的寄信
import smtplib

import notify_setup
from app import notify


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        self.port = port

    def starttls(self): pass
    def quit(self): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass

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
        FakeSMTP.sent.append(msg)


def _fake(monkeypatch, tmp_path, answers, pw="abcd efgh ijkl mnop"):
    for mod in (notify_setup.smtplib, notify.smtplib):
        monkeypatch.setattr(mod, "SMTP_SSL", FakeSMTP)
        monkeypatch.setattr(mod, "SMTP", FakeSMTP)
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda *a: next(it))
    monkeypatch.setattr(notify_setup.getpass, "getpass", lambda *a: pw)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.example").write_text("NOTIFY_CHANNELS=console\nSMTP_HOST=smtp.gmail.com\nSMTP_PASSWORD=\n# 註解\n", encoding="utf-8")
    FakeSMTP.sent = []


def test_gmail_sends_and_writes_env(monkeypatch, tmp_path):
    _fake(monkeypatch, tmp_path, ["me@gmail.com", "y"])
    assert notify_setup.gmail() == 0
    assert FakeSMTP.sent and FakeSMTP.sent[0]["To"] == "me@gmail.com"     # 寄給自己
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "SMTP_PASSWORD=abcdefghijklmnop" in env                         # 空格去掉
    assert "NOTIFY_CHANNELS=console,email" in env and "# 註解" in env       # 其他設定保留


def test_gmail_wrong_password_does_not_touch_env(monkeypatch, tmp_path):
    _fake(monkeypatch, tmp_path, ["me@gmail.com", "y"], pw="wrong")
    assert notify_setup.gmail() == 1
    assert not (tmp_path / ".env").exists()


def test_update_env_keeps_other_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\nB=2\n", encoding="utf-8")
    notify_setup.update_env(env, {"B": "3", "C": "4"})
    assert env.read_text(encoding="utf-8") == "A=1\nB=3\nC=4\n"
