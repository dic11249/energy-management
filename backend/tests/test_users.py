"""使用者管理 API 的整合測試（需要 PostgreSQL；每個測試結束時回滾）。"""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, verify_password
from app.models import Room, RoomOccupancy, User
from app.repositories import UserRepository
from app.services import UserService

pytestmark = pytest.mark.anyio

# 開發資料庫中可能已有使用者，email 加上隨機字串避免衝突。
# API 的 EmailStr 不接受 .test 等保留網域，所以用 example.com
UID = uuid.uuid4().hex[:8]
PASSWORD = "users-test-pass-1"


def _email(prefix: str) -> str:
    return f"{prefix}-{UID}@example.com"


async def _user(db: AsyncSession, prefix: str, role: str = "member") -> User:
    service = UserService(db, UserRepository(db))
    return await service.create_user(email=_email(prefix), name=f"{prefix} user",
                                     password=PASSWORD, role=role)


@pytest.fixture
async def admin(db: AsyncSession) -> User:
    return await _user(db, "admin", "admin")


@pytest.fixture
async def admin_client(client: AsyncClient, admin: User) -> AsyncClient:
    client.headers["Authorization"] = f"Bearer {create_access_token(admin.id)}"
    return client


async def _create(client: AsyncClient, prefix: str, **extra):
    payload = {"email": _email(prefix), "name": f"{prefix} user", "password": PASSWORD, **extra}
    return await client.post("/users", json=payload)


# ---------- 權限 ----------

async def test_requires_login(client):
    assert (await client.get("/users")).status_code == 401


async def test_member_forbidden(client, db):
    member = await _user(db, "member")
    res = await client.get("/users", headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403


# ---------- 新增 ----------

async def test_create_user(admin_client, db):
    res = await _create(admin_client, "alice", name="  Alice  ", phone=" 0912-345-678 ")
    body = res.json()
    assert res.status_code == 201
    assert body["message"] == "使用者已新增"
    user = body["data"]
    assert user["email"] == _email("alice")
    assert user["name"] == "Alice"
    assert user["phone"] == "0912-345-678"
    assert user["role"] == "member"  # 預設角色
    assert user["is_active"] is True
    assert user["current_room"] is None
    assert "password" not in user and "password_hash" not in user

    saved = await db.get(User, user["id"])
    assert await verify_password(PASSWORD, saved.password_hash)


async def test_create_duplicate_email_case_insensitive(admin_client):
    await _create(admin_client, "alice")
    res = await admin_client.post("/users", json={
        "email": _email("alice").upper(), "name": "A2", "password": PASSWORD,
    })
    assert res.status_code == 409


async def test_create_short_password(admin_client):
    res = await _create(admin_client, "short", password="short")
    assert res.status_code == 400
    assert "至少" in res.json()["message"]


@pytest.mark.parametrize("extra", [
    {"email": "not-an-email"},
    {"name": "  "},
    {"role": "owner"},
], ids=["bad-email", "blank-name", "bad-role"])
async def test_create_validation(admin_client, extra):
    assert (await _create(admin_client, "v", **extra)).status_code == 422


# ---------- 查詢 ----------

async def test_list_filters(admin_client, admin):
    await _create(admin_client, "bob", phone="0911000111")
    inactive = (await _create(admin_client, "carol")).json()["data"]
    await admin_client.patch(f"/users/{inactive['id']}", json={"is_active": False})

    async def emails(**params) -> list[str]:
        res = await admin_client.get("/users", params={"q": UID, **params})
        return [u["email"] for u in res.json()["data"]]

    # 依建立順序
    assert await emails() == [admin.email, _email("bob"), _email("carol")]
    assert await emails(role="admin") == [admin.email]
    assert await emails(is_active="false") == [_email("carol")]
    assert await emails(role="member", is_active="true") == [_email("bob")]
    # 也比對電話與姓名
    res = await admin_client.get("/users", params={"q": "0911000111"})
    assert [u["email"] for u in res.json()["data"]] == [_email("bob")]
    assert await emails(q="carol user") == [_email("carol")]


async def test_get_not_found(admin_client):
    assert (await admin_client.get("/users/999999999")).status_code == 404


async def test_includes_current_room(admin_client, db):
    tenant = await _user(db, "tenant")
    room = Room(name=f"U{UID}", monthly_rent=6000)
    db.add(room)
    await db.flush()
    move_in = datetime(2026, 3, 1, tzinfo=UTC)
    db.add(RoomOccupancy(room_id=room.id, user_id=tenant.id, move_in_at=move_in))
    await db.flush()

    data = (await admin_client.get(f"/users/{tenant.id}")).json()["data"]
    assert data["current_room"]["room_id"] == room.id
    assert data["current_room"]["name"] == room.name
    assert datetime.fromisoformat(data["current_room"]["move_in_at"]) == move_in


# ---------- 修改 ----------

async def test_update_user(admin_client):
    user = (await _create(admin_client, "dave", phone="0900")).json()["data"]
    res = await admin_client.patch(f"/users/{user['id']}", json={"name": "Dave", "role": "admin"})
    updated = res.json()["data"]
    assert res.status_code == 200
    assert (updated["name"], updated["role"]) == ("Dave", "admin")
    assert updated["phone"] == "0900"  # 沒帶的欄位不變

    # phone 空字串清空；必填欄位傳 null 不修改
    res = await admin_client.patch(f"/users/{user['id']}", json={"phone": "", "name": None})
    assert res.json()["data"]["phone"] is None
    assert res.json()["data"]["name"] == "Dave"


async def test_update_duplicate_email(admin_client):
    await _create(admin_client, "erin")
    user = (await _create(admin_client, "frank")).json()["data"]
    res = await admin_client.patch(f"/users/{user['id']}", json={"email": _email("ERIN")})
    assert res.status_code == 409


async def test_update_own_email_same_value_allowed(admin_client, admin):
    res = await admin_client.patch(f"/users/{admin.id}", json={"email": admin.email, "name": "Boss"})
    assert res.status_code == 200
    assert res.json()["data"]["name"] == "Boss"


@pytest.mark.parametrize(("payload", "message"), [
    ({"is_active": False}, "不能停用自己"),
    ({"role": "member"}, "不能變更自己的角色"),
])
async def test_cannot_lock_out_self(admin_client, admin, payload, message):
    res = await admin_client.patch(f"/users/{admin.id}", json=payload)
    assert res.status_code == 400
    assert message in res.json()["message"]


async def test_deactivated_user_cannot_use_token(admin_client, client, db):
    user = await _user(db, "gina")
    token = create_access_token(user.id)
    await admin_client.patch(f"/users/{user.id}", json={"is_active": False})
    res = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403


# ---------- 重設密碼 ----------

async def test_reset_password(admin_client, db):
    user = await _user(db, "henry")
    res = await admin_client.put(f"/users/{user.id}/password", json={"password": "brand-new-pass"})
    assert res.status_code == 200
    assert res.json()["message"] == "密碼已重設"
    await db.refresh(user)
    assert await verify_password("brand-new-pass", user.password_hash)


async def test_reset_password_too_short(admin_client, db):
    user = await _user(db, "ivy")
    assert (await admin_client.put(f"/users/{user.id}/password", json={"password": "123"})).status_code == 400


async def test_reset_password_not_found(admin_client):
    res = await admin_client.put("/users/999999999/password", json={"password": "long-enough-1"})
    assert res.status_code == 404


# ---------- 刪除 ----------

async def test_delete_user(admin_client, db):
    user = await _user(db, "jack")
    res = await admin_client.delete(f"/users/{user.id}")
    assert res.status_code == 200
    assert res.json()["message"] == "使用者已刪除"
    assert (await admin_client.get(f"/users/{user.id}")).status_code == 404


async def test_cannot_delete_self(admin_client, admin):
    res = await admin_client.delete(f"/users/{admin.id}")
    assert res.status_code == 400
    assert "自己" in res.json()["message"]


async def test_delete_user_with_occupancy(admin_client, db):
    tenant = await _user(db, "kate")
    room = Room(name=f"U{UID}", monthly_rent=6000)
    db.add(room)
    await db.flush()
    db.add(RoomOccupancy(room_id=room.id, user_id=tenant.id, move_in_at=datetime(2025, 1, 1, tzinfo=UTC),
                         move_out_at=datetime(2025, 6, 1, tzinfo=UTC)))
    await db.flush()

    res = await admin_client.delete(f"/users/{tenant.id}")
    assert res.status_code == 409
    assert "停用" in res.json()["message"]


async def test_delete_not_found(admin_client):
    assert (await admin_client.delete("/users/999999999")).status_code == 404
