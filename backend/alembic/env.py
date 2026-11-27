import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.config import settings
from app.models import Base

# Alembic 設定物件，對應 alembic.ini
config = context.config

# 依 alembic.ini 設定 logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# autogenerate 會比對這份 metadata 與資料庫的差異；app.models 已匯入所有 model
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """離線模式：不連資料庫，只輸出 SQL（alembic upgrade head --sql）。"""
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # 一併比對欄位預設值（server_default）的變更
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """使用與 API 相同的非同步驅動（asyncpg）；migration 本身透過 run_sync 以同步方式執行。"""
    connectable = create_async_engine(settings.database_url, poolclass=pool.NullPool)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """連線模式：直接對資料庫執行 migration。"""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
