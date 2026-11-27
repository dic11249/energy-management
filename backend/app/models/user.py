from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.room import RoomOccupancy

ROLES = ("admin", "member")


class User(IdMixin, TimestampMixin, Base):
    """使用者：租客（member）與管理者（admin）。"""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'member')", name="role"),
        # email 不分大小寫不可重複
        Index("users_email_lower_key", func.lower(text("email")), unique=True),
    )

    email: Mapped[str]
    password_hash: Mapped[str]  # 只存雜湊，不存明碼
    name: Mapped[str]
    phone: Mapped[str | None]
    role: Mapped[str] = mapped_column(server_default="member")
    # 停用帳號用；有入住紀錄的使用者不能刪除，改設為 false
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))

    occupancies: Mapped[list[RoomOccupancy]] = relationship(back_populates="user")
