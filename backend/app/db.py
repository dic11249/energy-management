"""資料庫連線與 session（非同步，驅動為 asyncpg）。

路由寫成 `async def`，所有資料庫操作都要 `await`：

    @router.get("/rooms/{room_id}")
    async def get_room(room_id: int, db: DbSession):
        room = await db.get(Room, room_id)

注意：非同步 session 不能延遲載入（lazy load）relationship，
存取 relationship 前要在查詢時預先載入，例如 select(Room).options(selectinload(Room.meter))，
否則會丟出 MissingGreenlet 錯誤。
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=True,  # 取用連線前先確認仍有效，資料庫重啟後不會拿到斷掉的連線
)

# expire_on_commit=False：commit 後物件仍可讀取屬性；非同步模式下讀取過期屬性會觸發延遲載入而出錯
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """每個請求一個 session；發生例外時 rollback，結束時一定關閉。

    session 不會自動 commit，寫入資料的路由要自己 await db.commit()。
    """
    async with SessionLocal() as db:
        try:
            yield db
        except Exception:
            await db.rollback()
            raise


# 路由參數用：async def handler(db: DbSession)
DbSession = Annotated[AsyncSession, Depends(get_db)]
