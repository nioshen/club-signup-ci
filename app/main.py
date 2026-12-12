# 建立 app、掛上 router（Controller 入口）
# 啟動：在 club-signup 根目錄執行  fastapi dev app/main.py
# 正式上線（第 13 週）：uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import select

from . import database
from .admin import setup_admin
from .config import (APP_ENV, APP_NAME, APP_VERSION, CORS_ORIGINS, DATABASE_URL, GIT_COMMIT,
                     IS_PRODUCTION, MAINTENANCE_FILE, mask_database_url, production_problems)
from .crud import event_out
from .database import SessionDep
from .models import Event
from .routers import auth, events, notifications, pages, posters, registrations

HERE = Path(__file__).parent
log = logging.getLogger("uvicorn.error")         # 印在伺服器 log（Render 的 Logs 頁面看得到）


@asynccontextmanager
async def lifespan(app: FastAPI):
    """伺服器啟動時執行一次：檢查設定、建立資料表、放入範例資料"""
    log.info("啟動 %s｜環境 %s｜版本 %s %s", APP_NAME, APP_ENV, APP_VERSION, GIT_COMMIT)
    log.info("資料庫：%s", mask_database_url(DATABASE_URL))     # 密碼會被換成 ***
    if IS_PRODUCTION:
        problems = production_problems()
        if problems:                                             # 第 13 週：設定不安全就拒絕啟動（Fail Fast）
            for p in problems:
                log.error("設定錯誤：%s", p)
            raise RuntimeError("正式環境設定不完整，伺服器停止啟動：" + "；".join(problems))
        if DATABASE_URL.startswith("sqlite"):
            log.warning("正式環境使用 SQLite：雲端主機重新部署或休眠後，資料可能會消失（建議改用 Supabase）")
    database.init_db(database.engine)
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan)

app.include_router(events.router)
app.include_router(registrations.router)
app.include_router(posters.router)               # 第 11 週：活動海報上傳
app.include_router(pages.router)                 # 第 11 週：傳統 HTML 表單報名頁
app.include_router(auth.router)                  # 第 12 週：註冊、登入、我的報名
app.include_router(notifications.router)         # 第 14 週：通知紀錄、測試通知
setup_admin(app, database.engine)              # 管理後台 http://127.0.0.1:8000/admin

app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request, session: SessionDep):
    """首頁：從資料庫讀活動，交給 Jinja2 模板（View）"""
    rows = session.exec(select(Event).order_by(Event.date)).all()
    return templates.TemplateResponse(
        request, "events.html",
        {"events": [event_out(session, e) for e in rows], "app_name": APP_NAME})


@app.get("/health", tags=["系統"], summary="健康檢查")
def health(session: SessionDep):
    """健康檢查：雲端平台與監控服務（UptimeRobot 等）會定期呼叫，回 200 就代表網站活著
    第 13 週加上版本與環境，方便確認「雲端跑的是不是最新版」；絕對不回傳密碼、金鑰、連線字串
    第 14 週：維護旗標檔存在時回 503，用來做「故障演練」"""
    if Path(MAINTENANCE_FILE).exists():
        return JSONResponse({"status": "maintenance", "version": APP_VERSION}, status_code=503)
    session.exec(select(1)).one()
    return {"status": "ok", "database": "ok", "version": APP_VERSION, "commit": GIT_COMMIT or None,
            "env": APP_ENV, "db_type": DATABASE_URL.split(":", 1)[0].split("+")[0]}
