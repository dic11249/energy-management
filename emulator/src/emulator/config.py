from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """模擬器設定，從環境變數或 .env 檔讀取（欄位名稱大寫即為環境變數名，例如 MQTT_HOST）。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # MQTT broker 連線
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_qos: int = 1
    topic_prefix: str = "energy/meters"  # 完整 topic：{prefix}/{meter_id}/telemetry

    # 模擬行為
    meter_count: int = 10
    publish_interval: float = 5.0  # 發送間隔（秒）
    timezone: str = "Asia/Taipei"  # 讀值時間戳記與日夜用電曲線所用的時區
    state_file: Path = Path("state/meters.json")  # 累積度數存檔位置，相對於執行目錄
