# 傳統 HTML 表單報名頁（第 11 週 11-2、11-3）
# 不用 JavaScript：瀏覽器直接把 <form> 以 application/x-www-form-urlencoded 送到伺服器
# 流程：GET 顯示表單 → POST 檢查 → 失敗：帶著錯誤與原本填的值重畫表單
#                                  → 成功：303 轉址到「完成頁」（PRG：Post／Redirect／Get）
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from ..config import APP_NAME
from ..crud import event_out, get_event_or_404, is_full
from ..database import SessionDep
from ..models import Registration
from ..schemas import RegistrationIn
from .registrations import notify_new_registration

router = APIRouter(include_in_schema=False)          # 給人看的網頁，不放進 /docs
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

# Pydantic 的英文錯誤 → 給使用者看的中文提示（依欄位）
FRIENDLY = {
    "student_id": "學號是 9 碼數字，例如 112000123",
    "name": "請填姓名（1～20 個字）",
    "email": "Email 最多 100 個字",
    "note": "備註最多 200 個字",
}


def render(request: Request, session, event_id: int, values=None, errors=None, status=200, demo=""):
    event = get_event_or_404(session, event_id)
    return templates.TemplateResponse(
        request, "signup.html",
        {"app_name": APP_NAME, "event": event_out(session, event), "values": values or {},
         "errors": errors or {}, "full": is_full(session, event), "demo": demo},
        status_code=status)


@router.get("/events/{event_id}/signup", response_class=HTMLResponse)
def signup_page(event_id: int, request: Request, session: SessionDep, demo: str = ""):
    """demo=novalidate：關掉瀏覽器的檢查，示範「後端也要檢查」"""
    return render(request, session, event_id, demo=demo)


@router.post("/events/{event_id}/signup", response_class=HTMLResponse)
def signup_submit(
    event_id: int,
    request: Request,
    session: SessionDep,
    background: BackgroundTasks,                     # 第 14 週：報名成功後在背景送通知
    # Form()：從表單本文讀欄位；名稱要和 <input name="..."> 一模一樣
    student_id: Annotated[str, Form()] = "",
    name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
    agree: Annotated[bool, Form()] = False,          # checkbox 沒勾，瀏覽器根本不會送這個欄位
    demo: Annotated[str, Form()] = "",
):
    values = {"student_id": student_id.strip(), "name": name.strip(),
              "email": email.strip(), "note": note.strip(), "agree": agree}
    errors = {}

    # 1. 用第 6 週寫好的 RegistrationIn 檢查：前端怎麼送，後端的規則都一樣
    try:
        reg = RegistrationIn(student_id=values["student_id"], name=values["name"],
                             email=values["email"] or None, note=values["note"])
    except ValidationError as e:
        for err in e.errors():
            field = err["loc"][0]
            errors[field] = FRIENDLY.get(field, err["msg"])
    if not agree:
        errors["agree"] = "請勾選同意個人資料使用說明"
    if errors:
        return render(request, session, event_id, values, errors, status=422, demo=demo)

    # 2. 商業規則：活動存在（404）、額滿（409）、重複報名（409）
    event = get_event_or_404(session, event_id)
    if is_full(session, event):
        return render(request, session, event_id, values, {"_form": "活動已額滿"}, status=409, demo=demo)
    record = Registration(event_id=event_id, **reg.model_dump())
    session.add(record)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return render(request, session, event_id, values, {"_form": "這個學號已經報名過了"}, status=409, demo=demo)

    notify_new_registration(session, background, event, record)   # 第 14 週：通知幹部

    # 3. 成功：303 See Other → 瀏覽器改用 GET 打開完成頁；重新整理也不會重複報名
    return RedirectResponse(f"/events/{event_id}/signup/done?rid={record.id}", status_code=303)


@router.get("/events/{event_id}/signup/done", response_class=HTMLResponse)
def signup_done(event_id: int, rid: int, request: Request, session: SessionDep):
    event = get_event_or_404(session, event_id)
    record = session.get(Registration, rid)
    if record is None or record.event_id != event_id:
        return RedirectResponse(f"/events/{event_id}/signup", status_code=303)
    return templates.TemplateResponse(
        request, "signup_done.html",
        {"app_name": APP_NAME, "event": event_out(session, event), "name": record.name, "rid": record.id})
