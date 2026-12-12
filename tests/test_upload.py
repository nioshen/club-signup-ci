# 第 11 週：活動海報上傳的驗收測試（對照簡報 11-5 的測試矩陣）
# TestClient 的 files= 會自動組成 multipart/form-data
# 執行：在 club-signup 根目錄  python -m pytest -v tests/test_upload.py
from app import uploads

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100           # 只要開頭對，就會被當成 PNG（教學用的假圖片）
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 100


def put(client, event_id, name, content, ctype="image/png"):
    return client.put(f"/events/{event_id}/poster", files={"file": (name, content, ctype)})


def leftover(folder):
    return list(folder.iterdir()) if folder.exists() else []


# ---------- 成功：PUT 第一次 201、再一次 200 ----------
def test_first_upload_201_with_location(client, upload_tmp):
    r = put(client, 1, "迎新海報.png", PNG)
    assert r.status_code == 201
    assert r.headers["location"] == "/events/1/poster"
    body = r.json()
    assert body["original_name"] == "迎新海報.png"
    assert body["content_type"] == "image/png" and body["size"] == len(PNG)
    assert "stored_name" not in body                         # 不洩漏伺服器上的檔名
    files = leftover(upload_tmp)
    assert len(files) == 1 and files[0].suffix == ".png"
    assert files[0].name != "迎新海報.png"                    # 伺服器自己取名


def test_replace_upload_200_and_old_file_removed(client, upload_tmp):
    put(client, 1, "a.png", PNG)
    r = put(client, 1, "b.jpg", JPG, "image/jpeg")
    assert r.status_code == 200
    assert r.json()["content_type"] == "image/jpeg"
    files = leftover(upload_tmp)
    assert len(files) == 1 and files[0].suffix == ".jpg"     # 舊檔案已刪除


def test_get_poster_returns_image(client):
    put(client, 1, "a.png", PNG)
    r = client.get("/events/1/poster")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content == PNG


def test_event_out_has_poster_url(client):
    assert client.get("/events/1").json()["poster_url"] is None
    put(client, 1, "a.png", PNG)
    assert client.get("/events/1").json()["poster_url"] == "/events/1/poster"


def test_webp_and_uppercase_ext_ok(client):
    assert put(client, 2, "POSTER.WEBP", WEBP, "image/webp").status_code == 201


def test_content_type_from_server_not_browser(client):
    """瀏覽器說是 application/octet-stream，伺服器看內容判斷是 JPEG"""
    r = put(client, 1, "a.jpg", JPG, "application/octet-stream")
    assert r.status_code == 201 and r.json()["content_type"] == "image/jpeg"


# ---------- 失敗：404、413、415、422 ----------
def test_upload_to_missing_event_404(client, upload_tmp):
    assert put(client, 99, "a.png", PNG).status_code == 404
    assert leftover(upload_tmp) == []                         # 沒有留下檔案


def test_wrong_extension_415(client):
    r = put(client, 1, "report.pdf", b"%PDF-1.7", "application/pdf")
    assert r.status_code == 415


def test_fake_image_415(client, upload_tmp):
    """副檔名和 Content-Type 都說是 PNG，內容其實是程式碼 → 看魔術數字擋下"""
    r = put(client, 1, "cute.png", b"<?php echo 'hi'; ?>", "image/png")
    assert r.status_code == 415
    assert leftover(upload_tmp) == []


def test_double_extension_415(client):
    assert put(client, 1, "poster.png.exe", PNG).status_code == 415


def test_too_large_413_and_no_leftover(client, upload_tmp, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_BYTES", 1024)           # 測試時把上限改成 1 KB
    r = put(client, 1, "big.png", PNG + b"\x00" * 2000)
    assert r.status_code == 413
    assert leftover(upload_tmp) == []                         # 寫到一半的檔案被刪掉


def test_missing_file_field_422(client):
    r = client.put("/events/1/poster", files={"photo": ("a.png", PNG, "image/png")})   # 欄位名稱寫錯
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "file"]


def test_path_traversal_filename_is_ignored(client, upload_tmp):
    r = put(client, 1, "..\\..\\app\\main.png", PNG)
    assert r.status_code == 201
    assert r.json()["original_name"] == "main.png"            # 路徑被拿掉
    assert all(f.parent == upload_tmp for f in leftover(upload_tmp))


# ---------- 刪除 ----------
def test_delete_poster_204(client, upload_tmp):
    put(client, 1, "a.png", PNG)
    assert client.delete("/events/1/poster").status_code == 204
    assert client.get("/events/1/poster").status_code == 404
    assert leftover(upload_tmp) == []
    assert client.delete("/events/1/poster").status_code == 404


def test_delete_event_also_deletes_poster(client, upload_tmp):
    new = client.post("/events", json={"title": "海報測試", "date": "2026-12-01", "capacity": 5}).json()
    put(client, new["id"], "a.png", PNG)
    assert client.delete(f"/events/{new['id']}").status_code == 204
    assert leftover(upload_tmp) == []


def test_poster_info(client):
    put(client, 1, "a.png", PNG)
    r = client.get("/events/1/poster/info")
    assert r.status_code == 200 and r.json()["url"] == "/events/1/poster"


def test_sniff_image_unit():
    assert uploads.sniff_image(PNG[:12]) == "image/png"
    assert uploads.sniff_image(JPG[:12]) == "image/jpeg"
    assert uploads.sniff_image(WEBP[:12]) == "image/webp"
    assert uploads.sniff_image(b"GIF89a......") is None
    assert uploads.sniff_image(b"") is None
