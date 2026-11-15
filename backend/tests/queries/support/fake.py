"""Fake repository：不連資料庫，以 Python 在記憶體中的測試資料上回答查詢。

藍圖第 4 節：查詢檔留空時，後端用 fake repository 完成自己的測試。它和
`app.queries.SqlQueryRepository` 有相同的 `run()`，P5 的 API 測試可以直接換上：

    dataset = Dataset()
    ...                                   # 建立測試資料
    repo = FakeQueryRepository(dataset)
    repo.run("U04", {...})                # 回傳的欄位與查詢檔的 returns 相同

`pending` 可以指定幾個查詢假裝尚未完成（丟出 QueryNotImplemented），用來測試 501。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from app.queries import QueryCatalog, QueryNotImplemented, get_catalog
from app.queries.repository import check_params
from tests.queries.support.dataset import T0, Dataset
from tests.queries.support.oracles import MONGO_ORACLES, SQL_ORACLES
from tests.queries.support.world import World


class FakeQueryRepository:
    def __init__(
        self,
        dataset: Dataset,
        *,
        catalog: QueryCatalog | None = None,
        now: datetime = T0,
        pending: Iterable[str] = (),
    ) -> None:
        self._dataset = dataset
        self._catalog = catalog or get_catalog()
        self._now = now
        self._pending = set(pending)

    def _answer(self, query_id: str, kind: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        query = self._catalog.get(query_id, kind)
        check_params(query, params)
        if query_id in self._pending:
            raise QueryNotImplemented(query_id)
        oracle = (SQL_ORACLES if kind == "sql" else MONGO_ORACLES)[query_id]
        # 每次呼叫都重新建立索引，所以測試中途修改 dataset 也會反映在結果上。
        rows = oracle(World(self._dataset, self._now), dict(params))
        for row in rows:
            if tuple(row) != query.column_names:
                raise AssertionError(
                    f"{query_id} 的 fake 結果欄位與查詢檔的 returns 不同：{list(row)}"
                )
        return rows

    def run(self, query_id: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        return self._answer(query_id, "sql", params)

    def run_mongo(self, query_id: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        return self._answer(query_id, "mongo", params)
