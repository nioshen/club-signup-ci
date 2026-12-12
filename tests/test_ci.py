# 第 15 週：CI/CD 設定檔與小工具的測試（不連網、不真的部署）
import json
import re
import shutil
from pathlib import Path

import yaml

import ci_deploy
import ci_lab
import ci_notify

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows" / "ci.yml"


def load_wf():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def test_workflow_triggers_on_push_and_pr():
    wf = load_wf()
    on = wf.get("on", wf.get(True))          # YAML 1.1 會把 on 讀成 True
    assert "push" in on and "pull_request" in on and "workflow_dispatch" in on
    assert on["push"]["branches"] == ["main"]
    assert wf["permissions"] == {"contents": "read"}


def test_workflow_runs_pytest_with_same_python_as_render():
    steps = load_wf()["jobs"]["test"]["steps"]
    runs = [s.get("run", "") for s in steps]
    assert "pip install -r requirements.txt" in runs and any(r.startswith("pytest") for r in runs)
    py = [s["with"]["python-version"] for s in steps if s.get("uses", "").startswith("actions/setup-python")][0]
    render = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    env = {e["key"]: e.get("value") for e in render["services"][0]["envVars"]}
    assert env["PYTHON_VERSION"].startswith(py + ".")      # CI 和 Render 用同一個 Python 版本


def test_workflow_uses_only_official_actions_with_major_version():
    text = WF.read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*(\S+)", text)
    assert uses and all(u.startswith("actions/") and re.search(r"@v\d+$", u) for u in uses)


def test_workflow_has_no_hardcoded_secrets():
    text = WF.read_text(encoding="utf-8")
    assert not re.search(r"\d{6,}:[A-Za-z0-9_-]{20,}", text)          # Telegram token 長相
    assert "api.render.com/deploy" not in text                         # Deploy Hook 網址
    assert "${{ secrets.TELEGRAM_BOT_TOKEN }}" in text


def test_notify_step_only_on_failure_and_deploy_needs_test():
    jobs = load_wf()["jobs"]
    notify = [s for s in jobs["test"]["steps"] if "ci_notify.py" in s.get("run", "")][0]
    assert notify["if"] == "failure()"
    assert jobs["deploy"]["needs"] == "test" and "refs/heads/main" in jobs["deploy"]["if"]


def test_render_deploys_only_after_checks_pass():
    render = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    assert render["services"][0]["autoDeployTrigger"] == "checksPass"


def test_ci_notify_skips_without_secrets(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert ci_notify.send("hi", post=lambda *a, **k: 1 / 0) == "skipped"


def test_ci_notify_message_and_mask(monkeypatch, tmp_path):
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps({"head_commit": {"message": "修正額滿判斷\n\n詳細說明"}}), encoding="utf-8")
    for k, v in {"GITHUB_REPOSITORY": "stu/club", "GITHUB_REF_NAME": "main", "GITHUB_SHA": "abcdef1234",
                 "GITHUB_ACTOR": "stu", "GITHUB_SERVER_URL": "https://github.com", "GITHUB_RUN_ID": "42",
                 "GITHUB_EVENT_PATH": str(ev)}.items():
        monkeypatch.setenv(k, v)
    msg = ci_notify.build_message("failure")
    assert msg.startswith("❌") and "stu/club（main）" in msg and "abcdef1" in msg
    assert "說明：修正額滿判斷" in msg and "https://github.com/stu/club/actions/runs/42" in msg

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:AAbbccddeeffgghhiijjkkllmmnnoo")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")

    def boom(url, **kw):
        raise ConnectionError("連不上 " + url)
    r = ci_notify.send("x", post=boom)
    assert r.startswith("failed") and "AAbbcc" not in r


def test_ci_deploy_skips_without_hook(monkeypatch):
    monkeypatch.delenv("RENDER_DEPLOY_HOOK_URL", raising=False)
    assert ci_deploy.main() == 0


def test_ci_deploy_waits_until_new_commit(monkeypatch):
    seq = iter(["old1234", "old1234", "abc1234"])

    class R:
        status_code = 200

        def __init__(self, c):
            self.c = c

        def json(self):
            return {"status": "ok", "commit": self.c}
    ok = ci_deploy.wait_for_version("https://x", "abc1234", timeout=60, every=15,
                                     get=lambda *a, **k: R(next(seq)), sleep=lambda s: None)
    assert ok
    never = ci_deploy.wait_for_version("https://x", "abc1234", timeout=30, every=15,
                                        get=lambda *a, **k: R("old1234"), sleep=lambda s: None)
    assert not never


def test_ci_lab_break_and_fix_on_copy(tmp_path, monkeypatch):
    """在複製的資料夾裡放 bug 再修回來：原始檔不受影響"""
    for rel in ("app/crud.py", "app/main.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    monkeypatch.setattr(ci_lab, "ROOT", tmp_path)
    ci_lab.fix()                                   # 就算課堂上正在練習放 bug，也從乾淨的版本開始
    clean = (tmp_path / "app/crud.py").read_text(encoding="utf-8")
    assert ci_lab.active_bugs() == []
    assert "🐛" in ci_lab.break_("capacity") and "🐛" in ci_lab.break_("health")
    assert ci_lab.active_bugs() == ["capacity", "health"]
    assert "已經放過了" in ci_lab.break_("capacity")
    assert "沒有這個 bug" in ci_lab.break_("nope")
    ci_lab.fix()
    assert ci_lab.active_bugs() == []
    assert (tmp_path / "app/crud.py").read_text(encoding="utf-8") == clean
