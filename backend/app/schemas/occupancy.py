from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class MoveIn(BaseModel):
    """辦理遷入；不帶 move_out_at 為目前入住，帶 move_out_at 為補登已遷出的歷史紀錄。"""

    room_id: int
    user_id: int
    move_in_at: AwareDatetime | None = Field(default=None, description="遷入時間（需含時區）；不帶則為現在")
    move_out_at: AwareDatetime | None = Field(default=None, description="補登歷史紀錄時的遷出時間")
    note: Note | None = None


class MoveOut(BaseModel):
    move_out_at: AwareDatetime | None = Field(default=None, description="遷出時間（需含時區）；不帶則為現在")
    note: Note | None = Field(default=None, description="例如退租原因；不帶則保留原備註")
    deactivate_user: bool = Field(default=False, description="同時停用租客帳號")


class OccupancyRoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class OccupancyUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    is_active: bool


class OccupancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room: OccupancyRoomOut
    user: OccupancyUserOut
    move_in_at: datetime
    move_out_at: datetime | None = Field(description="null 表示目前入住中")
    note: str | None
    created_at: datetime
    updated_at: datetime
