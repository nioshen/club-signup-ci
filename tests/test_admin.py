# 管理後台 /admin（SQLAdmin）的測試：用暫存資料庫建一個獨立的 app，不會動到 club.db
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.admin import setup_admin
from app.config import ADMIN_PASSWORD, ADMIN_USERNAME
from app.models import Event


@pytest.fixture
def admin_client(engine):
    app = FastAPI()
    setup_admin(app, engine)
    return TestClient(app)


def login(c, password=ADMIN_PASSWORD):
    return c.post("/admin/login", data={"username": ADMIN_USERNAME, "password": password},
                  follow_redirects=False)


def test_admin_requires_login(admin_client):
    r = admin_client.get("/admin/", follow_redirects=False)
    assert r.status_code in (302, 303, 307) and "/admin/login" in r.headers["location"]


def test_admin_wrong_password(admin_client):
    assert login(admin_client, "wrong").status_code == 400
    assert admin_client.get("/admin/", follow_redirects=False).status_code in (302, 303, 307)


def test_admin_lists_events_and_registrations(admin_client):
    assert login(admin_client).status_code in (302, 303)
    r = admin_client.get("/admin/event/list")
    assert r.status_code == 200 and "Git 工作坊" in r.text and "名額" in r.text
    r = admin_client.get("/admin/registration/list")
    assert r.status_code == 200 and "陳小安" in r.text


def test_admin_search(admin_client):
    login(admin_client)
    r = admin_client.get("/admin/event/list", params={"search": "慢跑"})
    assert "夜間慢跑" in r.text and "Git 工作坊" not in r.text


def test_admin_edit_writes_to_database(admin_client, engine):
    login(admin_client)
    with Session(engine) as s:
        run = s.get(Event, 3)
        form = {"title": run.title, "category": run.category, "date": run.date.isoformat(),
                "location": run.location, "capacity": "25"}
    r = admin_client.post("/admin/event/edit/3", data=form, follow_redirects=False)
    assert r.status_code in (302, 303)
    with Session(engine) as s:
        assert s.get(Event, 3).capacity == 25           # 後台改的，就是資料庫裡的值


# ---------- 第 12 週：後台改用 user 資料表登入 ----------
def test_admin_login_requires_admin_role(admin_client):
    """學生、幹部的帳密都正確，但角色不是 admin → 進不了後台"""
    from app.config import SEED_OFFICER_PASSWORD, SEED_STUDENT_PASSWORD
    r = admin_client.post("/admin/login", data={"username": "officer", "password": SEED_OFFICER_PASSWORD},
                          follow_redirects=False)
    assert r.status_code == 400
    r = admin_client.post("/admin/login", data={"username": "112000001", "password": SEED_STUDENT_PASSWORD},
                          follow_redirects=False)
    assert r.status_code == 400


def test_admin_user_list_hides_password_hash(admin_client):
    login(admin_client)
    r = admin_client.get("/admin/user/list")
    assert r.status_code == 200 and "王幹部" in r.text
    assert "$argon2id$" not in r.text                       # 列表不顯示雜湊值
    r = admin_client.get("/admin/user/details/2")
    assert r.status_code == 200 and "$argon2id$" not in r.text
