"""電表管理 API 的整合測試（需要 PostgreSQL；每個測試結束時回滾）。"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Meter, MeterReading, Room, User
from app.repositories import UserRepository
from app.services import UserService

pytestmark = pytest.mark.anyio

# 開發資料庫中可能已有電表（例如 MTR-0001），序號加上隨機字串避免衝突
UID = uuid.uuid4().hex[:6].upper()


def _serial(n: str) -> str:
    return f"T{UID}-{n}"


async def _user(db: AsyncSession, role: str) -> User:
    service = UserService(db, UserRepository(db))
    return await service.create_user(email=f"{role}-{uuid.uuid4().hex[:8]}@example.test",
                                     name=role, password="meters-test-pass", role=role)


@pytest.fixture
async def admin_client(client: AsyncClient, db: AsyncSession) -> AsyncClient:
    admin = await _user(db, "admin")
    client.headers["Authorization"] = f"Bearer {create_access_token(admin.id)}"
    return client


async def _room(db: AsyncSession, name: str) -> Room:
    room = Room(name=f"M{UID}-{name}", monthly_rent=5000)
    db.add(room)
    await db.flush()
    return room


async def _create(client: AsyncClient, serial: str, **extra):
    return await client.post("/meters", json={"serial_no": serial, **extra})


# ---------- 權限 ----------

async def test_requires_login(client):
    assert (await client.get("/meters")).status_code == 401


async def test_member_forbidden(client, db):
    member = await _user(db, "member")
    res = await client.get("/meters", headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403


# ---------- 新增 ----------

async def test_create_unassigned(admin_client):
    res = await _create(admin_client, f"  {_serial('0001')} ", name=" 一樓 ")
    body = res.json()
    assert res.status_code == 201
    assert body["message"] == "電表已新增"
    meter = body["data"]
    assert meter["serial_no"] == _serial("0001")
    assert meter["name"] == "一樓"
    assert meter["room"] is None
    assert meter["status"] == "unknown"
    assert meter["last_seen_at"] is None


async def test_create_assigned(admin_client, db):
    room = await _room(db, "301")
    res = await _create(admin_client, _serial("0001"), room_id=room.id)
    assert res.status_code == 201
    assert res.json()["data"]["room"] == {"id": room.id, "name": room.name}


async def test_create_duplicate_serial(admin_client):
    await _create(admin_client, _serial("0001"))
    res = await _create(admin_client, _serial("0001"))
    assert res.status_code == 409
    assert "已存在" in res.json()["message"]


async def test_create_room_not_found(admin_client):
    res = await _create(admin_client, _serial("0001"), room_id=999_999_999)
    assert res.status_code == 400
    assert res.json()["message"] == "房間不存在"


async def test_create_room_already_has_meter(admin_client, db):
    room = await _room(db, "301")
    await _create(admin_client, _serial("0001"), room_id=room.id)
    res = await _create(admin_client, _serial("0002"), room_id=room.id)
    assert res.status_code == 409
    assert _serial("0001") in res.json()["message"]


@pytest.mark.parametrize("serial", ["", "   ", "MTR/0001", "MTR+1", "MTR 01", "#"],
                         ids=["empty", "blank", "slash", "plus", "space", "hash"])
async def test_create_invalid_serial(admin_client, serial):
    # 序號會用在 MQTT topic，不可含 / + # 與空白
    assert (await _create(admin_client, serial)).status_code == 422


# ---------- 查詢 ----------

async def test_list_filters(admin_client, db):
    room = await _room(db, "301")
    await _create(admin_client, _serial("0002"))
    await _create(admin_client, _serial("0001"), room_id=room.id)
    offline = Meter(serial_no=_serial("0003"), status="offline")
    db.add(offline)
    await db.flush()

    async def serials(**params) -> list[str]:
        res = await admin_client.get("/meters", params={"q": f"T{UID}", **params})
        return [m["serial_no"] for m in res.json()["data"]]

    assert await serials() == [_serial("0001"), _serial("0002"), _serial("0003")]  # 依序號排序
    assert await serials(assigned="true") == [_serial("0001")]
    assert await serials(assigned="false") == [_serial("0002"), _serial("0003")]
    assert await serials(status="offline") == [_serial("0003")]
    # 也比對房間名稱（不分大小寫）
    res = await admin_client.get("/meters", params={"q": room.name.lower()})
    assert [m["serial_no"] for m in res.json()["data"]] == [_serial("0001")]


async def test_get_not_found(admin_client):
    assert (await admin_client.get("/meters/999999999")).status_code == 404


async def test_room_api_shows_meter(admin_client, db):
    room = await _room(db, "301")
    await _create(admin_client, _serial("0001"), room_id=room.id)
    data = (await admin_client.get(f"/rooms/{room.id}")).json()["data"]
    assert data["meter"]["serial_no"] == _serial("0001")


# ---------- 修改與分配 ----------

async def test_update_meter(admin_client):
    meter = (await _create(admin_client, _serial("0001"), name="舊名稱")).json()["data"]
    res = await admin_client.patch(f"/meters/{meter['id']}", json={"serial_no": _serial("0009")})
    updated = res.json()["data"]
    assert res.status_code == 200
    assert updated["serial_no"] == _serial("0009")
    assert updated["name"] == "舊名稱"  # 沒帶的欄位不變

    res = await admin_client.patch(f"/meters/{meter['id']}", json={"name": "", "serial_no": None})
    assert res.json()["data"]["name"] is None
    assert res.json()["data"]["serial_no"] == _serial("0009")


async def test_assign_move_and_unassign(admin_client, db):
    room_a = await _room(db, "A")
    room_b = await _room(db, "B")
    meter = (await _create(admin_client, _serial("0001"))).json()["data"]
    url = f"/meters/{meter['id']}"

    res = await admin_client.patch(url, json={"room_id": room_a.id})
    assert res.json()["data"]["room"]["id"] == room_a.id

    # 移到另一間房間
    res = await admin_client.patch(url, json={"room_id": room_b.id})
    assert res.json()["data"]["room"]["id"] == room_b.id
    assert (await admin_client.get(f"/rooms/{room_a.id}")).json()["data"]["meter"] is None

    # 同一間房間重新指定不算衝突
    assert (await admin_client.patch(url, json={"room_id": room_b.id})).status_code == 200

    # 改為未分配
    res = await admin_client.patch(url, json={"room_id": None})
    assert res.json()["data"]["room"] is None


async def test_assign_room_taken(admin_client, db):
    room = await _room(db, "301")
    await _create(admin_client, _serial("0001"), room_id=room.id)
    meter = (await _create(admin_client, _serial("0002"))).json()["data"]
    res = await admin_client.patch(f"/meters/{meter['id']}", json={"room_id": room.id})
    assert res.status_code == 409


async def test_update_duplicate_serial(admin_client):
    await _create(admin_client, _serial("0001"))
    meter = (await _create(admin_client, _serial("0002"))).json()["data"]
    res = await admin_client.patch(f"/meters/{meter['id']}", json={"serial_no": _serial("0001")})
    assert res.status_code == 409


async def test_status_not_editable(admin_client):
    meter = (await _create(admin_client, _serial("0001"))).json()["data"]
    res = await admin_client.patch(f"/meters/{meter['id']}", json={"status": "online"})
    assert res.status_code == 200
    assert res.json()["data"]["status"] == "unknown"  # 未知欄位會被忽略


# ---------- 刪除 ----------

async def test_delete_meter(admin_client, db):
    room = await _room(db, "301")
    meter = (await _create(admin_client, _serial("0001"), room_id=room.id)).json()["data"]
    res = await admin_client.delete(f"/meters/{meter['id']}")
    assert res.status_code == 200
    assert res.json()["message"] == "電表已刪除"
    assert (await admin_client.get(f"/meters/{meter['id']}")).status_code == 404
    assert (await admin_client.get(f"/rooms/{room.id}")).json()["data"]["meter"] is None


async def test_delete_meter_with_readings(admin_client, db):
    meter = (await _create(admin_client, _serial("0001"))).json()["data"]
    db.add(MeterReading(meter_id=meter["id"], ts=datetime(2026, 11, 1, tzinfo=UTC), voltage=220,
                        current=1, power=0.2, power_factor=0.95, frequency=60,
                        energy_total=Decimal("100.000")))
    await db.flush()
    res = await admin_client.delete(f"/meters/{meter['id']}")
    assert res.status_code == 409
    assert "用電紀錄" in res.json()["message"]


async def test_delete_not_found(admin_client):
    assert (await admin_client.delete("/meters/999999999")).status_code == 404
