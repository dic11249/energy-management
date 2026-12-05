from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import Meter, MeterReading
from app.repositories import MeterReadingRepository, MeterRepository, RoomRepository
from app.schemas.meter import MeterCreate, MeterUpdate

# 讀值查詢：未指定 since 時預設最近 30 分鐘；一次最多查 7 天
DEFAULT_READINGS_WINDOW = timedelta(minutes=30)
MAX_READINGS_WINDOW = timedelta(days=7)


class MeterService:
    """電表管理（admin）：新增、修改、分配到房間。

    status、last_seen_at 由收集服務依 MQTT 訊息更新，這裡不處理。
    回傳的 Meter 都已載入房間，可直接轉成 MeterOut。
    """

    def __init__(self, db: AsyncSession, meters: MeterRepository, rooms: RoomRepository,
                 readings: MeterReadingRepository) -> None:
        self.db = db  # 只用來 commit；資料存取一律透過 repository
        self.meters = meters
        self.rooms = rooms
        self.readings = readings

    async def list_meters(self, *, keyword: str | None = None, status: str | None = None,
                          assigned: bool | None = None) -> Sequence[Meter]:
        keyword = keyword.strip() if keyword else None
        return await self.meters.list_with_room(keyword=keyword or None, status=status, assigned=assigned)

    async def get_meter(self, meter_id: int) -> Meter:
        """取得電表；不存在 404。"""
        meter = await self.meters.get_with_room(meter_id)
        if meter is None:
            raise NotFoundError("找不到電表")
        return meter

    async def latest_readings(self, meters: Sequence[Meter]) -> dict[int, MeterReading]:
        """電表 id → 最新一筆讀值（即時資訊用）。"""
        return await self.readings.latest_by_meter([m.id for m in meters])

    async def list_readings(self, meter_id: int, *, since: datetime | None = None,
                            until: datetime | None = None, limit: int = 2000) -> list[MeterReading]:
        """電表在 [since, until) 的讀值，由舊到新。

        until 預設現在、since 預設 until 前 30 分鐘；電表不存在 404，
        since 不早於 until 或區間超過 7 天 400。超過 limit 筆時只回傳最新的 limit 筆。
        """
        await self.get_meter(meter_id)
        until = until or datetime.now(UTC)
        since = since or until - DEFAULT_READINGS_WINDOW
        if since >= until:
            raise BadRequestError("開始時間必須早於結束時間")
        if until - since > MAX_READINGS_WINDOW:
            raise BadRequestError("查詢區間最多 7 天")
        return await self.readings.list_between(meter_id, since, until, limit)

    async def _check_room_available(self, room_id: int, *, meter_id: int | None = None) -> None:
        """房間必須存在（400），且沒有安裝其他電表（409）。"""
        room = await self.rooms.get(room_id)
        if room is None:
            raise BadRequestError("房間不存在")
        installed = await self.meters.get_by_room(room_id)
        if installed is not None and installed.id != meter_id:
            raise ConflictError(f"房間 {room.name} 已安裝電表 {installed.serial_no}")

    async def create_meter(self, data: MeterCreate) -> Meter:
        """新增電表；序號重複 409，房間不存在 400，房間已有電表 409。"""
        if await self.meters.serial_exists(data.serial_no):
            raise ConflictError(f"電表序號已存在：{data.serial_no}")
        if data.room_id is not None:
            await self._check_room_available(data.room_id)

        meter = await self.meters.add(Meter(serial_no=data.serial_no, name=data.name or None,
                                            room_id=data.room_id))
        await self.db.commit()
        return await self.get_meter(meter.id)

    async def update_meter(self, meter_id: int, data: MeterUpdate) -> Meter:
        """部分更新；不存在 404，序號重複 409，房間不存在 400，房間已有其他電表 409。"""
        meter = await self.get_meter(meter_id)
        changes = data.model_dump(exclude_unset=True)
        # serial_no 是必填欄位，帶 null 視為不修改
        if "serial_no" in changes and changes["serial_no"] is None:
            changes.pop("serial_no")
        if "name" in changes:
            changes["name"] = changes["name"] or None

        if "serial_no" in changes and await self.meters.serial_exists(changes["serial_no"], exclude_id=meter_id):
            raise ConflictError(f"電表序號已存在：{changes['serial_no']}")
        if changes.get("room_id") is not None:
            await self._check_room_available(changes["room_id"], meter_id=meter_id)

        for field, value in changes.items():
            setattr(meter, field, value)
        await self.db.commit()
        return await self.get_meter(meter_id)

    async def delete_meter(self, meter_id: int) -> None:
        """刪除電表；不存在 404，已有讀值 409（讀值是歷史用電紀錄，不可隨電表刪除）。"""
        await self.get_meter(meter_id)
        if await self.meters.has_readings(meter_id):
            raise ConflictError("此電表已有用電紀錄，無法刪除；不再使用請改為未分配")
        await self.meters.delete(meter_id)
        await self.db.commit()
