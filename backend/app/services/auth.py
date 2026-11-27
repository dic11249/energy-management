from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import DUMMY_HASH, decode_access_token, verify_password
from app.models import User
from app.repositories import UserRepository


class AuthService:
    """登入驗證與 token 解析。"""

    def __init__(self, users: UserRepository) -> None:
        self.users = users

    async def authenticate(self, email: str, password: str) -> User:
        """以 email 與密碼驗證；失敗時丟出 401／403。"""
        user = await self.users.get_by_email(email)

        # 帳號不存在時也比對一次，讓兩種失敗的回應時間相近；訊息也相同，不透露帳號是否存在
        password_ok = await verify_password(password, user.password_hash if user else DUMMY_HASH)
        if user is None or not password_ok:
            raise UnauthorizedError("帳號或密碼錯誤")
        if not user.is_active:
            raise ForbiddenError("帳號已停用")
        return user

    async def get_user_by_token(self, token: str | None) -> User:
        """從 access token 取得使用者；沒帶、無效、過期或使用者不存在 401，帳號停用 403。"""
        if token is None:
            raise UnauthorizedError("請先登入")
        user_id = decode_access_token(token)
        user = await self.users.get(user_id) if user_id is not None else None
        if user is None:
            raise UnauthorizedError("登入資訊無效或已過期，請重新登入")
        if not user.is_active:
            raise ForbiddenError("帳號已停用")
        return user
