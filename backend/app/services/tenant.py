from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.models import User
from app.repositories import MeterReadingRepository, OccupancyRepository, RoomRepository
from app.schemas.meter import MeterReadingOut
from app.schemas.dashboard import HourlyUsage
from app.schemas.tenant import TenantMeter, TenantRoom, TenantRoomOut, TenantUsage
from app.services.energy import meter_usage

# 本月經過不到這麼久時不推估整月用電（剛過月初或剛遷入時，推估值會很不穩定）
MIN_PROJECTION_ELAPSED = timedelta(hours=1)


class TenantService:
    """租客（member）查看自己目前入住的房間、電表與用電。

    權限規則見 docs/database.md：只能看目前入住中的房間；遷出後就看不到。
    用電只計算入住後的部分，前租客期間的用電不算。
    """

    def __init__(self, occupancies: OccupancyRepository, rooms: RoomRepository,
                 readings: MeterReadingRepository, *, timezone: str, rate: Decimal) -> None:
        self.occupancies = occupancies
        self.rooms = rooms
        self.readings = readings
        self.tz = ZoneInfo(timezone)
        self.rate = rate

    async def get_my_room(self, user: User, now: datetime | None = None) -> TenantRoomOut:
        now = (now or datetime.now(UTC)).astimezone(self.tz)
        occupancy = await self.occupancies.get_current_by_user(user.id)
        room = await self.rooms.get_with_details(occupancy.room_id) if occupancy else None
        if occupancy is None or room is None:
            return TenantRoomOut(room=None, move_in_at=None, meter=None, usage=None)

        out = TenantRoomOut(
            room=TenantRoom(id=room.id, name=room.name, monthly_rent=room.monthly_rent,
                            description=room.description),
            move_in_at=occupancy.move_in_at, meter=None, usage=None,
        )
        meter = room.meter
        if meter is None:
            return out

        latest = (await self.readings.latest_by_meter([meter.id])).get(meter.id)
        out.meter = TenantMeter(
            serial_no=meter.serial_no, status=meter.status, last_seen_at=meter.last_seen_at,
            latest_reading=MeterReadingOut.model_validate(latest) if latest else None,
        )

        month_first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        month_end = month_first.replace(year=month_first.year + month_first.month // 12,
                                        month=month_first.month % 12 + 1)
        move_in = occupancy.move_in_at.astimezone(self.tz)
        month_start = max(month_first, move_in)

        # 今天每小時的區間：頭尾截在遷入時間與現在，完全在遷入前的時段不查度數
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        hours = [today + timedelta(hours=h) for h in range(now.hour + 1)]
        hour_spans = [(max(s, move_in), min(s + timedelta(hours=1), now)) for s in hours]
        span_points = [p for s, e in hour_spans if s < e for p in (s, e)]

        energy = (await self.readings.energy_at([move_in, month_start, now, *span_points], [meter.id])).get(meter.id, {})
        total = meter_usage(energy, move_in, now)
        this_month = meter_usage(energy, month_start, now)
        today_hourly = [
            HourlyUsage(start=start, kwh=float(meter_usage(energy, s, e)) if s < e else 0.0)
            for start, (s, e) in zip(hours, hour_spans, strict=True)
        ]

        elapsed = now - month_start
        projected = None
        if elapsed >= MIN_PROJECTION_ELAPSED:
            projected = this_month * Decimal((month_end - month_start) / elapsed)

        out.usage = TenantUsage(
            total_kwh=float(total),
            rate=float(self.rate),
            month_start=month_start,
            month_end=month_end,
            this_month_kwh=float(this_month),
            this_month_cost=float(round(this_month * self.rate, 2)),
            projected_month_kwh=float(round(projected, 3)) if projected is not None else None,
            projected_month_cost=float(round(projected * self.rate, 2)) if projected is not None else None,
            today_hourly=today_hourly,
        )
        return out
