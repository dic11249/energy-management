from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import REAL, BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.room import Room

METER_STATUSES = ("online", "offline", "unknown")


class Meter(IdMixin, TimestampMixin, Base):
    """電表。"""

    __tablename__ = "meters"
    __table_args__ = (
        CheckConstraint("status IN ('online', 'offline', 'unknown')", name="status"),
    )

    serial_no: Mapped[str] = mapped_column(unique=True)  # 對應 MQTT payload 的 meter_id
    name: Mapped[str | None]
    # NULL = 尚未分配；UNIQUE：一間房間只有一個電表（多個 NULL 不衝突）
    # 刪除房間時電表保留，變成未分配
    room_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("rooms.id", ondelete="SET NULL"), unique=True
    )
    status: Mapped[str] = mapped_column(server_default="unknown")  # 由 MQTT status topic 更新
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    room: Mapped[Room | None] = relationship(back_populates="meter")


class MeterReading(Base):
    """電力歷史紀錄：每筆 MQTT telemetry 一列。

    主鍵為 (meter_id, ts)，QoS 1 重送的重複訊息以 ON CONFLICT DO NOTHING 略過。
    資料量大，所以沒有流水號 id，也不建立 ORM relationship 以免意外載入大量讀值。
    """

    __tablename__ = "meter_readings"

    # 有讀值的電表不可刪除（RESTRICT）
    meter_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("meters.id", ondelete="RESTRICT"), primary_key=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)  # 量測時間
    voltage: Mapped[float] = mapped_column(REAL)  # V
    current: Mapped[float] = mapped_column(REAL)  # A
    power: Mapped[float] = mapped_column(REAL)  # kW
    power_factor: Mapped[float] = mapped_column(REAL)
    frequency: Mapped[float] = mapped_column(REAL)  # Hz
    # 累積度數 kWh；用 numeric 保持精確，區間用電 = 兩筆相減
    energy_total: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    # 寫入時間，可用來觀察收集延遲
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
