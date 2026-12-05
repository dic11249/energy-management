"""收集服務主程式：從 MQTT 收訊息、分批寫入資料庫、寫入成功後 ack。

在 backend 的 lifespan 中以 asyncio 背景工作執行（見 app/main.py）：

    collector = Collector(settings)
    await collector.start()
    ...
    await collector.stop()
"""

import asyncio
import logging
import sys
import time
from collections.abc import Sequence

from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collector.messages import CollectorMessage, parse_message
from app.collector.mqtt import MqttBridge, RawMessage
from app.config import Settings
from app.db import SessionLocal
from app.repositories import MeterReadingRepository, MeterRepository
from app.services import BatchResult, CollectorService

log = logging.getLogger("collector")

_STOP = object()  # 放進 queue 代表要結束
_IDLE_FLUSH = 0.05  # 這麼久沒有新訊息就先寫入，broker 補送積壓訊息時才不會每批都等滿 flush_interval
_RETRY_MAX_DELAY = 30.0
_UNKNOWN_LOG_INTERVAL = 600.0  # 同一個未登記序號每 10 分鐘最多記一次 log
_SUMMARY_INTERVAL = 60.0  # 每分鐘記一次寫入統計


def _setup_logging() -> None:
    """uvicorn 只設定自己的 logger；collector 的 INFO log 要自己加 handler 才看得到。"""
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [collector] %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False


class Collector:
    def __init__(self, settings: Settings,
                 session_factory: async_sessionmaker[AsyncSession] = SessionLocal) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self._queue: asyncio.Queue[RawMessage | object] = asyncio.Queue()
        self._bridge: MqttBridge | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop_seen = False
        self._unknown_logged: dict[str, float] = {}
        self._stats = BatchResult()
        self._stats_since = time.monotonic()

    @property
    def connected(self) -> bool:
        return self._bridge is not None and self._bridge.connected

    async def start(self) -> None:
        _setup_logging()
        loop = asyncio.get_running_loop()
        self._bridge = MqttBridge(
            host=self.settings.mqtt_host, port=self.settings.mqtt_port,
            client_id=self.settings.mqtt_client_id, topic_prefix=self.settings.mqtt_topic_prefix,
            # paho 的背景執行緒不能直接操作 asyncio.Queue，要交給 event loop 執行
            on_message=lambda m: loop.call_soon_threadsafe(self._queue.put_nowait, m),
        )
        self._task = asyncio.create_task(self._run(), name="collector")
        self._bridge.start()
        log.info("Collector started, subscribing %s on %s:%d",
                 ", ".join(self._bridge.topics), self.settings.mqtt_host, self.settings.mqtt_port)

    async def stop(self, timeout: float = 10.0) -> None:
        """停止接收新訊息，把已收到的寫完並 ack 後再斷線；逾時就放棄，未 ack 的下次重送。"""
        if self._bridge is None or self._task is None:
            return
        self._bridge.stop_accepting()
        self._queue.put_nowait(_STOP)
        try:
            await asyncio.wait_for(self._task, timeout)
        except TimeoutError:
            log.warning("Collector did not finish within %.0fs; unsaved messages will be redelivered", timeout)
        except Exception:
            log.exception("Collector task failed")
        self._bridge.stop()
        self._log_summary(force=True)
        log.info("Collector stopped")

    # ---------- 背景工作 ----------

    async def _run(self) -> None:
        while not self._stop_seen:
            batch = await self._next_batch()
            if batch:
                await self._process(batch)

    async def _next_batch(self) -> list[RawMessage]:
        """等到第一則訊息後，再收集到批次上限、閒置或 flush_interval 為止。"""
        loop = asyncio.get_running_loop()
        batch: list[RawMessage] = []
        first = await self._queue.get()
        if first is _STOP:
            self._stop_seen = True
            return batch
        batch.append(first)  # type: ignore[arg-type]
        deadline = loop.time() + self.settings.collector_flush_interval
        while len(batch) < self.settings.collector_batch_size:
            timeout = min(_IDLE_FLUSH, deadline - loop.time())
            if timeout <= 0:
                break
            try:
                item = await asyncio.wait_for(self._queue.get(), timeout)
            except TimeoutError:
                break
            if item is _STOP:
                self._stop_seen = True
                break
            batch.append(item)  # type: ignore[arg-type]
        return batch

    async def _process(self, batch: list[RawMessage]) -> None:
        prefix = self.settings.mqtt_topic_prefix
        parsed = [
            p for m in batch
            if (p := parse_message(m.topic, m.payload, prefix=prefix, retained=m.retain,
                                   received_at=m.received_at)) is not None
        ]
        delay = 1.0
        while True:
            try:
                result = await self._save(parsed)
                break
            except Exception:
                if self._stop_seen:
                    # 關閉中不再重試；沒有 ack，下次啟動時 broker 會重送
                    log.exception("Failed to save %d messages during shutdown", len(parsed))
                    return
                log.exception("Failed to save %d messages, retrying in %.0fs", len(parsed), delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, _RETRY_MAX_DELAY)

        # 寫入成功才 ack；格式錯誤而被丟棄的訊息也一併 ack，不然 broker 會一直重送
        assert self._bridge is not None
        self._bridge.ack(batch)
        self._record(result)

    async def _save(self, messages: Sequence[CollectorMessage]) -> BatchResult:
        """寫入一批；某一筆資料讓資料庫拒絕時（例如數值超出範圍），改成逐筆寫入並丟棄有問題的那幾筆。"""
        try:
            return await self._save_once(messages)
        except (DataError, IntegrityError):
            if len(messages) <= 1:
                log.exception("Dropping message rejected by database: %r", messages)
                return BatchResult()
        total = BatchResult()
        for m in messages:
            try:
                r = await self._save_once([m])
            except (DataError, IntegrityError):
                log.exception("Dropping message rejected by database: %r", m)
                continue
            total.inserted += r.inserted
            total.duplicates += r.duplicates
            total.unknown_serials |= r.unknown_serials
        return total

    async def _save_once(self, messages: Sequence[CollectorMessage]) -> BatchResult:
        async with self.session_factory() as db:
            service = CollectorService(db, MeterRepository(db), MeterReadingRepository(db))
            return await service.save_batch(messages)

    # ---------- log ----------

    def _record(self, result: BatchResult) -> None:
        now = time.monotonic()
        for serial in result.unknown_serials:
            if now - self._unknown_logged.get(serial, -_UNKNOWN_LOG_INTERVAL) >= _UNKNOWN_LOG_INTERVAL:
                self._unknown_logged[serial] = now
                log.warning("Ignoring messages from unregistered meter %s (add it in meter management)", serial)
        self._stats.inserted += result.inserted
        self._stats.duplicates += result.duplicates
        self._log_summary()

    def _log_summary(self, *, force: bool = False) -> None:
        elapsed = time.monotonic() - self._stats_since
        if not force and elapsed < _SUMMARY_INTERVAL:
            return
        if self._stats.inserted or self._stats.duplicates:
            log.info("Saved %d readings in the last %.0fs (%d duplicates skipped)",
                     self._stats.inserted, elapsed, self._stats.duplicates)
        self._stats = BatchResult()
        self._stats_since = time.monotonic()
