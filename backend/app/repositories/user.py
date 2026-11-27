from sqlalchemy import func, select

from app.models import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        """email 不分大小寫，與資料庫的唯一索引 lower(email) 一致。"""
        return await self.db.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower())
        )

    async def email_exists(self, email: str) -> bool:
        found = await self.db.scalar(
            select(User.id).where(func.lower(User.email) == email.strip().lower())
        )
        return found is not None
