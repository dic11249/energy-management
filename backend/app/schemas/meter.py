from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# 序號會成為 MQTT topic 的一段（energy/meters/{serial_no}/...），不可含 / + # 與空白
SerialNo = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
]
MeterName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
MeterStatus = Literal["online", "offline", "unknown"]


class MeterCreate(BaseModel):
    serial_no: SerialNo = Field(examples=["MTR-0001"], description="對應 MQTT payload 的 meter_id")
    name: MeterName | None = None
    room_id: int | None = Field(default=None, description="安裝的房間；null 表示未分配")


class MeterUpdate(BaseModel):
    """部分更新：只修改有帶的欄位。name 傳 null 或空字串清空，room_id 傳 null 表示改為未分配。

    status、last_seen_at 由收集服務依 MQTT 訊息更新，不能從 API 修改。
    """

    serial_no: SerialNo | None = None
    name: MeterName | None = None
    room_id: int | None = None


class MeterRoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class MeterReadingOut(BaseModel):
    """一筆電表讀值。"""

    model_config = ConfigDict(from_attributes=True)

    ts: datetime = Field(description="量測時間")
    voltage: float = Field(description="電壓 V")
    current: float = Field(description="電流 A")
    power: float = Field(description="有功功率 kW")
    power_factor: float = Field(description="功率因數")
    frequency: float = Field(description="頻率 Hz")
    energy_total: float = Field(description="累積用電度數 kWh")


class MeterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial_no: str
    name: str | None
    room: MeterRoomOut | None = Field(description="安裝的房間；null 表示未分配")
    status: MeterStatus
    last_seen_at: datetime | None = Field(description="最後收到該電表 MQTT 訊息的時間")
    latest_reading: MeterReadingOut | None = Field(
        default=None, description="最新一筆讀值；列表與單一電表查詢時提供，沒有讀值時為 null")
    created_at: datetime
    updated_at: datetime
