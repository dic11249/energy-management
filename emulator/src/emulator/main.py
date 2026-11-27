"""模擬器進入點：建立多台電表，定期把讀值發送到 MQTT。"""

import json
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt

from emulator.config import Settings
from emulator.meter import SmartMeter
from emulator.state import load_state, save_state

log = logging.getLogger("emulator")


class MeterClient:
    """一台電表對應一條 MQTT 連線。

    每台各自連線，才能各自設定 Last Will：電表異常斷線時，
    broker 會替它發出 offline 狀態，也更接近真實設備的行為。
    """

    def __init__(self, meter: SmartMeter, settings: Settings) -> None:
        self.meter = meter
        self.settings = settings
        base = f"{settings.topic_prefix}/{meter.meter_id}"
        self.telemetry_topic = f"{base}/telemetry"  # 用電讀值
        self.status_topic = f"{base}/status"  # online / offline（retain）

        # client_id 必須唯一；同一個 id 重複連線時，broker 會踢掉舊的連線
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"meter-{meter.meter_id}"
        )
        # Last Will：沒有正常 disconnect 就斷線時，由 broker 發出 offline
        self.client.will_set(self.status_topic, "offline", qos=1, retain=True)
        # 斷線後自動重連，間隔從 1 秒逐步拉長到最多 30 秒
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("%s connect failed: %s", self.meter.meter_id, reason_code)
            return
        # 每次（重新）連線都發一次 online，broker 重啟或 Last Will 觸發後狀態才會恢復正確
        client.publish(self.status_topic, "online", qos=1, retain=True)
        log.info("%s connected", self.meter.meter_id)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        # reason_code 為 0 代表是我們自己正常斷線，不需要警告
        if reason_code != 0:
            log.warning("%s disconnected (%s), retrying", self.meter.meter_id, reason_code)

    def start(self) -> None:
        # connect_async + loop_start：在背景執行緒處理連線、重連與網路收發，不會卡住主迴圈
        self.client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=30)
        self.client.loop_start()

    def publish(self, now: datetime) -> dict | None:
        """產生一筆讀值並發送；未連線時不產生讀值，回傳 None。"""
        if not self.client.is_connected():
            return None
        reading = self.meter.read(now, self.settings.publish_interval)
        self.client.publish(self.telemetry_topic, json.dumps(reading), qos=self.settings.mqtt_qos)
        return reading

    def stop(self) -> None:
        """正常關閉：先發出 offline（正常 disconnect 不會觸發 Last Will），再斷線。"""
        if self.client.is_connected():
            info = self.client.publish(self.status_topic, "offline", qos=1, retain=True)
            info.wait_for_publish(timeout=2)
        self.client.disconnect()
        self.client.loop_stop()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    tz = ZoneInfo(settings.timezone)

    # 建立電表 MTR-0001 ~ MTR-NNNN，並從存檔接續上次的累積度數
    meters = [SmartMeter(f"MTR-{i:04d}") for i in range(1, settings.meter_count + 1)]
    load_state(settings.state_file, meters)
    clients = [MeterClient(m, settings) for m in meters]
    log.info(
        "Starting %d meters -> %s:%d, every %.1fs",
        len(clients), settings.mqtt_host, settings.mqtt_port, settings.publish_interval,
    )
    for c in clients:
        c.start()

    try:
        # 最多等 5 秒讓電表連上 broker，避免第一輪因為還沒連線而被略過
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not all(c.client.is_connected() for c in clients):
            time.sleep(0.1)

        # 用固定的下一次時間點排程，發送耗時不會讓間隔越拖越長
        next_tick = time.monotonic()
        while True:
            now = datetime.now(tz)
            readings = [r for c in clients if (r := c.publish(now))]
            if readings:
                # 每輪發送後立即存檔，程式當掉時度數最多只少最後一輪
                save_state(settings.state_file, meters, now)
                total_kw = sum(r["power"] for r in readings)
                log.info("published %d/%d readings, total %.2f kW",
                         len(readings), len(clients), total_kw)
            else:
                log.warning("no meters connected to broker")
            next_tick += settings.publish_interval
            time.sleep(max(0.0, next_tick - time.monotonic()))
    except KeyboardInterrupt:
        log.info("Shutting down")
    finally:
        # 不論如何結束都存檔，並讓每台電表發出 offline 後斷線
        save_state(settings.state_file, meters, datetime.now(tz))
        for c in clients:
            c.stop()


if __name__ == "__main__":
    main()
