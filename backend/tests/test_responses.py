"""統一回應格式與 exception handler 的測試。"""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.core.handlers import _pg_error_info, register_exception_handlers
from app.core.response import ApiResponse, ok
from app.main import app as main_app

ENVELOPE_KEYS = {"success", "message", "data", "errors"}


class Item(BaseModel):
    name: str
    price: int


def _integrity_error(sqlstate: str, constraint: str | None, detail: str = "") -> IntegrityError:
    """模擬 asyncpg 經 SQLAlchemy 包裝後的 IntegrityError（只需要 handler 會讀的屬性）：
    sqlstate 在 orig 上，約束名稱與細節在原始的 asyncpg 例外（orig.__cause__）上。"""
    asyncpg_error = SimpleNamespace(sqlstate=sqlstate, constraint_name=constraint, detail=detail)
    orig = SimpleNamespace(sqlstate=sqlstate, __cause__=asyncpg_error)
    return IntegrityError("INSERT ...", {}, orig)


def _build_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/item", response_model=ApiResponse[Item])
    def get_item():
        return ok(Item(name="電表", price=100), message="取得成功")

    @app.post("/item", response_model=ApiResponse[Item])
    def create_item(item: Item):
        return ok(item)

    @app.get("/not-found")
    def not_found():
        raise NotFoundError("找不到房間")

    @app.get("/forbidden")
    def forbidden():
        raise ForbiddenError()

    @app.get("/conflict")
    def conflict():
        raise ConflictError("房間已有租客")

    @app.get("/http-exception")
    def http_exception():
        raise HTTPException(status_code=400, detail="自訂的錯誤說明")

    @app.get("/integrity/{kind}")
    def integrity(kind: str):
        raise {
            "unique": _integrity_error("23505", "users_email_lower_key"),
            "unique-unknown": _integrity_error("23505", "some_other_key"),
            "exclusion": _integrity_error("23P01", "room_occupancies_no_overlap"),
            "fk-delete": _integrity_error(
                "23503", "room_occupancies_user_id_fkey",
                'Key (id)=(1) is still referenced from table "room_occupancies".'),
            "fk-insert": _integrity_error(
                "23503", "meters_room_id_fkey", 'Key (room_id)=(99) is not present in table "rooms".'),
            "check": _integrity_error("23514", "rooms_monthly_rent_check"),
        }[kind]

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    return app


@pytest.fixture(scope="module")
def client() -> TestClient:
    # raise_server_exceptions=False：讓 500 經過 handler 回傳，而不是直接在測試中拋出
    return TestClient(_build_app(), raise_server_exceptions=False)


def test_success_envelope(client):
    body = client.get("/item").json()
    assert body == {
        "success": True, "message": "取得成功",
        "data": {"name": "電表", "price": 100}, "errors": None,
    }


def test_health_endpoint_uses_envelope():
    body = TestClient(main_app).get("/health").json()
    assert body["success"] is True and body["data"] == {"status": "ok", "collector": "disabled"}


@pytest.mark.parametrize(
    ("path", "status", "message"),
    [
        ("/not-found", 404, "找不到房間"),
        ("/forbidden", 403, "沒有權限執行此操作"),
        ("/conflict", 409, "房間已有租客"),
        ("/http-exception", 400, "自訂的錯誤說明"),
        ("/no-such-route", 404, "找不到資源"),
    ],
)
def test_app_and_http_errors(client, path, status, message):
    res = client.get(path)
    body = res.json()
    assert res.status_code == status
    assert set(body) == ENVELOPE_KEYS
    assert (body["success"], body["message"], body["data"]) == (False, message, None)


def test_method_not_allowed(client):
    res = client.delete("/item")
    assert res.status_code == 405
    assert res.json()["message"] == "不支援此 HTTP 方法"
    assert "allow" in res.headers  # 保留框架提供的 Allow header


def test_validation_error_lists_fields(client):
    res = client.post("/item", json={"name": "電表", "price": "很貴"})
    body = res.json()
    assert res.status_code == 422
    assert body["message"] == "請求資料格式錯誤"
    assert [e["field"] for e in body["errors"]] == ["body.price"]


def test_validation_error_missing_body_field(client):
    body = client.post("/item", json={"price": 1}).json()
    assert [e["field"] for e in body["errors"]] == ["body.name"]


@pytest.mark.parametrize(
    ("kind", "status", "message"),
    [
        ("unique", 409, "此 Email 已被使用"),
        ("unique-unknown", 409, "資料已存在或與現有資料衝突"),
        ("exclusion", 409, "此房間在該期間已有租客"),
        ("fk-delete", 409, "仍有關聯資料，無法刪除"),
        ("fk-insert", 400, "關聯的資料不存在"),
        ("check", 400, "資料不符合規則"),
    ],
)
def test_integrity_errors(client, kind, status, message):
    res = client.get(f"/integrity/{kind}")
    body = res.json()
    assert res.status_code == status
    assert (body["success"], body["message"]) == (False, message)


def test_unhandled_error_hides_details(client):
    res = client.get("/boom")
    body = res.json()
    assert res.status_code == 500
    assert body["message"] == "伺服器發生錯誤"
    assert "secret" not in res.text


@pytest.mark.anyio
async def test_real_asyncpg_errors_are_parsed(db):
    """用真正的資料庫錯誤確認 _pg_error_info 能取出 SQLSTATE、約束名稱與細節；資料庫沒開時略過。"""
    room_id = await db.scalar(text("INSERT INTO rooms (name, monthly_rent) VALUES ('__test__', 1) RETURNING id"))
    user_id = await db.scalar(text(
        "INSERT INTO users (email, password_hash, name) VALUES ('__test__@x', 'x', 'T') RETURNING id"))
    await db.execute(text(
        f"INSERT INTO room_occupancies (room_id, user_id, move_in_at) VALUES ({room_id}, {user_id}, now())"))

    cases = [
        ("INSERT INTO rooms (name, monthly_rent) VALUES ('__test__', 1)", "23505", "rooms_name_key", ""),
        ("INSERT INTO meters (serial_no, room_id) VALUES ('__t__', 999999999)",
         "23503", "meters_room_id_fkey", "is not present"),
        (f"DELETE FROM users WHERE id = {user_id}",
         "23503", "room_occupancies_user_id_fkey", "is still referenced"),
        ("INSERT INTO rooms (name, monthly_rent) VALUES ('__test2__', -1)", "23514", "rooms_monthly_rent_check", ""),
    ]
    for sql, sqlstate, constraint, detail_part in cases:
        savepoint = await db.begin_nested()
        with pytest.raises(IntegrityError) as info:
            await db.execute(text(sql))
        await savepoint.rollback()
        got_state, got_constraint, got_detail = _pg_error_info(info.value)
        assert (got_state, got_constraint) == (sqlstate, constraint)
        assert detail_part in got_detail
