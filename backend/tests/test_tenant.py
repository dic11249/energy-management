"""租客專區（GET /me/room）的測試（需要 PostgreSQL；每個測試結束時回滾）。

測試電表從 2020-01-12 0 時起每小時一筆讀值，每小時用 0.5 度；「現在」是 2020-01-15 12 時。
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Meter, MeterReading, Room, RoomOccupancy, User
from app.repositories import MeterReadingRepository, OccupancyRepository, RoomRepository, UserRepository
from app.services import TenantService, UserService

pytestmark = pytest.mark.anyio

TZ = ZoneInfo("Asia/Taipei")
NOW = datetime(2020, 1, 15, 12, tzinfo=TZ)
START = datetime(2020, 1, 12, tzinfo=TZ)
UID = uuid.uuid4().hex[:6].upper()


def _at(day: int, hour: int = 0, month: int = 1, year: int = 2020) -> datetime:
    return datetime(year, month, day, hour, tzinfo=TZ)


async def _tenant(db: AsyncSession, name: str = "t") -> User:
    return await UserService(db, UserRepository(db)).create_user(
        email=f"{name}-{uuid.uuid4().hex[:8]}@example.test", name=name, password="tenant-test-pass", role="member")


async def _room(db: AsyncSession, n: str, *, with_meter: bool = True) -> Room:
    room = Room(name=f"T{UID}-{n}", monthly_rent=6500, description="三樓雅房")
    db.add(room)
    await db.flush()
    if with_meter:
        meter = Meter(serial_no=f"T{UID}-{n}", room_id=room.id, status="online")
        db.add(meter)
        await db.flush()
        hours = int((NOW - START).total_seconds() // 3600)
        db.add_all([
            MeterReading(meter_id=meter.id, ts=START + timedelta(hours=h), voltage=220, current=2, power=0.5,
                         power_factor=0.95, frequency=60, energy_total=Decimal(100) + Decimal("0.5") * h)
            for h in range(hours + 1)
        ])
        await db.flush()
    return room


async def _move_in(db: AsyncSession, room: Room, user: User, move_in: datetime,
                   move_out: datetime | None = None) -> None:
    db.add(RoomOccupancy(room_id=room.id, user_id=user.id, move_in_at=move_in, move_out_at=move_out))
    await db.flush()


def _service(db: AsyncSession) -> TenantService:
    return TenantService(OccupancyRepository(db), RoomRepository(db), MeterReadingRepository(db),
                         timezone="Asia/Taipei", rate=Decimal("5"))


async def test_usage_since_move_in(db):
    room = await _room(db, "1")
    user = await _tenant(db)
    await _move_in(db, room, user, _at(13))

    out = await _service(db).get_my_room(user, NOW)

    assert (out.room.name, out.room.monthly_rent, out.move_in_at) == (room.name, 6500, _at(13))
    assert out.meter.status == "online"
    assert out.meter.latest_reading.energy_total == 142
    u = out.usage
    # 只算入住後：13 日 0 時到現在 60 小時 × 0.5 度
    assert (u.total_kwh, u.this_month_kwh, u.this_month_cost, u.rate) == (30, 30, 150, 5)
    # 月中遷入：本月從遷入算起，推估到 2 月 1 日（19 天）
    assert (u.month_start, u.month_end) == (_at(13), _at(1, month=2))
    assert u.projected_month_kwh == pytest.approx(30 * 19 * 24 / 60, abs=0.001)
    assert u.projected_month_cost == pytest.approx(u.projected_month_kwh * 5, abs=0.01)
    # 今天 0 時到 12 時共 13 段（含目前這個小時，12:00 剛開始所以是 0）
    assert [h.start for h in u.today_hourly] == [_at(15, h) for h in range(13)]
    assert [h.kwh for h in u.today_hourly] == [0.5] * 12 + [0]


async def test_today_hourly_starts_at_move_in(db):
    room = await _room(db, "1")
    user = await _tenant(db)
    # 今天 9:30 遷入：之前的時段為 0；9 時這段從 9:30 算起
    # （測試讀值每小時一筆，9:30 的度數取 9:00 那筆，所以仍是 0.5；實際電表每 5 秒一筆）
    await _move_in(db, room, user, _at(15, 9) + timedelta(minutes=30))

    u = (await _service(db).get_my_room(user, NOW)).usage
    assert [h.kwh for h in u.today_hourly] == [0] * 9 + [0.5, 0.5, 0.5, 0]


async def test_moved_in_last_month(db):
    room = await _room(db, "1")
    user = await _tenant(db)
    await _move_in(db, room, user, _at(20, month=12, year=2019))

    u = (await _service(db).get_my_room(user, NOW)).usage
    # 電表 1/12 才開始有讀值，從第一筆算起
    assert (u.total_kwh, u.this_month_kwh) == (42, 42)
    assert u.month_start == _at(1)
    assert u.projected_month_kwh == pytest.approx(42 * 31 / 14.5, abs=0.001)


async def test_no_projection_right_after_month_start(db):
    room = await _room(db, "1")
    user = await _tenant(db)
    await _move_in(db, room, user, _at(13))

    u = (await _service(db).get_my_room(user, _at(13) + timedelta(minutes=30))).usage
    assert u.projected_month_kwh is None and u.projected_month_cost is None


async def test_room_without_meter(db):
    room = await _room(db, "N", with_meter=False)
    user = await _tenant(db)
    await _move_in(db, room, user, _at(13))

    out = await _service(db).get_my_room(user, NOW)
    assert out.room.name == room.name
    assert out.meter is None and out.usage is None


async def test_not_living_anywhere(db):
    room = await _room(db, "1")
    moved_out = await _tenant(db, "old")
    await _move_in(db, room, moved_out, _at(12), _at(14))
    nobody = await _tenant(db, "new")

    # 遷出後就看不到原本的房間
    for user in (moved_out, nobody):
        out = await _service(db).get_my_room(user, NOW)
        assert (out.room, out.move_in_at, out.meter, out.usage) == (None, None, None, None)


async def test_api(client: AsyncClient, db):
    assert (await client.get("/me/room")).status_code == 401

    room = await _room(db, "1")
    user = await _tenant(db)
    await _move_in(db, room, user, _at(13))
    res = await client.get("/me/room", headers={"Authorization": f"Bearer {create_access_token(user.id)}"})
    body = res.json()["data"]
    assert res.status_code == 200
    assert body["room"]["name"] == room.name
    assert body["meter"]["serial_no"] == f"T{UID}-1"
    # 實際的「現在」是 2026 年，讀值只到 2020 年：累積用電仍是遷入到最後一筆
    assert body["usage"]["total_kwh"] == 30
