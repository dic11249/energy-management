from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

RoomName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
MonthlyRent = Annotated[int, Field(ge=0, le=10_000_000, description="每月租金，新台幣元")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class RoomCreate(BaseModel):
    name: RoomName = Field(examples=["301"])
    monthly_rent: MonthlyRent
    description: Description | None = None


class RoomUpdate(BaseModel):
    """部分更新：只修改有帶的欄位；description 傳 null 表示清空。"""

    name: RoomName | None = None
    monthly_rent: MonthlyRent | None = None
    description: Description | None = None


class RoomMeterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial_no: str
    status: str


class RoomTenantOut(BaseModel):
    """目前入住中的租客。"""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    name: str
    move_in_at: datetime


class RoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    monthly_rent: int
    description: str | None
    meter: RoomMeterOut | None = Field(description="安裝的電表；null 表示尚未安裝")
    current_tenant: RoomTenantOut | None = Field(description="目前租客；null 表示空房")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_room(cls, room) -> RoomOut:
        """從 Room model 轉換；room 需預先載入 meter 與 current_occupancy.user（見 RoomRepository）。"""
        occ = room.current_occupancy
        tenant = (
            RoomTenantOut(user_id=occ.user_id, name=occ.user.name, move_in_at=occ.move_in_at)
            if occ is not None else None
        )
        return cls(
            id=room.id, name=room.name, monthly_rent=room.monthly_rent,
            description=room.description,
            meter=RoomMeterOut.model_validate(room.meter) if room.meter else None,
            current_tenant=tenant,
            created_at=room.created_at, updated_at=room.updated_at,
        )
