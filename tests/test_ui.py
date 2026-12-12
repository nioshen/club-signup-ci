# 第 15 週：網頁改版（導覽列、活動卡片、報名流程）的測試
# 規則 33：新功能要附測試；這裡檢查「畫面該有的東西有出現」和「活動名稱有引號也不會壞」


def test_every_page_has_same_navbar(client):
    for url in ["/", "/events/1/signup", "/static/me.html", "/static/manage.html", "/static/notifications.html"]:
        html = client.get(url).text
        assert 'class="navbar' in html, url
        for link in ['href="/static/me.html"', 'href="/static/manage.html"']:
            assert link in html, (url, link)


def test_home_card_shows_weekday_and_seats_left(client):
    html = client.get("/").text
    assert "12/18（五）" in html                       # 迎新茶會：日期加星期
    assert "還剩" in html and "已額滿" in html          # 還有名額的顯示「還剩」；Git 工作坊 3/3 額滿
    assert 'data-title="迎新茶會"' in html              # 活動資料放在 data- 屬性


def test_title_with_quote_is_escaped(client):
    r = client.post("/events", json={"title": "O'Neil 的 <b>派對</b>", "date": "2026-12-31", "capacity": 5})
    assert r.status_code == 201
    html = client.get("/").text
    assert "<b>派對</b>" not in html                    # 不會變成真的 HTML
    assert "onclick=\"selectEvent" not in html          # 不再把標題寫進 onclick
