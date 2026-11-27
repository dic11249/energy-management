from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, MetaData, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 約束與索引的命名規則，與 PostgreSQL 預設命名一致（例如 users_pkey、meters_serial_no_key），
# migration 產生的名稱才會固定，之後修改或刪除約束時也找得到
NAMING_CONVENTION = {
    "pk": "%(table_name)s_pkey",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
    "ix": "%(table_name)s_%(column_0_N_name)s_idx",
    "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
    "ck": "%(table_name)s_%(constraint_name)s_check",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Python str 一律對應 PostgreSQL text（不限長度），而不是預設的 VARCHAR
    type_annotation_map = {str: Text}


class IdMixin:
    """自動編號主鍵：bigint GENERATED ALWAYS AS IDENTITY。"""

    # sort_order 讓 id 排在資料表的第一欄
    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True, sort_order=-10
    )


class TimestampMixin:
    """建立與更新時間；透過 ORM 更新資料時 updated_at 會自動改為當下時間。"""

    # sort_order 讓時間欄位排在資料表的最後
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=10
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=10
    )
