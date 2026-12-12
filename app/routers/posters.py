# 活動海報（第 11 週）：故事 11「身為幹部，我想要上傳活動海報，以便吸引同學報名」
# 一個活動最多一張海報 → 把海報當成活動底下的「單一子資源」 /events/{id}/poster
#   PUT    上傳或換掉海報（第一次 201，之後 200）
#   GET    看海報（回傳圖片本身）
#   DELETE 刪掉海報（204）
# 第 12 週：看海報公開；上傳、刪除只有幹部可以
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from ..crud import get_event_or_404, get_poster
from ..database import SessionDep
from ..models import Poster
from ..schemas import PosterOut
from ..security import OFFICER_ONLY
from ..uploads import remove_file, save_image, upload_dir

router = APIRouter(prefix="/events/{event_id}/poster", tags=["海報"])


def poster_out(p: Poster) -> dict:
    return {**p.model_dump(), "url": f"/events/{p.event_id}/poster"}


@router.put("", response_model=PosterOut, summary="上傳或更換活動海報（幹部）", dependencies=[OFFICER_ONLY],
            responses={201: {"description": "第一次上傳"}, 404: {"description": "找不到這個活動"},
                       413: {"description": "檔案太大"}, 415: {"description": "不是允許的圖片"}})
async def upload_poster(
    event_id: int,
    file: Annotated[UploadFile, File(description="JPG、PNG 或 WebP，2 MB 以內")],
    response: Response,
    session: SessionDep,
):
    """multipart/form-data 上傳，欄位名稱是 file（要和 HTML 的 name="file" 一樣）"""
    get_event_or_404(session, event_id)                 # 404：先確認活動存在，再碰檔案
    info = await save_image(file)                       # 415、413：檢查並存檔

    poster = get_poster(session, event_id)
    if poster is None:                                  # 第一次上傳 → 201
        poster = Poster(event_id=event_id, **info)
        response.status_code = 201
        response.headers["Location"] = f"/events/{event_id}/poster"
    else:                                               # 換海報 → 200，舊檔案刪掉
        remove_file(poster.stored_name)
        poster.sqlmodel_update(info)
    session.add(poster)
    session.commit()
    session.refresh(poster)
    return poster_out(poster)


@router.get("", summary="看活動海報（回傳圖片）", response_class=FileResponse,
            responses={404: {"description": "這個活動還沒有海報"}})
def get_poster_file(event_id: int, session: SessionDep):
    poster = get_poster(session, event_id)
    if poster is None:
        raise HTTPException(404, "這個活動還沒有海報")
    path = upload_dir() / poster.stored_name
    if not path.exists():
        raise HTTPException(404, "海報檔案不見了")
    return FileResponse(
        path,
        media_type=poster.content_type,                  # 用伺服器檢查出來的型別
        headers={"X-Content-Type-Options": "nosniff"},   # 叫瀏覽器不要自己猜型別
    )


@router.get("/info", response_model=PosterOut, summary="海報資訊（檔名、大小）")
def get_poster_info(event_id: int, session: SessionDep):
    poster = get_poster(session, event_id)
    if poster is None:
        raise HTTPException(404, "這個活動還沒有海報")
    return poster_out(poster)


@router.delete("", status_code=204, summary="刪除活動海報（幹部）", dependencies=[OFFICER_ONLY])
def delete_poster(event_id: int, session: SessionDep):
    poster = get_poster(session, event_id)
    if poster is None:
        raise HTTPException(404, "這個活動還沒有海報")
    remove_file(poster.stored_name)                     # 檔案和資料庫的紀錄都要刪
    session.delete(poster)
    session.commit()
    return Response(status_code=204)
