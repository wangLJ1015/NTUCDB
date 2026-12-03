"""MongoDB 連線（行為資料，規格見 docs/spec/nosql_spec.md）。

MongoDB 連不上不影響 API：健康檢查回報 down。行為事件的寫入另用一條逾時較短的連線，
在背景執行緒進行（app.behavior）。
"""

import logging

from pymongo import MongoClient
from pymongo.database import Database as MongoDatabase

logger = logging.getLogger(__name__)


class Mongo:
    def __init__(self, uri: str | None, db_name: str) -> None:
        self._db_name = db_name
        self._client: MongoClient | None = None
        if uri:
            # MongoClient 建立時不連線，第一次操作才連。
            self._client = MongoClient(
                uri,
                serverSelectionTimeoutMS=3000,
                connectTimeoutMS=3000,
                tz_aware=True,
            )

    @property
    def configured(self) -> bool:
        return self._client is not None

    @property
    def db(self) -> MongoDatabase:
        if self._client is None:
            raise RuntimeError("MONGODB_URI 尚未設定")
        return self._client[self._db_name]

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def ping(self) -> bool:
        if self._client is None:
            return False
        try:
            self._client.admin.command("ping")
            return True
        except Exception:
            logger.warning("MongoDB 連線測試失敗", exc_info=True)
            return False
