# Pydantic：進來與出去的資料格式（第 6 週 6-5，本週只多了 Out 模型的欄位）
import datetime as dt
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Category(str, Enum):
    """活動分類：只能選這三種"""
    social = "social"
    study = "study"
    sport = "sport"


class EventOut(BaseModel):
    """活動回應：registered 不存在資料表裡，是用 COUNT 算出來的"""
    id: int
    title: str
    category: str
    date: dt.date
    location: str
    capacity: int
    registered: int
    poster_url: str | None = None      # 第 11 週：有海報才有網址


class RegistrationIn(BaseModel):
    """報名時前端送進來的資料（和第 6 週相同）"""
    student_id: str = Field(pattern=r"^\d{9}$")      # 9 碼數字為示意，依學校格式調整
    name: str = Field(min_length=1, max_length=20)
    email: str | None = Field(default=None, max_length=100)
    note: str = Field(default="", max_length=200)


class RegistrationOut(BaseModel):
    """報名成功回傳：不回傳學號與 email"""
    id: int
    event_id: int
    name: str


class RosterItem(BaseModel):
    """幹部看的報名名單（第 12 週加上登入後才開放給幹部）"""
    id: int
    student_id: str
    name: str
    created_at: dt.datetime


# ---------- 第 9 週：RESTful API 新增的輸入模型 ----------
class EventCreate(BaseModel):
    """新增活動（POST）與完整替換（PUT）：每個欄位都要給"""
    title: str = Field(min_length=1, max_length=50)
    category: Category = Category.social
    date: dt.date
    location: str = Field(default="", max_length=50)
    capacity: int = Field(gt=0, le=1000)


class EventUpdate(BaseModel):
    """部分更新（PATCH）：只送要改的欄位，沒送的保留原值"""
    title: str | None = Field(default=None, min_length=1, max_length=50)
    category: Category | None = None
    date: dt.date | None = None
    location: str | None = Field(default=None, max_length=50)
    capacity: int | None = Field(default=None, gt=0, le=1000)


class RegistrationUpdate(BaseModel):
    """修改報名資料（PATCH）：學號與活動不能改，要改請取消後重報"""
    name: str | None = Field(default=None, min_length=1, max_length=20)
    email: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=200)


# ---------- 第 11 週：檔案上傳 ----------
class PosterOut(BaseModel):
    """海報資訊：不回傳伺服器上的路徑，只給下載網址"""
    event_id: int
    url: str                 # 例如 /events/1/poster
    original_name: str
    content_type: str
    size: int
    uploaded_at: dt.datetime


# ---------- 第 12 週：帳號登入與驗證 ----------
# 常見的弱密碼（示意）：NIST SP 800-63B 建議用「外洩密碼清單」擋，而不是規定要有大小寫符號
COMMON_PASSWORDS = {"12345678", "123456789", "1234567890", "password", "password1", "qwerty123",
                    "11111111", "00000000", "abc12345", "iloveyou", "asdfghjk", "88888888"}


class UserCreate(BaseModel):
    """學生自己註冊：只收這三個欄位
    注意沒有 role：就算有人多送 "role": "admin"，Pydantic 也會直接忽略（防止「大量指派」）"""
    student_id: str = Field(pattern=r"^\d{9}$", description="學號（也是登入帳號）")
    name: str = Field(min_length=1, max_length=20)
    password: str = Field(min_length=8, max_length=64, description="至少 8 個字")

    @field_validator("password")
    @classmethod
    def not_common(cls, v: str, info):
        if v.lower() in COMMON_PASSWORDS:
            raise ValueError("這個密碼太常見，很容易被猜到，請換一個")
        if v == info.data.get("student_id"):
            raise ValueError("密碼不能和學號相同")
        return v


class UserPublic(BaseModel):
    """可以給前端看的使用者資料：沒有 hashed_password"""
    id: int
    username: str
    display_name: str
    student_id: str | None
    role: str


class Token(BaseModel):
    """登入成功的回應（OAuth2 規定的欄位名稱）"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int                  # 幾秒後過期


class MyRegistration(BaseModel):
    """我的報名：多帶活動名稱與日期，前端比較好顯示"""
    id: int
    event_id: int
    event_title: str
    event_date: dt.date
    name: str
    note: str
    created_at: dt.datetime
