from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.repositories import MeterReadingRepository, MeterRepository, RoomRepository
from app.schemas.dashboard import (
    DailyUsage,
    DashboardOut,
    EnergySummary,
    HourlyUsage,
    MeterAlert,
    RoomUsage,
)

# 在線電表的讀值超過這麼久沒更新，就不算進目前功率，並列入需要注意（電表每 5 秒送一次）
STALE_AFTER = timedelta(seconds=60)


class DashboardService:
    """首頁儀表板（admin）：房間、電表、租客數量，目前功率與各區間用電。

    區間用電 = 區間結束時的累積度數 - 開始時的累積度數（見 MeterReadingRepository.energy_at）。
    度數倒退（電表重設）的區間以 0 計；讀值歸屬看電表目前所在的房間（見 docs/database.md）。
    """

    def __init__(self, rooms: RoomRepository, meters: MeterRepository, readings: MeterReadingRepository,
                 *, timezone: str) -> None:
        self.rooms = rooms
        self.meters = meters
        self.readings = readings
        self.tz = ZoneInfo(timezone)

    async def get_dashboard(self, now: datetime | None = None) -> DashboardOut:
        now = (now or datetime.now(UTC)).astimezone(self.tz)
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        month = today.replace(day=1)
        last_month = (month - timedelta(days=1)).replace(day=1)
        hour = now.replace(minute=0, second=0, microsecond=0)
        hours = [hour - timedelta(hours=i) for i in range(23, -1, -1)]  # 最近 24 小時的開始時間
        days = [month + timedelta(days=i) for i in range(now.day)]  # 本月每天的開始時間

        rooms = await self.rooms.list_with_details()
        meters = await self.meters.list_with_room()
        latest = await self.readings.latest_by_meter([m.id for m in meters])
        energy = await self.readings.energy_at([now, today, yesterday, month, last_month, *hours, *days])

        def usage(start: datetime, end: datetime, meter_ids=None) -> float:
            """區間 [start, end) 的用電（kWh），預設為全部電表加總。"""
            total = Decimal(0)
            for meter_id, at in energy.items():
                if meter_ids is not None and meter_id not in meter_ids:
                    continue
                if start in at and end in at:
                    total += max(Decimal(0), at[end] - at[start])
            return float(total)

        def live_power(meter) -> float | None:
            reading = latest.get(meter.id)
            if meter.status != "online" or reading is None or now - reading.ts > STALE_AFTER:
                return None
            return round(reading.power, 3)  # 資料庫是 real（4 bytes），去掉轉成 float 後多出來的尾數

        hour_ends = [*hours[1:], now]
        day_ends = [*days[1:], now]

        room_usage = sorted(
            (
                RoomUsage(
                    room_id=r.id, room_name=r.name,
                    tenant_name=r.current_occupancy.user.name if r.current_occupancy else None,
                    meter_serial_no=r.meter.serial_no, meter_status=r.meter.status,
                    power_kw=live_power(r.meter), this_month_kwh=usage(month, now, {r.meter.id}),
                )
                for r in rooms if r.meter is not None
            ),
            key=lambda u: (-u.this_month_kwh, u.room_name),
        )

        alerts = []
        for m in meters:
            if m.room is None:
                continue
            reading = latest.get(m.id)
            if reading is None:
                reason = "no_data"
            elif m.status != "online":
                reason = "offline"
            elif now - reading.ts > STALE_AFTER:
                reason = "stale"
            else:
                continue
            alerts.append(MeterAlert(meter_id=m.id, serial_no=m.serial_no, room_name=m.room.name,
                                     reason=reason, last_seen_at=m.last_seen_at))

        return DashboardOut(
            generated_at=now,
            timezone=str(self.tz),
            rooms_total=len(rooms),
            rooms_occupied=sum(r.current_occupancy is not None for r in rooms),
            tenants_active=len({r.current_occupancy.user_id for r in rooms if r.current_occupancy}),
            meters_total=len(meters),
            meters_online=sum(m.status == "online" for m in meters),
            meters_offline=sum(m.status == "offline" for m in meters),
            meters_unassigned=sum(m.room is None for m in meters),
            power_kw=round(sum(p for m in meters if (p := live_power(m)) is not None), 3),
            energy=EnergySummary(
                today=usage(today, now), yesterday=usage(yesterday, today),
                this_month=usage(month, now), last_month=usage(last_month, month),
            ),
            hourly=[HourlyUsage(start=s, kwh=usage(s, e)) for s, e in zip(hours, hour_ends, strict=True)],
            daily=[DailyUsage(date=s.date(), kwh=usage(s, e)) for s, e in zip(days, day_ends, strict=True)],
            room_usage=room_usage,
            alerts=alerts,
        )
