from collections.abc import Collection, Mapping, Sequence
from datetime import datetime

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import selectinload

from app.models import Meter, MeterReading, Room
from app.repositories.base import BaseRepository


class MeterRepository(BaseRepository[Meter]):
    model = Meter

    async def list_with_room(self, *, keyword: str | None = None, status: str | None = None,
                             assigned: bool | None = None) -> Sequence[Meter]:
        """電表列表（含房間），依序號排序。

        keyword 比對序號、名稱、房間名稱，不分大小寫；status、assigned 為 None 時不篩選。
        """
        stmt = select(Meter).options(selectinload(Meter.room)).order_by(Meter.serial_no)
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.outerjoin(Meter.room).where(
                Meter.serial_no.ilike(pattern) | Meter.name.ilike(pattern) | Room.name.ilike(pattern)
            )
        if status is not None:
            stmt = stmt.where(Meter.status == status)
        if assigned is not None:
            stmt = stmt.where(Meter.room_id.is_not(None) if assigned else Meter.room_id.is_(None))
        return (await self.db.scalars(stmt)).all()

    async def get_with_room(self, meter_id: int) -> Meter | None:
        """取得單一電表（含房間）。

        populate_existing：已在 session 中的物件也重新讀取，更新後才拿得到新的房間與 updated_at。
        """
        stmt = (
            select(Meter).where(Meter.id == meter_id).options(selectinload(Meter.room))
            .execution_options(populate_existing=True)
        )
        return await self.db.scalar(stmt)

    async def serial_exists(self, serial_no: str, *, exclude_id: int | None = None) -> bool:
        stmt = select(Meter.id).where(Meter.serial_no == serial_no)
        if exclude_id is not None:
            stmt = stmt.where(Meter.id != exclude_id)
        return await self.db.scalar(stmt) is not None

    async def get_by_room(self, room_id: int) -> Meter | None:
        """房間目前安裝的電表。"""
        return await self.db.scalar(select(Meter).where(Meter.room_id == room_id))

    async def has_readings(self, meter_id: int) -> bool:
        return bool(await self.db.scalar(select(exists().where(MeterReading.meter_id == meter_id))))

    async def delete(self, meter_id: int) -> None:
        """刪除電表並 flush，不 commit；用 DELETE 陳述式避免 ORM 延遲載入 relationship。"""
        await self.db.execute(delete(Meter).where(Meter.id == meter_id))
        await self.db.flush()

    # ---------- 收集服務用 ----------

    async def get_ids_by_serials(self, serials: Collection[str]) -> dict[str, int]:
        """序號 → 電表 id；未登記的序號不會出現在結果中。"""
        if not serials:
            return {}
        rows = await self.db.execute(select(Meter.serial_no, Meter.id).where(Meter.serial_no.in_(serials)))
        return {serial: id_ for serial, id_ in rows}

    async def touch_last_seen(self, seen: Mapping[int, datetime]) -> None:
        """更新最後收到訊息的時間，只往後更新（訊息延遲或重送時不會把時間改回去）。

        每 5 秒都會更新，不算是資料異動，所以 updated_at 維持原值。
        """
        for meter_id, seen_at in seen.items():
            await self.db.execute(
                update(Meter).where(Meter.id == meter_id)
                .values(last_seen_at=func.greatest(func.coalesce(Meter.last_seen_at, seen_at), seen_at),
                        updated_at=Meter.updated_at)
            )

    async def set_statuses(self, statuses: Mapping[int, str]) -> None:
        """更新上下線狀態；狀態沒有改變的不寫入，updated_at 只在狀態真的改變時更新。"""
        for meter_id, status in statuses.items():
            await self.db.execute(
                update(Meter).where(Meter.id == meter_id, Meter.status != status)
                .values(status=status)
            )
