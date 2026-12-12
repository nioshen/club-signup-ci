# 帳號相關路由（第 12 週）
# 故事 13：身為幹部，我想要登入後才能管理活動，以便不讓別人亂改
# 故事 14：身為學生，我想要用自己的帳號查看、取消「我的報名」，以便別人不能取消我的報名
#   POST /auth/register          註冊（201）
#   POST /auth/token             登入，拿到 access token（OAuth2 密碼流程，表單格式）
#   GET  /users/me               我是誰
#   GET  /users/me/registrations 我的報名
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from ..config import ACCESS_TOKEN_MINUTES
from ..database import SessionDep
from ..models import Event, Registration, User
from ..schemas import MyRegistration, Token, UserCreate, UserPublic
from ..security import (CurrentUser, authenticate_user, check_login_allowed, create_access_token,
                        hash_password, record_login_fail, reset_login_fails)

router = APIRouter(tags=["帳號"])


@router.post("/auth/register", status_code=201, response_model=UserPublic, summary="學生註冊",
             responses={409: {"description": "這個學號已經註冊過"}})
def register(data: UserCreate, response: Response, session: SessionDep):
    """帳號就是學號；角色一律是 student（幹部帳號由管理員在 /admin 設定）"""
    user = User(username=data.student_id, student_id=data.student_id, display_name=data.name,
                hashed_password=hash_password(data.password), role="student")
    session.add(user)
    try:
        session.commit()
    except IntegrityError:                     # username／student_id 是 UNIQUE
        session.rollback()
        raise HTTPException(409, "這個學號已經註冊過")
    session.refresh(user)
    response.headers["Location"] = "/users/me"
    return user                                # response_model 會濾掉 hashed_password


@router.post("/auth/token", response_model=Token, summary="登入（取得 access token）",
             responses={401: {"description": "帳號或密碼錯誤"}, 403: {"description": "帳號已停用"},
                        429: {"description": "失敗太多次，暫時鎖住"}})
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep):
    """OAuth2 規定：用表單（application/x-www-form-urlencoded）送 username、password"""
    check_login_allowed(form.username)                                   # 429
    user = authenticate_user(session, form.username, form.password)
    if user is None:
        record_login_fail(form.username)
        raise HTTPException(401, "帳號或密碼錯誤",                         # 不說是哪一個錯
                            headers={"WWW-Authenticate": "Bearer"})
    if user.disabled:
        raise HTTPException(403, "這個帳號已停用")
    reset_login_fails(form.username)
    return Token(access_token=create_access_token(user.username),
                 expires_in=ACCESS_TOKEN_MINUTES * 60)


@router.get("/users/me", response_model=UserPublic, summary="我是誰")
def read_me(user: CurrentUser):
    return user


@router.get("/users/me/registrations", response_model=list[MyRegistration], summary="我的報名")
def my_registrations(user: CurrentUser, session: SessionDep):
    """用 token 認出來的學號查，不用前端送學號：所以只看得到自己的"""
    if user.student_id is None:
        return []
    stmt = (select(Registration, Event)
            .join(Event, Event.id == Registration.event_id)
            .where(Registration.student_id == user.student_id)
            .order_by(Event.date))
    return [MyRegistration(**r.model_dump(), event_title=e.title, event_date=e.date)
            for r, e in session.exec(stmt)]
