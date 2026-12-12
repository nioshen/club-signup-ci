# 第 15 週：CI 的結果傳到 Telegram（沿用第 14 週的機器人）
# 用法（在 GitHub Actions 裡自動執行）：python ci_notify.py failure | success | deployed | deploy_failed
# 沒有設定 TELEGRAM_BOT_TOKEN／TELEGRAM_CHAT_ID 時只印一行說明、不算失敗。
# 只用到 GitHub 自動提供的環境變數（GITHUB_REPOSITORY、GITHUB_SHA…），不需要讀網站的程式。
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows 主控台也能顯示表情符號

TITLES = {
    "failure": "❌ 自動測試失敗：這次的修改 **不會** 部署",
    "success": "✅ 自動測試通過",
    "deployed": "🚀 新版本已上線",
    "deploy_failed": "🚨 部署或上線檢查失敗：請看 Render 的 log",
}


def mask(text: str) -> str:
    """錯誤訊息裡如果出現 bot token，遮起來（和第 14 週 notify.mask_secrets 同樣的規則）"""
    return re.sub(r"\d{6,}:[A-Za-z0-9_-]{20,}", "***", text)


def commit_title() -> str:
    """從 GitHub 提供的事件檔讀 commit 訊息第一行（讀不到就空白）"""
    path = os.getenv("GITHUB_EVENT_PATH", "")
    try:
        with open(path, encoding="utf-8") as f:
            ev = json.load(f)
        msg = (ev.get("head_commit") or {}).get("message") or (ev.get("pull_request") or {}).get("title") or ""
        return msg.splitlines()[0][:60] if msg else ""
    except (OSError, ValueError):
        return ""


def build_message(kind: str, extra: str = "") -> str:
    repo = os.getenv("GITHUB_REPOSITORY", "（本機測試）")
    branch = os.getenv("GITHUB_REF_NAME", "?")
    sha = os.getenv("GITHUB_SHA", "")[:7] or "?"
    who = os.getenv("GITHUB_ACTOR", "?")
    lines = [TITLES.get(kind, kind).replace("**", ""), f"儲存庫：{repo}（{branch}）", f"commit {sha}　by {who}"]
    title = commit_title()
    if title:
        lines.append(f"說明：{title}")
    if extra:
        lines.append(extra)
    server, run_id = os.getenv("GITHUB_SERVER_URL"), os.getenv("GITHUB_RUN_ID")
    if server and run_id:
        lines.append(f"看紀錄：{server}/{repo}/actions/runs/{run_id}")
    return "\n".join(lines)


def send(text: str, post=None) -> str:
    """送出 Telegram 訊息；回傳 'sent'／'skipped'／'failed: 原因'。通知失敗不讓流程失敗。"""
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        return "skipped"
    if post is None:
        import httpx
        post = httpx.post
    try:
        r = post(f"https://api.telegram.org/bot{token}/sendMessage",
                 json={"chat_id": chat, "text": text, "disable_web_page_preview": True}, timeout=10)
        if r.status_code == 200:
            return "sent"
        return mask(f"failed: HTTP {r.status_code} {r.text[:120]}")
    except Exception as e:            # 網路錯誤也只回報，不中斷 CI
        return mask(f"failed: {type(e).__name__}: {e}")[:200]


def main(argv: list[str]) -> int:
    kind = argv[1] if len(argv) > 1 else "failure"
    extra = argv[2] if len(argv) > 2 else ""
    result = send(build_message(kind, extra))
    if result == "skipped":
        print("ℹ️ 沒有設定 TELEGRAM_BOT_TOKEN／TELEGRAM_CHAT_ID（Settings → Secrets and variables → Actions），略過通知")
    elif result == "sent":
        print("📨 已傳送 Telegram 通知")
    else:
        print("⚠️ Telegram 通知沒送出：" + result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
