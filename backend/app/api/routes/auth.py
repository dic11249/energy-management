"""登入與目前使用者。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select

from app.api.deps import CurrentUser
from app.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.response import ApiResponse, error_responses, ok
from app.core.security import DUMMY_HASH, create_access_token, verify_password
from app.db import DbSession
from app.models import User
from app.schemas.auth import Token, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=Token, responses=error_responses(401, 403))
async def login(db: DbSession, form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    """以 email 與密碼登入，取得 access token。

    依 OAuth2 規範，欄位名稱為 username（填 email）與 password，以表單格式送出；
    回傳的 token 不包統一回應格式，Swagger 的 Authorize 按鈕才能直接使用。
    """
    # email 不分大小寫（資料庫的唯一索引也是 lower(email)）
    user = await db.scalar(
        select(User).where(func.lower(User.email) == form.username.strip().lower())
    )

    # 帳號不存在時也比對一次，讓兩種失敗的回應時間相近；訊息也相同，不透露帳號是否存在
    password_ok = await verify_password(form.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok:
        raise UnauthorizedError("帳號或密碼錯誤")
    if not user.is_active:
        raise ForbiddenError("帳號已停用")

    return Token(
        access_token=create_access_token(user.id),
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=ApiResponse[UserOut], responses=error_responses(401, 403))
async def read_me(user: CurrentUser):
    """取得目前登入的使用者。"""
    return ok(UserOut.model_validate(user))
