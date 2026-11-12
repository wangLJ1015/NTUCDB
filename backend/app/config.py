"""設定：從環境變數與專案根目錄的 .env 讀取（.env 不進版控，見 .env.example）。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    # PostgreSQL（Neon）：API 走 pooled 端點；migration、COPY、pg_dump 走 direct 端點。
    database_url: str | None = None
    database_url_direct: str | None = None
    test_database_url: str | None = None
    test_database_url_direct: str | None = None

    # MongoDB（Atlas）
    mongodb_uri: str | None = None
    mongodb_db: str = "ntucdb"
    mongodb_test_db: str = "ntucdb_test"

    gemini_api_key: str | None = None
    jwt_secret: str | None = None
    frontend_origins: str = "http://localhost:5173,http://localhost:5174"

    current_academic_year: int = 115
    current_term: int = 1

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def frontend_origin_list(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    def for_testing(self) -> "Settings":
        """自動測試只連 Neon 的 test branch 與 MongoDB 的測試資料庫。"""
        return self.model_copy(
            update={
                "database_url": self.test_database_url,
                "database_url_direct": self.test_database_url_direct,
                "mongodb_db": self.mongodb_test_db,
            }
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
