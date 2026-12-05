"""共用 fixture。

需要資料庫的測試連到本機 PostgreSQL（需先執行 alembic upgrade head）。
每個測試包在一個交易中，結束時回滾，不會留下資料；資料庫沒啟動時自動略過。

非同步測試請在模組加上 `pytestmark = pytest.mark.anyio`（使用 FastAPI 附帶的 anyio pytest plugin）。
測試、資料庫連線與 API 呼叫必須在同一個 event loop，所以用 httpx.AsyncClient 而不是 TestClient。
"""

import os
from collections.abc import AsyncIterator

# 測試不連 MQTT broker：在匯入 app 之前關掉收集服務（lifespan 不會啟動它）
os.environ.setdefault("COLLECTOR_ENABLED", "false")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    # 每個測試用獨立的 engine：asyncpg 連線綁定建立它的 event loop，不能跨測試共用連線池
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        conn = await engine.connect()
    except (OSError, OperationalError):
        await engine.dispose()
        pytest.skip("PostgreSQL is not running")
    trans = await conn.begin()
    # create_savepoint：程式裡的 commit() 只會釋放 savepoint，外層交易最後仍會回滾
    session = AsyncSession(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        await session.close()
        await trans.rollback()
        await conn.close()
        await engine.dispose()


@pytest.fixture
async def client(db: AsyncSession) -> AsyncIterator[AsyncClient]:
    """使用測試 session 的 API client。"""
    app.dependency_overrides[get_db] = lambda: db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c
    finally:
        app.dependency_overrides.clear()
