# 第 13 週：部署相關的測試（設定檢查、健康檢查、連線字串、部署檔案）
import pathlib
import subprocess
import sys

import pytest

from app.config import (INSECURE_DEFAULTS, mask_database_url, normalize_database_url,
                        production_problems)

ROOT = pathlib.Path(__file__).resolve().parent.parent


# ---------- 健康檢查 ----------
def test_health_has_version_and_env(anon):
    r = anon.get("/health")                               # 不用登入就能看
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok" and j["version"] and j["env"] == "development"
    assert j["db_type"] == "sqlite"


def test_health_does_not_leak_secrets(anon):
    text = anon.get("/health").text.lower()
    for word in ("password", "secret", "jwt", "sqlite:///", "postgresql://"):
        assert word not in text


# ---------- 連線字串 ----------
@pytest.mark.parametrize("given, expected", [
    ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),          # Render／Heroku 的寫法
    ("postgresql://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),        # Supabase 複製下來的寫法
    ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),          # 已經寫對就不動
    ("sqlite:///./club.db", "sqlite:///./club.db"),
    ("  sqlite:///./club.db\n", "sqlite:///./club.db"),                         # 複製時多了空白
])
def test_normalize_database_url(given, expected):
    assert normalize_database_url(given) == expected


def test_mask_database_url_hides_password():
    url = "postgresql+psycopg://postgres.abc:MyS3cret@aws-1.pooler.supabase.com:5432/postgres"
    masked = mask_database_url(url)
    assert "MyS3cret" not in masked and ":***@" in masked
    assert mask_database_url("sqlite:///./club.db") == "sqlite:///./club.db"


# ---------- 正式環境設定檢查（Fail Fast） ----------
GOOD = {
    "JWT_SECRET_KEY": "x" * 43,
    "ADMIN_SECRET_KEY": "y" * 43,
    "ADMIN_PASSWORD": "a-long-admin-passphrase",
    "SEED_OFFICER_PASSWORD": "a-long-officer-passphrase",
}


def test_production_ok_when_all_set():
    assert production_problems(GOOD) == []


@pytest.mark.parametrize("name", list(INSECURE_DEFAULTS))
def test_production_rejects_default(name):
    env = dict(GOOD, **{name: INSECURE_DEFAULTS[name]})
    problems = production_problems(env)
    assert any(name in p for p in problems)


def test_production_rejects_missing_and_short_key():
    assert production_problems({}) != []                            # 什麼都沒設
    env = dict(GOOD, JWT_SECRET_KEY="short")
    assert any("太短" in p for p in production_problems(env))
    env = dict(GOOD, JWT_SECRET_KEY="請貼上自己產生的亂碼")            # 直接複製 .env.example
    assert production_problems(env) != []


def _start_app(env_extra):
    """在另一個 Python 行程裡，用指定的環境變數跑一次 lifespan（模擬雲端啟動）"""
    code = ("import asyncio\n"
            "from app.main import app, lifespan\n"
            "async def go():\n"
            "    async with lifespan(app):\n"
            "        print('STARTED')\n"
            "asyncio.run(go())\n")
    import os
    env = {k: v for k, v in os.environ.items() if k not in INSECURE_DEFAULTS}
    env.update(env_extra)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)


def test_production_start_fails_with_defaults(tmp_path):
    r = _start_app({"APP_ENV": "production", "DATABASE_URL": f"sqlite:///{tmp_path / 'p.db'}",
                    "PYTHONIOENCODING": "utf-8"})
    assert r.returncode != 0 and "STARTED" not in r.stdout
    assert "JWT_SECRET_KEY" in r.stderr


def test_production_start_ok_with_good_settings(tmp_path):
    r = _start_app(dict(GOOD, APP_ENV="production", DATABASE_URL=f"sqlite:///{tmp_path / 'p.db'}",
                        PYTHONIOENCODING="utf-8"))
    assert r.returncode == 0, r.stderr[-800:]
    assert "STARTED" in r.stdout


# ---------- 部署檔案 ----------
def test_requirements_has_runtime_packages():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    for pkg in ("fastapi", "sqlmodel", "pyjwt", "pwdlib", "psycopg"):
        assert pkg in req


def test_render_yaml_matches_app():
    y = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "app.main:app" in y and "$PORT" in y and "0.0.0.0" in y
    assert "healthCheckPath: /health" in y
    assert "APP_ENV" in y and "generateValue: true" in y
    assert "--reload" not in y                                      # 正式環境不用自動重載


def test_secrets_not_committed():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in ignore and "*.db" in ignore
    docker_ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert ".env" in docker_ignore
