# AGENTS.md：給 AI 程式助理看的專案規則

> Antigravity、Codex、Claude Code 都會讀這個檔案（Claude Code 沒有 CLAUDE.md 時會讀 AGENTS.md）。
> 寫在這裡的規則，每次對話都會自動帶入，不用每次重講。

## 專案
- 社團活動報名網站的後端（網站系統建置與規劃，第 13 週範例：網站建置與部署）。
- 技術：Python 3.12 以上、FastAPI 0.143、SQLModel 0.0.48、SQLite（開發）；也要能在 MySQL、PostgreSQL（Supabase）上跑。
- 結構：`app/models.py` 資料表、`app/schemas.py` 輸入輸出格式、`app/crud.py` 共用查詢、`app/routers/` 路由、`app/database.py` 連線、`app/admin.py` 管理後台、`app/uploads.py` 上傳工具、`app/security.py` 密碼雜湊／JWT／權限、`app/templates/` 網頁模板、`tests/` 自動測試。

## 一定要遵守
1. **不要刪除或清空資料庫**：不可執行 `DROP TABLE`、`DELETE` 全表、刪除 `club.db`，也不可修改 `.env`。需要時先停下來問我。
2. 不要安裝新套件（第 12 週已加 pyjwt、pwdlib[argon2]；第 13 週已加 psycopg[binary]）；需要新套件時，先說明理由並等我同意（教室是離線環境）。
3. 資料表用 SQLModel（`table=True`）；輸入驗證用 `schemas.py` 的 Pydantic 模型，不要直接用資料表模型當輸入。
4. 查詢一律用 SQLModel 或參數化查詢，**不可用 f-string 組 SQL**。
5. 建表放在 `lifespan`，**不要用 `@app.on_event`**（已棄用）。
6. 日期時間用 `dt.datetime.now(dt.UTC)`（SQLModel 0.0.48 要求有時區）。
7. 文字欄位都要寫 `max_length`（MySQL 的 VARCHAR 需要長度）。
8. 錯誤回應沿用現有慣例：找不到 404、違反規則或重複 409、格式錯誤交給 Pydantic 回 422；新增回 201（附 Location）、刪除回 204；路徑用複數名詞，不要把動詞放進網址。
9. 新功能一定要在 `tests/` 加測試；改完執行 `python -m pytest -q`，全部通過才算完成。
10. 程式註解、錯誤訊息用 **繁體中文（台灣用語）**。

## 檔案上傳（第 11 週新增）
11. 上傳一律用 UploadFile，重用 `app/uploads.py` 的 `save_image()`（副檔名允許清單、檔案開頭檢查、2 MB 上限、uuid 檔名）。
12. 不可用使用者的 filename 當存檔路徑；不可相信 `content_type`。
13. 檔案存在 `UPLOAD_DIR`（uploads/），不可放進 `static/`，也不可用 StaticFiles 公開。
14. 刪除資料時，要一起刪掉檔案。
15. 前端用 FormData 上傳時，不可自己設定 Content-Type。
16. 每個失敗情境（404、413、415、422）都要有 pytest，並檢查失敗時沒有留下檔案。

## 帳號與權限（第 12 週新增）
17. 密碼只存雜湊值：一律用 `security.hash_password()`／`verify_password()`，**不可自己用 hashlib、不可存明文、不可把密碼寫進 log**。
18. 要登入的路由用 `CurrentUser`；只有幹部能做的用 `dependencies=[OFFICER_ONLY]`。**不要只在前端隱藏按鈕**。
19. 動到「某個人的資料」時，要檢查是不是他本人（`is_owner_or_officer`）；**身分一律從 token 取得，不相信前端送來的學號、user_id、role**。
20. 回應模型不可包含 `hashed_password`；JWT payload 只放 sub、exp，不放密碼或個資。
21. `JWT_SECRET_KEY` 只從環境變數讀，不可寫死在程式或上傳 GitHub。
22. 每個需要權限的 API 都要有三種測試：沒登入 401、權限不足 403、有權限成功。

## 部署（第 13 週新增）
23. 所有會因環境不同的設定（金鑰、密碼、資料庫網址、網域）都從 `app/config.py` 讀環境變數，**不可寫死在程式裡**；新增設定要同步更新 `.env.example`（只放範例值）與 `render.yaml`。
24. 正式環境的啟動指令固定為 `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`，**不要加 `--reload`**。
25. 新增需要保密的設定時，要加進 `config.py` 的 `INSECURE_DEFAULTS`，讓正式環境用範例值時拒絕啟動。
26. `/health` 只回狀態、版本、環境，**不可回傳金鑰、密碼、連線字串**；log 印連線字串要用 `mask_database_url()`。
27. 雲端主機的硬碟會被清空：要長期保存的資料放資料庫（Supabase），不要寫成本機檔案；改完執行 `python smoke_test.py http://127.0.0.1:8000` 全部通過。

## 訊息通知（第 14 週新增）
28. 要通知時只呼叫 `notify.notify(session, background, event_key, kind, text)`：先寫通知紀錄、再用 BackgroundTasks 送出；**不要在路由裡直接呼叫 Telegram／LINE 的 API**。
29. `event_key` 代表「同一件事」（例如 `registration:{id}:created`），同一件事只通知一次；**動作失敗（4xx）時不發通知**。
30. 通知內容不可放 Email、密碼、完整學號（用 `mask_student_id()`）；Bot token、Webhook 網址只從環境變數讀，錯誤訊息寫入 log 前用 `mask_secrets()`。
31. 通知失敗不可讓原本的功能失敗（報名還是要 201）；新增通道要附「用假的 httpx.post」的測試，不真的連網。

## CI/CD（第 15 週新增）
32. 改完程式要能通過 `.github/workflows/ci.yml`：push 前先在本機跑 `pytest -q`（或 `python ci_lab.py run`）全部通過；**不可以為了讓 CI 變綠而刪除或跳過測試**（`skip`、`xfail`、改小斷言都不行）。
33. 新增功能一定要附測試：CI 只會檢查「有寫測試」的部分。
34. workflow 裡的金鑰一律用 `${{ secrets.名稱 }}`，不可寫在 yml 或程式裡；公開資訊（網址）用 `${{ vars.名稱 }}`；`permissions` 只給需要的（預設 `contents: read`）。
35. 只用官方或可信任的 Action（`actions/…`），並寫明主要版本（例如 `@v7`）；不要隨便加來路不明的第三方 Action。

## 完成後請回報
- 改了哪些檔案、新增哪些 API（方法＋路徑＋狀態碼）。
- pytest 的結果（貼最後一行）。
- 有沒有任何你不確定、需要我確認的地方。
