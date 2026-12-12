# 測試用的資料庫：每個測試都用一個全新的暫存 SQLite 檔，不會動到 club.db
# 想改用 MySQL 測：設定環境變數 TEST_DATABASE_URL=mysql+pymysql://club:club_pass@127.0.0.1:3306/club_api
import os

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from app import database, security
from app.config import SEED_OFFICER_PASSWORD, SEED_STUDENT_PASSWORD
from app.main import app


@pytest.fixture
def engine(tmp_path):
    url = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    eng = database.make_engine(url)
    SQLModel.metadata.drop_all(eng)          # 每個測試從空的資料表開始
    database.init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def anon(engine):
    """第 12 週：沒有登入的用戶端（訪客）"""
    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[database.get_session] = override_session   # 換成測試資料庫
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, username, password):
    """登入並回傳 Authorization 標頭；登入失敗就讓測試直接失敗"""
    r = client.post("/auth/token", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def client(anon):
    """第 9、11 週的舊測試都在做「幹部」的事：第 12 週起預設先用幹部帳號登入
    （舊測試一行都不用改；權限的測試在 test_auth.py 用 anon、student 另外測）"""
    anon.headers.update(login(anon, "officer", SEED_OFFICER_PASSWORD))
    return anon


@pytest.fixture
def student(anon):          # 依賴 anon：確保已換成測試資料庫
    """以學生 112000001（陳小安）登入的用戶端；和 anon 是不同的 TestClient，標頭不會互相影響"""
    c = TestClient(app)
    c.headers.update(login(c, "112000001", SEED_STUDENT_PASSWORD))
    return c


@pytest.fixture(autouse=True)
def clear_login_fails():
    """登入失敗次數存在記憶體：每個測試前清空，測試之間才不會互相影響"""
    security.reset_login_fails()


@pytest.fixture(autouse=True)
def upload_tmp(tmp_path, monkeypatch):
    """第 11 週：上傳的檔案存到暫存資料夾，不會弄髒專案的 uploads/"""
    from app import uploads
    folder = tmp_path / "uploads"
    monkeypatch.setattr(uploads, "UPLOAD_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def notify_env(tmp_path, monkeypatch):
    """第 14 週：測試時只用 console 通道（不會真的發 Telegram）、重試不等待；維護旗標放暫存資料夾"""
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "DISCORD_WEBHOOK_URL", "LINE_CHANNEL_ACCESS_TOKEN",
              "LINE_TO", "SMTP_USER", "SMTP_PASSWORD", "MAIL_TO", "PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NOTIFY_CHANNELS", "console")
    monkeypatch.setenv("NOTIFY_RETRY_DELAY", "0")
    from app import notify
    monkeypatch.setattr(notify, "_checked", None)          # 通知中心的勾選不要影響下一個測試
    import app.main
    flag = tmp_path / "maintenance.flag"
    monkeypatch.setattr(app.main, "MAINTENANCE_FILE", str(flag))
    return flag
