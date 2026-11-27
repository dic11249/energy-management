"""登入與目前使用者。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import AuthServiceDep, CurrentUser
from app.config import settings
from app.core.response import ApiResponse, error_responses, ok
from app.core.security import create_access_token
from app.schemas.auth import Token, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=Token, responses=error_responses(401, 403))
async def login(auth: AuthServiceDep, form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    """以 email 與密碼登入，取得 access token。

    依 OAuth2 規範，欄位名稱為 username（填 email）與 password，以表單格式送出；
    回傳的 token 不包統一回應格式，Swagger 的 Authorize 按鈕才能直接使用。
    """
    user = await auth.authenticate(form.username, form.password)
    return Token(
        access_token=create_access_token(user.id),
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=ApiResponse[UserOut], responses=error_responses(401, 403))
async def read_me(user: CurrentUser):
    """取得目前登入的使用者。"""
    return ok(UserOut.model_validate(user))
