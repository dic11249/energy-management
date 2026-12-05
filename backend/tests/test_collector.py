"""收集服務的測試：訊息解析（不需要資料庫）與寫入（需要 PostgreSQL；每個測試結束時回滾）。

不連 MQTT broker：寫入流程用假的 bridge 檢查 ack。
"""

import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.collector.messages import StatusUpdate, Telemetry, parse_message
from app.collector.mqtt import RawMessage
from app.collector.runner import Collector
from app.config import Settings
from app.models import Meter, MeterReading
from app.repositories import MeterReadingRepository, MeterRepository
from app.services import CollectorService

PREFIX = "energy/meters"
NOW = datetime(2026, 12, 5, 10, 0, 0, tzinfo=UTC)
# 開發資料庫中可能已有電表（例如 MTR-0001），序號加上隨機字串避免衝突
UID = uuid.uuid4().hex[:6].upper()


def _payload(serial: str, ts: str = "2026-12-05T18:00:05+08:00", **overrides) -> bytes:
    data = {"meter_id": serial, "ts": ts, "voltage": 220.4, "current": 12.31, "power": 2.65,
            "power_factor": 0.95, "frequency": 60.01, "energy_total": 12345.678} | overrides
    return json.dumps(data).encode()


def _parse(topic: str, payload: bytes, retained: bool = False):
    return parse_message(topic, payload, prefix=PREFIX, retained=retained, received_at=NOW)


# ---------- 訊息解析 ----------


def test_parse_telemetry():
    msg = _parse(f"{PREFIX}/MTR-0001/telemetry", _payload("MTR-0001"))
    assert isinstance(msg, Telemetry)
    assert msg.serial_no == "MTR-0001"
    assert msg.ts == datetime(2026, 12, 5, 10, 0, 5, tzinfo=UTC)
    assert msg.energy_total == Decimal("12345.678")
    assert msg.received_at == NOW


@pytest.mark.parametrize("payload", [
    b"not json",
    _payload("MTR-0001", ts="2026-12-05T18:00:05"),  # 沒有時區
    _payload("MTR-0002"),  # 與 topic 的序號不一致
    _payload("MTR-0001", power="abc"),
    _payload("MTR-0001", energy_total=-1),
    json.dumps({"meter_id": "MTR-0001"}).encode(),
])
def test_parse_invalid_telemetry(payload):
    assert _parse(f"{PREFIX}/MTR-0001/telemetry", payload) is None


def test_parse_status():
    msg = _parse(f"{PREFIX}/MTR-0001/status", b"offline", retained=True)
    assert msg == StatusUpdate(serial_no="MTR-0001", status="offline", retained=True, received_at=NOW)
    assert _parse(f"{PREFIX}/MTR-0001/status", b"broken") is None


@pytest.mark.parametrize("topic", [
    f"{PREFIX}/MTR-0001/other", f"{PREFIX}/MTR-0001", f"{PREFIX}//telemetry",
    f"x/{PREFIX}/MTR-0001/telemetry", "other/MTR-0001/telemetry",
])
def test_parse_unexpected_topic(topic):
    assert _parse(topic, _payload("MTR-0001")) is None


# ---------- 寫入資料庫 ----------


async def _meter(db: AsyncSession, n: str) -> Meter:
    meter = Meter(serial_no=f"C{UID}-{n}")
    db.add(meter)
    await db.flush()
    return meter


def _telemetry(serial: str, ts: datetime, received_at: datetime = NOW, energy: str = "100.5") -> Telemetry:
    return Telemetry(serial_no=serial, ts=ts, voltage=220.0, current=1.0, power=0.2, power_factor=0.95,
                     frequency=60.0, energy_total=Decimal(energy), received_at=received_at)


def _service(db: AsyncSession) -> CollectorService:
    return CollectorService(db, MeterRepository(db), MeterReadingRepository(db))


async def _readings(db: AsyncSession, meter_id: int) -> list[MeterReading]:
    return list(await db.scalars(
        select(MeterReading).where(MeterReading.meter_id == meter_id).order_by(MeterReading.ts)))


@pytest.mark.anyio
async def test_save_batch_inserts_and_skips_duplicates(db: AsyncSession):
    meter = await _meter(db, "1")
    t1, t2 = NOW, NOW + timedelta(seconds=5)
    result = await _service(db).save_batch([
        _telemetry(meter.serial_no, t1),
        _telemetry(meter.serial_no, t1),  # 同一批內重複
        _telemetry(meter.serial_no, t2, energy="100.75"),
    ])
    assert (result.inserted, result.duplicates, result.unknown_serials) == (2, 1, set())

    # QoS 1 重送：已存在的讀值略過，不會出錯
    result = await _service(db).save_batch([_telemetry(meter.serial_no, t2)])
    assert (result.inserted, result.duplicates) == (0, 1)

    rows = await _readings(db, meter.id)
    assert [(r.ts, r.energy_total) for r in rows] == [(t1, Decimal("100.500")), (t2, Decimal("100.750"))]


@pytest.mark.anyio
async def test_save_batch_skips_unknown_meter(db: AsyncSession):
    unknown = f"C{UID}-NOPE"
    result = await _service(db).save_batch([_telemetry(unknown, NOW), StatusUpdate(
        serial_no=unknown, status="online", retained=False, received_at=NOW)])
    assert (result.inserted, result.unknown_serials) == (0, {unknown})


@pytest.mark.anyio
async def test_save_batch_updates_status_and_last_seen(db: AsyncSession):
    meter = await _meter(db, "2")
    later = NOW + timedelta(seconds=10)
    await _service(db).save_batch([
        StatusUpdate(serial_no=meter.serial_no, status="offline", retained=False, received_at=NOW),
        _telemetry(meter.serial_no, NOW, received_at=later),
        StatusUpdate(serial_no=meter.serial_no, status="online", retained=False, received_at=NOW),
    ])
    await db.refresh(meter)
    assert (meter.status, meter.last_seen_at) == ("online", later)

    # 較早的訊息（延遲或重送）不會把 last_seen_at 改回去；retained 狀態不更新 last_seen_at
    await _service(db).save_batch([
        _telemetry(meter.serial_no, NOW - timedelta(seconds=5), received_at=NOW),
        StatusUpdate(serial_no=meter.serial_no, status="offline", retained=True,
                     received_at=later + timedelta(minutes=1)),
    ])
    await db.refresh(meter)
    assert (meter.status, meter.last_seen_at) == ("offline", later)


class FakeBridge:
    def __init__(self) -> None:
        self.acked: list[int] = []

    def ack(self, messages) -> None:
        self.acked += [m.mid for m in messages]


def _raw(mid: int, topic: str, payload: bytes) -> RawMessage:
    return RawMessage(topic=topic, payload=payload, qos=1, mid=mid, retain=False, received_at=NOW, generation=1)


@pytest.mark.anyio
async def test_collector_process_saves_then_acks(db: AsyncSession):
    meter = await _meter(db, "3")

    @asynccontextmanager
    async def session_factory():
        yield db

    collector = Collector(Settings(), session_factory=session_factory)  # type: ignore[arg-type]
    collector._bridge = bridge = FakeBridge()  # type: ignore[assignment]
    await collector._process([
        _raw(1, f"{PREFIX}/{meter.serial_no}/telemetry", _payload(meter.serial_no)),
        _raw(2, f"{PREFIX}/{meter.serial_no}/telemetry", b"broken"),  # 格式錯誤：丟棄但仍 ack
        _raw(3, f"{PREFIX}/{meter.serial_no}/status", b"online"),
    ])
    assert bridge.acked == [1, 2, 3]
    assert len(await _readings(db, meter.id)) == 1
