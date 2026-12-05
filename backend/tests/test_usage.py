"""區間用電統計的測試（需要 PostgreSQL；每個測試結束時回滾）。

開發資料庫可能已有其他電表與讀值，所以把「現在」設在 2020 年：
其他電表在這段時間沒有讀值，各區間用電都是 0，不影響這裡的數字。
測試電表從 2020-01-12 0 時起每小時一筆讀值，每小時用 0.5 度。
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError
from app.core.security import create_access_token
from app.models import Meter, MeterReading, Room, RoomOccupancy
from app.repositories import (
    MeterReadingRepository,
    MeterRepository,
    OccupancyRepository,
    RoomRepository,
    UserRepository,
)
from app.services import UsageService, UserService
from app.services.energy import bucket_boundaries

pytestmark = pytest.mark.anyio

TZ = ZoneInfo("Asia/Taipei")
NOW = datetime(2020, 1, 15, 12, 30, tzinfo=TZ)
START = datetime(2020, 1, 12, tzinfo=TZ)
UID = uuid.uuid4().hex[:6].upper()


def _at(day: int, hour: int = 0, minute: int = 0, month: int = 1, year: int = 2020) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=TZ)


async def _room_with_meter(db: AsyncSession, n: str) -> tuple[Room, Meter]:
    room = Room(name=f"U{UID}-{n}", monthly_rent=5000)
    db.add(room)
    await db.flush()
    meter = Meter(serial_no=f"U{UID}-{n}", room_id=room.id)
    db.add(meter)
    await db.flush()
    hours = int((NOW - START).total_seconds() // 3600)
    db.add_all([
        MeterReading(meter_id=meter.id, ts=START + timedelta(hours=h), voltage=220, current=2, power=0.5,
                     power_factor=0.95, frequency=60, energy_total=Decimal(100) + Decimal("0.5") * h)
        for h in range(hours + 1)
    ])
    await db.flush()
    return room, meter


def _service(db: AsyncSession) -> UsageService:
    return UsageService(RoomRepository(db), MeterRepository(db), OccupancyRepository(db),
                        MeterReadingRepository(db), timezone="Asia/Taipei")


# ---------- 切分點 ----------

def test_bucket_boundaries():
    assert bucket_boundaries(_at(15, 10, 30), _at(15, 12, 15), "hour", TZ) == [
        _at(15, 10, 30), _at(15, 11), _at(15, 12), _at(15, 12, 15)]
    assert bucket_boundaries(_at(30, 12, month=12, year=2019), _at(2, 6), "day", TZ) == [
        _at(30, 12, month=12, year=2019), _at(31, month=12, year=2019), _at(1), _at(2), _at(2, 6)]
    assert bucket_boundaries(_at(15, month=11, year=2019), _at(15, 12, 30), "month", TZ) == [
        _at(15, month=11, year=2019), _at(1, month=12, year=2019), _at(1), _at(15, 12, 30)]
    # 頭尾剛好在切分點上時不會多出空的區間
    assert bucket_boundaries(_at(13), _at(15), "day", TZ) == [_at(13), _at(14), _at(15)]


# ---------- 區間用電 ----------

async def test_usage_by_day(db):
    room, meter = await _room_with_meter(db, "1")
    d = await _service(db).get_usage(_at(13), _at(20), granularity="day", room_ids=[room.id], now=NOW)

    assert d.until == NOW  # 晚於現在的結束時間改為現在
    assert [(b.start, b.kwh) for b in d.series] == [(_at(13), 12), (_at(14), 12), (_at(15), 6)]
    assert d.total_kwh == 30
    assert d.meter_count == 1
    assert [(m.meter_serial_no, m.room_name, m.kwh, m.share) for m in d.meters] == [
        (meter.serial_no, room.name, 30, 1)]


async def test_usage_by_hour_with_partial_buckets(db):
    room, _ = await _room_with_meter(db, "1")
    d = await _service(db).get_usage(_at(15, 10, 30), _at(15, 12, 15), granularity="hour",
                                     room_ids=[room.id], now=NOW)
    # 10:30 的度數取 10:00 那筆；12:15 取 12:00 那筆
    assert [b.kwh for b in d.series] == [0.5, 0.5, 0]


async def test_usage_by_month_and_meter_starting_later(db):
    room, _ = await _room_with_meter(db, "1")
    d = await _service(db).get_usage(_at(20, month=12, year=2019), NOW, granularity="month",
                                     room_ids=[room.id], now=NOW)
    # 12 月還沒有讀值，1 月從第一筆讀值算起
    assert [(b.start, b.kwh) for b in d.series] == [(_at(20, month=12, year=2019), 0), (_at(1), 42)]


async def test_usage_room_filter_and_share(db):
    room1, m1 = await _room_with_meter(db, "1")
    room2, m2 = await _room_with_meter(db, "2")
    svc = _service(db)

    both = await svc.get_usage(_at(15), NOW, room_ids=[room1.id, room2.id], now=NOW)
    assert both.total_kwh == 12
    assert {m.meter_serial_no: m.share for m in both.meters} == {m1.serial_no: 0.5, m2.serial_no: 0.5}

    only1 = await svc.get_usage(_at(15), NOW, room_ids=[room1.id], now=NOW)
    assert [m.meter_serial_no for m in only1.meters] == [m1.serial_no]

    # 沒帶房間時包含全部電表；其他電表在 2020 年沒有讀值，用電為 0
    everything = await svc.get_usage(_at(15), NOW, now=NOW)
    assert everything.total_kwh == 12
    assert everything.meter_count >= 2


@pytest.mark.parametrize(("since", "until", "granularity", "message"), [
    (_at(15), _at(15), "day", "早於結束時間"),
    (_at(16), _at(17), "day", "不能晚於現在"),
    (_at(1, month=11, year=2019), _at(15), "hour", "太多段"),
])
async def test_usage_invalid_range(db, since, until, granularity, message):
    with pytest.raises(BadRequestError, match=message):
        await _service(db).get_usage(since, until, granularity=granularity, now=NOW)


# ---------- 租客入住期間 ----------

async def test_occupancy_usage(db):
    room, meter = await _room_with_meter(db, "1")
    users = UserService(db, UserRepository(db))
    alice = await users.create_user(email=f"alice-{UID.lower()}@example.test", name="Alice",
                                    password="usage-test-pass", role="member")
    bob = await users.create_user(email=f"bob-{UID.lower()}@example.test", name="Bob",
                                  password="usage-test-pass", role="member")
    db.add_all([
        RoomOccupancy(room_id=room.id, user_id=alice.id, move_in_at=_at(10), move_out_at=_at(14, 12)),
        RoomOccupancy(room_id=room.id, user_id=bob.id, move_in_at=_at(14, 12)),
    ])
    await db.flush()

    rows = await _service(db).get_occupancy_usage(_at(13), _at(31), room_ids=[room.id], now=NOW)
    # Alice：查詢開始（13 日）到遷出；Bob：遷入到現在
    assert [(r.tenant_name, r.start, r.end, r.kwh) for r in rows] == [
        ("Alice", _at(13), _at(14, 12), 18),
        ("Bob", _at(14, 12), NOW, 12),
    ]
    assert rows[0].meter_serial_no == meter.serial_no

    only_bob = await _service(db).get_occupancy_usage(_at(1), _at(31), user_id=bob.id, now=NOW)
    assert [r.tenant_name for r in only_bob] == ["Bob"]
    # 查詢區間在 Alice 遷出之後：只有 Bob
    later = await _service(db).get_occupancy_usage(_at(15), _at(31), room_ids=[room.id], now=NOW)
    assert [r.tenant_name for r in later] == ["Bob"]


# ---------- API ----------

async def test_usage_api(client: AsyncClient, db):
    room1, _ = await _room_with_meter(db, "1")
    room2, _ = await _room_with_meter(db, "2")
    users = UserService(db, UserRepository(db))
    admin = await users.create_user(email=f"a-{UID.lower()}@example.test", name="a",
                                    password="usage-test-pass", role="admin")
    member = await users.create_user(email=f"m-{UID.lower()}@example.test", name="m",
                                     password="usage-test-pass", role="member")
    params = {"since": _at(13).isoformat(), "until": _at(15).isoformat(), "granularity": "day"}

    res = await client.get("/usage", params=params,
                           headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403

    client.headers["Authorization"] = f"Bearer {create_access_token(admin.id)}"
    res = await client.get("/usage", params={**params, "room_id": [room1.id, room2.id]})
    body = res.json()["data"]
    assert res.status_code == 200
    assert body["total_kwh"] == 48 and body["meter_count"] == 2
    assert [b["kwh"] for b in body["series"]] == [24, 24]

    assert (await client.get("/usage", params={**params, "since": "2020-01-13T00:00:00"})).status_code == 422
    assert (await client.get("/usage", params={**params, "granularity": "week"})).status_code == 422
    assert (await client.get("/usage", params={**params, "until": params["since"]})).status_code == 400

    res = await client.get("/usage/occupancies", params={"since": params["since"], "until": params["until"]})
    assert res.status_code == 200
