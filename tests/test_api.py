# 自動測試：對照簡報每個課堂練習的驗收標準
# 執行：在 club-signup 根目錄  python -m pytest -v
import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session, select

from app import database
from app.models import Event, Registration

OK = {"student_id": "112000123", "name": "王小明"}


# ---------- 7-5 啟動與健康檢查 ----------
def test_health_checks_database(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["database"] == "ok"   # 第 13 週起還多了版本、環境等欄位


def test_openapi_has_all_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/events", "/events/{event_id}", "/events/{event_id}/registrations",
            "/registrations/{registration_id}"} <= set(paths)


# ---------- 故事 1、2：查詢改成 SQL ----------
def test_list_events_ordered_by_date(client):
    r = client.get("/events")
    assert r.status_code == 200
    assert [e["id"] for e in r.json()] == [1, 2, 3]


def test_registered_is_counted(client):
    counts = {e["id"]: e["registered"] for e in client.get("/events").json()}
    assert counts == {1: 2, 2: 3, 3: 1}                       # 由 COUNT(*) 算出


def test_keyword_git(client):
    r = client.get("/events", params={"keyword": "Git"})
    assert [e["title"] for e in r.json()] == ["Git 工作坊"]


def test_keyword_and_category(client):
    r = client.get("/events", params={"keyword": "茶", "category": "social"})
    assert [e["id"] for e in r.json()] == [1]


def test_search_no_result_is_empty_200(client):
    r = client.get("/events", params={"keyword": "桌遊"})
    assert r.status_code == 200 and r.json() == []


def test_limit_and_validation(client):
    assert len(client.get("/events", params={"limit": 2}).json()) == 2
    assert client.get("/events", params={"limit": 999}).status_code == 422
    assert client.get("/events", params={"category": "music"}).status_code == 422


def test_get_event_detail(client):
    r = client.get("/events/2")
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Git 工作坊" and body["location"] == "電腦教室 A"
    assert body["capacity"] == 3 and body["registered"] == 3


def test_get_event_404_and_422(client):
    assert client.get("/events/99").json() == {"detail": "找不到這個活動"}
    assert client.get("/events/99").status_code == 404
    assert client.get("/events/abc").status_code == 422


def test_upcoming_excludes_full(client):
    assert [e["id"] for e in client.get("/events/upcoming").json()] == [1, 3]


# ---------- 故事 3、4：報名寫入資料庫 ----------
def test_register_201_and_saved(client, engine):
    r = client.post("/events/1/registrations", json=OK)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"id", "event_id", "name"}            # 不回傳學號
    assert body["event_id"] == 1 and body["name"] == "王小明"
    assert client.get("/events/1").json()["registered"] == 3
    with Session(engine) as s:                                 # 真的寫進資料表
        row = s.get(Registration, body["id"])
        assert row.student_id == "112000123" and row.created_at is not None


def test_register_duplicate_409(client):
    client.post("/events/1/registrations", json=OK)
    r = client.post("/events/1/registrations", json=OK)
    assert r.status_code == 409 and r.json()["detail"] == "你已經報名過了"
    assert client.get("/events/1").json()["registered"] == 3  # 只多一筆


def test_same_student_other_event_ok(client):
    assert client.post("/events/1/registrations", json=OK).status_code == 201
    assert client.post("/events/3/registrations", json=OK).status_code == 201


def test_register_full_409(client, engine):
    r = client.post("/events/2/registrations", json=OK)
    assert r.status_code == 409 and r.json()["detail"] == "活動已額滿"
    with Session(engine) as s:
        assert s.exec(select(Registration).where(Registration.student_id == OK["student_id"])).first() is None


def test_register_event_not_found_404(client):
    assert client.post("/events/99/registrations", json=OK).status_code == 404


@pytest.mark.parametrize("body, loc", [
    ({"student_id": "112000123"}, ["body", "name"]),
    ({"student_id": "11200012", "name": "王小明"}, ["body", "student_id"]),
    ({"student_id": "112000123", "name": ""}, ["body", "name"]),
])
def test_register_validation_422(client, body, loc):
    r = client.post("/events/1/registrations", json=body)
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == loc


# ---------- 故事 5、6：名單與取消 ----------
def test_roster(client):
    r = client.get("/events/2/registrations")
    assert r.status_code == 200
    assert [x["name"] for x in r.json()] == ["陳小安", "張大同", "黃小婷"]
    assert client.get("/events/99/registrations").status_code == 404


def test_cancel_frees_a_seat(client):
    first = client.get("/events/2/registrations").json()[0]
    assert client.delete(f"/registrations/{first['id']}").status_code == 204
    assert client.get("/events/2").json()["registered"] == 2
    assert client.post("/events/2/registrations", json=OK).status_code == 201   # 有名額了
    assert client.delete(f"/registrations/{first['id']}").status_code == 404    # 已刪除


# ---------- 資料庫本身的限制 ----------
def test_data_survives_restart(tmp_path):
    """模擬伺服器重啟：關掉 engine 再開一個新的，資料還在（本週的目標）"""
    url = f"sqlite:///{tmp_path / 'restart.db'}"
    eng = database.make_engine(url)
    database.init_db(eng)
    with Session(eng) as s:
        s.add(Registration(event_id=1, student_id="112000123", name="王小明"))
        s.commit()
    eng.dispose()

    eng2 = database.make_engine(url)
    database.init_db(eng2)                                     # 不會重複放範例資料
    with Session(eng2) as s:
        assert len(s.exec(select(Event)).all()) == 3
        assert s.exec(select(Registration).where(Registration.student_id == "112000123")).one().name == "王小明"
    eng2.dispose()


@pytest.mark.parametrize("row", [
    Registration(event_id=99, student_id="112000123", name="王小明"),   # 外鍵：活動不存在
    Registration(event_id=1, student_id="112000001", name="陳小安"),    # UNIQUE：重複報名
    Event(title="空活動", date=dt.date(2026, 12, 1), capacity=0),              # CHECK：名額 > 0
])
def test_database_constraints(engine, row):
    with Session(engine) as s:
        s.add(row)
        # SQLite 一律是 IntegrityError；MySQL 違反 CHECK 時是 OperationalError（錯誤碼 3819）
        with pytest.raises((IntegrityError, OperationalError)):
            s.commit()


# ---------- 模板 ----------
def test_home_reads_from_database(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "Git 工作坊" in r.text and "已額滿" in r.text and "電腦教室 A" in r.text


def test_static_files(client):
    assert client.get("/static/register.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200
