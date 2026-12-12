# 第 14 週：訊息通知
# 流程：網站事件（有人報名）→ 建立「通知紀錄」→ 背景送出到各通道 → 記下結果
#
# 通道（channel）用環境變數 NOTIFY_CHANNELS 選，可以同時開好幾個，用逗號分隔：
#   console   只印在伺服器 log（預設；不用任何帳號，上課一定能跑）
#   telegram  Telegram Bot：TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID
#   discord   Discord 頻道的 Webhook：DISCORD_WEBHOOK_URL
#   line      LINE 官方帳號（Messaging API）：LINE_CHANNEL_ACCESS_TOKEN、LINE_TO（你的 userId）
#   email     Email（SMTP，例如 Gmail 應用程式密碼）：SMTP_HOST、SMTP_PORT、SMTP_USER、SMTP_PASSWORD、MAIL_TO
#
# 規則：金鑰只從環境變數讀；通知內容不放 Email、完整學號等個資；錯誤訊息裡的金鑰要遮掉
import datetime as dt
import logging
import os
import smtplib
import time
from email.message import EmailMessage

import httpx
from sqlmodel import Session, select

from .models import Notification

log = logging.getLogger("uvicorn.error")

# 每個通道需要哪些環境變數（全部有值才算「設定好了」）
CHANNEL_ENV = {
    "console": [],
    "telegram": ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"],
    "discord": ["DISCORD_WEBHOOK_URL"],
    "line": ["LINE_CHANNEL_ACCESS_TOKEN", "LINE_TO"],
    "email": ["SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_TO"],
}
SECRET_ENV = ["TELEGRAM_BOT_TOKEN", "DISCORD_WEBHOOK_URL", "LINE_CHANNEL_ACCESS_TOKEN", "SMTP_PASSWORD"]


def env(name: str, default: str = "") -> str:
    """每次都重新讀環境變數：Colab 改了設定、重開伺服器就生效（測試也方便替換）"""
    return os.getenv(name, default).strip()


# 幹部在通知中心「勾選」的通道（存在記憶體：伺服器重新啟動就回到 NOTIFY_CHANNELS 的設定）
_checked: list[str] | None = None


def enabled_channels() -> list[str]:
    if _checked is not None:
        names = _checked
    else:
        names = [c.strip().lower() for c in env("NOTIFY_CHANNELS", "console").split(",") if c.strip()]
    return [c for c in names if c in CHANNEL_ENV] or ["console"]


def set_enabled_channels(names: list[str]) -> list[str]:
    """通知中心的勾選框：只接受認得的通道名稱；全部不勾就退回 console"""
    global _checked
    unknown = [n for n in names if n not in CHANNEL_ENV]
    if unknown:
        raise ValueError("不認得的通道：" + "、".join(unknown))
    _checked = [n for n in CHANNEL_ENV if n in names]   # 照固定順序
    return enabled_channels()


def channel_status() -> dict:
    """給幹部看「哪些通道設定好了」：只回 True／False，絕不回傳金鑰本身"""
    on = enabled_channels()
    return {name: {"enabled": name in on, "configured": all(env(k) for k in keys)}
            for name, keys in CHANNEL_ENV.items()}


def mask_secrets(text: str) -> str:
    """錯誤訊息常常含有網址（Telegram 的金鑰就在網址裡），寫進 log 或資料庫前先遮掉"""
    text = str(text)
    for name in SECRET_ENV:
        value = env(name)
        if len(value) >= 6:
            text = text.replace(value, f"<{name}>")
    return text


def public_url(path: str = "") -> str:
    """通知裡的連結：Render 會自動提供 RENDER_EXTERNAL_URL；Colab 的 Tunnel 網址可設在 PUBLIC_BASE_URL"""
    base = env("PUBLIC_BASE_URL") or env("RENDER_EXTERNAL_URL")
    return (base.rstrip("/") + path) if base else ""


def mask_student_id(sid: str) -> str:
    """112000001 → 112***001：幹部認得出是誰，截圖外流也不會洩漏完整學號"""
    sid = str(sid)
    return sid[:3] + "***" + sid[-3:] if len(sid) >= 7 else "***"


# ---------------- 各通道的「轉接頭」（adapter）：把同一則文字，轉成各家 API 要的格式 ----------------
TIMEOUT = 10        # 秒：對方伺服器沒回應就放棄，不要讓網站卡住


def send_console(text: str) -> str:
    log.info("【通知】%s", text.replace("\n", "｜"))
    return "已印在伺服器 log"


def send_telegram(text: str) -> str:
    # 文件：https://core.telegram.org/bots/api#sendmessage
    url = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendMessage"
    r = httpx.post(url, json={"chat_id": env("TELEGRAM_CHAT_ID"), "text": text,
                              "disable_web_page_preview": True}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError(f"Telegram 回應 {r.status_code}：{r.text[:120]}")
    return "Telegram 200"


def send_discord(text: str) -> str:
    # 文件：https://discord.com/developers/docs/resources/webhook#execute-webhook（content 上限 2000 字）
    r = httpx.post(env("DISCORD_WEBHOOK_URL"), json={"content": text[:2000], "username": "社團報名小幫手"},
                   timeout=TIMEOUT)
    if r.status_code not in (200, 204):
        raise RuntimeError(f"Discord 回應 {r.status_code}：{r.text[:120]}")
    return f"Discord {r.status_code}"


def send_line(text: str) -> str:
    # 文件：https://developers.line.biz/en/reference/messaging-api/#send-push-message
    # 注意：LINE Notify 已在 2025-03-31 結束服務，現在要用 LINE 官方帳號＋Messaging API（免費額度有限）
    r = httpx.post("https://api.line.me/v2/bot/message/push",
                   headers={"Authorization": f"Bearer {env('LINE_CHANNEL_ACCESS_TOKEN')}"},
                   json={"to": env("LINE_TO"), "messages": [{"type": "text", "text": text[:5000]}]},
                   timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError(f"LINE 回應 {r.status_code}：{r.text[:120]}")
    return "LINE 200"


def send_email(text: str) -> str:
    msg = EmailMessage()
    msg["Subject"] = text.splitlines()[0][:80]
    msg["From"] = env("SMTP_USER")
    msg["To"] = env("MAIL_TO")
    msg.set_content(text)
    host, user = env("SMTP_HOST"), env("SMTP_USER")
    password = env("SMTP_PASSWORD").replace(" ", "")   # Gmail 應用程式密碼顯示時有空格
    first = int(env("SMTP_PORT", "465"))
    # 465＝一連線就加密（SSL）；587＝先連線再加密（STARTTLS）。有些網路只開其中一個，所以兩個都試
    ports = [first] + [p for p in (465, 587) if p != first]
    errors = []
    for port in ports:
        try:
            if port == 465:
                smtp = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT)
            else:
                smtp = smtplib.SMTP(host, port, timeout=TIMEOUT)
                smtp.starttls()
            with smtp:
                # 不用 smtp.login()：它在密碼錯（535）後會自動換另一種登入方式再試，
                # 但 Gmail 回 535 後就把連線關掉 → 錯誤變成「連線被切斷」，真正的原因被蓋掉
                smtp.ehlo()
                smtp.user, smtp.password = user, password
                smtp.auth("PLAIN", smtp.auth_plain)
                smtp.send_message(msg)
            return f"Email 已送出（埠 {port}）"
        except smtplib.SMTPAuthenticationError:
            raise                      # 帳號或密碼錯：換埠也沒用，直接回報（535）
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError) as e:
            errors.append(f"埠 {port}：{type(e).__name__}")   # 連線被擋或被切斷 → 試下一個埠
    raise RuntimeError("連不上寄信伺服器（" + "；".join(errors) + "）：這個網路可能擋住 SMTP")


SENDERS = {"console": send_console, "telegram": send_telegram, "discord": send_discord,
           "line": send_line, "email": send_email}


def send_text(text: str, channels: list[str] | None = None) -> dict[str, str]:
    """把一則文字送到指定的通道（沒指定＝目前勾選的通道）；每個通道最多試 NOTIFY_MAX_ATTEMPTS 次。
    回傳 {"telegram": "✅ Telegram 200", "discord": "❌ ..."}；不會丟例外（通知失敗不能讓網站壞掉）"""
    attempts = max(1, int(env("NOTIFY_MAX_ATTEMPTS", "3")))
    delay = float(env("NOTIFY_RETRY_DELAY", "1"))          # 第 1 次失敗等 1 秒、第 2 次等 2 秒…（越等越久）
    results = {}
    for name in (channels or enabled_channels()):
        if name not in CHANNEL_ENV:
            continue
        missing = [k for k in CHANNEL_ENV[name] if not env(k)]
        if missing:
            results[name] = "⚠️ 沒設定 " + "、".join(missing)
            continue
        for i in range(1, attempts + 1):
            try:
                results[name] = "✅ " + SENDERS[name](text)
                break
            except Exception as e:                       # 逾時、網路錯誤、金鑰錯都算失敗
                results[name] = f"❌ 第 {i} 次失敗：" + mask_secrets(f"{type(e).__name__}: {e}")[:150]
                log.warning("通知 %s 失敗（第 %d 次）：%s", name, i, results[name])
                if i < attempts:
                    time.sleep(delay * i)
    return results


# ---------------- 通知紀錄：先記下來，再送出 ----------------
def create(session: Session, event_key: str, kind: str, text: str,
           channels: list[str] | None = None) -> Notification | None:
    """建立一筆通知紀錄。event_key 代表「同一件事」：同一件事只通知一次（重送、重新整理都不會洗版）"""
    if session.exec(select(Notification).where(Notification.event_key == event_key)).first():
        return None
    notice = Notification(event_key=event_key, kind=kind, text=text[:1000],
                          channels=",".join(channels or enabled_channels()))
    session.add(notice)
    session.commit()
    session.refresh(notice)
    return notice


def deliver(engine, notice_id: int, channels: list[str] | None = None) -> None:
    """在背景執行（回應送出之後）：真的去送，然後把結果寫回通知紀錄。
    channels 沒給＝照建立時記下的通道送（重送也一樣）"""
    with Session(engine) as session:
        notice = session.get(Notification, notice_id)
        if notice is None:
            return
        if channels:
            notice.channels = ",".join(channels)
        results = send_text(notice.text, notice.channels.split(","))
        notice.attempts += 1
        notice.status = "sent" if all(v.startswith("✅") for v in results.values()) else "failed"
        notice.result = "；".join(f"{k} {v}" for k, v in results.items())[:500]
        notice.sent_at = dt.datetime.now(dt.UTC)
        session.add(notice)
        session.commit()


def notify(session: Session, background, event_key: str, kind: str, text: str,
           channels: list[str] | None = None) -> Notification | None:
    """routers 只要呼叫這一行：記錄 → 交給 BackgroundTasks 在背景送出（報名的人不用等）"""
    notice = create(session, event_key, kind, text, channels)
    if notice is not None:
        background.add_task(deliver, session.get_bind(), notice.id)
    return notice


# ---------------- 通知文案（固定格式，方便手機一眼看懂） ----------------
def registration_text(event, reg, count: int) -> str:
    lines = [f"📝 新報名｜{event.title}",
             f"{reg.name}（{mask_student_id(reg.student_id)}）",
             f"目前 {count}／{event.capacity} 人｜活動日 {event.date}"]
    link = public_url("/static/manage.html")
    if link:
        lines.append(f"名單：{link}")
    return "\n".join(lines)


def full_text(event) -> str:
    return f"🈵 已額滿｜{event.title}\n{event.capacity} 個名額都報滿了，之後的報名會被擋下（409）"


def cancel_text(event, reg, count: int) -> str:
    return (f"↩️ 取消報名｜{event.title}\n{reg.name}（{mask_student_id(reg.student_id)}）\n"
            f"目前 {count}／{event.capacity} 人，空出 1 個名額")
