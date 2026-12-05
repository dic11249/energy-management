from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """backend 設定，從環境變數或 .env 檔讀取（欄位名稱大寫即為環境變數名）。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # 非同步驅動 asyncpg；預設值對應根目錄 docker-compose 的 PostgreSQL
    database_url: str = "postgresql+asyncpg://energy:energy@localhost:5432/energy"
    # 連線池：同時處理中的請求各占一條連線；之後收集服務也會占用連線
    db_pool_size: int = 10
    db_max_overflow: int = 10

    # JWT 簽章金鑰：預設值只供本機開發，部署時務必用環境變數換成隨機字串
    # 產生方式：uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
    jwt_secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # 統計用的時區：「今日」「本月」與每小時、每日用電的切分點
    timezone: str = "Asia/Taipei"
    # 電費單價（新台幣元／度），租客頁面的本月電費以此計算；目前統一費率，不分級距與夏月
    electricity_rate: Decimal = Decimal("5")

    # 收集服務：在 API 行程中訂閱 MQTT，把電表讀值寫入資料庫
    # 同一個 client_id 只能有一條連線，多個 worker 時只能有一個行程開啟（其他設為 false）
    collector_enabled: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_topic_prefix: str = "energy/meters"  # 訂閱 {prefix}/+/telemetry 與 {prefix}/+/status
    # 固定的 client_id 搭配 persistent session：收集服務停機期間 broker 會保留訊息，重新連線後補收
    mqtt_client_id: str = "em-collector"
    collector_batch_size: int = 500  # 累積幾筆就寫入一次
    collector_flush_interval: float = 1.0  # 最多等幾秒就寫入一次


settings = Settings()
