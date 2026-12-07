"""設定：從環境變數與設定檔讀取（設定檔不進版控，見 .env.example）。

設定檔預設是專案根目錄的 `.env`。要改用另一份（例如寫入 production 用的 `.env.prod`，
藍圖 3.0.3 P4-1）時，在啟動前把環境變數 `NTUCDB_ENV_FILE` 設為它的路徑；腳本另外提供
`--env-file` 參數。相對路徑以專案根目錄為準。指定的檔案不存在時直接報錯，不會退回 `.env`。
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"
ENV_FILE_VAR = "NTUCDB_ENV_FILE"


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
    # P11 效能實驗用的 Neon `perf` branch（direct 端點），只有 scripts/perf.py 與
    # `scripts/migrate.py --target perf` 會用；實驗結束後刪除 branch，這一行也清空。
    perf_database_url_direct: str | None = None

    # MongoDB（Atlas）
    mongodb_uri: str | None = None
    mongodb_db: str = "ntucdb"
    mongodb_test_db: str = "ntucdb_test"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    jwt_secret: str | None = None
    frontend_origins: str = "http://localhost:5173,http://localhost:5174"

    current_academic_year: int = 115
    current_term: int = 1

    # 登入（api_spec.md 1.2；藍圖 3.0.12 P5-3、P5-4、P5-6）
    bcrypt_cost: int = 12
    session_ttl_seconds: int = 86_400
    login_max_failures: int = 5
    login_window_seconds: int = 900

    # 背景工作（api_spec.md 第 9 節）：AI 摘要批次每小時一次
    ai_jobs_enabled: bool = True
    ai_summary_interval_seconds: int = 3600
    ai_summary_batch_size: int = 20
    ai_summary_max_remarks: int = 30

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


def resolve_env_file(env_file: str | os.PathLike[str] | None = None) -> Path:
    """決定要讀哪一份設定檔：參數 → 環境變數 NTUCDB_ENV_FILE → 專案根目錄的 .env。

    明確指定（參數或環境變數）的檔案必須存在，避免打錯檔名時默默改用開發用的 .env。
    """
    chosen = env_file if env_file else os.environ.get(ENV_FILE_VAR) or None
    if chosen is None:
        return DEFAULT_ENV_FILE
    path = Path(chosen)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(f"找不到指定的設定檔：{path}")
    return path


def load_settings(env_file: str | os.PathLike[str] | None = None) -> Settings:
    return Settings(_env_file=resolve_env_file(env_file))


@lru_cache
def get_settings() -> Settings:
    return load_settings()
