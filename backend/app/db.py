"""PostgreSQL 連線池與交易（psycopg 3，純 SQL，不用 ORM）。

API 走 Neon 的 pooled 端點（PgBouncer transaction mode），所以：
- 關閉 prepared statement（prepare_threshold=None）；
- 不用 session 層級的 SET、advisory lock、LISTEN/NOTIFY，只用交易層級的設定。

交易的約定見 docs/spec/transactions.md 第 1 節：
- 一個寫入 API 請求就是一個交易（`Database.write`），隔離等級為預設的 READ COMMITTED；
  遇到死結或序列化失敗時整筆重試，重試 3 次仍失敗回 409 `concurrent_conflict`。
- SSE 廣播、行為紀錄等交易以外的動作以 `Tx.after_commit` 登記，提交成功後才執行。
- 讀取端點依序呼叫多個查詢時用 `REPEATABLE READ READ ONLY`（第 6 節）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any, TypeVar

import psycopg
from psycopg import errors as pgerrors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app.dberrors import map_db_error
from app.errors import ApiError
from app.events import EventBroker
from app.queries import QueryCatalog, SqlQueryRepository, get_catalog

logger = logging.getLogger(__name__)

T = TypeVar("T")

# AL-17（docs/spec/transactions.md 第 4 節）：健康檢查的連線測試，不讀任何表。
PING_SQL = "SELECT 1 -- AL-17"
SNAPSHOT_BEGIN = "BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY"

# transactions.md 1.1「重試」：第一次加上重試 3 次。
MAX_ATTEMPTS = 4
RETRYABLE = (pgerrors.DeadlockDetected, pgerrors.SerializationFailure)


class RetryTransaction(Exception):
    """交易內發現讀到的上層列已改變（例如 AL-15、W-30 恢復時期間發生整併），整筆重試。"""


def unavailable() -> ApiError:
    return ApiError(503, "service_unavailable", "資料庫暫時無法連線")


class Tx:
    """一個寫入交易。SQL 一律以具名參數執行（%(name)s），不拼接字串。"""

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self._after: list[Callable[[], None]] = []
        self.events: list[tuple[str, dict[str, Any]]] = []

    def execute(self, sql: str, params: Mapping[str, Any] | None = None) -> psycopg.Cursor:
        cur = self.conn.cursor(row_factory=dict_row)
        cur.execute(sql, params)
        return cur

    def one(self, sql: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        return self.execute(sql, params).fetchone()

    def all(self, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        return self.execute(sql, params).fetchall()

    def many(self, sql: str, params_seq: list[Mapping[str, Any]]) -> None:
        if params_seq:
            with self.conn.cursor() as cur:
                cur.executemany(sql, params_seq)

    def after_commit(self, callback: Callable[[], None]) -> None:
        self._after.append(callback)

    def emit(self, name: str, **data: Any) -> None:
        """登記一個 SSE 事件（api_spec.md 第 8 節）；提交成功後才廣播，回滾時不廣播。"""
        if (name, data) not in self.events:
            self.events.append((name, data))

    def run_after_commit(self, broker: EventBroker | None = None) -> None:
        if broker is not None:
            for name, data in self.events:
                try:
                    broker.publish(name, **data)
                except Exception:
                    logger.exception("SSE 廣播失敗")
        for callback in self._after:
            try:
                callback()
            except Exception:
                # 提交後的動作（SSE、行為紀錄、排入背景工作）失敗不影響已提交的結果。
                logger.exception("交易提交後的動作失敗")


class Database:
    def __init__(
        self,
        conninfo: str | None,
        *,
        max_size: int = 10,
        configure: Callable[[psycopg.Connection], None] | None = None,
        catalog: QueryCatalog | None = None,
    ) -> None:
        self._pool: ConnectionPool | None = None
        self.catalog = catalog
        self.broker: EventBroker | None = None
        if conninfo:
            self._pool = ConnectionPool(
                conninfo,
                min_size=1,
                max_size=max_size,
                open=False,
                timeout=5,
                configure=configure,
                # 連線以 autocommit 開啟：只呼叫一個查詢的讀取直接以單一語句執行（READ
                # COMMITTED，一個語句就是一個快照），不必另送 BEGIN 與 COMMIT；寫入與快照
                # 讀取仍明確開始交易。每次往返 Neon 約 100 ms，這樣讀取只需一次往返。
                kwargs={"prepare_threshold": None, "connect_timeout": 5, "autocommit": True},
            )

    @property
    def configured(self) -> bool:
        return self._pool is not None

    def catalog_or_default(self) -> QueryCatalog:
        return self.catalog or get_catalog()

    def open(self) -> None:
        # 不等待連線建立：資料庫連不上時後端仍要能啟動，由健康檢查回 503。
        if self._pool is not None:
            self._pool.open(wait=False)

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    def connection(self) -> AbstractContextManager[psycopg.Connection]:
        """取得一條 autocommit 的連線；交易由呼叫者明確開始（read、write）。"""
        if self._pool is None:
            raise unavailable()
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

    # ------------------------------------------------------------------
    # 讀取：只透過查詢檔（QueryRepository）
    # ------------------------------------------------------------------

    def read(self, fn: Callable[[SqlQueryRepository], T], *, snapshot: bool = False) -> T:
        """執行讀取。只呼叫一個查詢時以單一語句執行（預設的 READ COMMITTED）；
        snapshot=True 時整段在一個 REPEATABLE READ READ ONLY 交易中執行，所有查詢看到
        同一個快照（R-05，transactions.md 第 6 節）。"""
        try:
            with self.connection() as conn:
                repo = SqlQueryRepository(conn, self.catalog)
                if not snapshot:
                    return fn(repo)
                conn.execute(SNAPSHOT_BEGIN)
                try:
                    result = fn(repo)
                except BaseException:
                    if conn.info.transaction_status != psycopg.pq.TransactionStatus.UNKNOWN:
                        conn.execute("ROLLBACK")
                    raise
                conn.execute("COMMIT")
                return result
        except (psycopg.OperationalError, PoolTimeout) as exc:
            logger.warning("讀取時資料庫無法連線：%s", exc)
            raise unavailable() from None
        except psycopg.Error as exc:
            raise map_db_error(exc) from exc

    # ------------------------------------------------------------------
    # 寫入：一個請求一個交易，死結與序列化失敗時重試
    # ------------------------------------------------------------------

    def write(self, fn: Callable[[Tx], T]) -> T:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                with self.connection() as conn:
                    tx = Tx(conn)
                    with conn.transaction():
                        result = fn(tx)
            except (*RETRYABLE, RetryTransaction) as exc:
                logger.info("交易第 %d 次因 %s 失敗", attempt, type(exc).__name__)
                if attempt == MAX_ATTEMPTS:
                    raise ApiError(
                        409, "concurrent_conflict", "同時有其他操作，請稍後再試"
                    ) from None
                continue
            except (psycopg.OperationalError, PoolTimeout) as exc:
                if isinstance(exc, psycopg.errors.QueryCanceled):
                    raise map_db_error(exc) from exc
                logger.warning("寫入時資料庫無法連線：%s", exc)
                raise unavailable() from None
            except psycopg.Error as exc:
                raise map_db_error(exc) from exc
            tx.run_after_commit(self.broker)
            return result
        raise AssertionError("unreachable")
