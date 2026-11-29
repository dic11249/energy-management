from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.auth import UserOut

UserName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]
# 長度下限在 UserService 檢查（CLI 也共用）；上限避免雜湊超長字串
Password = Annotated[str, Field(max_length=128)]
Role = Literal["admin", "member"]


class UserCreate(BaseModel):
    email: EmailStr
    name: UserName
    phone: Phone | None = None
    role: Role = "member"
    password: Password


class UserUpdate(BaseModel):
    """部分更新：只修改有帶的欄位；phone 傳 null 或空字串表示清空。密碼另用重設密碼 API。"""

    email: EmailStr | None = None
    name: UserName | None = None
    phone: Phone | None = None
    role: Role | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: Password


class UserRoomOut(BaseModel):
    """目前入住的房間。"""

    room_id: int
    name: str
    move_in_at: datetime


class UserDetailOut(UserOut):
    """使用者管理用；比 /auth/me 多了目前入住房間與時間欄位。"""

    current_room: UserRoomOut | None = Field(description="目前入住的房間；null 表示沒有入住")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_user(cls, user) -> UserDetailOut:
        """從 User model 轉換；user 需預先載入 current_occupancy.room（見 UserRepository）。"""
        occ = user.current_occupancy
        room = (
            UserRoomOut(room_id=occ.room_id, name=occ.room.name, move_in_at=occ.move_in_at)
            if occ is not None else None
        )
        return cls(
            id=user.id, email=user.email, name=user.name, phone=user.phone,
            role=user.role, is_active=user.is_active, current_room=room,
            created_at=user.created_at, updated_at=user.updated_at,
        )
