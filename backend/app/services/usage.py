from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.core.exceptions import BadRequestError
from app.repositories import MeterReadingRepository, MeterRepository, OccupancyRepository, RoomRepository
from app.schemas.usage import Granularity, MeterUsage, OccupancyUsage, UsageBucket, UsageOut
from app.services.energy import bucket_boundaries, count_buckets, meter_usage, usage_between

# 一次最多切成幾段：每小時約 41 天、每日約 2.7 年、每月約 76 年
MAX_BUCKETS = 1000


class UsageService:
    """區間用電統計（admin）：任意區間的總用電、依時間切分、依電表與租客入住期間。

    計算規則見 app/services/energy.py；讀值歸屬看電表目前所在的房間（見 docs/database.md）。
    """

    def __init__(self, rooms: RoomRepository, meters: MeterRepository, occupancies: OccupancyRepository,
                 readings: MeterReadingRepository, *, timezone: str) -> None:
        self.rooms = rooms
        self.meters = meters
        self.occupancies = occupancies
        self.readings = readings
        self.tz = ZoneInfo(timezone)

    def _check_range(self, since: datetime, until: datetime, now: datetime) -> datetime:
        """檢查區間並回傳實際的結束時間（晚於現在時改為現在）。"""
        if since >= until:
            raise BadRequestError("開始時間必須早於結束時間")
        if since >= now:
            raise BadRequestError("開始時間不能晚於現在")
        return min(until, now)

    async def get_usage(self, since: datetime, until: datetime, *, granularity: Granularity = "day",
                        room_ids: Sequence[int] | None = None, now: datetime | None = None) -> UsageOut:
        """[since, until) 的用電；room_ids 有值時只算這些房間目前的電表，否則算全部電表（含未分配）。"""
        now = now or datetime.now(UTC)
        until = self._check_range(since, until, now)
        if count_buckets(since, until, granularity) > MAX_BUCKETS:
            raise BadRequestError("區間切成太多段，請縮短查詢區間或改用較大的時間單位")

        meters = [m for m in await self.meters.list_with_room() if not room_ids or m.room_id in room_ids]
        tenants = {
            r.id: r.current_occupancy.user.name
            for r in await self.rooms.list_with_details() if r.current_occupancy is not None
        }
        points = bucket_boundaries(since, until, granularity, self.tz)
        energy = await self.readings.energy_at(points, [m.id for m in meters])

        start, end = points[0], points[-1]
        per_meter = [(m, float(meter_usage(energy.get(m.id, {}), start, end))) for m in meters]
        total = sum(kwh for _, kwh in per_meter)
        return UsageOut(
            since=start,
            until=end,
            granularity=granularity,
            timezone=str(self.tz),
            total_kwh=total,
            meter_count=len(meters),
            series=[
                UsageBucket(start=s, end=e, kwh=float(usage_between(energy, s, e)))
                for s, e in zip(points, points[1:])
            ],
            meters=sorted(
                (
                    MeterUsage(
                        meter_id=m.id, meter_serial_no=m.serial_no, room_id=m.room_id,
                        room_name=m.room.name if m.room else None,
                        tenant_name=tenants.get(m.room_id) if m.room_id else None,
                        kwh=kwh, share=kwh / total if total else 0,
                    )
                    for m, kwh in per_meter
                ),
                key=lambda u: (-u.kwh, u.meter_serial_no),
            ),
        )

    async def get_occupancy_usage(self, since: datetime, until: datetime, *,
                                  room_ids: Sequence[int] | None = None, user_id: int | None = None,
                                  now: datetime | None = None) -> list[OccupancyUsage]:
        """與 [since, until) 重疊的每筆入住紀錄，在重疊期間內的用電（房間目前的電表）。"""
        now = now or datetime.now(UTC)
        until = self._check_range(since, until, now)
        found = await self.occupancies.list_overlapping(since, until, room_ids=room_ids, user_id=user_id)

        periods = []
        for o in found:
            start = max(o.move_in_at, since).astimezone(self.tz)
            end = min(o.move_out_at or until, until).astimezone(self.tz)
            if start < end:
                periods.append((o, start, end))
        meter_ids = {o.room.meter.id for o, _, _ in periods if o.room.meter is not None}
        energy = await self.readings.energy_at([t for _, s, e in periods for t in (s, e)], meter_ids)

        return [
            OccupancyUsage(
                occupancy_id=o.id, room_id=o.room_id, room_name=o.room.name,
                user_id=o.user_id, tenant_name=o.user.name,
                move_in_at=o.move_in_at, move_out_at=o.move_out_at, start=start, end=end,
                meter_serial_no=o.room.meter.serial_no if o.room.meter else None,
                kwh=float(meter_usage(energy.get(o.room.meter.id, {}), start, end)) if o.room.meter else None,
            )
            for o, start, end in periods
        ]
