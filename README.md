# 社團活動報名網站（club-signup）

![CI](https://github.com/你的帳號/你的儲存庫/actions/workflows/ci.yml/badge.svg)

> ↑ 狀態徽章（第 15 週）：把網址裡的「你的帳號/你的儲存庫」換成自己的，例如 `nioshen/club-signup-ci`。
> 綠色 **passing**＝最新一版的自動測試通過；紅色 **failing**＝有測試沒過，Render 不會部署這一版。

網站系統建置與規劃（115-1）課堂範例：FastAPI＋SQLModel，第 6～15 週一路長大。

| 週 | 加了什麼 |
|---|---|
| 6～9 | 活動、報名的 REST API，pytest 自動測試 |
| 11 | 表單報名、海報上傳 |
| 12 | 帳號登入（JWT）、幹部權限 |
| 13 | 部署到 Render（render.yaml）、/health、冒煙測試 smoke_test.py |
| 14 | 訊息通知（Telegram、Discord、LINE、Gmail）、服務監控 monitor.py |
| **15** | **CI/CD**：`.github/workflows/ci.yml` 每次 push 自動跑 pytest；失敗通知 Telegram；通過才部署到 Render |

## CI/CD 怎麼運作

```
你改程式 → push 到 GitHub → GitHub Actions 開一台乾淨的電腦跑 pytest
   ├─ ✅ 通過 → Render 自動部署新版本（Auto-Deploy：After CI Checks Pass）
   └─ ❌ 失敗 → 不部署，線上維持舊版本；（有設定的話）Telegram 通知你
```

- 看結果：GitHub 儲存庫上方的 **Actions** 分頁。
- 失敗通知：Settings → Secrets and variables → Actions → New repository secret，新增 `TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`（第 14 週的機器人）。
- 做法 B（選做）：Render 的 Auto-Deploy 改 Off，新增 Secret `RENDER_DEPLOY_HOOK_URL` 與 Variable `SITE_URL`，由 `ci_deploy.py` 叫 Render 部署並做冒煙測試。

## 在自己電腦跑

```
pip install -r requirements.txt
pytest -q                     # 188 passed
python ci_lab.py run          # 照 ci.yml 的步驟跑一次，顯示可不可以部署
python ci_lab.py break capacity   # 放一個 bug 看 CI 變紅；python ci_lab.py fix 修回來
fastapi dev app/main.py
```
