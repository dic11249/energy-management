"""登入、目前使用者與權限檢查的測試。"""

import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AdminUser
from app.core.exceptions import BadRequestError, ConflictError
from app.core.handlers import register_exception_handlers
from app.core.response import ok
from app.core.security import create_access_token, verify_password
from app.db import get_db
from app.main import app as main_app
from app.models import User
from app.repositories import UserRepository
from app.services import UserService

pytestmark = pytest.mark.anyio

# 測試連的是本機開發資料庫，裡面可能已有真實帳號；email 加上隨機字串避免撞到既有資料
UID = uuid.uuid4().hex[:8]
ADMIN_EMAIL = f"admin-{UID}@example.test"
MEMBER_EMAIL = f"Alice-{UID}@Example.test"  # 大小寫混合，用來測試 email 不分大小寫

# 只用於測試的密碼，資料在每個測試結束時回滾
ADMIN_PASSWORD = "admin-test-pass-1"
MEMBER_PASSWORD = "member-test-pass-1"


def _email(prefix: str) -> str:
    return f"{prefix}-{UID}@example.test"


@pytest.fixture
def user_service(db: AsyncSession) -> UserService:
    return UserService(db, UserRepository(db))


@pytest.fixture
async def admin(user_service: UserService) -> User:
    return await user_service.create_user(email=ADMIN_EMAIL, name="Admin",
                                          password=ADMIN_PASSWORD, role="admin")


@pytest.fixture
async def member(user_service: UserService) -> User:
    return await user_service.create_user(email=MEMBER_EMAIL, name="Alice",
                                          password=MEMBER_PASSWORD)


async def _login(client: AsyncClient, username: str, password: str):
    # OAuth2 密碼流程使用表單格式，不是 JSON
    return await client.post("/auth/token", data={"username": username, "password": password})


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------- 登入 ----------

async def test_login_returns_oauth2_token(client, admin):
    res = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    body = res.json()
    assert res.status_code == 200
    # 依 OAuth2 規範回傳，不包統一回應格式
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 3600


async def test_login_email_is_case_insensitive(client, member):
    assert (await _login(client, f"  {MEMBER_EMAIL.upper()} ", MEMBER_PASSWORD)).status_code == 200


@pytest.mark.parametrize(
    ("username", "password"),
    [(ADMIN_EMAIL, "wrong-password"), (_email("nobody"), ADMIN_PASSWORD)],
    ids=["wrong-password", "unknown-email"],
)
async def test_login_failure_does_not_reveal_which_part_is_wrong(client, admin, username, password):
    res = await _login(client, username, password)
    assert res.status_code == 401
    assert res.json()["message"] == "帳號或密碼錯誤"
    assert res.headers["www-authenticate"] == "Bearer"


async def test_login_inactive_user(client, db, member):
    member.is_active = False
    await db.flush()
    res = await _login(client, MEMBER_EMAIL, MEMBER_PASSWORD)
    assert res.status_code == 403
    assert res.json()["message"] == "帳號已停用"


async def test_login_missing_fields_uses_envelope(client):
    res = await client.post("/auth/token", data={"username": "a@example.com"})
    assert res.status_code == 422
    assert [e["field"] for e in res.json()["errors"]] == ["body.password"]


# ---------- 目前使用者 ----------

async def test_me_returns_current_user(client, member):
    token = (await _login(client, MEMBER_EMAIL, MEMBER_PASSWORD)).json()["access_token"]
    body = (await client.get("/auth/me", headers=_auth(token))).json()
    assert body["success"] is True
    assert body["data"] == {
        "id": member.id, "email": MEMBER_EMAIL, "name": "Alice",
        "phone": None, "role": "member", "is_active": True,
    }
    assert "password_hash" not in body["data"]


async def test_me_without_token(client):
    res = await client.get("/auth/me")
    assert res.status_code == 401
    assert res.json()["message"] == "請先登入"
    assert res.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda user: "not-a-jwt",
        lambda user: create_access_token(user.id, expires_delta=timedelta(minutes=-1)),  # 已過期
        lambda user: create_access_token(999_999_999),  # 使用者不存在
        lambda user: create_access_token(user.id)[:-2] + "xx",  # 簽章被竄改
    ],
    ids=["garbage", "expired", "unknown-user", "tampered"],
)
async def test_me_with_invalid_token(client, member, token_factory):
    res = await client.get("/auth/me", headers=_auth(token_factory(member)))
    assert res.status_code == 401
    assert res.json()["message"] == "登入資訊無效或已過期，請重新登入"


async def test_me_after_user_deactivated(client, db, member):
    """token 還沒過期，但帳號被停用後立即失效。"""
    token = create_access_token(member.id)
    member.is_active = False
    await db.flush()
    res = await client.get("/auth/me", headers=_auth(token))
    assert res.status_code == 403


# ---------- 角色權限 ----------

@pytest.fixture
async def admin_client(db: AsyncSession):
    """掛一個只允許 admin 的路由來測試 require_admin。"""
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/admin-only")
    async def admin_only(user: AdminUser):
        return ok({"id": user.id})

    app.dependency_overrides[get_db] = lambda: db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_admin_only_route(admin_client, admin, member):
    res = await admin_client.get("/admin-only", headers=_auth(create_access_token(admin.id)))
    assert res.status_code == 200
    res = await admin_client.get("/admin-only", headers=_auth(create_access_token(member.id)))
    assert res.status_code == 403
    assert res.json()["message"] == "需要管理者權限"


# ---------- 建立使用者（UserService，CLI 也使用） ----------

async def test_create_user_hashes_password(admin):
    assert admin.password_hash != ADMIN_PASSWORD
    assert await verify_password(ADMIN_PASSWORD, admin.password_hash)


async def test_create_user_rejects_duplicate_email_case_insensitive(user_service, member):
    with pytest.raises(ConflictError, match="已被使用"):
        await user_service.create_user(email=MEMBER_EMAIL.upper(), name="A2", password="another-pass-1")


async def test_create_user_rejects_short_password(user_service):
    with pytest.raises(BadRequestError, match="至少"):
        await user_service.create_user(email=_email("short"), name="S", password="short")


async def test_create_user_rejects_invalid_role(user_service):
    with pytest.raises(BadRequestError, match="角色"):
        await user_service.create_user(email=_email("role"), name="R", password="valid-pass-1",
                                       role="owner")


# ---------- Swagger ----------

def test_swagger_authorize_uses_token_endpoint():
    schema = main_app.openapi()
    scheme = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert scheme["flows"]["password"]["tokenUrl"] == "/auth/token"
    assert "security" in schema["paths"]["/auth/me"]["get"]
