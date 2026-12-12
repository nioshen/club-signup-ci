# 第 15 週：在自己電腦（或 Colab）體驗 CI —— 照 .github/workflows/ci.yml 的步驟跑一次
# 用法：
#   python ci_lab.py run              照 ci.yml 跑測試，顯示 ✅／❌ 和「可不可以部署」
#   python ci_lab.py break capacity   放一個 bug：額滿判斷 >= 改成 >（會多收一個人）
#   python ci_lab.py break syntax     放一個 bug：少一個冒號（程式根本跑不起來）
#   python ci_lab.py break health     放一個 bug：/health 回 "OK"（大寫），監控會以為網站壞了
#   python ci_lab.py fix              把所有 bug 修回來
#   python ci_lab.py status           現在有哪些 bug
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows 主控台也能顯示表情符號

ROOT = Path(__file__).resolve().parent
BUGS = {
    "capacity": ("app/crud.py", "return registered_count(session, event.id) >= event.capacity",
                 "return registered_count(session, event.id) > event.capacity",
                 "額滿判斷 >= 改成 >：名額 3 人會收到第 4 人"),
    "syntax": ("app/crud.py", "def is_full(session: Session, event: Event) -> bool:",
               "def is_full(session: Session, event: Event) -> bool",
               "少了一個冒號：Python 根本讀不懂這個檔案"),
    "health": ("app/main.py", 'return {"status": "ok", "database": "ok"',
               'return {"status": "OK", "database": "ok"',
               '/health 回 "OK"（大寫）：監控和冒煙測試會以為網站壞了'),
}


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _write(rel, text):
    (ROOT / rel).write_text(text, encoding="utf-8")


def active_bugs() -> list[str]:
    return [k for k, (f, good, bad, _) in BUGS.items() if bad in _read(f) and good not in _read(f)]


def break_(name: str) -> str:
    if name not in BUGS:
        return f"沒有這個 bug：{name}（可以用 {'、'.join(BUGS)}）"
    f, good, bad, desc = BUGS[name]
    text = _read(f)
    if good not in text:
        return f"已經放過了：{desc}"
    _write(f, text.replace(good, bad, 1))
    return f"🐛 放了一個 bug（{f}）：{desc}"


def fix() -> str:
    fixed = []
    for name in active_bugs():
        f, good, bad, _ = BUGS[name]
        _write(f, _read(f).replace(bad, good, 1))
        fixed.append(name)
    return "🔧 已修好：" + "、".join(fixed) if fixed else "沒有 bug，不用修"


def workflow_steps() -> list[dict]:
    """讀 ci.yml 裡 test 這個 job 的步驟（名稱、uses 或 run）"""
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    return wf["jobs"]["test"]["steps"]


def run(install: bool = False, out=print) -> bool:
    out("🖥️  CI 開始：借一台乾淨的電腦（這裡用你目前的環境模擬）")
    out(f"📄 依照 .github/workflows/ci.yml，共 {len(workflow_steps())} 個步驟\n")
    passed, failed_tests, t_all = True, [], time.time()
    for st in workflow_steps():
        name = st.get("name", "?")
        cond = st.get("if", "")
        if "failure()" in cond:
            if passed:
                out(f"⏭️  {name}：前面都成功，這一步略過")
            else:
                out(f"📨 {name}：（模擬）測試失敗 → 會傳 Telegram 通知")
            continue
        if not passed:
            out(f"⏭️  {name}：前一步失敗，這一步不會執行")
            continue
        if "uses" in st:
            out(f"✅ {name}（{st['uses']}）")
            continue
        cmd = st.get("run", "").strip()
        if cmd.startswith("pip install") and not install:
            out(f"✅ {name}：{cmd}（套件已經裝好，模擬略過）")
            continue
        t = time.time()
        if cmd.startswith("pytest"):
            args = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=line"]
        else:
            args = cmd.split()
            if args[0] in ("pip", "python"):
                args = [sys.executable] + (["-m", "pip"] if args[0] == "pip" else []) + args[1:]
        p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        sec = time.time() - t
        last = (p.stdout.strip().splitlines() or [""])[-1]
        if p.returncode == 0:
            out(f"✅ {name}：{cmd}（{sec:.0f} 秒）{last}")
        else:
            passed = False
            out(f"❌ {name}：{cmd}（{sec:.0f} 秒）")
            text = (p.stdout + p.stderr).replace(str(ROOT) + os.sep, "")
            failed_tests = re.findall(r"^FAILED (\S+)", text, re.M)
            for ln in failed_tests[:6]:
                out(f"     ✗ {ln}")
            err = (re.findall(r"^E\s+(.*Error.*)$", text, re.M) or re.findall(r"^E\s+(.+)$", text, re.M)
                   or re.findall(r"(\w+Error: .+)$", text, re.M))
            err = list(dict.fromkeys(err))           # 一樣的錯誤只顯示一次
            for ln in err[:3]:
                out(f"     {ln[:110]}")
            out(f"     {last}")
    out("")
    out(f"⏱️ 共 {time.time() - t_all:.0f} 秒")
    if passed:
        out("🟢 CI 通過 → 🚀 可以部署（CD）")
    else:
        out("🔴 CI 失敗 → ⛔ 不部署：線上網站維持舊版本，使用者不受影響")
    (ROOT / ".ci_last.json").write_text(json.dumps({"passed": passed, "failed": failed_tests,
                                                    "bugs": active_bugs(), "time": time.time()}), encoding="utf-8")
    return passed


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return 0 if run(install="--install" in argv) else 1
    if cmd == "break":
        print(break_(argv[2] if len(argv) > 2 else "capacity"))
        return 0
    if cmd == "fix":
        print(fix())
        return 0
    if cmd == "status":
        b = active_bugs()
        print("目前的 bug：" + "、".join(f"{k}（{BUGS[k][3]}）" for k in b) if b else "目前沒有 bug ✅")
        return 0
    print(__doc__ or "")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
