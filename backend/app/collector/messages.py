"""MQTT 訊息解析：把 topic 與 payload 轉成收集服務要寫入的資料。

只負責格式檢查，不碰資料庫；格式錯誤的訊息記 log 後回傳 None（呼叫端直接丟棄）。
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

log = logging.getLogger("collector")


class TelemetryPayload(BaseModel):
    """`{prefix}/{meter_id}/telemetry` 的 JSON 內容，格式見 docs/architecture.md。"""

    # 不接受 NaN／Infinity；多出來的欄位忽略，電表韌體日後加欄位不會造成收集失敗
    model_config = ConfigDict(allow_inf_nan=False, extra="ignore")

    meter_id: str = Field(min_length=1)
    ts: AwareDatetime  # 必須帶時區，否則無法正確存成 timestamptz
    voltage: float
    current: float
    power: float
    power_factor: float
    frequency: float
    # 對應 numeric(14,3)：整數部分最多 11 位
    energy_total: Decimal = Field(ge=0, lt=10**11)


@dataclass(frozen=True, slots=True)
class Telemetry:
    """一筆電表讀值。"""

    serial_no: str
    ts: datetime
    voltage: float
    current: float
    power: float
    power_factor: float
    frequency: float
    energy_total: Decimal
    received_at: datetime


@dataclass(frozen=True, slots=True)
class StatusUpdate:
    """電表上下線狀態。

    retained：broker 在訂閱時回放的舊狀態，不代表剛剛收到電表的訊息，不更新 last_seen_at。
    """

    serial_no: str
    status: Literal["online", "offline"]
    retained: bool
    received_at: datetime


type CollectorMessage = Telemetry | StatusUpdate


def parse_message(topic: str, payload: bytes, *, prefix: str, retained: bool,
                  received_at: datetime) -> CollectorMessage | None:
    """解析一則 MQTT 訊息；不認得的 topic 或格式錯誤回傳 None。"""
    head, sep, rest = topic.partition(prefix.rstrip("/") + "/")
    parts = rest.split("/")
    if head or not sep or len(parts) != 2 or not parts[0]:
        log.warning("Ignoring message on unexpected topic %s", topic)
        return None
    serial_no, kind = parts

    if kind == "telemetry":
        try:
            data = TelemetryPayload.model_validate_json(payload)
        except ValidationError as exc:
            log.warning("Invalid telemetry on %s: %s", topic, exc.errors(include_url=False))
            return None
        if data.meter_id != serial_no:
            # topic 與 payload 的序號不一致時不知道該信哪一個，乾脆不寫入
            log.warning("Telemetry meter_id %r does not match topic %s", data.meter_id, topic)
            return None
        return Telemetry(
            serial_no=serial_no, ts=data.ts, voltage=data.voltage, current=data.current,
            power=data.power, power_factor=data.power_factor, frequency=data.frequency,
            energy_total=data.energy_total, received_at=received_at,
        )

    if kind == "status":
        status = payload.decode("utf-8", errors="replace").strip()
        if status not in ("online", "offline"):
            log.warning("Invalid status %r on %s", status, topic)
            return None
        return StatusUpdate(serial_no=serial_no, status=status, retained=retained,
                            received_at=received_at)

    log.warning("Ignoring message on unexpected topic %s", topic)
    return None
