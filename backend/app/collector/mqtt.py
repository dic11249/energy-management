"""paho-mqtt 與 asyncio 之間的橋接。

為什麼不用 aiomqtt：它需要 event loop 的 add_reader，Windows 預設的 ProactorEventLoop 不支援。
paho 在自己的背景執行緒處理連線、重連與收發，收到的訊息用 call_soon_threadsafe 交給 asyncio，
不受 event loop 種類影響。

不漏資料的做法：
- 固定 client_id + clean_session=False（persistent session）+ QoS 1 訂閱：
  收集服務停機期間 broker 會保留訊息，重新連線後補送
- 手動 ack：資料寫入並 commit 後才 ack，程式中途當掉時，未 ack 的訊息 broker 會重送
"""

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

import paho.mqtt.client as mqtt

log = logging.getLogger("collector")


@dataclass(frozen=True, slots=True)
class RawMessage:
    """從 broker 收到、尚未解析的訊息。"""

    topic: str
    payload: bytes
    qos: int
    mid: int
    retain: bool
    received_at: datetime
    generation: int  # 收到時是第幾次連線；重新連線後，舊連線的訊息不能再 ack


class MqttBridge:
    def __init__(self, *, host: str, port: int, client_id: str, topic_prefix: str,
                 on_message: Callable[[RawMessage], None]) -> None:
        self.host = host
        self.port = port
        self.topics = [f"{topic_prefix}/+/telemetry", f"{topic_prefix}/+/status"]
        self._on_message_cb = on_message
        self._lock = threading.Lock()
        self._generation = 0
        self._accepting = True

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
            protocol=mqtt.MQTTv311, clean_session=False,
        )
        self.client.manual_ack_set(True)
        # 斷線後自動重連，間隔從 1 秒逐步拉長到最多 30 秒
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    @property
    def connected(self) -> bool:
        return self.client.is_connected()

    # 以下三個 callback 都在 paho 的背景執行緒中執行

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("MQTT connect failed: %s", reason_code)
            return
        with self._lock:
            self._generation += 1
        # 每次連線都重新訂閱：broker 若遺失 session（例如資料被清掉），訂閱才會恢復
        client.subscribe([(t, 1) for t in self.topics])
        log.info("MQTT connected to %s:%d (session present: %s)",
                 self.host, self.port, flags.session_present)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        # reason_code 為 0 代表是我們自己正常斷線
        if reason_code != 0:
            log.warning("MQTT disconnected (%s), retrying", reason_code)

    def _on_message(self, client, userdata, msg: mqtt.MQTTMessage) -> None:
        with self._lock:
            if not self._accepting:
                # 關閉中：不收也不 ack，下次連線時 broker 會重送
                return
            generation = self._generation
        self._on_message_cb(RawMessage(
            topic=msg.topic, payload=msg.payload, qos=msg.qos, mid=msg.mid, retain=msg.retain,
            received_at=datetime.now(UTC), generation=generation,
        ))

    def ack(self, messages: Iterable[RawMessage]) -> None:
        """依收到的順序 ack；QoS 0 與重新連線前收到的訊息略過。"""
        with self._lock:
            generation = self._generation
        for m in messages:
            if m.qos > 0 and m.generation == generation:
                self.client.ack(m.mid, m.qos)

    def start(self) -> None:
        # connect_async + loop_start：在背景執行緒連線，broker 尚未啟動時也會持續重試
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop_accepting(self) -> None:
        """不再接收新訊息（關閉的第一步），已收到的仍可 ack。"""
        with self._lock:
            self._accepting = False

    def stop(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()
