# 帳號登入與驗證的核心（第 12 週）
#   1. 密碼：只存雜湊值（Argon2id），登入時重新計算比對      → hash_password / verify_password
#   2. 登入：帳密正確才發 JWT（有簽章、有到期時間）          → authenticate_user / create_access_token
#   3. 之後每個請求：從 Authorization: Bearer <token> 認人   → get_current_user（身分驗證，401）
#   4. 認出是誰之後，再判斷能不能做這件事                    → require_roles、is_owner_or_officer（授權，403）
import datetime as dt
import time
from collections import defaultdict
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from sqlmodel import Session, select

from .config import (ACCESS_TOKEN_MINUTES, JWT_ALGORITHM, JWT_SECRET_KEY,
                     LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILS)
from .database import SessionDep
from .models import User

# ---------- 1. 密碼雜湊 ----------
# recommended()＝Argon2id（2015 年密碼雜湊競賽冠軍），會自動產生 salt、把參數一起存進結果
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """'student123' → '$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>'：同一個密碼每次結果都不同"""
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """用存起來的 salt 和參數重新算一次，比對是否相同（不能用 == 比字串）"""
    return password_hash.verify(password, hashed)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("這只是用來拖時間的假密碼")


@lru_cache
def seed_hash(password: str) -> str:
    """範例帳號用：同一個密碼只算一次雜湊，測試才不會變慢"""
    return hash_password(password)


# ---------- 2. 登入 ----------
def get_user(session: Session, username: str) -> User | None:
    return session.exec(select(User).where(User.username == username)).first()


def authenticate_user(session: Session, username: str, password: str) -> User | None:
    """帳號不存在、密碼錯誤都回 None：對外不透露是哪一個錯"""
    user = get_user(session, username)
    if user is None:
        verify_password(password, _dummy_hash())   # 帳號不存在也算一次雜湊，讓回應時間差不多
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def create_access_token(username: str, minutes: int = ACCESS_TOKEN_MINUTES) -> str:
    """JWT 的內容（payload）任何人都能解開來看，所以只放「是誰」和「何時過期」，不放密碼、個資"""
    now = dt.datetime.now(dt.UTC)
    payload = {"sub": username, "iat": now, "exp": now + dt.timedelta(minutes=minutes)}
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


# ---------- 登入失敗次數限制（教學版：存在記憶體，伺服器重開就清空） ----------
_fails: dict[str, list[float]] = defaultdict(list)


def check_login_allowed(username: str) -> None:
    """同一個帳號在 LOGIN_LOCK_MINUTES 分鐘內失敗 LOGIN_MAX_FAILS 次 → 429，請稍後再試"""
    window = LOGIN_LOCK_MINUTES * 60
    now = time.monotonic()
    recent = [t for t in _fails[username] if now - t < window]
    _fails[username] = recent
    if len(recent) >= LOGIN_MAX_FAILS:
        retry = int(window - (now - recent[0])) + 1
        raise HTTPException(429, f"登入失敗太多次，請 {retry} 秒後再試",
                            headers={"Retry-After": str(retry)})


def record_login_fail(username: str) -> None:
    _fails[username].append(time.monotonic())


def reset_login_fails(username: str | None = None) -> None:
    if username is None:
        _fails.clear()
    else:
        _fails.pop(username, None)


# ---------- 3. 身分驗證：你是誰？（失敗 → 401） ----------
# tokenUrl 告訴 /docs 的 Authorize 按鈕要去哪裡登入；它也會從 Authorization 標頭取出 token
# auto_error=False：沒帶 token 時不要回英文的 "Not authenticated"，交給 get_current_user 回中文訊息
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def credentials_error(detail: str = "請先登入，或登入已過期") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail,
                         headers={"WWW-Authenticate": "Bearer"})   # 401 規定要附這個標頭


def get_current_user(token: Annotated[str | None, Depends(oauth2_scheme)], session: SessionDep) -> User:
    """檢查簽章與到期時間 → 讀出 sub → 回資料庫找人（角色、停用狀態以資料庫為準）"""
    if token is None:                              # 沒有 Authorization: Bearer ... 標頭
        raise credentials_error("請先登入")
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM],   # 只接受 HS256
                             options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError:
        raise credentials_error("登入已過期，請重新登入")
    except InvalidTokenError:                      # 被改過、簽章不對、格式錯誤
        raise credentials_error("token 無效，請重新登入")
    user = get_user(session, payload["sub"])
    if user is None:
        raise credentials_error()
    if user.disabled:
        raise HTTPException(403, "這個帳號已停用")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


# ---------- 4. 授權：你能做什麼？（失敗 → 403） ----------
def require_roles(*roles: str):
    """用法：dependencies=[Depends(require_roles("officer", "admin"))]"""
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(403, "權限不足：這個操作只有幹部可以做")
        return user
    return checker


OfficerUser = Annotated[User, Depends(require_roles("officer", "admin"))]


def is_officer(user: User) -> bool:
    return user.role in ("officer", "admin")


def is_owner_or_officer(user: User, student_id: str) -> bool:
    """資料是不是「他自己的」？用伺服器從 token 認出的學號比對，不相信前端送來的學號"""
    return is_officer(user) or (user.student_id is not None and user.student_id == student_id)


# 只檢查、不需要拿到 user 物件時用：@router.post(..., dependencies=[OFFICER_ONLY])
OFFICER_ONLY = Depends(require_roles("officer", "admin"))
