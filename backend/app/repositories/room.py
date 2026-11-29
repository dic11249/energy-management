from collections.abc import Sequence

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import selectinload

from app.models import Room, RoomOccupancy
from app.repositories.base import BaseRepository

# 房間列表與詳細資料都要顯示電表與目前租客
_DETAIL_OPTIONS = (
    selectinload(Room.meter),
    selectinload(Room.current_occupancy).selectinload(RoomOccupancy.user),
)


class RoomRepository(BaseRepository[Room]):
    model = Room

    async def list_with_details(self, keyword: str | None = None) -> Sequence[Room]:
        """全部房間（含電表、目前租客），依名稱排序；keyword 比對名稱與說明，不分大小寫。"""
        stmt = select(Room).options(*_DETAIL_OPTIONS).order_by(Room.name)
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.where(Room.name.ilike(pattern) | Room.description.ilike(pattern))
        return (await self.db.scalars(stmt)).all()

    async def get_with_details(self, room_id: int) -> Room | None:
        """取得單一房間（含電表、目前租客）。

        populate_existing：已在 session 中的物件也重新讀取，更新後才拿得到資料庫產生的 updated_at。
        """
        stmt = (
            select(Room).where(Room.id == room_id).options(*_DETAIL_OPTIONS)
            .execution_options(populate_existing=True)
        )
        return await self.db.scalar(stmt)

    async def name_exists(self, name: str, *, exclude_id: int | None = None) -> bool:
        stmt = select(Room.id).where(Room.name == name)
        if exclude_id is not None:
            stmt = stmt.where(Room.id != exclude_id)
        return await self.db.scalar(stmt) is not None

    async def has_occupancies(self, room_id: int) -> bool:
        """是否有任何入住紀錄（包含已遷出）。"""
        return bool(await self.db.scalar(select(exists().where(RoomOccupancy.room_id == room_id))))

    async def delete(self, room_id: int) -> None:
        """刪除房間並 flush，不 commit。

        用 DELETE 陳述式而不是 session.delete()：後者會先載入 meter 等 relationship 再逐一處理，
        非同步模式不能延遲載入；電表改為未分配交給資料庫的 ON DELETE SET NULL。
        """
        await self.db.execute(delete(Room).where(Room.id == room_id))
        await self.db.flush()
