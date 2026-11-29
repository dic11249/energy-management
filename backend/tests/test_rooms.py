"""房間管理 API 的整合測試（需要 PostgreSQL；每個測試結束時回滾）。"""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Meter, Room, RoomOccupancy, User
from app.repositories import UserRepository
from app.services import UserService

pytestmark = pytest.mark.anyio

# 開發資料庫中可能已有房間，名稱加上隨機字串避免衝突
UID = uuid.uuid4().hex[:6]


def _name(n: str) -> str:
    return f"T{UID}-{n}"


async def _user(db: AsyncSession, role: str) -> User:
    service = UserService(db, UserRepository(db))
    return await service.create_user(email=f"{role}-{uuid.uuid4().hex[:8]}@example.test",
                                     name=f"{role} user", password="rooms-test-pass", role=role)


@pytest.fixture
async def admin_client(client: AsyncClient, db: AsyncSession) -> AsyncClient:
    admin = await _user(db, "admin")
    client.headers["Authorization"] = f"Bearer {create_access_token(admin.id)}"
    return client


async def _create(client: AsyncClient, name: str, rent: int = 8000, **extra):
    return await client.post("/rooms", json={"name": name, "monthly_rent": rent, **extra})


# ---------- 權限 ----------

async def test_requires_login(client):
    assert (await client.get("/rooms")).status_code == 401


async def test_member_forbidden(client, db):
    member = await _user(db, "member")
    res = await client.get("/rooms", headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403


# ---------- 新增 ----------

async def test_create_room(admin_client):
    res = await _create(admin_client, f"  {_name('301')}  ", 8500, description=" 有陽台 ")
    body = res.json()
    assert res.status_code == 201
    assert body["message"] == "房間已新增"
    room = body["data"]
    assert room["name"] == _name("301")  # 前後空白會去掉
    assert room["monthly_rent"] == 8500
    assert room["description"] == "有陽台"
    assert room["meter"] is None
    assert room["current_tenant"] is None


async def test_create_duplicate_name(admin_client):
    await _create(admin_client, _name("301"))
    res = await _create(admin_client, _name("301"))
    assert res.status_code == 409
    assert "已存在" in res.json()["message"]


@pytest.mark.parametrize("payload", [
    {"name": "   ", "monthly_rent": 1000},
    {"name": "A", "monthly_rent": -1},
    {"name": "A"},
], ids=["blank-name", "negative-rent", "missing-rent"])
async def test_create_validation(admin_client, payload):
    assert (await admin_client.post("/rooms", json=payload)).status_code == 422


# ---------- 查詢 ----------

async def test_list_and_search(admin_client):
    await _create(admin_client, _name("302"))
    await _create(admin_client, _name("301"), description="邊間")
    await _create(admin_client, _name("401"))

    res = await admin_client.get("/rooms", params={"q": f"T{UID}"})
    assert [r["name"] for r in res.json()["data"]] == [_name("301"), _name("302"), _name("401")]

    res = await admin_client.get("/rooms", params={"q": f"{UID}-3"})
    assert len(res.json()["data"]) == 2

    # 也比對說明
    res = await admin_client.get("/rooms", params={"q": "邊間"})
    assert _name("301") in [r["name"] for r in res.json()["data"]]


async def test_get_not_found(admin_client):
    assert (await admin_client.get("/rooms/999999999")).status_code == 404


async def test_includes_meter_and_current_tenant(admin_client, db):
    room_id = (await _create(admin_client, _name("501"))).json()["data"]["id"]
    tenant = await _user(db, "member")
    db.add(Meter(serial_no=f"MTR-{UID}", room_id=room_id))
    move_in = datetime(2026, 1, 1, tzinfo=UTC)
    # 已遷出的紀錄不算目前租客
    db.add(RoomOccupancy(room_id=room_id, user_id=tenant.id, move_in_at=datetime(2025, 1, 1, tzinfo=UTC),
                         move_out_at=datetime(2025, 6, 1, tzinfo=UTC)))
    db.add(RoomOccupancy(room_id=room_id, user_id=tenant.id, move_in_at=move_in))
    await db.flush()

    room = (await admin_client.get(f"/rooms/{room_id}")).json()["data"]
    assert room["meter"]["serial_no"] == f"MTR-{UID}"
    assert room["meter"]["status"] == "unknown"
    assert room["current_tenant"]["user_id"] == tenant.id
    assert room["current_tenant"]["name"] == tenant.name
    assert datetime.fromisoformat(room["current_tenant"]["move_in_at"]) == move_in


# ---------- 修改 ----------

async def test_update_room(admin_client):
    room = (await _create(admin_client, _name("301"), description="舊說明")).json()["data"]
    res = await admin_client.patch(f"/rooms/{room['id']}", json={"monthly_rent": 9000})
    updated = res.json()["data"]
    assert res.status_code == 200
    assert updated["monthly_rent"] == 9000
    assert updated["name"] == _name("301")  # 沒帶的欄位不變
    assert updated["description"] == "舊說明"

    # description 傳 null 清空；name 傳 null 不修改
    res = await admin_client.patch(f"/rooms/{room['id']}", json={"description": None, "name": None})
    assert res.json()["data"]["description"] is None
    assert res.json()["data"]["name"] == _name("301")


async def test_update_same_name_allowed(admin_client):
    room = (await _create(admin_client, _name("301"))).json()["data"]
    res = await admin_client.patch(f"/rooms/{room['id']}", json={"name": _name("301")})
    assert res.status_code == 200


async def test_update_duplicate_name(admin_client):
    await _create(admin_client, _name("301"))
    room = (await _create(admin_client, _name("302"))).json()["data"]
    res = await admin_client.patch(f"/rooms/{room['id']}", json={"name": _name("301")})
    assert res.status_code == 409


async def test_update_not_found(admin_client):
    assert (await admin_client.patch("/rooms/999999999", json={"monthly_rent": 1})).status_code == 404


# ---------- 刪除 ----------

async def test_delete_room_unassigns_meter(admin_client, db):
    room_id = (await _create(admin_client, _name("301"))).json()["data"]["id"]
    meter = Meter(serial_no=f"MTR-{UID}")
    meter.room_id = room_id
    db.add(meter)
    await db.flush()

    res = await admin_client.delete(f"/rooms/{room_id}")
    assert res.status_code == 200
    assert res.json()["message"] == "房間已刪除"
    assert (await admin_client.get(f"/rooms/{room_id}")).status_code == 404
    # 電表保留，變成未分配
    await db.refresh(meter)
    assert meter.room_id is None


async def test_delete_room_with_occupancy(admin_client, db):
    room_id = (await _create(admin_client, _name("301"))).json()["data"]["id"]
    tenant = await _user(db, "member")
    db.add(RoomOccupancy(room_id=room_id, user_id=tenant.id, move_in_at=datetime(2025, 1, 1, tzinfo=UTC),
                         move_out_at=datetime(2025, 6, 1, tzinfo=UTC)))
    await db.flush()

    res = await admin_client.delete(f"/rooms/{room_id}")
    assert res.status_code == 409
    assert "入住紀錄" in res.json()["message"]
    assert await db.get(Room, room_id) is not None


async def test_delete_not_found(admin_client):
    assert (await admin_client.delete("/rooms/999999999")).status_code == 404
