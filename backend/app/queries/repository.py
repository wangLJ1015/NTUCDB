"""查詢的執行介面。

API 只透過 QueryRepository 讀取資料：正式環境用 SqlQueryRepository 執行組員寫的查詢檔，
測試可以換成 fake（backend/tests/queries/support/fake.py），所以查詢檔留空時 API 的
其他部分仍然可以開發與測試（藍圖第 4 節）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import psycopg

from app.queries.contract import QueryFile
from app.queries.loader import QueryCatalog, QueryNotImplemented, get_catalog


class QueryParamError(ValueError):
    """呼叫查詢時給的參數與查詢檔檔頭列出的不同。"""


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    type_oids: tuple[int, ...]
    rows: list[tuple[Any, ...]]

    def dicts(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, row, strict=True)) for row in self.rows]


def check_params(query: QueryFile, params: Mapping[str, Any]) -> None:
    expected, given = set(query.param_names), set(params)
    problems = []
    if expected - given:
        problems.append("缺少 " + "、".join(sorted(expected - given)))
    if given - expected:
        problems.append("多了 " + "、".join(sorted(given - expected)))
    if problems:
        raise QueryParamError(f"{query.query_id} 的參數不符：" + "；".join(problems))


def execute_sql(
    conn: psycopg.Connection, query: QueryFile, params: Mapping[str, Any]
) -> QueryResult:
    """執行一個已填寫的 SQL 查詢檔；參數一律以具名參數代入，不拼接字串。"""
    check_params(query, params)
    with conn.cursor(row_factory=psycopg.rows.tuple_row) as cur:
        cur.execute(query.body, dict(params))
        description = cur.description or []
        return QueryResult(
            columns=tuple(column.name for column in description),
            type_oids=tuple(column.type_code for column in description),
            rows=cur.fetchall(),
        )


class QueryRepository(Protocol):
    def run(self, query_id: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        """執行查詢目錄中的一個查詢，回傳每列一個 dict（欄位依查詢檔的 returns）。"""
        ...


class SqlQueryRepository:
    """在給定的連線（也就是呼叫者的交易）上執行查詢檔。"""

    def __init__(self, conn: psycopg.Connection, catalog: QueryCatalog | None = None) -> None:
        self._conn = conn
        self._catalog = catalog or get_catalog()

    def run(self, query_id: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        query = self._catalog.get(query_id, "sql")
        check_params(query, params)
        if query.is_blank:
            raise QueryNotImplemented(query_id)
        return execute_sql(self._conn, query, params).dicts()
