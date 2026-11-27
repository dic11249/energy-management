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


settings = Settings()
