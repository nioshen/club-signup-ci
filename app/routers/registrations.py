# 報名相關路由（Controller）：故事 3、4，第 7 週的故事 5、6，第 9 週的故事 10
# 第 12 週：報名名單只給幹部看；查詢、修改、取消單筆報名要登入，而且只能動「自己的」（幹部例外）
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from .. import notify
from ..crud import get_event_or_404, is_full, registered_count
from ..database import SessionDep
from ..models import Registration
from ..schemas import RegistrationIn, RegistrationOut, RegistrationUpdate, RosterItem
from ..security import OFFICER_ONLY, CurrentUser, is_owner_or_officer

router = APIRouter(tags=["報名"])


@router.post("/events/{event_id}/registrations",
             status_code=201,
             response_model=RegistrationOut, summary="報名活動")
def register(event_id: int, reg: RegistrationIn, response: Response, session: SessionDep,
             background: BackgroundTasks):
    """故事 3：線上報名；故事 4：額滿自動停止報名

    關卡順序：格式（422，Pydantic）→ 活動存在（404）→ 額滿（409）
              → 寫入；資料庫 UNIQUE 擋下重複報名（409）→ 建立（201）
    """
    event = get_event_or_404(session, event_id)              # 404

    if is_full(session, event):
        raise HTTPException(409, "活動已額滿")

    record = Registration(event_id=event_id, **reg.model_dump())
    session.add(record)
    try:
        session.commit()                                     # INSERT INTO registration ...
    except IntegrityError:                                   # UNIQUE(event_id, student_id)
        session.rollback()
        raise HTTPException(409, "你已經報名過了")
    session.refresh(record)                                  # 讀回 id、created_at
    response.headers["Location"] = f"/registrations/{record.id}"   # 第 9 週：201 附上新資源的網址
    notify_new_registration(session, background, event, record)   # 第 14 週：通知幹部（背景送出，不用等）
    return record    # 有學號、email，但 response_model 只回傳 id、event_id、name


def notify_new_registration(session, background, event, record) -> None:
    """第 14 週：有人報名 → 通知幹部；剛好報滿 → 再發一則「已額滿」
    API 報名（這裡）和表單報名（pages.py）共用這個函式，規則只寫一次"""
    count = registered_count(session, event.id)
    notify.notify(session, background, f"registration:{record.id}:created", "registration",
                  notify.registration_text(event, record, count))
    if count >= event.capacity:
        notify.notify(session, background, f"event:{event.id}:full:{event.capacity}", "full",
                      notify.full_text(event))


@router.get("/events/{event_id}/registrations", response_model=list[RosterItem], summary="報名名單（幹部）",
            dependencies=[OFFICER_ONLY])
def list_registrations(event_id: int, session: SessionDep):
    """故事 5：身為幹部，我想要查看報名名單，以便準備簽到表
    第 12 週：名單有學號，是個人資料 → 只讓幹部看"""
    get_event_or_404(session, event_id)
    stmt = (select(Registration)
            .where(Registration.event_id == event_id)
            .order_by(Registration.created_at, Registration.id))
    return session.exec(stmt).all()


def get_registration_or_404(session, registration_id: int) -> Registration:
    record = session.get(Registration, registration_id)
    if record is None:
        raise HTTPException(404, "找不到這筆報名")
    return record


def get_own_registration(session, registration_id: int, user) -> Registration:
    """先找到資料（404），再檢查是不是他的（403）：每一筆資料都要檢查，不能只檢查有沒有登入"""
    record = get_registration_or_404(session, registration_id)
    if not is_owner_or_officer(user, record.student_id):
        raise HTTPException(403, "這不是你的報名")
    return record


@router.delete("/registrations/{registration_id}", status_code=204, summary="取消報名（本人或幹部）")
def cancel_registration(registration_id: int, user: CurrentUser, session: SessionDep,
                        background: BackgroundTasks):
    """故事 6：身為學生，我想要取消報名，以便把名額讓給別人
    第 12 週：只能取消自己的（故事 14）；改網址的數字也取消不了別人的"""
    record = get_own_registration(session, registration_id, user)
    event = get_event_or_404(session, record.event_id)
    session.delete(record)                                   # DELETE FROM registration WHERE id = ?
    session.commit()
    notify.notify(session, background, f"registration:{registration_id}:cancelled", "cancel",
                  notify.cancel_text(event, record, registered_count(session, event.id)))   # 第 14 週
    return Response(status_code=204)


@router.get("/registrations/{registration_id}", response_model=RosterItem, summary="查詢單筆報名（本人或幹部）")
def get_registration(registration_id: int, user: CurrentUser, session: SessionDep):
    """第 9 週：每個資源都要能用自己的網址查到（201 的 Location 就指向這裡）"""
    return get_own_registration(session, registration_id, user)


@router.patch("/registrations/{registration_id}", response_model=RosterItem, summary="修改報名資料（本人或幹部）")
def update_registration(registration_id: int, data: RegistrationUpdate, user: CurrentUser, session: SessionDep):
    """故事 10：身為學生，我想要修改報名的姓名或備註，以便資料正確
    學號與活動不能改：要換活動請取消（DELETE）後重新報名（POST）"""
    record = get_own_registration(session, registration_id, user)
    record.sqlmodel_update(data.model_dump(exclude_unset=True))
    session.add(record)
    session.commit()
    session.refresh(record)
    return record
