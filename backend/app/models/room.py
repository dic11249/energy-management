from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.meter import Meter
    from app.models.user import User


class Room(IdMixin, TimestampMixin, Base):
    """房間：出租單位，不屬於任何使用者，由 admin 管理。"""

    __tablename__ = "rooms"
    __table_args__ = (CheckConstraint("monthly_rent >= 0", name="monthly_rent"),)

    name: Mapped[str] = mapped_column(unique=True)  # 例如「301」
    monthly_rent: Mapped[int]  # 每月租金，新台幣元
    description: Mapped[str | None]

    occupancies: Mapped[list[RoomOccupancy]] = relationship(back_populates="room")
    # 目前入住中的紀錄（move_out_at IS NULL，EXCLUDE 約束保證最多一筆）；唯讀，只用來查詢
    current_occupancy: Mapped[RoomOccupancy | None] = relationship(
        primaryjoin="and_(Room.id == RoomOccupancy.room_id, RoomOccupancy.move_out_at.is_(None))",
        viewonly=True,
    )
    # 一間房間只有一個電表（meters.room_id 為 UNIQUE）
    meter: Mapped[Meter | None] = relationship(back_populates="room")


class RoomOccupancy(IdMixin, TimestampMixin, Base):
    """遷入遷出紀錄：連結使用者與房間，move_out_at 為 NULL 表示目前入住中。"""

    __tablename__ = "room_occupancies"
    __table_args__ = (
        CheckConstraint("move_out_at IS NULL OR move_out_at > move_in_at", name="move_out_after_move_in"),
        # 同一房間的入住期間不可重疊（同時只有一位租客）；需要 btree_gist extension
        ExcludeConstraint(
            ("room_id", "="),
            (func.tstzrange(text("move_in_at"), text("move_out_at")), "&&"),
            using="gist",
            name="room_occupancies_no_overlap",
        ),
        # 查房間目前的租客
        Index("room_occupancies_current_idx", "room_id", postgresql_where=text("move_out_at IS NULL")),
    )

    # 有入住紀錄的房間與使用者都不可刪除（RESTRICT）
    room_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("rooms.id", ondelete="RESTRICT"))
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    move_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    move_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None]  # 例如退租原因

    room: Mapped[Room] = relationship(back_populates="occupancies")
    user: Mapped[User] = relationship(back_populates="occupancies")
