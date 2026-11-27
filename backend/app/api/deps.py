"""路由共用的依賴注入：取得目前登入的使用者、檢查角色。"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db import DbSession
from app.models import User

# tokenUrl 是 Swagger「Authorize」按鈕用來登入的路徑。
# auto_error=False：沒帶 token 時不讓 FastAPI 自己丟錯，改由下面丟出統一格式的 401
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


async def get_current_user(
    db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> User:
    """從 Authorization: Bearer <token> 取得目前登入的使用者。"""
    if token is None:
        raise UnauthorizedError("請先登入")
    user_id = decode_access_token(token)
    user = await db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise UnauthorizedError("登入資訊無效或已過期，請重新登入")
    if not user.is_active:
        raise ForbiddenError("帳號已停用")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    """只允許 admin；member 會得到 403。"""
    if user.role != "admin":
        raise ForbiddenError("需要管理者權限")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
