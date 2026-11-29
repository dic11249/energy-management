from collections.abc import Sequence

from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import selectinload

from app.models import RoomOccupancy, User
from app.repositories.base import BaseRepository

# 使用者管理的列表與詳細資料要顯示目前入住的房間
_DETAIL_OPTIONS = (selectinload(User.current_occupancy).selectinload(RoomOccupancy.room),)


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        """email 不分大小寫，與資料庫的唯一索引 lower(email) 一致。"""
        return await self.db.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower())
        )

    async def email_exists(self, email: str, *, exclude_id: int | None = None) -> bool:
        stmt = select(User.id).where(func.lower(User.email) == email.strip().lower())
        if exclude_id is not None:
            stmt = stmt.where(User.id != exclude_id)
        return await self.db.scalar(stmt) is not None

    async def list_with_details(self, *, keyword: str | None = None, role: str | None = None,
                                is_active: bool | None = None) -> Sequence[User]:
        """使用者列表（含目前入住房間），依建立順序排列。

        keyword 比對姓名、email、電話，不分大小寫；role、is_active 為 None 時不篩選。
        """
        stmt = select(User).options(*_DETAIL_OPTIONS).order_by(User.id)
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.where(
                User.name.ilike(pattern) | User.email.ilike(pattern) | User.phone.ilike(pattern)
            )
        if role is not None:
            stmt = stmt.where(User.role == role)
        if is_active is not None:
            stmt = stmt.where(User.is_active == is_active)
        return (await self.db.scalars(stmt)).all()

    async def get_with_details(self, user_id: int) -> User | None:
        """取得單一使用者（含目前入住房間）。

        populate_existing：已在 session 中的物件也重新讀取，更新後才拿得到資料庫產生的 updated_at。
        """
        stmt = (
            select(User).where(User.id == user_id).options(*_DETAIL_OPTIONS)
            .execution_options(populate_existing=True)
        )
        return await self.db.scalar(stmt)

    async def has_occupancies(self, user_id: int) -> bool:
        """是否有任何入住紀錄（包含已遷出）。"""
        return bool(await self.db.scalar(select(exists().where(RoomOccupancy.user_id == user_id))))

    async def delete(self, user_id: int) -> None:
        """刪除使用者並 flush，不 commit。

        用 DELETE 陳述式而不是 session.delete()，避免 ORM 先延遲載入 relationship（非同步不支援）。
        """
        await self.db.execute(delete(User).where(User.id == user_id))
        await self.db.flush()
