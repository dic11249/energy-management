from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import DateTime, func, literal, select
from sqlalchemy.dialects.postgresql import TSTZRANGE
from sqlalchemy.orm import selectinload

from app.models import Room, RoomOccupancy
from app.repositories.base import BaseRepository

_DETAIL_OPTIONS = (selectinload(RoomOccupancy.room), selectinload(RoomOccupancy.user))


class OccupancyRepository(BaseRepository[RoomOccupancy]):
    model = RoomOccupancy

    async def list_with_details(self, *, room_id: int | None = None, user_id: int | None = None,
                                current: bool | None = None) -> Sequence[RoomOccupancy]:
        """遷入遷出紀錄（含房間、租客），最新遷入的在前。

        current：True 只列入住中，False 只列已遷出，None 不篩選。
        """
        stmt = (
            select(RoomOccupancy).options(*_DETAIL_OPTIONS)
            .order_by(RoomOccupancy.move_in_at.desc(), RoomOccupancy.id.desc())
        )
        if room_id is not None:
            stmt = stmt.where(RoomOccupancy.room_id == room_id)
        if user_id is not None:
            stmt = stmt.where(RoomOccupancy.user_id == user_id)
        if current is not None:
            stmt = stmt.where(
                RoomOccupancy.move_out_at.is_(None) if current else RoomOccupancy.move_out_at.is_not(None)
            )
        return (await self.db.scalars(stmt)).all()

    async def get_with_details(self, occupancy_id: int) -> RoomOccupancy | None:
        """取得單一紀錄（含房間、租客）。populate_existing：更新後重新讀取 updated_at 與租客狀態。"""
        stmt = (
            select(RoomOccupancy).where(RoomOccupancy.id == occupancy_id).options(*_DETAIL_OPTIONS)
            .execution_options(populate_existing=True)
        )
        return await self.db.scalar(stmt)

    async def get_current_by_room(self, room_id: int) -> RoomOccupancy | None:
        """房間目前的入住紀錄（含租客）。"""
        stmt = (
            select(RoomOccupancy).options(*_DETAIL_OPTIONS)
            .where(RoomOccupancy.room_id == room_id, RoomOccupancy.move_out_at.is_(None))
        )
        return await self.db.scalar(stmt)

    async def get_current_by_user(self, user_id: int) -> RoomOccupancy | None:
        """租客目前的入住紀錄（含房間）。"""
        stmt = (
            select(RoomOccupancy).options(*_DETAIL_OPTIONS)
            .where(RoomOccupancy.user_id == user_id, RoomOccupancy.move_out_at.is_(None))
            .limit(1)
        )
        return await self.db.scalar(stmt)

    async def find_overlap(self, room_id: int, start: datetime, end: datetime | None) -> RoomOccupancy | None:
        """同一房間中與 [start, end) 期間重疊的紀錄；條件與資料庫的 EXCLUDE 約束相同（end 為 None 表示無上限）。"""
        existing = func.tstzrange(RoomOccupancy.move_in_at, RoomOccupancy.move_out_at)
        tz = DateTime(timezone=True)
        new = func.tstzrange(literal(start, tz), literal(end, tz), type_=TSTZRANGE)
        stmt = (
            select(RoomOccupancy).options(*_DETAIL_OPTIONS)
            .where(RoomOccupancy.room_id == room_id, existing.op("&&")(new))
            .order_by(RoomOccupancy.move_in_at)
            .limit(1)
        )
        return await self.db.scalar(stmt)

    async def list_overlapping(self, since: datetime, until: datetime, *, room_ids: Sequence[int] | None = None,
                               user_id: int | None = None) -> Sequence[RoomOccupancy]:
        """與 [since, until) 有重疊的入住紀錄（含房間與房間目前的電表、租客），依遷入時間排序。"""
        stmt = (
            select(RoomOccupancy)
            .options(selectinload(RoomOccupancy.room).selectinload(Room.meter), selectinload(RoomOccupancy.user))
            .where(
                RoomOccupancy.move_in_at < until,
                RoomOccupancy.move_out_at.is_(None) | (RoomOccupancy.move_out_at > since),
            )
            .order_by(RoomOccupancy.move_in_at, RoomOccupancy.id)
        )
        if room_ids:
            stmt = stmt.where(RoomOccupancy.room_id.in_(room_ids))
        if user_id is not None:
            stmt = stmt.where(RoomOccupancy.user_id == user_id)
        return (await self.db.scalars(stmt)).all()
