"""MongoDB 查詢檔：把本體的 JSON 轉成 aggregation pipeline，並代入具名參數。

本體是一個 JSON 陣列（pipeline 的各個階段）。參數寫成內容恰好是 `%(名稱)s` 的字串，
代入時整個字串換成參數的值，型態不變（日期仍是日期、整數仍是整數）：

    {"$match": {"ts": {"$gte": "%(since)s", "$lt": "%(until)s"}}}

本體中以 `//` 開頭的整行是註解。這裡只產生 pipeline，不連線、不執行。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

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
