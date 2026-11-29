from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.security import hash_password
from app.models import User
from app.models.user import ROLES
from app.repositories import UserRepository
from app.schemas.user import UserUpdate

MIN_PASSWORD_LENGTH = 8


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise BadRequestError(f"密碼至少需要 {MIN_PASSWORD_LENGTH} 個字元")


class UserService:
    """使用者管理。

    管理者不能停用、降級或刪除自己的帳號：避免誤操作後把自己鎖在外面，
    也因此系統中永遠至少有一位啟用中的 admin（做這些操作的人自己就是）。
    """

    def __init__(self, db: AsyncSession, users: UserRepository) -> None:
        self.db = db  # 只用來 commit／rollback；資料存取一律透過 repository
        self.users = users

    async def create_user(self, *, email: str, name: str, password: str,
                          role: str = "member", phone: str | None = None) -> User:
        """建立使用者；密碼太短或角色不正確 400，email 重複（不分大小寫）409。"""
        email = email.strip()
        _check_password(password)
        if role not in ROLES:
            raise BadRequestError(f"角色必須是 {'、'.join(ROLES)} 其中之一")
        if await self.users.email_exists(email):
            raise ConflictError(f"Email 已被使用：{email}")

        user = await self.users.add(User(
            email=email, name=name, phone=phone or None, role=role,
            password_hash=await hash_password(password),
        ))
        await self.db.commit()
        return user

    async def list_users(self, *, keyword: str | None = None, role: str | None = None,
                         is_active: bool | None = None) -> Sequence[User]:
        keyword = keyword.strip() if keyword else None
        return await self.users.list_with_details(keyword=keyword or None, role=role, is_active=is_active)

    async def get_user(self, user_id: int) -> User:
        """取得使用者（含目前入住房間）；不存在 404。"""
        user = await self.users.get_with_details(user_id)
        if user is None:
            raise NotFoundError("找不到使用者")
        return user

    async def update_user(self, actor: User, user_id: int, data: UserUpdate) -> User:
        """部分更新；不存在 404，email 重複 409，停用或降級自己 400。"""
        user = await self.get_user(user_id)
        changes = data.model_dump(exclude_unset=True)
        # email、name、role、is_active 是必填欄位，帶 null 視為不修改
        for field in ("email", "name", "role", "is_active"):
            if field in changes and changes[field] is None:
                changes.pop(field)
        if "phone" in changes:
            changes["phone"] = changes["phone"] or None

        if user.id == actor.id:
            if changes.get("is_active") is False:
                raise BadRequestError("不能停用自己的帳號")
            if changes.get("role", user.role) != user.role:
                raise BadRequestError("不能變更自己的角色")

        if "email" in changes and await self.users.email_exists(changes["email"], exclude_id=user_id):
            raise ConflictError(f"Email 已被使用：{changes['email']}")

        for field, value in changes.items():
            setattr(user, field, value)
        await self.db.commit()
        return await self.get_user(user_id)

    async def reset_password(self, user_id: int, password: str) -> None:
        """管理者重設密碼；不存在 404，密碼太短 400。已發出的 token 在到期前仍有效。"""
        user = await self.get_user(user_id)
        _check_password(password)
        user.password_hash = await hash_password(password)
        await self.db.commit()

    async def delete_user(self, actor: User, user_id: int) -> None:
        """刪除使用者；不存在 404，刪除自己 400，有入住紀錄（含已遷出）409，請改為停用。"""
        await self.get_user(user_id)
        if user_id == actor.id:
            raise BadRequestError("不能刪除自己的帳號")
        if await self.users.has_occupancies(user_id):
            raise ConflictError("此使用者有入住紀錄，無法刪除，請改為停用")
        await self.users.delete(user_id)
        await self.db.commit()
