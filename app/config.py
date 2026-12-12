# 設定：從 .env 讀取（12-Factor III）
import os

from dotenv import load_dotenv

load_dotenv()

APP_NAME = os.getenv("APP_NAME", "社團活動報名")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./club.db")   # 第 7 週開始使用
SQL_ECHO = os.getenv("SQL_ECHO", "false").lower() == "true"

# 允許跨來源呼叫的前端網址，用逗號分隔；沒設定就不開放
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

# 管理後台 /admin 的帳號密碼（SQLAdmin）。教學用預設值，自己的專案請在 .env 改掉
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "change-me-please")   # 簽署登入 cookie 用

# 第 11 週：檔案上傳
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")                            # 存放上傳檔案的資料夾（不放在 static/ 裡）
MAX_POSTER_MB = float(os.getenv("MAX_POSTER_MB", "2"))                     # 海報大小上限（MB）

# 第 12 週：帳號登入與驗證
# 簽 JWT 用的秘密金鑰：任何人拿到它就能偽造登入，一定要放 .env、不可上傳 GitHub
# 產生方式：python -c "import secrets; print(secrets.token_urlsafe(32))"
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-only-change-me-in-dotenv-0123456789abcdef")
JWT_ALGORITHM = "HS256"                                                    # 固定寫死，不從 token 讀
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))        # token 有效時間（分鐘）
LOGIN_MAX_FAILS = int(os.getenv("LOGIN_MAX_FAILS", "5"))                   # 連續失敗幾次就暫時鎖住
LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", "5"))             # 鎖住幾分鐘
# 範例帳號的密碼（只在資料庫還沒有任何使用者時建立一次）；教學用，自己的專案請改掉
SEED_OFFICER_PASSWORD = os.getenv("SEED_OFFICER_PASSWORD", "officer123")
SEED_STUDENT_PASSWORD = os.getenv("SEED_STUDENT_PASSWORD", "student123")

# 第 13 週：網站建置與部署
# APP_ENV=development（自己電腦，預設）或 production（雲端正式上線）
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"
APP_VERSION = os.getenv("APP_VERSION", "15.0")                             # 版本號，/health 會顯示，方便確認雲端跑的是哪一版
# Render 會自動提供 RENDER_GIT_COMMIT（這次部署的 commit），有的話也顯示前 7 碼
GIT_COMMIT = (os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "")[:7]


def normalize_database_url(url: str) -> str:
    """雲端平台給的 PostgreSQL 網址常是 postgres:// 或 postgresql://，
    SQLModel 要寫成 postgresql+psycopg:// 才知道用哪個驅動程式，這裡自動補上"""
    url = url.strip()
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


def mask_database_url(url: str) -> str:
    """把連線字串裡的密碼換成 ***（印在 log 時用，避免密碼外洩）"""
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    if parts.password:
        netloc = parts.netloc.replace(":" + parts.password + "@", ":***@")
        return urlunsplit(parts._replace(netloc=netloc))
    return url


DATABASE_URL = normalize_database_url(DATABASE_URL)

# 教學用的預設值：正式上線時如果還在用這些，啟動就直接失敗（Fail Fast）
INSECURE_DEFAULTS = {
    "JWT_SECRET_KEY": "dev-only-change-me-in-dotenv-0123456789abcdef",
    "ADMIN_SECRET_KEY": "change-me-please",
    "ADMIN_PASSWORD": "admin123",
    "SEED_OFFICER_PASSWORD": "officer123",     # 幹部能刪活動，公開網站不能用大家都知道的密碼
}


def production_problems(env=None) -> list[str]:
    """檢查正式環境的設定，回傳問題清單（空的＝可以上線）"""
    env = os.environ if env is None else env
    problems = []
    for name, default in INSECURE_DEFAULTS.items():
        value = env.get(name, default)
        if value == default or value.startswith("請"):
            problems.append(f"{name} 還是範例值，請在平台的「環境變數」設定新的值")
    if len(env.get("JWT_SECRET_KEY", "")) < 32:
        problems.append("JWT_SECRET_KEY 太短（至少 32 個字元）")
    return problems

# 第 14 週：訊息通知、服務監控
# 金鑰（TELEGRAM_BOT_TOKEN 等）在 app/notify.py 每次送出時才從環境變數讀，這裡只放非機密的設定
# 維護旗標：這個檔案存在時，/health 回 503（故障演練用：建立檔案＝假裝網站壞了，刪掉＝恢復）
MAINTENANCE_FILE = os.getenv("MAINTENANCE_FILE", "maintenance.flag")
