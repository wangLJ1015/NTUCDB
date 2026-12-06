"""MongoDB 查詢檔：把本體的 JSON 轉成 aggregation pipeline，並代入具名參數。

本體是一個 JSON 陣列（pipeline 的各個階段）。參數寫成內容恰好是 `%(名稱)s` 的字串，
代入時整個字串換成參數的值，型態不變（日期仍是日期、整數仍是整數）：

    {"$match": {"ts": {"$gte": "%(since)s", "$lt": "%(until)s"}}}

本體中以 `//` 開頭的整行是註解。

`MongoQueryRunner` 是 API 執行 MongoDB 查詢檔的唯一呼叫點（`transactions.md` AL-23）：
把 `render_pipeline()` 產生的 pipeline 直接交給 `aggregate()`，不另寫任何讀取或 pipeline
階段；回傳前做與合約測試相同的回傳欄位檢查。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pymongo.database import Database as MongoDatabase

from app.queries.contract import QueryFile, QueryFileError
from app.queries.loader import QueryNotImplemented
from app.queries.repository import check_params

_PLACEHOLDER_RE = re.compile(r"^%\((\w+)\)s$")


def _substitute(node: Any, params: Mapping[str, Any], query_id: str) -> Any:
    if isinstance(node, str):
        match = _PLACEHOLDER_RE.match(node)
        if not match:
            return node
        if match.group(1) not in params:
            raise QueryFileError(f"{query_id}：本體用了檔頭沒有列出的參數 {match.group(1)}")
        return params[match.group(1)]
    if isinstance(node, list):
        return [_substitute(item, params, query_id) for item in node]
    if isinstance(node, dict):
        return {key: _substitute(value, params, query_id) for key, value in node.items()}
    return node


def render_pipeline(query: QueryFile, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    if query.kind != "mongo":
        raise QueryFileError(f"{query.query_id}：不是 MongoDB 查詢檔")
    check_params(query, params)
    if query.is_blank:
        raise QueryNotImplemented(query.query_id)
    source = "\n".join(
        "" if line.lstrip().startswith("//") else line for line in query.body.splitlines()
    )
    try:
        pipeline = json.loads(source)
    except json.JSONDecodeError as exc:
        raise QueryFileError(
            f"{query.query_id}：本體不是合法的 JSON（本體第 {exc.lineno} 行：{exc.msg}）"
        ) from None
    if not isinstance(pipeline, list) or not all(isinstance(stage, dict) for stage in pipeline):
        raise QueryFileError(f"{query.query_id}：本體必須是 JSON 陣列，每個元素是一個階段")
    return _substitute(pipeline, params, query.query_id)


# 回傳欄位的型態（查詢檔 returns）對應到 Python 的型態。合約測試用同一份檢查。
MONGO_PYTHON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "int": (int,),
    "double": (float, int),
    "date": (datetime,),
}


class MongoResultError(RuntimeError):
    """MongoDB 查詢檔的結果不符合檔頭的 returns。"""


def check_documents(query: QueryFile, documents: list[dict[str, Any]]) -> None:
    """每一筆的欄位名稱與檔頭的 returns 相同，型態也相符。"""
    expected = set(query.column_names)
    for index, document in enumerate(documents, start=1):
        if set(document) != expected:
            raise MongoResultError(
                f"{query.query_id}：第 {index} 筆的欄位與檔頭的 returns 不同"
                f"（記得去掉 _id）。\n  預期：{sorted(expected)}\n  實際：{sorted(document)}"
            )
        for field in query.returns:
            value = document[field.name]
            allowed = MONGO_PYTHON_TYPES[field.type]
            if isinstance(value, bool) or not isinstance(value, allowed):
                raise MongoResultError(
                    f"{query.query_id}：第 {index} 筆的 {field.name} 應為 {field.type}，"
                    f"實際是 {type(value).__name__}（{value!r}）"
                )


class MongoQueryRunner:
    """執行組員撰寫的 MongoDB 查詢檔（AL-23）。集合名稱取自查詢檔檔頭的 collection。"""

    def __init__(self, database: MongoDatabase) -> None:
        self._database = database

    def __call__(self, query: QueryFile, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        if query.kind != "mongo" or query.collection is None:
            raise QueryFileError(f"{query.query_id}：不是 MongoDB 查詢檔")
        collection = self._database[query.collection]
        documents = list(collection.aggregate(render_pipeline(query, params)))
        check_documents(query, documents)
        return documents
