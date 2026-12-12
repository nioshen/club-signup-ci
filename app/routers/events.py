# 活動相關路由（Controller）：故事 1、2，以及第 9 週新增的幹部故事 7～9
# 第 9 週：同一個資源 /events，用 HTTP 方法區分「查、建、換、改、刪」
# 第 12 週：查詢公開；新增、修改、刪除只有幹部可以（OFFICER_ONLY：沒登入 401、不是幹部 403）
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from sqlmodel import select

from ..crud import check_capacity, event_out, get_event_or_404, get_poster, is_full, registered_count
from ..database import SessionDep
from ..models import Event
from ..schemas import Category, EventCreate, EventOut, EventUpdate
from ..security import OFFICER_ONLY
from ..uploads import remove_file

router = APIRouter(prefix="/events", tags=["活動"])


@router.get("", response_model=list[EventOut], summary="查詢活動列表")
def list_events(
    session: SessionDep,
    keyword: Annotated[str | None, Query(max_length=20)] = None,
    category: Category | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    """故事 1：身為學生，我想要瀏覽活動列表（可搜尋、篩選、分頁）"""
    stmt = select(Event)
    if keyword:
        stmt = stmt.where(Event.title.contains(keyword))       # WHERE title LIKE '%keyword%'
    if category:
        stmt = stmt.where(Event.category == category.value)   # WHERE category = ?
    stmt = stmt.order_by(Event.date, Event.id).offset(offset).limit(limit)   # 分頁
    return [event_out(session, e) for e in session.exec(stmt)]


@router.post("", status_code=201, response_model=EventOut, summary="新增活動（幹部）",
             dependencies=[OFFICER_ONLY])   # 第 12 週：要登入、而且是幹部
def create_event(data: EventCreate, response: Response, session: SessionDep):
    """故事 7：身為幹部，我想要新增活動並設定名額，以便公告新活動
    成功回 201 Created，Location 標頭告訴前端新活動的網址"""
    event = Event(**data.model_dump())
    session.add(event)
    session.commit()
    session.refresh(event)                                    # 讀回自動編號的 id
    response.headers["Location"] = f"/events/{event.id}"
    return event_out(session, event)


# 固定路徑要放在 /{event_id} 前面（第 6 週「路由的順序」）
@router.get("/upcoming", response_model=list[EventOut], summary="還有名額的活動")
def upcoming_events(session: SessionDep):
    """只列出還有名額的活動"""
    events = session.exec(select(Event).order_by(Event.date)).all()
    return [event_out(session, e) for e in events if not is_full(session, e)]


@router.get("/{event_id}", response_model=EventOut, summary="查詢單一活動",
            responses={404: {"description": "找不到這個活動"}})
def get_event(event_id: int, session: SessionDep):
    """故事 2：身為學生，我想要查看活動詳情（含剩餘名額）"""
    return event_out(session, get_event_or_404(session, event_id))


@router.put("/{event_id}", response_model=EventOut, summary="整筆替換活動（幹部）", dependencies=[OFFICER_ONLY],
            responses={404: {"description": "找不到這個活動"}, 409: {"description": "名額少於已報名人數"}})
def replace_event(event_id: int, data: EventCreate, session: SessionDep):
    """故事 8（PUT）：幹部用「編輯表單」整筆送出；沒送的欄位會變回預設值"""
    event = get_event_or_404(session, event_id)
    check_capacity(session, event, data.capacity)
    event.sqlmodel_update(data.model_dump())                  # 全部欄位都換掉
    session.add(event)
    session.commit()
    session.refresh(event)
    return event_out(session, event)


@router.patch("/{event_id}", response_model=EventOut, summary="修改活動部分欄位（幹部）", dependencies=[OFFICER_ONLY],
              responses={404: {"description": "找不到這個活動"}, 409: {"description": "名額少於已報名人數"}})
def update_event(event_id: int, data: EventUpdate, session: SessionDep):
    """故事 8（PATCH）：只改有送來的欄位，例如只把名額從 40 改成 60"""
    event = get_event_or_404(session, event_id)
    changes = data.model_dump(exclude_unset=True)             # 只拿「有送來」的欄位
    if "capacity" in changes:
        check_capacity(session, event, changes["capacity"])
    event.sqlmodel_update(changes)
    session.add(event)
    session.commit()
    session.refresh(event)
    return event_out(session, event)


@router.delete("/{event_id}", status_code=204, summary="刪除活動（幹部）", dependencies=[OFFICER_ONLY],
               responses={404: {"description": "找不到這個活動"}, 409: {"description": "已經有人報名"}})
def delete_event(event_id: int, session: SessionDep):
    """故事 9：幹部刪除活動；已經有人報名的活動不能刪（請先取消報名）"""
    event = get_event_or_404(session, event_id)
    if registered_count(session, event.id) > 0:
        raise HTTPException(409, "已經有人報名，不能刪除活動")
    poster = get_poster(session, event.id)              # 第 11 週：有海報要一起刪（檔案＋紀錄）
    if poster:
        remove_file(poster.stored_name)
        session.delete(poster)
        session.flush()                                 # 先刪海報，再刪活動（外鍵）
    session.delete(event)
    session.commit()
    return Response(status_code=204)                           # 204：成功，沒有內容
