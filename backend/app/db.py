"""PostgreSQL 連線池（psycopg 3，純 SQL，不用 ORM）。

API 走 Neon 的 pooled 端點（PgBouncer transaction mode），所以：
- 關閉 prepared statement（prepare_threshold=None）；
- 不用 session 層級的 SET、advisory lock、LISTEN/NOTIFY。
"""

import logging
from contextlib import AbstractContextManager

import psycopg
from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)

# AL-17（docs/spec/transactions.md 第 4 節）：健康檢查的連線測試，不讀任何表。
PING_SQL = "SELECT 1 -- AL-17"


class Database:
    def __init__(self, conninfo: str | None, *, max_size: int = 10) -> None:
        self._pool: ConnectionPool | None = None
        if conninfo:
            self._pool = ConnectionPool(
                conninfo,
                min_size=1,
                max_size=max_size,
                open=False,
                timeout=5,
                kwargs={"prepare_threshold": None, "connect_timeout": 5},
            )

    @property
    def configured(self) -> bool:
        return self._pool is not None

    def open(self) -> None:
        # 不等待連線建立：資料庫連不上時後端仍要能啟動，由健康檢查回 503。
        if self._pool is not None:
            self._pool.open(wait=False)

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    def connection(self) -> AbstractContextManager[psycopg.Connection]:
        """取得一條連線；離開 with 區塊時提交，發生例外時回滾。"""
        if self._pool is None:
            raise RuntimeError("DATABASE_URL 尚未設定")
        return self._pool.connection()

    def ping(self) -> bool:
        if self._pool is None:
            return False
        try:
            with self._pool.connection(timeout=5) as conn:
                conn.execute(PING_SQL)
            return True
        except Exception:
            logger.warning("PostgreSQL 連線測試失敗", exc_info=True)
            return False
