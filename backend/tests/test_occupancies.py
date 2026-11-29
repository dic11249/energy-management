"""遷入遷出 API 的整合測試（需要 PostgreSQL；每個測試結束時回滾）。"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Room, User
from app.repositories import UserRepository
from app.services import UserService

pytestmark = pytest.mark.anyio

UID = uuid.uuid4().hex[:6]
NOW = datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


async def _user(db: AsyncSession, name: str, role: str = "member") -> User:
    service = UserService(db, UserRepository(db))
    return await service.create_user(email=f"{name}-{uuid.uuid4().hex[:8]}@example.test",
                                     name=name, password="occupancy-test-pass", role=role)


async def _room(db: AsyncSession, name: str) -> Room:
    room = Room(name=f"O{UID}-{name}", monthly_rent=5000)
    db.add(room)
    await db.flush()
    return room


@pytest.fixture
async def admin_client(client: AsyncClient, db: AsyncSession) -> AsyncClient:
    admin = await _user(db, "admin", "admin")
    client.headers["Authorization"] = f"Bearer {create_access_token(admin.id)}"
    return client


async def _move_in(client: AsyncClient, room: Room, user: User, **extra):
    return await client.post("/occupancies", json={"room_id": room.id, "user_id": user.id, **extra})


async def _move_out(client: AsyncClient, occupancy_id: int, **extra):
    return await client.post(f"/occupancies/{occupancy_id}/move-out", json=extra)


# ---------- 權限 ----------

async def test_requires_login(client):
    assert (await client.get("/occupancies")).status_code == 401


async def test_member_forbidden(client, db):
    member = await _user(db, "member")
    res = await client.get("/occupancies", headers={"Authorization": f"Bearer {create_access_token(member.id)}"})
    assert res.status_code == 403


# ---------- 遷入 ----------

async def test_move_in_now(admin_client, db):
    room, tenant = await _room(db, "301"), await _user(db, "Alice")
    res = await _move_in(admin_client, room, tenant, note=" 押金已收 ")
    body = res.json()
    assert res.status_code == 201
    assert body["message"] == "已辦理遷入"
    occ = body["data"]
    assert occ["room"] == {"id": room.id, "name": room.name}
    assert occ["user"]["id"] == tenant.id
    assert occ["move_out_at"] is None
    assert occ["note"] == "押金已收"
    # 不帶時間就是現在
    assert abs(datetime.fromisoformat(occ["move_in_at"]) - datetime.now(UTC)) < timedelta(minutes=1)

    # 房間與使用者 API 都會顯示目前入住
    assert (await admin_client.get(f"/rooms/{room.id}")).json()["data"]["current_tenant"]["user_id"] == tenant.id
    assert (await admin_client.get(f"/users/{tenant.id}")).json()["data"]["current_room"]["room_id"] == room.id


async def test_move_in_with_time(admin_client, db):
    room, tenant = await _room(db, "301"), await _user(db, "Alice")
    move_in_at = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    res = await _move_in(admin_client, room, tenant, move_in_at=_iso(move_in_at))
    assert datetime.fromisoformat(res.json()["data"]["move_in_at"]) == move_in_at


async def test_move_in_room_occupied(admin_client, db):
    room = await _room(db, "301")
    alice, bob = await _user(db, "Alice"), await _user(db, "Bob")
    await _move_in(admin_client, room, alice)
    res = await _move_in(admin_client, room, bob)
    assert res.status_code == 409
    assert "Alice" in res.json()["message"]


async def test_move_in_user_already_in_other_room(admin_client, db):
    room_a, room_b = await _room(db, "A"), await _room(db, "B")
    alice = await _user(db, "Alice")
    await _move_in(admin_client, room_a, alice)
    res = await _move_in(admin_client, room_b, alice)
    assert res.status_code == 409
    assert room_a.name in res.json()["message"]


@pytest.mark.parametrize(("case", "message"), [
    ("admin", "只有租客"),
    ("inactive", "已停用"),
    ("future", "不可晚於現在"),
    ("naive", None),  # 沒有時區 → 422
])
async def test_move_in_rejects(admin_client, db, case, message):
    room = await _room(db, "301")
    user = await _user(db, "X", "admin" if case == "admin" else "member")
    extra = {}
    if case == "inactive":
        user.is_active = False
        await db.flush()
    elif case == "future":
        extra["move_in_at"] = _iso(NOW + timedelta(days=1))
    elif case == "naive":
        extra["move_in_at"] = "2026-01-01T10:00:00"

    res = await _move_in(admin_client, room, user, **extra)
    if message is None:
        assert res.status_code == 422
    else:
        assert res.status_code == 400
        assert message in res.json()["message"]


async def test_move_in_not_found(admin_client, db):
    room, user = await _room(db, "301"), await _user(db, "Alice")
    res = await admin_client.post("/occupancies", json={"room_id": 999_999_999, "user_id": user.id})
    assert (res.status_code, res.json()["message"]) == (400, "房間不存在")
    res = await admin_client.post("/occupancies", json={"room_id": room.id, "user_id": 999_999_999})
    assert (res.status_code, res.json()["message"]) == (400, "使用者不存在")


# ---------- 補登歷史紀錄 ----------

async def test_backfill_history(admin_client, db):
    room = await _room(db, "301")
    alice, bob = await _user(db, "Alice"), await _user(db, "Bob")
    # Bob 目前入住；補登 Alice 之前的紀錄不受「房間已有租客」限制
    await _move_in(admin_client, room, bob, move_in_at=_iso(datetime(2026, 6, 1, tzinfo=UTC)))
    res = await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2025, 1, 1, tzinfo=UTC)),
                         move_out_at=_iso(datetime(2026, 6, 1, tzinfo=UTC)))
    assert res.status_code == 201
    assert res.json()["message"] == "已補登入住紀錄"

    # 已停用的帳號也可以補登歷史紀錄
    carol = await _user(db, "Carol")
    carol.is_active = False
    await db.flush()
    res = await _move_in(admin_client, room, carol, move_in_at=_iso(datetime(2024, 1, 1, tzinfo=UTC)),
                         move_out_at=_iso(datetime(2024, 6, 1, tzinfo=UTC)))
    assert res.status_code == 201


async def test_backfill_overlap(admin_client, db):
    room = await _room(db, "301")
    alice, bob = await _user(db, "Alice"), await _user(db, "Bob")
    await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2025, 1, 1, tzinfo=UTC)),
                   move_out_at=_iso(datetime(2025, 6, 1, tzinfo=UTC)))
    res = await _move_in(admin_client, room, bob, move_in_at=_iso(datetime(2025, 5, 1, tzinfo=UTC)),
                         move_out_at=_iso(datetime(2025, 8, 1, tzinfo=UTC)))
    assert res.status_code == 409
    assert "重疊" in res.json()["message"]


async def test_move_in_now_overlaps_history(admin_client, db):
    """目前入住的開始時間落在既有歷史紀錄中也算重疊。"""
    room = await _room(db, "301")
    alice, bob = await _user(db, "Alice"), await _user(db, "Bob")
    await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2025, 1, 1, tzinfo=UTC)),
                   move_out_at=_iso(datetime(2025, 6, 1, tzinfo=UTC)))
    res = await _move_in(admin_client, room, bob, move_in_at=_iso(datetime(2025, 3, 1, tzinfo=UTC)))
    assert res.status_code == 409


async def test_backfill_out_before_in(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    res = await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2025, 6, 1, tzinfo=UTC)),
                         move_out_at=_iso(datetime(2025, 1, 1, tzinfo=UTC)))
    assert res.status_code == 400


# ---------- 遷出 ----------

async def test_move_out(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice, note="押金已收",
                          move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    res = await _move_out(admin_client, occ["id"])
    data = res.json()["data"]
    assert res.status_code == 200
    assert res.json()["message"] == "已辦理遷出"
    assert data["move_out_at"] is not None
    assert data["note"] == "押金已收"  # 沒帶 note 保留原備註
    assert data["user"]["is_active"] is True

    # 房間空出來，其他租客可以遷入；同一刻遷入也可以（期間是 [遷入, 遷出)）
    assert (await admin_client.get(f"/rooms/{room.id}")).json()["data"]["current_tenant"] is None
    bob = await _user(db, "Bob")
    assert (await _move_in(admin_client, room, bob, move_in_at=data["move_out_at"])).status_code == 201


async def test_move_out_with_note_and_deactivate(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    move_out_at = datetime(2026, 3, 31, 12, 0, tzinfo=UTC)
    res = await _move_out(admin_client, occ["id"], move_out_at=_iso(move_out_at), note="合約到期",
                          deactivate_user=True)
    data = res.json()["data"]
    assert datetime.fromisoformat(data["move_out_at"]) == move_out_at
    assert data["note"] == "合約到期"
    assert data["user"]["is_active"] is False


async def test_move_out_twice(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    await _move_out(admin_client, occ["id"])
    res = await _move_out(admin_client, occ["id"])
    assert res.status_code == 409
    assert "已於" in res.json()["message"]


@pytest.mark.parametrize("move_out_at", [datetime(2025, 12, 31, tzinfo=UTC), NOW + timedelta(days=1)],
                         ids=["before-move-in", "future"])
async def test_move_out_invalid_time(admin_client, db, move_out_at):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    assert (await _move_out(admin_client, occ["id"], move_out_at=_iso(move_out_at))).status_code == 400


async def test_move_out_not_found(admin_client):
    assert (await _move_out(admin_client, 999_999_999)).status_code == 404


# ---------- 查詢 ----------

async def test_list_filters(admin_client, db):
    room_a, room_b = await _room(db, "A"), await _room(db, "B")
    alice, bob = await _user(db, "Alice"), await _user(db, "Bob")
    old = (await _move_in(admin_client, room_a, alice, move_in_at=_iso(datetime(2025, 1, 1, tzinfo=UTC)),
                          move_out_at=_iso(datetime(2025, 6, 1, tzinfo=UTC)))).json()["data"]
    cur_a = (await _move_in(admin_client, room_a, bob, move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    cur_b = (await _move_in(admin_client, room_b, alice, move_in_at=_iso(datetime(2026, 2, 1, tzinfo=UTC)))).json()["data"]

    async def ids(**params) -> list[int]:
        return [o["id"] for o in (await admin_client.get("/occupancies", params=params)).json()["data"]]

    assert await ids(room_id=room_a.id) == [cur_a["id"], old["id"]]  # 最新遷入的在前
    assert await ids(user_id=alice.id) == [cur_b["id"], old["id"]]
    assert await ids(user_id=alice.id, current="true") == [cur_b["id"]]
    assert await ids(room_id=room_a.id, current="false") == [old["id"]]


async def test_get_occupancy(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice)).json()["data"]
    res = await admin_client.get(f"/occupancies/{occ['id']}")
    assert res.json()["data"]["user"]["name"] == "Alice"
    assert (await admin_client.get("/occupancies/999999999")).status_code == 404


async def test_room_with_history_cannot_be_deleted(admin_client, db):
    room, alice = await _room(db, "301"), await _user(db, "Alice")
    occ = (await _move_in(admin_client, room, alice, move_in_at=_iso(datetime(2026, 1, 1, tzinfo=UTC)))).json()["data"]
    await _move_out(admin_client, occ["id"])
    assert (await admin_client.delete(f"/rooms/{room.id}")).status_code == 409
    assert (await admin_client.delete(f"/users/{alice.id}")).status_code == 409
