# Model：資料表（簡報 7-5「資料表模型」）
# 第 6 週這裡是 list，第 7 週換成 SQLModel 資料表；routers 幾乎不用改
# 文字欄位都寫 max_length：MySQL 的 VARCHAR 一定要有長度（SQLite 不檢查長度）
import datetime as dt

from sqlmodel import CheckConstraint, Field, SQLModel, UniqueConstraint


class Event(SQLModel, table=True):
    """活動（對應期中報告規定的 event 資料表草案）"""
    __table_args__ = (CheckConstraint("capacity > 0", name="capacity_positive"),)

    id: int | None = Field(default=None, primary_key=True)        # 主鍵，自動編號
    title: str = Field(max_length=50)                              # 必填
    category: str = Field(default="social", max_length=20, index=True)
    date: dt.date
    location: str = Field(default="", max_length=50)
    capacity: int                                                  # 名額，> 0


class Registration(SQLModel, table=True):
    """報名紀錄：一個活動有很多筆報名（一對多）"""
    __table_args__ = (UniqueConstraint("event_id", "student_id", name="one_registration_per_student"),)

    id: int | None = Field(default=None, primary_key=True)
    event_id: int = Field(foreign_key="event.id", index=True)       # 外鍵 → event.id
    student_id: str = Field(max_length=9)
    name: str = Field(max_length=20)
    email: str | None = Field(default=None, max_length=100)
    note: str = Field(default="", max_length=200)
    created_at: dt.datetime = Field(default_factory=lambda: dt.datetime.now(dt.UTC))  # 系統自動填入（UTC）


class Poster(SQLModel, table=True):
    """活動海報的「資料」（第 11 週）
    檔案本身存在 uploads/ 資料夾，資料庫只記檔名、型別、大小：檔案與資料庫分工"""
    id: int | None = Field(default=None, primary_key=True)
    event_id: int = Field(foreign_key="event.id", unique=True)     # 一個活動最多一張海報
    stored_name: str = Field(max_length=64)       # 伺服器產生的檔名（uuid），不用使用者的檔名
    original_name: str = Field(max_length=255)    # 原始檔名：只拿來顯示，不拿來存檔
    content_type: str = Field(max_length=50)      # 伺服器自己檢查出來的型別，不是瀏覽器說的
    size: int                                     # 位元組（byte）
    uploaded_at: dt.datetime = Field(default_factory=lambda: dt.datetime.now(dt.UTC))


class User(SQLModel, table=True):
    """使用者帳號（第 12 週）
    資料庫只存密碼的「雜湊值」（hashed_password），永遠不存密碼本身"""
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(max_length=30, unique=True, index=True)      # 登入帳號；學生用學號
    hashed_password: str = Field(max_length=255)                       # 例如 $argon2id$v=19$m=65536,t=3,p=4$...
    display_name: str = Field(max_length=20)
    student_id: str | None = Field(default=None, max_length=9, unique=True)   # 學生才有；用來對「我的報名」
    role: str = Field(default="student", max_length=10)               # student／officer（幹部）／admin
    disabled: bool = False                                             # 停用的帳號不能登入
    created_at: dt.datetime = Field(default_factory=lambda: dt.datetime.now(dt.UTC))


class Notification(SQLModel, table=True):
    """通知紀錄（第 14 週）：先「記下來」再「送出去」
    有紀錄才回答得了「到底有沒有通知？送到哪？失敗原因是什麼？」"""
    id: int | None = Field(default=None, primary_key=True)
    event_key: str = Field(max_length=100, unique=True)   # 代表「同一件事」，例如 registration:7:created；同一件事只通知一次
    kind: str = Field(max_length=30, index=True)          # registration／full／cancel／test
    text: str = Field(max_length=1000)                    # 通知內容（不放 Email、完整學號）
    channels: str = Field(default="console", max_length=100)   # 這次要送的通道
    status: str = Field(default="pending", max_length=10)       # pending（等待中）→ sent（成功）／failed（失敗）
    attempts: int = 0                                     # 送了幾輪
    result: str = Field(default="", max_length=500)       # 各通道結果，例如「telegram ✅ Telegram 200」
    created_at: dt.datetime = Field(default_factory=lambda: dt.datetime.now(dt.UTC))
    sent_at: dt.datetime | None = None
