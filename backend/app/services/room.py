from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Room
from app.repositories import RoomRepository
from app.schemas.room import RoomCreate, RoomUpdate


class RoomService:
    """房間管理（admin）。回傳的 Room 都已載入電表與目前租客，可直接轉成 RoomOut。"""

    def __init__(self, db: AsyncSession, rooms: RoomRepository) -> None:
        self.db = db  # 只用來 commit；資料存取一律透過 repository
        self.rooms = rooms

    async def list_rooms(self, keyword: str | None = None) -> Sequence[Room]:
        keyword = keyword.strip() if keyword else None
        return await self.rooms.list_with_details(keyword or None)

    async def get_room(self, room_id: int) -> Room:
        """取得房間；不存在 404。"""
        room = await self.rooms.get_with_details(room_id)
        if room is None:
            raise NotFoundError("找不到房間")
        return room

    async def create_room(self, data: RoomCreate) -> Room:
        """新增房間；名稱重複 409。"""
        if await self.rooms.name_exists(data.name):
            raise ConflictError(f"房間名稱已存在：{data.name}")
        room = await self.rooms.add(Room(**data.model_dump()))
        await self.db.commit()
        return await self.get_room(room.id)

    async def update_room(self, room_id: int, data: RoomUpdate) -> Room:
        """部分更新；不存在 404，名稱與其他房間重複 409。"""
        room = await self.get_room(room_id)
        changes = data.model_dump(exclude_unset=True)
        # name、monthly_rent 是必填欄位，帶 null 視為不修改
        for field in ("name", "monthly_rent"):
            if changes.get(field, ...) is None:
                changes.pop(field)

        if "name" in changes and await self.rooms.name_exists(changes["name"], exclude_id=room_id):
            raise ConflictError(f"房間名稱已存在：{changes['name']}")

        for field, value in changes.items():
            setattr(room, field, value)
        await self.db.commit()
        return await self.get_room(room_id)

    async def delete_room(self, room_id: int) -> None:
        """刪除房間；不存在 404，有入住紀錄（含已遷出）409。安裝的電表會變成未分配。"""
        await self.get_room(room_id)
        if await self.rooms.has_occupancies(room_id):
            raise ConflictError("此房間有入住紀錄，無法刪除")
        await self.rooms.delete(room_id)
        await self.db.commit()
