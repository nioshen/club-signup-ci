# 第 9 週 RESTful API 的驗收測試：對照簡報 9-4、9-5 的測試矩陣
# 執行：在 club-signup 根目錄  python -m pytest -v
NEW = {"title": "桌遊之夜", "category": "social", "date": "2026-11-20", "location": "B101", "capacity": 12}


# ---------- POST：新增 → 201＋Location ----------
def test_create_event_201_with_location(client):
    r = client.post("/events", json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert body["id"] == 4 and body["registered"] == 0
    assert r.headers["location"] == "/events/4"
    assert client.get(r.headers["location"]).json()["title"] == "桌遊之夜"   # Location 真的查得到


def test_create_event_default_category(client):
    data = {k: v for k, v in NEW.items() if k != "category"}
    assert client.post("/events", json=data).json()["category"] == "social"


def test_create_event_validation_422(client):
    assert client.post("/events", json={**NEW, "capacity": 0}).status_code == 422
    assert client.post("/events", json={**NEW, "title": ""}).status_code == 422
    assert client.post("/events", json={**NEW, "category": "music"}).status_code == 422
    assert client.post("/events", json={"title": "缺日期", "capacity": 5}).status_code == 422


def test_post_is_not_idempotent(client):
    a = client.post("/events", json=NEW).json()["id"]
    b = client.post("/events", json=NEW).json()["id"]
    assert a != b                                   # 送兩次 POST，就多兩筆


# ---------- PUT：整筆替換 ----------
def test_put_replaces_whole_event(client):
    r = client.put("/events/3", json={"title": "晨跑", "date": "2026-11-05", "capacity": 30})
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "晨跑" and body["capacity"] == 30
    assert body["location"] == "" and body["category"] == "social"   # 沒送的欄位回到預設值


def test_put_is_idempotent(client):
    data = {**NEW, "capacity": 50}
    first = client.put("/events/1", json=data).json()
    second = client.put("/events/1", json=data).json()
    assert first == second


def test_put_requires_all_fields(client):
    assert client.put("/events/1", json={"capacity": 50}).status_code == 422


def test_put_404(client):
    assert client.put("/events/99", json=NEW).status_code == 404


# ---------- PATCH：部分更新 ----------
def test_patch_only_changes_sent_fields(client):
    before = client.get("/events/1").json()
    r = client.patch("/events/1", json={"capacity": 60})
    assert r.status_code == 200
    after = r.json()
    assert after["capacity"] == 60
    assert {k: v for k, v in after.items() if k != "capacity"} == {k: v for k, v in before.items() if k != "capacity"}


def test_patch_capacity_below_registered_409(client):
    r = client.patch("/events/2", json={"capacity": 2})      # Git 工作坊已有 3 人
    assert r.status_code == 409 and r.json()["detail"] == "名額不能少於已報名人數"
    assert client.get("/events/2").json()["capacity"] == 3   # 沒有被改掉


def test_patch_404_and_422(client):
    assert client.patch("/events/99", json={"capacity": 5}).status_code == 404
    assert client.patch("/events/1", json={"capacity": -1}).status_code == 422


def test_patch_empty_body_changes_nothing(client):
    before = client.get("/events/1").json()
    assert client.patch("/events/1", json={}).json() == before


# ---------- DELETE：204，重複刪除 404 ----------
def test_delete_event_204_then_404(client):
    new_id = client.post("/events", json=NEW).json()["id"]
    r = client.delete(f"/events/{new_id}")
    assert r.status_code == 204 and r.content == b""
    assert client.get(f"/events/{new_id}").status_code == 404
    assert client.delete(f"/events/{new_id}").status_code == 404


def test_delete_event_with_registrations_409(client):
    r = client.delete("/events/1")
    assert r.status_code == 409 and r.json()["detail"] == "已經有人報名，不能刪除活動"
    assert client.get("/events/1").status_code == 200


# ---------- 分頁 ----------
def test_offset_and_limit(client):
    for i in range(5):
        client.post("/events", json={**NEW, "title": f"活動{i}", "date": f"2026-12-0{i + 1}"})
    page1 = [e["id"] for e in client.get("/events", params={"limit": 3}).json()]
    page2 = [e["id"] for e in client.get("/events", params={"offset": 3, "limit": 3}).json()]
    assert len(page1) == 3 and len(page2) == 3 and not set(page1) & set(page2)
    assert client.get("/events", params={"offset": -1}).status_code == 422


# ---------- 報名：Location、查單筆、PATCH ----------
def test_register_location_points_to_registration(client):
    r = client.post("/events/1/registrations", json={"student_id": "112000123", "name": "王小明"})
    assert r.status_code == 201
    loc = r.headers["location"]
    assert loc == f"/registrations/{r.json()['id']}"
    assert client.get(loc).json()["student_id"] == "112000123"


def test_patch_registration(client):
    r = client.patch("/registrations/1", json={"name": "陳小安（改）"})
    assert r.status_code == 200 and r.json()["name"] == "陳小安（改）"
    assert r.json()["student_id"] == "112000001"            # 學號沒變
    assert client.patch("/registrations/99", json={"name": "x"}).status_code == 404
    assert client.patch("/registrations/1", json={"name": ""}).status_code == 422


def test_cannot_change_student_id_by_patch(client):
    client.patch("/registrations/1", json={"student_id": "999999999"})   # 多送的欄位被忽略
    assert client.get("/registrations/1").json()["student_id"] == "112000001"


# ---------- 文件 ----------
def test_openapi_lists_all_methods(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths["/events"]) == {"get", "post"}
    assert set(paths["/events/{event_id}"]) == {"get", "put", "patch", "delete"}
    assert set(paths["/registrations/{registration_id}"]) == {"get", "patch", "delete"}


def test_manage_page_static(client):
    assert client.get("/static/manage.html").status_code == 200
    assert client.get("/static/manage.js").status_code == 200
