# 讀寫資料庫的共用函式：routers 只呼叫這裡，不直接寫查詢
from fastapi import HTTPException
from sqlmodel import Session, func, select

from .models import Event, Poster, Registration


def get_event_or_404(session: Session, event_id: int) -> Event:
    """用主鍵找活動；找不到就回 404"""
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="找不到這個活動")
    return event


def registered_count(session: Session, event_id: int) -> int:
    """SELECT COUNT(*) FROM registration WHERE event_id = ?"""
    stmt = select(func.count()).select_from(Registration).where(Registration.event_id == event_id)
    return session.exec(stmt).one()


def is_full(session: Session, event: Event) -> bool:
    return registered_count(session, event.id) >= event.capacity


def event_out(session: Session, event: Event) -> dict:
    """資料表的欄位＋算出來的報名人數"""
    poster = get_poster(session, event.id)
    return {**event.model_dump(), "registered": registered_count(session, event.id),
            "poster_url": f"/events/{event.id}/poster" if poster else None}


def check_capacity(session: Session, event: Event, new_capacity: int) -> None:
    """名額不能改得比已報名人數還少（第 9 週：PUT、PATCH 共用）"""
    if new_capacity < registered_count(session, event.id):
        raise HTTPException(409, "名額不能少於已報名人數")


def get_poster(session: Session, event_id: int) -> Poster | None:
    """第 11 週：找活動的海報資料（沒有就回 None）"""
    return session.exec(select(Poster).where(Poster.event_id == event_id)).first()
