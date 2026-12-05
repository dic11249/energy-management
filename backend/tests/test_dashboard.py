"""首頁儀表板的測試（需要 PostgreSQL；每個測試結束時回滾）。

開發資料庫可能已有其他電表與讀值，所以把「現在」設在 2020 年：
其他電表在這段時間沒有讀值，各區間用電都是 0，不影響這裡的數字。
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Meter, MeterReading, Room
from app.repositories import MeterReadingRepository, MeterRepository, RoomRepository, UserRepository
from app.services import DashboardService, UserService

pytestmark = pytest.mark.anyio

TZ = ZoneInfo("Asia/Taipei")
NOW = datetime(2020, 1, 15, 12, 30, tzinfo=TZ)
UID = uuid.uuid4().hex[:6].upper()


def _at(day: int, hour: int = 0, minute: int = 0, month: int = 1, year: int = 2020) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=TZ)


async def _meter_in_room(db: AsyncSession, n: str, *, status: str = "unknown") -> Meter:
    room = Room(name=f"D{UID}-{n}", monthly_rent=5000)
    db.add(room)
    await db.flush()
    meter = Meter(serial_no=f"D{UID}-{n}", room_id=room.id, status=status)
    db.add(meter)
    await db.flush()
    return meter


async def _readings(db: AsyncSession, meter: Meter, points: list[tuple[datetime, str]], power: float = 1.2) -> None:
    db.add_all([
        MeterReading(meter_id=meter.id, ts=ts, voltage=220, current=5, power=power, power_factor=0.95,
                     frequency=60, energy_total=Decimal(kwh))
        for ts, kwh in points
    ])
    await db.flush()


def _service(db: AsyncSession) -> DashboardService:
    return DashboardService(RoomRepository(db), MeterRepository(db), MeterReadingRepository(db),
                            timezone="Asia/Taipei")


async def test_energy_usage_by_period(db):
    meter = await _meter_in_room(db, "1", status="online")
    await _readings(db, meter, [
        (_at(1, month=12, year=2019), "50"),
        (_at(1), "80"),  # 本月開始
        (_at(14), "90"),  # 昨天開始
        (_at(15), "95"),  # 今天開始
        (_at(15, 11), "97"),
        (_at(15, 12), "99.5"),
        (NOW, "100"),
    ], power=2.5)

    d = await _service(db).get_dashboard(NOW)

    assert (d.energy.last_month, d.energy.this_month, d.energy.yesterday, d.energy.today) == (30, 20, 5, 5)
    # 最近 24 小時：最後一格是目前這個小時（12:00 ~ 12:30）
    assert len(d.hourly) == 24
    assert d.hourly[-1].start == _at(15, 12) and d.hourly[-1].kwh == 0.5
    assert d.hourly[-2].kwh == 2.5  # 11:00 ~ 12:00
    assert d.hourly[0].start == _at(14, 13)
    assert sum(h.kwh for h in d.hourly) == pytest.approx(10)  # 100 - 昨天 13:00 時的 90
    # 本月每日：1 日到今天
    assert [x.date.day for x in d.daily] == list(range(1, 16))
    assert d.daily[13].kwh == 5 and d.daily[14].kwh == 5
    assert sum(x.kwh for x in d.daily) == pytest.approx(20)

    usage = next(u for u in d.room_usage if u.meter_serial_no == meter.serial_no)
    assert (usage.this_month_kwh, usage.power_kw, usage.tenant_name) == (20, 2.5, None)
    assert d.power_kw >= 2.5


async def test_reset_counts_as_zero_and_meter_starting_mid_period(db):
    reset = await _meter_in_room(db, "R")
    # 度數倒退（電表重設）的區間以 0 計，不會變成負數
    await _readings(db, reset, [(_at(15, 1), "500"), (_at(15, 2), "10"), (_at(15, 3), "12")])
    late = await _meter_in_room(db, "L")
    # 今天 9 點才開始回報的電表：第一筆之前沒有讀值，也算得到今天的用電
    await _readings(db, late, [(_at(15, 9), "1000"), (_at(15, 12), "1003")])

    d = await _service(db).get_dashboard(NOW)

    assert d.energy.today == 3
    usage = {u.meter_serial_no: u.this_month_kwh for u in d.room_usage}
    assert (usage[reset.serial_no], usage[late.serial_no]) == (0, 3)
    # 依本月用電由多到少
    kwh = [u.this_month_kwh for u in d.room_usage]
    assert kwh == sorted(kwh, reverse=True)


async def test_alerts_and_power(db):
    ok_meter = await _meter_in_room(db, "OK", status="online")
    await _readings(db, ok_meter, [(NOW - timedelta(seconds=5), "1")])
    stale = await _meter_in_room(db, "ST", status="online")
    await _readings(db, stale, [(NOW - timedelta(minutes=5), "1")])
    offline = await _meter_in_room(db, "OFF", status="offline")
    await _readings(db, offline, [(NOW - timedelta(seconds=5), "1")])
    no_data = await _meter_in_room(db, "ND")

    d = await _service(db).get_dashboard(NOW)

    alerts = {a.serial_no: a.reason for a in d.alerts if a.serial_no.startswith(f"D{UID}")}
    assert alerts == {stale.serial_no: "stale", offline.serial_no: "offline", no_data.serial_no: "no_data"}
    power = {u.meter_serial_no: u.power_kw for u in d.room_usage}
    # 只有在線且 60 秒內有讀值的電表算目前功率
    assert power[ok_meter.serial_no] == 1.2
    assert power[stale.serial_no] is None and power[offline.serial_no] is None


async def test_dashboard_api_requires_admin(client: AsyncClient, db):
    users = UserService(db, UserRepository(db))
    member = await users.create_user(email=f"m-{UID.lower()}@example.test", name="m",
                                     password="dashboard-pass-1", role="member")
    admin = await users.create_user(email=f"a-{UID.lower()}@example.test", name="a",
                                    password="dashboard-pass-1", role="admin")

    assert (await client.get("/dashboard")).status_code == 401
    res = await client.get("/dashboard", headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403
    res = await client.get("/dashboard", headers={"Authorization": f"Bearer {create_access_token(admin.id)}"})
    body = res.json()["data"]
    assert res.status_code == 200
    assert body["timezone"] == "Asia/Taipei"
    assert len(body["hourly"]) == 24
