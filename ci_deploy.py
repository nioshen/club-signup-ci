# 第 15 週：持續部署（CD）做法 B —— 測試通過後，由 GitHub Actions 叫 Render 部署
# 步驟：① 呼叫 Render 的 Deploy Hook ② 每 15 秒看一次 SITE_URL/health，等 commit 變成這一版
#       ③ 跑 smoke_test.py（冒煙測試）④ 結果傳到 Telegram（有設定才會送）
# 需要（GitHub → Settings → Secrets and variables → Actions）：
#   Secret   RENDER_DEPLOY_HOOK_URL  ← Render → Settings → Deploy Hook（等同密碼，不可公開）
#   Variable SITE_URL                ← 你的網址，例如 https://club-signup-xxxx.onrender.com（公開資訊，用 Variable）
# 沒設定 RENDER_DEPLOY_HOOK_URL＝你用的是做法 A（Render 的 After CI Checks Pass），這支程式直接略過。
import os
import sys
import time

import ci_notify


def wait_for_version(site: str, sha7: str, timeout: int = 600, every: int = 15, get=None, sleep=time.sleep) -> bool:
    """一直看 /health，直到回報的 commit 等於這一版（Render 會把 RENDER_GIT_COMMIT 給網站）"""
    if get is None:
        import httpx
        get = httpx.get
    waited = 0
    while waited <= timeout:
        try:
            r = get(site.rstrip("/") + "/health", timeout=90)    # 免費方案休眠時要等比較久
            now = (r.json().get("commit") or "") if r.status_code == 200 else ""
            print(f"  {waited:>4} 秒：HTTP {r.status_code}，線上版本 commit={now or '?'}（等 {sha7}）")
            if now == sha7:
                return True
        except Exception as e:
            print(f"  {waited:>4} 秒：還連不上（{type(e).__name__}）")
        sleep(every)
        waited += every
    return False


def main() -> int:
    hook = os.getenv("RENDER_DEPLOY_HOOK_URL", "").strip()
    site = os.getenv("SITE_URL", "").strip()
    sha7 = os.getenv("GITHUB_SHA", "")[:7]
    if not hook:
        print("ℹ️ 沒有設定 RENDER_DEPLOY_HOOK_URL：使用做法 A（Render 的 After CI Checks Pass），這一段略過")
        return 0

    import httpx
    print("① 呼叫 Render Deploy Hook …")
    try:
        r = httpx.post(hook, timeout=30)
    except Exception as e:
        print("❌ 連不上 Render：" + ci_notify.mask(str(e))[:120])
        ci_notify.main(["", "deploy_failed", "連不上 Render Deploy Hook"])
        return 1
    if r.status_code not in (200, 201, 202):
        # 401／404：網址或 key 錯了（請到 Render 重新複製）；409：服務被暫停
        print(f"❌ Render 回 {r.status_code}：Deploy Hook 網址可能貼錯")
        ci_notify.main(["", "deploy_failed", f"Deploy Hook 回 {r.status_code}"])
        return 1
    print(f"✅ Render 收到了（HTTP {r.status_code}），開始建置新版本")

    if not site:
        print("ℹ️ 沒有設定 Variable SITE_URL，不等上線、不做冒煙測試")
        return 0

    print(f"② 等 {site} 換成新版本（最多 10 分鐘）…")
    if not wait_for_version(site, sha7):
        print("❌ 10 分鐘內新版本沒有上線：請看 Render 的 Events／Logs")
        ci_notify.main(["", "deploy_failed", "等不到新版本上線"])
        return 1

    print("③ 冒煙測試")
    import smoke_test
    code = smoke_test.main(["smoke_test.py", site])
    ci_notify.main(["", "deployed" if code == 0 else "deploy_failed", f"網址：{site}"])
    return code


if __name__ == "__main__":
    sys.exit(main())
