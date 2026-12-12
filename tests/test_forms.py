# 第 11 週：傳統 HTML 表單報名頁（Form()＋PRG）的測試
# TestClient 的 data= 會送 application/x-www-form-urlencoded，和瀏覽器送 <form> 一樣
GOOD = {"student_id": "112000999", "name": "王小明", "email": "", "note": "", "agree": "on"}


def test_signup_page_has_form(client):
    r = client.get("/events/1/signup")
    assert r.status_code == 200
    html = r.text
    assert 'method="post"' in html and 'name="student_id"' in html
    assert r'pattern="\d{9}"' in html and "required" in html
    assert '<label for="student_id"' in html


def test_novalidate_demo(client):
    assert " novalidate" in client.get("/events/1/signup?demo=novalidate").text
    assert " novalidate" not in client.get("/events/1/signup").text


def test_signup_success_redirect_303(client):
    r = client.post("/events/1/signup", data=GOOD, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/events/1/signup/done?rid=")
    done = client.get(r.headers["location"])
    assert "報名完成" in done.text and "王小明" in done.text
    assert client.get("/events/1").json()["registered"] == 3


def test_signup_validation_rerender_422(client):
    bad = {**GOOD, "student_id": "abc", "name": ""}
    r = client.post("/events/1/signup", data=bad)
    assert r.status_code == 422
    assert "學號是 9 碼數字" in r.text and "請填姓名" in r.text
    assert 'value="abc"' in r.text                    # 保留使用者填過的值，不用重打
    assert client.get("/events/1").json()["registered"] == 2   # 沒有寫進資料庫


def test_checkbox_not_checked_422(client):
    data = {k: v for k, v in GOOD.items() if k != "agree"}   # 沒勾 → 瀏覽器根本不送 agree
    r = client.post("/events/1/signup", data=data)
    assert r.status_code == 422 and "請勾選同意" in r.text


def test_signup_duplicate_409(client):
    data = {**GOOD, "student_id": "112000001"}        # 陳小安已經報名迎新茶會
    r = client.post("/events/1/signup", data=data)
    assert r.status_code == 409 and "已經報名過了" in r.text


def test_signup_full_409(client):
    r = client.post("/events/2/signup", data=GOOD)     # Git 工作坊 3/3 額滿
    assert r.status_code == 409 and "額滿" in r.text


def test_signup_missing_event_404(client):
    assert client.get("/events/99/signup").status_code == 404


def test_json_api_still_works(client):
    """同一個規則（RegistrationIn），JSON API 一樣擋 422"""
    r = client.post("/events/1/registrations", json={"student_id": "abc", "name": "x"})
    assert r.status_code == 422
