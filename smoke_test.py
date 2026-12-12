# 冒煙測試（Smoke Test）：網站部署完，花 10 秒確認「最重要的幾件事」都正常
# 用法：python smoke_test.py https://你的網址            （只讀取，不改任何資料）
#       python smoke_test.py http://127.0.0.1:8000
# 不用登入密碼也能跑；想多測「學生登入」可加：--student 112000001 student123
import sys
import time

import httpx


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("用法：python smoke_test.py <網站網址> [--student 帳號 密碼]")
        return 2
    base = argv[1].rstrip("/")
    student = None
    if "--student" in argv:
        i = argv.index("--student")
        student = (argv[i + 1], argv[i + 2])

    results = []

    def check(name, fn):
        t = time.perf_counter()
        try:
            ok, info = fn()
        except Exception as e:                         # 連不上、逾時都算失敗
            ok, info = False, f"{type(e).__name__}: {e}"[:80]
        ms = (time.perf_counter() - t) * 1000
        results.append(ok)
        print(f"{'✅' if ok else '❌'} {name:<26} {ms:>6.0f} ms  {info}")

    # 免費雲端主機休眠時，第一次要等比較久，所以逾時設長一點
    with httpx.Client(base_url=base, timeout=90, follow_redirects=False) as c:
        def health():
            r = c.get("/health")
            j = r.json()
            leaked = [k for k in ("password", "secret", "key") if k in r.text.lower()]
            return r.status_code == 200 and j.get("status") == "ok" and not leaked, \
                f"{r.status_code} 版本 {j.get('version')} {j.get('commit') or ''} 環境 {j.get('env')} 資料庫 {j.get('db_type')}"

        def https():
            if base.startswith("http://127.0.0.1") or base.startswith("http://localhost"):
                return True, "本機測試，略過"
            return base.startswith("https://"), "網址是 https://" if base.startswith("https://") else "沒有用 HTTPS！"

        def home():
            r = c.get("/")
            return r.status_code == 200 and "<html" in r.text.lower(), f"{r.status_code} 首頁有 HTML"

        def events():
            r = c.get("/events")
            return r.status_code == 200 and isinstance(r.json(), list), f"{r.status_code} 共 {len(r.json())} 個活動"

        def docs():
            r = c.get("/docs")
            return r.status_code == 200, f"{r.status_code}"

        def static():
            r = c.get("/static/me.html")
            return r.status_code == 200, f"{r.status_code}"

        def need_login():
            r = c.get("/users/me")
            return r.status_code == 401, f"{r.status_code}（沒登入應該是 401）"

        def officer_only():
            r = c.delete("/events/1")
            return r.status_code == 401, f"{r.status_code}（沒登入刪活動應該是 401）"

        def bad_login():
            r = c.post("/auth/token", data={"username": "nobody-smoke-test", "password": "wrong-password"})
            return r.status_code == 401, f"{r.status_code}（錯誤密碼應該是 401）"

        check("1 健康檢查 /health", health)
        check("2 使用 HTTPS", https)
        check("3 首頁 /", home)
        check("4 活動列表 /events", events)
        check("5 API 文件 /docs", docs)
        check("6 靜態網頁 /static", static)
        check("7 沒登入看自己 → 401", need_login)
        check("8 沒登入刪活動 → 401", officer_only)
        check("9 錯誤密碼 → 401", bad_login)

        if student:
            def student_login():
                r = c.post("/auth/token", data={"username": student[0], "password": student[1]})
                if r.status_code != 200:
                    return False, f"{r.status_code} 登入失敗"
                h = {"Authorization": "Bearer " + r.json()["access_token"]}
                me = c.get("/users/me", headers=h).json()
                forbid = c.delete("/events/1", headers=h).status_code
                return forbid == 403, f"登入成功（{me.get('display_name')}），刪活動 → {forbid}（應該是 403）"
            check("10 學生登入、不能刪活動", student_login)

    passed = sum(results)
    print(f"\n結果：{passed}/{len(results)} 通過" + ("　🎉 可以上線！" if passed == len(results) else "　⚠️ 請看 ❌ 那幾行"))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
