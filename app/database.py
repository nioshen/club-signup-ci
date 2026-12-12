# 資料庫連線：engine、Session、建表與範例資料（簡報 7-5）
import datetime as dt
from typing import Annotated

from fastapi import Depends
from sqlalchemy import event as sa_event
from sqlmodel import Session, SQLModel, create_engine, select

from .config import DATABASE_URL, SQL_ECHO
from .models import Event, Registration, User


def make_engine(url: str, **kwargs):
    """建立 engine；SQLite 要另外打開外鍵檢查"""
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, echo=SQL_ECHO, connect_args=connect_args, **kwargs)

    if url.startswith("sqlite"):
        @sa_event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn, _record):
            dbapi_conn.execute("PRAGMA foreign_keys = ON")

    return engine


engine = make_engine(DATABASE_URL)


def get_session():
    """每個請求開一個 Session，回應送出後自動關閉（Depends 會處理）"""
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def init_db(engine) -> None:
    """建立資料表；資料庫是空的才放範例資料"""
    SQLModel.metadata.create_all(engine)   # 只會「新增」還沒有的資料表（例如第 12 週的 user），舊資料不動
    seed_users(engine)
    with Session(engine) as session:
        if session.exec(select(Event)).first() is not None:
            return
        # id 交給資料庫自動編號（SQLite、MySQL、PostgreSQL 都適用）
        tea = Event(title="迎新茶會", category="social", date=dt.date(2026, 12, 18), location="學生活動中心", capacity=40)
        git = Event(title="Git 工作坊", category="study", date=dt.date(2026, 12, 23), location="電腦教室 A", capacity=3)
        run = Event(title="夜間慢跑", category="sport", date=dt.date(2026, 12, 30), location="田徑場", capacity=20)
        session.add_all([tea, git, run])
        session.flush()   # 先送出活動，拿到 id，報名的外鍵才找得到
        session.add_all([
            Registration(event_id=tea.id, student_id="112000001", name="陳小安"),
            Registration(event_id=tea.id, student_id="112000002", name="林小美"),
            Registration(event_id=git.id, student_id="112000001", name="陳小安"),
            Registration(event_id=git.id, student_id="112000003", name="張大同"),
            Registration(event_id=git.id, student_id="112000004", name="黃小婷"),
            Registration(event_id=run.id, student_id="112000002", name="林小美"),
        ])
        session.commit()


def seed_users(engine) -> None:
    """第 12 週：還沒有任何使用者時，建立範例帳號（密碼只存雜湊值）"""
    from .config import ADMIN_PASSWORD, ADMIN_USERNAME, SEED_OFFICER_PASSWORD, SEED_STUDENT_PASSWORD
    from .security import seed_hash                 # 放在函式裡 import，避免和 security.py 互相 import
    with Session(engine) as session:
        if session.exec(select(User)).first() is not None:
            return
        session.add_all([
            User(username=ADMIN_USERNAME, display_name="系統管理員", role="admin",
                 hashed_password=seed_hash(ADMIN_PASSWORD)),
            User(username="officer", display_name="王幹部", role="officer",
                 hashed_password=seed_hash(SEED_OFFICER_PASSWORD)),
            User(username="112000001", student_id="112000001", display_name="陳小安",
                 hashed_password=seed_hash(SEED_STUDENT_PASSWORD)),
            User(username="112000002", student_id="112000002", display_name="林小美",
                 hashed_password=seed_hash(SEED_STUDENT_PASSWORD)),
        ])
        session.commit()
