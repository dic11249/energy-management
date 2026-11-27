from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError
from app.core.security import hash_password
from app.models import User
from app.models.user import ROLES
from app.repositories import UserRepository

MIN_PASSWORD_LENGTH = 8


class UserService:
    """使用者管理。"""

    def __init__(self, db: AsyncSession, users: UserRepository) -> None:
        self.db = db  # 只用來 commit／rollback；資料存取一律透過 repository
        self.users = users

    async def create_user(self, *, email: str, name: str, password: str,
                          role: str = "member", phone: str | None = None) -> User:
        """建立使用者；密碼太短或角色不正確 400，email 重複（不分大小寫）409。"""
        email = email.strip()
        if len(password) < MIN_PASSWORD_LENGTH:
            raise BadRequestError(f"密碼至少需要 {MIN_PASSWORD_LENGTH} 個字元")
        if role not in ROLES:
            raise BadRequestError(f"角色必須是 {'、'.join(ROLES)} 其中之一")
        if await self.users.email_exists(email):
            raise ConflictError(f"Email 已被使用：{email}")

        user = await self.users.add(User(
            email=email, name=name, phone=phone, role=role,
            password_hash=await hash_password(password),
        ))
        await self.db.commit()
        return user
