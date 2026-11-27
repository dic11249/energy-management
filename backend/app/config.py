from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """backend 設定，從環境變數或 .env 檔讀取（欄位名稱大寫即為環境變數名）。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # 使用 psycopg 3 驅動；預設值對應根目錄 docker-compose 的 PostgreSQL
    database_url: str = "postgresql+psycopg://energy:energy@localhost:5432/energy"


settings = Settings()
