"""查詢合約：讀取 backend/app/sql/queries/ 的查詢檔並執行（藍圖第 4 節、P3）。

查詢本身由組員寫在查詢檔的開始標記與結束標記之間；這個套件只負責讀檔、檢查參數、
執行，以及在查詢檔仍是空白時回報 QueryNotImplemented（API 轉成 501）。
"""

from app.queries.contract import Field, QueryFile, QueryFileError, parse_query_file
from app.queries.loader import QueryCatalog, QueryNotImplemented, get_catalog
from app.queries.mongo import MongoQueryRunner, MongoResultError, render_pipeline
from app.queries.repository import (
    QueryParamError,
    QueryRepository,
    QueryResult,
    SqlQueryRepository,
    execute_sql,
)

__all__ = [
    "Field",
    "MongoQueryRunner",
    "MongoResultError",
    "QueryCatalog",
    "QueryFile",
    "QueryFileError",
    "QueryNotImplemented",
    "QueryParamError",
    "QueryRepository",
    "QueryResult",
    "SqlQueryRepository",
    "execute_sql",
    "get_catalog",
    "parse_query_file",
    "render_pipeline",
]
