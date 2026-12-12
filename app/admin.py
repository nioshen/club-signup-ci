# 管理後台：SQLAdmin（簡報 7-5「用網頁看資料庫」）
# 啟動後打開 http://127.0.0.1:8000/admin ，用 .env 的 ADMIN_USERNAME／ADMIN_PASSWORD 登入
# 換成 MySQL、PostgreSQL（Supabase）也一樣能用：它直接讀 SQLModel 的資料表
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from starlette.requests import Request

from sqlmodel import Session

from .config import ADMIN_SECRET_KEY, IS_PRODUCTION
from .models import Event, Registration, User
from .security import authenticate_user, get_user


class EventAdmin(ModelView, model=Event):
    name = "活動"
    name_plural = "活動"
    icon = "fa-solid fa-calendar"
    column_list = [Event.id, Event.title, Event.category, Event.date, Event.location, Event.capacity]
    column_labels = {Event.title: "名稱", Event.category: "分類", Event.date: "日期",
                     Event.location: "地點", Event.capacity: "名額"}
    column_searchable_list = [Event.title]
    column_sortable_list = [Event.id, Event.date, Event.capacity]


class RegistrationAdmin(ModelView, model=Registration):
    name = "報名紀錄"
    name_plural = "報名紀錄"
    icon = "fa-solid fa-user-check"
    column_list = [Registration.id, Registration.event_id, Registration.student_id,
                   Registration.name, Registration.created_at]
    column_labels = {Registration.event_id: "活動編號", Registration.student_id: "學號",
                     Registration.name: "姓名", Registration.created_at: "報名時間（UTC）"}
    column_searchable_list = [Registration.student_id, Registration.name]
    column_sortable_list = [Registration.id, Registration.event_id, Registration.created_at]
    column_default_sort = [(Registration.id, True)]          # 最新的報名排最上面
    form_excluded_columns = [Registration.created_at]       # 報名時間由系統自動填


class UserAdmin(ModelView, model=User):
    """第 12 週：管理員在這裡把學生設成幹部（role=officer）、停用帳號"""
    name = "使用者"
    name_plural = "使用者"
    icon = "fa-solid fa-users"
    column_list = [User.id, User.username, User.display_name, User.role, User.disabled, User.created_at]
    column_labels = {User.username: "帳號", User.display_name: "名稱", User.role: "角色",
                     User.disabled: "停用", User.created_at: "建立時間（UTC）"}
    column_searchable_list = [User.username, User.display_name]
    column_details_exclude_list = [User.hashed_password]       # 連雜湊值都不顯示
    form_columns = [User.display_name, User.role, User.disabled]   # 只能改這三欄；密碼不在後台改
    form_choices = {"role": [("student", "學生"), ("officer", "幹部"), ("admin", "管理員")]}
    can_create = False                                          # 帳號從 /auth/register 註冊


class AdminAuth(AuthenticationBackend):
    """第 12 週：改用 user 資料表登入（密碼比對雜湊值），而且角色要是 admin
    這是「Session（伺服器記住你）」的做法：登入後瀏覽器拿到一個簽過名的 cookie"""

    def __init__(self, secret_key: str, engine):
        super().__init__(secret_key=secret_key, https_only=IS_PRODUCTION)   # 第 13 週：正式環境的 cookie 只走 HTTPS（Secure）
        self.engine = engine

    async def login(self, request: Request) -> bool:
        form = await request.form()
        with Session(self.engine) as session:
            user = authenticate_user(session, str(form.get("username", "")), str(form.get("password", "")))
        if user is None or user.role != "admin" or user.disabled:
            return False
        request.session["username"] = user.username       # 存進簽過名的 session cookie
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        username = request.session.get("username")
        if not username:
            return False
        with Session(self.engine) as session:                 # 每次都回資料庫確認：被停用或降級就立刻失效
            user = get_user(session, username)
        return user is not None and user.role == "admin" and not user.disabled


def setup_admin(app, engine) -> Admin:
    """把 /admin 後台掛到 FastAPI 上"""
    admin = Admin(app, engine, title="社團活動報名｜管理後台",
                  authentication_backend=AdminAuth(secret_key=ADMIN_SECRET_KEY, engine=engine))
    admin.add_view(EventAdmin)
    admin.add_view(RegistrationAdmin)
    admin.add_view(UserAdmin)
    return admin
