# 第 14 週：通知紀錄（幹部才能看）
# GET  /notifications           最近的通知紀錄（成功／失敗、送到哪些通道）
# GET  /notifications/channels  哪些通道開了、設定好了沒（只回 True／False，不回金鑰）
# PUT  /notifications/channels  勾選要開的通道（例如 ["console", "telegram"]）
# POST /notifications/test      發一則測試通知（?channel=telegram 只測這一個通道）
# POST /notifications/{id}/retry  失敗的通知再送一次
import uuid

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from .. import notify
from ..database import SessionDep
from ..models import Notification
from ..security import OFFICER_ONLY, CurrentUser

router = APIRouter(prefix="/notifications", tags=["通知"], dependencies=[OFFICER_ONLY])


@router.get("", summary="通知紀錄（幹部）")
def list_notifications(session: SessionDep, limit: int = 30):
    stmt = select(Notification).order_by(Notification.id.desc()).limit(min(max(limit, 1), 100))
    return session.exec(stmt).all()


@router.get("/channels", summary="通知通道設定狀態（幹部）")
def channels():
    return notify.channel_status()


class ChannelChoice(BaseModel):
    enabled: list[str]


@router.put("/channels", summary="勾選要開的通知通道（幹部）")
def choose_channels(body: ChannelChoice):
    """只改「開哪些」；金鑰還是放在環境變數。伺服器重新啟動會回到 NOTIFY_CHANNELS 的設定"""
    try:
        notify.set_enabled_channels([n.strip().lower() for n in body.enabled])
    except ValueError as e:
        raise HTTPException(422, str(e))
    return notify.channel_status()


@router.post("/test", status_code=202, summary="發送測試通知（幹部）")
def send_test(user: CurrentUser, session: SessionDep, background: BackgroundTasks, channel: str | None = None):
    """202 Accepted：已經收下、會在背景送出（不是「已經送到」）。channel＝只測這一個通道（沒勾也能測）"""
    only = None
    if channel:
        channel = channel.strip().lower()
        if channel not in notify.CHANNEL_ENV:
            raise HTTPException(404, f"沒有 {channel} 這個通道")
        only = [channel]
    label = f"（{channel}）" if channel else ""
    notice = notify.notify(session, background, f"test:{uuid.uuid4().hex}", "test",
                           f"🔔 測試通知{label}\n{user.display_name} 按了「發送測試通知」，收到代表設定成功！", only)
    return {"id": notice.id, "channels": notice.channels, "status": notice.status}


@router.post("/{notice_id}/retry", status_code=202, summary="失敗的通知再送一次（幹部）")
def retry(notice_id: int, session: SessionDep, background: BackgroundTasks):
    notice = session.get(Notification, notice_id)
    if notice is None:
        raise HTTPException(404, "找不到這筆通知")
    if notice.status == "sent":
        raise HTTPException(409, "這筆通知已經送成功了，不重送（避免洗版）")
    background.add_task(notify.deliver, session.get_bind(), notice.id)   # 照原本的通道重送（測 Telegram 的就重送 Telegram）
    return {"id": notice.id, "status": "retrying"}
