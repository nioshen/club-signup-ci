# 迷你服務監控（第 14 週）：每隔幾秒檢查一次 /health，「狀態改變」才通知
# 用法：python monitor.py https://你的網址                 （預設 30 秒檢查一次，連續失敗 2 次才算「掛了」）
#       python monitor.py http://127.0.0.1:8000 --interval 10 --fails 2 --rounds 30
# 通知通道和網站共用（NOTIFY_CHANNELS、TELEGRAM_BOT_TOKEN…，見 .env.example）
# 真正上線請用 UptimeRobot、Uptime Kuma 這類服務：它們在「網站以外」的地方檢查，網站整台掛了也通知得到
import datetime as dt
import sys
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
from app.notify import send_text  # noqa: E402  （先讀 .env 再載入）


def check(base: str, timeout: float = 10) -> tuple[bool, str]:
    """回傳（是否正常, 說明）；連不上、逾時、不是 200、status 不是 ok 都算失敗
    timeout：等幾秒算「逾時」。免費主機休眠後第一次要等很久，檢查這種網站可以設長一點"""
    try:
        r = httpx.get(base.rstrip("/") + "/health", timeout=timeout)
        ok = r.status_code == 200 and r.json().get("status") == "ok"
        return ok, f"HTTP {r.status_code}"
    except Exception as e:
        return False, type(e).__name__


class Monitor:
    """狀態機：UP（正常）⇄ DOWN（掛了）。只有「狀態改變」時回傳一則通知，其餘回傳 None
    - 連續失敗 fails 次才判定 DOWN（避免網路抖一下就吵醒人）
    - DOWN 期間繼續失敗：不重複通知（避免洗版）
    - 恢復時發 RECOVERY，附上掛了多久（讓接收者知道事情結束了）"""

    def __init__(self, name: str, fails: int = 2):
        self.name, self.need = name, fails
        self.state, self.bad, self.down_since = "UP", 0, None

    def step(self, ok: bool, info: str, now: dt.datetime) -> str | None:
        if ok:
            self.bad = 0
            if self.state == "DOWN":
                minutes = (now - self.down_since).total_seconds() / 60
                self.state = "UP"
                return f"✅ 恢復正常（RECOVERY）｜{self.name}\n{now:%H:%M:%S} 恢復，中斷約 {minutes:.1f} 分鐘"
            return None
        self.bad += 1
        if self.state == "UP" and self.bad >= self.need:
            self.state, self.down_since = "DOWN", now
            return (f"🚨 網站掛了（DOWN）｜{self.name}\n{now:%H:%M:%S} 連續 {self.bad} 次檢查失敗（{info}）\n"
                    f"下一步：開 Render 的 Logs 看錯誤訊息")
        return None


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("用法：python monitor.py <網站網址> [--interval 秒] [--fails 次數] [--rounds 次數]")
        return 2
    base = argv[1]

    def opt(name, default):
        return float(argv[argv.index(name) + 1]) if name in argv else default

    interval, rounds = opt("--interval", 30), int(opt("--rounds", 0))
    mon = Monitor(base, fails=int(opt("--fails", 2)))
    print(f"開始監控 {base}/health，每 {interval:g} 秒一次（Ctrl+C 停止）")
    n = 0
    while rounds == 0 or n < rounds:
        n += 1
        ok, info = check(base)
        now = dt.datetime.now()
        print(f"{now:%H:%M:%S}  {'🟢' if ok else '🔴'} {info:<16} 狀態 {mon.state}")
        alert = mon.step(ok, info, now)
        if alert:
            print("  → 發出通知：", alert.splitlines()[0], send_text(alert))
        time.sleep(interval)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
