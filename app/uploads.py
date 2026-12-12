# 檔案上傳的共用工具（第 11 週 11-4、11-5）
# 原則：使用者送來的檔名、型別、大小「全部不相信」，由伺服器自己檢查
from pathlib import Path, PureWindowsPath
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from .config import MAX_POSTER_MB, UPLOAD_DIR

MAX_BYTES = int(MAX_POSTER_MB * 1024 * 1024)
CHUNK = 64 * 1024                       # 一次讀 64 KB，不要一口氣把整個檔案讀進記憶體

# 允許的副檔名（第一道關卡：只是快速擋掉明顯不對的檔案）
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}

# 檔案開頭的「魔術數字」（magic number）：真正決定檔案型別的依據
#   型別         → 存檔用的副檔名
MAGIC = {
    "image/jpeg": ".jpg",    # FF D8 FF
    "image/png": ".png",     # 89 50 4E 47 0D 0A 1A 0A
    "image/webp": ".webp",   # RIFF....WEBP
}


def upload_dir() -> Path:
    path = Path(UPLOAD_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def sniff_image(head: bytes) -> str | None:
    """看檔案前 12 個位元組判斷真正的型別；不是允許的圖片就回 None"""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


async def save_image(file: UploadFile) -> dict:
    """檢查並儲存一張圖片，回傳要寫進資料庫的資訊

    關卡順序：有沒有檔案 → 副檔名（415）→ 魔術數字（415）→ 大小（413）→ 改名存檔
    """
    if not file.filename:
        raise HTTPException(422, "請選擇檔案")

    name = PureWindowsPath(file.filename).name       # 去掉路徑：..\..\a.png、../a.png 都只剩 a.png
    ext = PureWindowsPath(name).suffix.lower()       # "海報.PNG" → ".png"
    if ext not in ALLOWED_EXT:
        raise HTTPException(415, "只接受 JPG、PNG、WebP 圖片")

    head = await file.read(12)                       # 只讀開頭 12 bytes
    real_type = sniff_image(head)
    if real_type is None:                            # 副檔名是 .jpg，內容卻不是圖片
        raise HTTPException(415, "檔案內容不是 JPG、PNG、WebP 圖片")
    await file.seek(0)                               # 讀過開頭了，要移回最前面再存

    stored_name = uuid4().hex + MAGIC[real_type]     # 伺服器自己取名：不會重複、不會有 ../
    target = upload_dir() / stored_name
    size = 0
    try:
        with target.open("wb") as out:
            while chunk := await file.read(CHUNK):   # 一塊一塊讀、一塊一塊寫
                size += len(chunk)
                if size > MAX_BYTES:                 # 邊寫邊算，超過就停（不相信 Content-Length）
                    raise HTTPException(413, f"檔案太大，上限 {MAX_POSTER_MB:g} MB")
                out.write(chunk)
    except BaseException:
        target.unlink(missing_ok=True)               # 失敗就把寫到一半的檔案刪掉
        raise
    finally:
        await file.close()

    return {
        "stored_name": stored_name,
        "original_name": name[:255],                 # 原始檔名只拿來顯示
        "content_type": real_type,
        "size": size,
    }


def remove_file(stored_name: str) -> None:
    """刪掉 uploads/ 裡的檔案（找不到也沒關係）"""
    (upload_dir() / Path(stored_name).name).unlink(missing_ok=True)
