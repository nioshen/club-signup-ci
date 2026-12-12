# 第 12 週：帳號登入與驗證的驗收測試（對照簡報 12-6 的測試矩陣）
#   anon＝沒登入的訪客、student＝學生 112000001 陳小安、client＝幹部 officer
# 執行：在 club-signup 根目錄  python -m pytest -v tests/test_auth.py
import datetime as dt

import jwt
import pytest
from sqlmodel import Session, select

from app import security
from app.config import JWT_SECRET_KEY, LOGIN_MAX_FAILS, SEED_STUDENT_PASSWORD
from app.models import User
from tests.conftest import login

NEW_USER = {"student_id": "112000777", "name": "吳小華", "password": "rainy-day-2026"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- 1. 密碼雜湊 ----------
def test_hash_is_not_password_and_has_salt():
    h1, h2 = security.hash_password("student123"), security.hash_password("student123")
    assert h1.startswith("$argon2id$") and "student123" not in h1
    assert h1 != h2                                           # 每次 salt 不同，結果就不同
    assert security.verify_password("student123", h1) and security.verify_password("student123", h2)
    assert not security.verify_password("Student123", h1)     # 大小寫不同就不對


def test_database_never_stores_plain_password(anon, engine):
    anon.post("/auth/register", json=NEW_USER)
    with Session(engine) as s:
        user = s.exec(select(User).where(User.username == "112000777")).one()
        assert user.hashed_password != NEW_USER["password"]
        assert security.verify_password(NEW_USER["password"], user.hashed_password)


# ---------- 2. 註冊 ----------
def test_register_201_and_no_hash_in_response(anon):
    r = anon.post("/auth/register", json=NEW_USER)
    assert r.status_code == 201 and r.headers["location"] == "/users/me"
    body = r.json()
    assert body["username"] == "112000777" and body["role"] == "student"
    assert "password" not in body and "hashed_password" not in body


def test_register_ignores_role_field(anon):
    """大量指派（mass assignment）：多送 role=admin 也不會變成管理員"""
    r = anon.post("/auth/register", json={**NEW_USER, "role": "admin"})
    assert r.status_code == 201 and r.json()["role"] == "student"


def test_register_duplicate_409(anon):
    assert anon.post("/auth/register", json=NEW_USER).status_code == 201
    assert anon.post("/auth/register", json=NEW_USER).status_code == 409


@pytest.mark.parametrize("password", ["short", "12345678", "password", "112000777", "x" * 65])
def test_register_weak_password_422(anon, password):
    r = anon.post("/auth/register", json={**NEW_USER, "password": password})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "password"


# ---------- 3. 登入 ----------
def test_login_returns_bearer_token(anon):
    r = anon.post("/auth/token", data={"username": "112000001", "password": SEED_STUDENT_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 30 * 60
    payload = jwt.decode(body["access_token"], options={"verify_signature": False})   # 不驗簽章也解得開
    assert payload["sub"] == "112000001" and "exp" in payload
    assert SEED_STUDENT_PASSWORD not in str(payload)          # payload 裡沒有密碼


def test_login_wrong_password_and_unknown_user_same_message(anon):
    a = anon.post("/auth/token", data={"username": "112000001", "password": "wrong-pass"})
    b = anon.post("/auth/token", data={"username": "999999999", "password": "wrong-pass"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()                               # 不透露「帳號不存在」
    assert a.headers["www-authenticate"] == "Bearer"


def test_login_must_be_form_not_json(anon):
    r = anon.post("/auth/token", json={"username": "112000001", "password": SEED_STUDENT_PASSWORD})
    assert r.status_code == 422                               # OAuth2 規定用表單送


def test_login_throttle_429(anon):
    for _ in range(LOGIN_MAX_FAILS):
        assert anon.post("/auth/token", data={"username": "112000001", "password": "guess"}).status_code == 401
    r = anon.post("/auth/token", data={"username": "112000001", "password": SEED_STUDENT_PASSWORD})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0   # 密碼對了也要等


def test_disabled_user_cannot_login(anon, engine):
    with Session(engine) as s:
        u = s.exec(select(User).where(User.username == "112000002")).one()
        u.disabled = True
        s.add(u)
        s.commit()
    r = anon.post("/auth/token", data={"username": "112000002", "password": SEED_STUDENT_PASSWORD})
    assert r.status_code == 403


# ---------- 4. 用 token 認人（401） ----------
def test_me_requires_login(anon):
    r = anon.get("/users/me")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_me_with_token(student):
    r = student.get("/users/me")
    assert r.status_code == 200
    assert r.json()["display_name"] == "陳小安" and "hashed_password" not in r.json()


def test_tampered_token_401(anon):
    token = login(anon, "112000001", SEED_STUDENT_PASSWORD)["Authorization"].split()[1]
    head, payload, sig = token.split(".")
    bad = f"{head}.{payload}.{sig[:-2]}{'AA' if sig[-2:] != 'AA' else 'BB'}"   # 改簽章最後兩個字
    assert anon.get("/users/me", headers=bearer(bad)).status_code == 401


def test_forged_token_with_other_key_401(anon):
    """自己用別的金鑰簽一張「我是幹部」的 token → 簽章對不上"""
    fake = jwt.encode({"sub": "officer", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)},
                      "attacker-guessed-key-0123456789abcdef", algorithm="HS256")
    assert anon.get("/users/me", headers=bearer(fake)).status_code == 401


def test_alg_none_token_401(anon):
    """把演算法改成 none（沒有簽章）的經典攻擊：伺服器只接受 HS256"""
    fake = jwt.encode({"sub": "officer", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)},
                      None, algorithm="none")
    assert anon.get("/users/me", headers=bearer(fake)).status_code == 401


def test_expired_token_401(anon):
    old = security.create_access_token("112000001", minutes=-1)
    r = anon.get("/users/me", headers=bearer(old))
    assert r.status_code == 401 and "過期" in r.json()["detail"]


def test_token_of_deleted_user_401(anon):
    """簽章正確，但資料庫裡沒有這個人 → 401"""
    token = jwt.encode({"sub": "ghost", "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)},
                       JWT_SECRET_KEY, algorithm="HS256")
    assert anon.get("/users/me", headers=bearer(token)).status_code == 401


# ---------- 5. 角色授權（403） ----------
WRITE_REQUESTS = [
    ("post", "/events", {"json": {"title": "桌遊之夜", "date": "2026-12-01", "capacity": 10}}),
    ("patch", "/events/1", {"json": {"capacity": 99}}),
    ("delete", "/events/3", {}),
    ("put", "/events/1/poster", {"files": {"file": ("a.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 50, "image/png")}}),
    ("delete", "/events/1/poster", {}),
    ("get", "/events/2/registrations", {}),
]


@pytest.mark.parametrize("method,url,kw", WRITE_REQUESTS)
def test_officer_only_anon_401(anon, method, url, kw):
    assert getattr(anon, method)(url, **kw).status_code == 401


@pytest.mark.parametrize("method,url,kw", WRITE_REQUESTS)
def test_officer_only_student_403(student, method, url, kw):
    assert getattr(student, method)(url, **kw).status_code == 403


def test_public_pages_still_open(anon):
    assert anon.get("/events").status_code == 200
    assert anon.get("/events/1").status_code == 200
    assert anon.get("/").status_code == 200
    assert anon.post("/events/1/registrations", json={"student_id": "112000999", "name": "訪客"}).status_code == 201


def test_role_change_takes_effect_without_new_token(student, engine):
    """token 裡沒有放角色：管理員把他升成幹部，同一張 token 馬上就能用"""
    assert student.get("/events/2/registrations").status_code == 403
    with Session(engine) as s:
        u = s.exec(select(User).where(User.username == "112000001")).one()
        u.role = "officer"
        s.add(u)
        s.commit()
    assert student.get("/events/2/registrations").status_code == 200


# ---------- 6. 本人才能動自己的資料（物件層級授權） ----------
def my_reg_ids(c):
    return [r["id"] for r in c.get("/users/me/registrations").json()]


def test_my_registrations_only_mine(student):
    rows = student.get("/users/me/registrations").json()
    assert len(rows) == 2                                     # 陳小安報了迎新茶會、Git 工作坊
    assert {r["event_title"] for r in rows} == {"迎新茶會", "Git 工作坊"}


def test_cannot_touch_others_registration(student, client):
    roster = client.get("/events/1/registrations").json()     # 幹部看名單，找林小美那一筆
    other = next(r["id"] for r in roster if r["student_id"] == "112000002")
    assert student.get(f"/registrations/{other}").status_code == 403
    assert student.patch(f"/registrations/{other}", json={"note": "惡作劇"}).status_code == 403
    assert student.delete(f"/registrations/{other}").status_code == 403
    assert client.get(f"/registrations/{other}").status_code == 200     # 還在


def test_can_cancel_own_registration(student):
    mine = my_reg_ids(student)[0]
    assert student.delete(f"/registrations/{mine}").status_code == 204
    assert mine not in my_reg_ids(student)


def test_cancel_requires_login(anon):
    assert anon.delete("/registrations/1").status_code == 401


def test_officer_can_cancel_anyone(client):
    assert client.delete("/registrations/1").status_code == 204


# ---------- 7. /docs 有 Authorize 按鈕 ----------
def test_openapi_has_oauth2_scheme(anon):
    spec = anon.get("/openapi.json").json()
    scheme = spec["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert scheme["flows"]["password"]["tokenUrl"] == "/auth/token"
