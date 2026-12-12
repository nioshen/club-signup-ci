# 通知設定小幫手（第 14 週）
#   python notify_setup.py telegram <BOT_TOKEN>   檢查 token、找出你的 chat_id（先在手機對機器人說一句話）
#   python notify_setup.py test                   用 .env 的設定發一則測試訊息到所有開啟的通道
#   python notify_setup.py gmail                  設定 Gmail 寄信：連線檢查 → 寄測試信給自己 → 寫進 .env
#   （Colab 會擋寄信的埠 465／587，Gmail 請在自己的電腦用這個指令）
import getpass
import os
import pathlib
import shutil
import smtplib
import sys

import httpx
from dotenv import load_dotenv


def telegram(token: str) -> int:
    api = f"https://api.telegram.org/bot{token}"
    me = httpx.get(api + "/getMe", timeout=10).json()
    if not me.get("ok"):
        print("❌ token 不對：請回 @BotFather 重新複製（整串，含冒號）")
        return 1
    print(f"✅ 機器人：@{me['result']['username']}")
    updates = httpx.get(api + "/getUpdates", timeout=10).json().get("result", [])
    chats = {}
    for u in updates:
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat")
        if chat:
            chats[chat["id"]] = chat.get("title") or chat.get("first_name") or ""
    if not chats:
        print("⚠️ 還找不到聊天室：請在 Telegram 搜尋 @" + me["result"]["username"] + "，按「開始」並傳一句話，再執行一次")
        return 1
    for cid, name in chats.items():
        print(f"   chat_id = {cid}   （{name}）")
    print("把 chat_id 貼到 TELEGRAM_CHAT_ID")
    return 0


def test() -> int:
    load_dotenv()
    from app.notify import send_text
    for ch, result in send_text("🔔 測試通知：收到代表設定成功！").items():
        print(f"{ch:<9} {result}")
    return 0


def update_env(path: pathlib.Path, values: dict) -> None:
    """把 KEY=值 寫進 .env：有這一行就改掉，沒有就加在最後（其他設定不動）"""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in values and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={values[key]}"
            done.add(key)
    lines += [f"{k}={v}" for k, v in values.items() if k not in done]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def gmail() -> int:
    print("Gmail 寄信設定：先開「兩步驟驗證」，再到 https://myaccount.google.com/apppasswords 建立應用程式密碼（16 碼）")
    ok_ports = []
    for port in (465, 587):
        try:
            s = smtplib.SMTP_SSL("smtp.gmail.com", port, timeout=10) if port == 465 else smtplib.SMTP("smtp.gmail.com", port, timeout=10)
            if port == 587:
                s.starttls()
            s.ehlo(); s.quit(); ok_ports.append(port); print(f"   埠 {port}：✅ 連得上")
        except Exception as e:
            print(f"   埠 {port}：❌ {type(e).__name__}")
    if not ok_ports:
        print("❌ 這個網路擋住寄信（學校或公司網路常見）：換手機熱點再試，或請老師示範")
        return 1
    address = input("Gmail 地址：").strip()
    password = getpass.getpass("應用程式密碼 16 碼（輸入時不會顯示）：").replace(" ", "").strip()
    os.environ.update({"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": str(ok_ports[0]), "SMTP_USER": address,
                       "SMTP_PASSWORD": password, "MAIL_TO": address, "NOTIFY_MAX_ATTEMPTS": "1"})
    from app.notify import send_email
    try:
        print("✅ " + send_email("🔔 測試通知（Gmail）\n收到這封信，代表社團報名網站可以寄信了！"))
    except smtplib.SMTPAuthenticationError:
        print("❌ 535：Gmail 地址或 16 碼不對（不是登入密碼！）；找不到應用程式密碼頁＝沒開兩步驟驗證或學校帳號")
        return 1
    except Exception as e:
        print(f"❌ {type(e).__name__}: {e}")
        return 1
    print("去收件匣看看（沒有就看垃圾郵件）")
    if input("要寫進 .env，讓網站之後也能寄信嗎？(y/N) ").strip().lower() != "y":
        return 0
    env = pathlib.Path(".env")
    if not env.exists() and pathlib.Path(".env.example").exists():
        shutil.copy(".env.example", env)
    load_dotenv(env)
    chans = [c.strip() for c in os.getenv("NOTIFY_CHANNELS", "console").split(",") if c.strip()]
    update_env(env, {"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": str(ok_ports[0]), "SMTP_USER": address,
                     "SMTP_PASSWORD": password, "MAIL_TO": address,
                     "NOTIFY_CHANNELS": ",".join(chans + ([] if "email" in chans else ["email"]))})
    print("✅ 已寫進 .env（不要上傳 GitHub）：重新啟動網站 → 通知中心就會看到 Email「設定好了」")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "gmail":
        sys.exit(gmail())
    if len(sys.argv) >= 3 and sys.argv[1] == "telegram":
        sys.exit(telegram(sys.argv[2].strip()))
    if len(sys.argv) >= 2 and sys.argv[1] == "test":
        sys.exit(test())
    print("用法：python notify_setup.py telegram <BOT_TOKEN>｜python notify_setup.py test｜python notify_setup.py gmail")
    sys.exit(2)
