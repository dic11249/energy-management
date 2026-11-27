"""密碼雜湊與 JWT access token。"""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from starlette.concurrency import run_in_threadpool

from app.config import settings

# 使用 FastAPI 文件建議的 pwdlib，演算法為 Argon2
_password_hash = PasswordHash.recommended()

# 帳號不存在時也做一次雜湊比對，讓回應時間和「密碼錯誤」差不多，
# 避免攻擊者從回應速度判斷 email 是否已註冊
DUMMY_HASH = _password_hash.hash("dummy-password-for-timing")


# Argon2 刻意設計得很耗 CPU（每次數十毫秒），直接在 async 函式裡執行會卡住 event loop，
# 讓其他請求都得等待；所以放到執行緒池執行
async def hash_password(password: str) -> str:
    return await run_in_threadpool(_password_hash.hash, password)


async def verify_password(password: str, hashed: str) -> bool:
    return await run_in_threadpool(_password_hash.verify, password, hashed)


def create_access_token(user_id: int, expires_delta: timedelta | None = None) -> str:
    """產生 access token；sub 存使用者 id（JWT 規定為字串）。

    token 裡不放角色等資料，每次請求都從資料庫讀取使用者，
    停用帳號或變更角色時可以立即生效。
    """
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> int | None:
    """驗證 token 並取出使用者 id；簽章錯誤、過期或格式不對時回傳 None。"""
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None
