"""Service 單元測試：以假的 repository 取代資料庫，不需要 PostgreSQL。

示範 repository 模式的好處：業務規則可以獨立測試，速度快、不依賴資料庫狀態。
"""

from datetime import timedelta

import pytest

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import create_access_token, hash_password
from app.models import User
from app.services import AuthService

pytestmark = pytest.mark.anyio

PASSWORD = "unit-test-pass-1"


class FakeUserRepository:
    """只實作 AuthService 會用到的方法，資料存在記憶體中。"""

    def __init__(self, users: list[User]) -> None:
        self.users = {u.id: u for u in users}

    async def get(self, id_: int) -> User | None:
        return self.users.get(id_)

    async def get_by_email(self, email: str) -> User | None:
        email = email.strip().lower()
        return next((u for u in self.users.values() if u.email.lower() == email), None)


@pytest.fixture
async def auth() -> AuthService:
    hashed = await hash_password(PASSWORD)
    users = [
        User(id=1, email="Alice@Example.com", name="Alice", role="member", is_active=True,
             password_hash=hashed),
        User(id=2, email="bob@example.com", name="Bob", role="member", is_active=False,
             password_hash=hashed),
    ]
    return AuthService(FakeUserRepository(users))  # type: ignore[arg-type]


async def test_authenticate_success_case_insensitive(auth):
    user = await auth.authenticate(" alice@EXAMPLE.com ", PASSWORD)
    assert user.id == 1


@pytest.mark.parametrize(("email", "password"), [("alice@example.com", "wrong"), ("nobody@x.com", PASSWORD)])
async def test_authenticate_failure_same_message(auth, email, password):
    with pytest.raises(UnauthorizedError, match="帳號或密碼錯誤"):
        await auth.authenticate(email, password)


async def test_authenticate_inactive(auth):
    with pytest.raises(ForbiddenError, match="停用"):
        await auth.authenticate("bob@example.com", PASSWORD)


async def test_get_user_by_token(auth):
    assert (await auth.get_user_by_token(create_access_token(1))).id == 1


@pytest.mark.parametrize(
    ("token", "error"),
    [
        (None, UnauthorizedError),
        ("garbage", UnauthorizedError),
        (create_access_token(1, expires_delta=timedelta(minutes=-1)), UnauthorizedError),
        (create_access_token(99), UnauthorizedError),
        (create_access_token(2), ForbiddenError),  # 帳號停用
    ],
    ids=["missing", "garbage", "expired", "unknown-user", "inactive"],
)
async def test_get_user_by_token_rejects(auth, token, error):
    with pytest.raises(error):
        await auth.get_user_by_token(token)
