"""合約測試的執行與比對。

`Runner` 把一個查詢包成可以直接呼叫的物件，每個測試都會跑兩次：

* `fake`：用 fake repository（Python 算出的預期結果）。這一輪確認測試本身與測試資料
  沒有寫錯，查詢檔留空時也會通過。
* `sql`／`mongo`：執行組員寫在查詢檔裡的查詢。查詢檔仍是空白時標記為待完成（xfail），
  填寫之後就必須通過。

真正執行查詢的那一輪另外檢查：只用了檔頭列出的參數、回傳欄位的名稱與順序、欄位型態，
而且查詢是唯讀的。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import psycopg

from app.queries import QueryFile, execute_sql, render_pipeline
from app.queries.repository import check_params
from tests.queries.support.dataset import Dataset
from tests.queries.support.fake import FakeQueryRepository
from tests.queries.support.oracles import MONGO_ORACLES, SQL_ORACLES
from tests.queries.support.world import World

# 回傳欄位的型態（查詢檔 returns）對應到 PostgreSQL 的型態代號。varchar 欄位視同 text。
PG_TYPE_OIDS: dict[str, dict[int, str]] = {
    "text": {25: "text", 1043: "varchar"},
    "bigint": {20: "bigint"},
    "smallint": {21: "smallint"},
    "int": {23: "integer"},
    "numeric": {1700: "numeric"},
    "boolean": {16: "boolean"},
    "timestamptz": {1184: "timestamptz"},
    "text[]": {1009: "text[]", 1015: "varchar[]"},
    "bigint[]": {1016: "bigint[]"},
    "jsonb": {3802: "jsonb"},
}
_OID_NAMES = {oid: name for names in PG_TYPE_OIDS.values() for oid, name in names.items()}
_OID_NAMES.update({1082: "date", 1114: "timestamp", 114: "json", 701: "double precision"})
_OID_NAMES.update({700: "real", 1005: "smallint[]", 1007: "integer[]", 705: "unknown"})

MONGO_PYTHON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "int": (int,),
    "double": (float, int),
    "date": (datetime,),
}

Row = dict[str, Any]


class ContractViolation(AssertionError):
    """查詢的結果不符合查詢檔檔頭的合約。"""


def _type_name(oid: int) -> str:
    if oid in _OID_NAMES:
        return _OID_NAMES[oid]
    info = psycopg.postgres.types.get(oid)
    return info.name if info is not None else f"oid {oid}"


def check_placeholders(query: QueryFile) -> None:
    extra = query.placeholders() - set(query.param_names)
    if extra:
        raise ContractViolation(
            f"{query.query_id}：用了檔頭沒有列出的參數：{'、'.join(sorted(extra))}（通用要求 1）"
        )
    stray = query.stray_percent_lines()
    if stray:
        raise ContractViolation(
            f"{query.query_id}：查詢中的百分號要寫成 %%（例如 LIKE '%%' || ... ）；"
            f"有問題的是查詢本體的第 {'、'.join(map(str, stray))} 行"
        )


def check_columns(query: QueryFile, columns: tuple[str, ...], type_oids: tuple[int, ...]) -> None:
    expected = query.column_names
    if columns != expected:
        problems = []
        missing = [name for name in expected if name not in columns]
        extra = [name for name in columns if name not in expected]
        if missing:
            problems.append("缺少 " + "、".join(missing))
        if extra:
            problems.append("多了 " + "、".join(extra))
        if not problems:
            problems.append("順序不同")
        raise ContractViolation(
            f"{query.query_id}：回傳欄位與檔頭的 returns 不同（{'；'.join(problems)}）。\n"
            f"  預期：{', '.join(expected)}\n  實際：{', '.join(columns)}"
        )
    wrong = [
        f"{field.name} 應為 {field.type}，實際是 {_type_name(oid)}"
        for field, oid in zip(query.returns, type_oids, strict=True)
        if oid not in PG_TYPE_OIDS[field.type]
    ]
    if wrong:
        raise ContractViolation(
            f"{query.query_id}：回傳欄位的型態與檔頭的 returns 不同（必要時用 CAST 或 ::）：\n  "
            + "\n  ".join(wrong)
        )


def check_documents(query: QueryFile, documents: list[Row]) -> None:
    expected = set(query.column_names)
    for index, document in enumerate(documents, start=1):
        if set(document) != expected:
            raise ContractViolation(
                f"{query.query_id}：第 {index} 筆的欄位與檔頭的 returns 不同"
                f"（記得去掉 _id）。\n  預期：{sorted(expected)}\n  實際：{sorted(document)}"
            )
        for field in query.returns:
            value = document[field.name]
            allowed = MONGO_PYTHON_TYPES[field.type]
            if isinstance(value, bool) or not isinstance(value, allowed):
                raise ContractViolation(
                    f"{query.query_id}：第 {index} 筆的 {field.name} 應為 {field.type}，"
                    f"實際是 {type(value).__name__}（{value!r}）"
                )


# ---- 比對 ------------------------------------------------------------------


def same(actual: Any, expected: Any, tolerance: Decimal | None = None) -> bool:
    """兩個值是否相同。數字不論 int、Decimal 或 float 都以數值比較；
    JSON 裡以字串表示的時間，與預期的時間比較同一個時間點。"""
    if actual is None or expected is None:
        return actual is None and expected is None
    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual is expected
    if isinstance(expected, int | float | Decimal):
        if not isinstance(actual, int | float | Decimal):
            return False
        difference = abs(Decimal(str(actual)) - Decimal(str(expected)))
        return difference <= (tolerance or 0)
    if isinstance(expected, datetime):
        if isinstance(actual, str):
            try:
                actual = datetime.fromisoformat(actual)
            except ValueError:
                return False
        return isinstance(actual, datetime) and actual.tzinfo is not None and actual == expected
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(same(a, e) for a, e in zip(actual, expected, strict=True))
        )
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and set(actual) == set(expected)
            and all(same(actual[key], value) for key, value in expected.items())
        )
    return actual == expected


def conform(actual: Any, expected: Any) -> Any:
    """把已經比對相同（`same`）的實際值轉成與預期值相同的 Python 型態。

    jsonb 欄位讀回來時，時間是 ISO 8601 字串、數字是 int 或 float；預期值用的是
    datetime 與 Decimal。其餘的值原樣回傳。
    """
    if isinstance(expected, datetime) and isinstance(actual, str):
        return datetime.fromisoformat(actual)
    if (
        isinstance(expected, Decimal)
        and isinstance(actual, int | float)
        and not isinstance(actual, bool)
    ):
        return Decimal(str(actual))
    if isinstance(expected, list) and isinstance(actual, list):
        return [conform(a, e) for a, e in zip(actual, expected, strict=True)]
    if isinstance(expected, dict) and isinstance(actual, dict):
        return {key: conform(value, expected.get(key)) for key, value in actual.items()}
    return actual


def _show(value: Any) -> str:
    text = repr(value) if not isinstance(value, datetime | Decimal) else str(value)
    return text if len(text) <= 300 else text[:300] + "…"


def assert_rows(
    query_id: str,
    actual: list[Row],
    expected: list[Row],
    *,
    params: Mapping[str, Any],
    approx: Mapping[str, str] | None = None,
) -> None:
    """逐列、逐欄比對（列的順序也要相同）；不同時列出前幾個差異。"""
    tolerances = {name: Decimal(value) for name, value in (approx or {}).items()}
    differences: list[str] = []
    if len(actual) != len(expected):
        differences.append(f"列數不同：預期 {len(expected)} 列，實際 {len(actual)} 列")
    for index, (got, want) in enumerate(zip(actual, expected, strict=False), start=1):
        for column, value in want.items():
            if not same(got.get(column), value, tolerances.get(column)):
                differences.append(
                    f"第 {index} 列的 {column}：預期 {_show(value)}，實際 {_show(got.get(column))}"
                )
    if differences:
        shown = differences[:8]
        if len(differences) > len(shown):
            shown.append(f"……另有 {len(differences) - len(shown)} 處不同")
        first = next(iter(expected[0])) if expected else None
        if first is not None and len(actual) != len(expected):
            shown.append(f"預期的 {first}：{[row[first] for row in expected][:20]}")
            shown.append(f"實際的 {first}：{[row.get(first) for row in actual][:20]}")
        raise AssertionError(
            f"{query_id} 的結果與預期不同。\n參數：{dict(params)}\n  " + "\n  ".join(shown)
        )


# ---- 執行 ------------------------------------------------------------------


class Runner:
    """一個查詢在一種執行方式下的入口。

    `runner(**params)` 執行查詢並回傳每列一個 dict；檔頭標為 NULL 的參數可以省略（視為空值）。
    `runner.check(**params)` 另外和 Python 算出的預期結果逐列比對，再回傳結果；回傳前把
    jsonb 欄位中的時間字串與數字轉成 datetime 與 Decimal，所以可以直接和已知答案比較。
    要和手寫的已知答案比較時一律用 `check`。
    """

    def __init__(
        self,
        query: QueryFile,
        mode: str,
        dataset: Dataset,
        *,
        now: datetime,
        conn: psycopg.Connection | None = None,
        collection: Any = None,
        oracle: Callable[[World, dict[str, Any]], list[Row]] | None = None,
    ) -> None:
        self.query = query
        self.mode = mode  # fake、sql 或 mongo
        self.dataset = dataset
        self.world = World(dataset, now)
        self._conn = conn
        self._collection = collection
        # 目錄內的查詢由 fake repository 回答；示範查詢（不在目錄內）另外給 oracle。
        self._oracle = oracle
        self._fake = FakeQueryRepository(dataset, now=now)
        self.last_params: dict[str, Any] = {}

    def _params(self, given: Mapping[str, Any]) -> dict[str, Any]:
        params = {field.name: None for field in self.query.params if field.nullable}
        params.update(given)
        return params

    def expected(self, **given: Any) -> list[Row]:
        if self._oracle is not None:
            return self._oracle(self.world, self._params(given))
        oracles = SQL_ORACLES if self.query.kind == "sql" else MONGO_ORACLES
        return oracles[self.query.query_id](self.world, self._params(given))

    def __call__(self, **given: Any) -> list[Row]:
        params = self._params(given)
        self.last_params = params
        if self.mode == "fake":
            if self._oracle is not None:
                check_params(self.query, params)
                return self._oracle(self.world, params)
            if self.query.kind == "sql":
                return self._fake.run(self.query.query_id, params)
            return self._fake.run_mongo(self.query.query_id, params)
        if self.mode == "sql":
            assert self._conn is not None
            check_placeholders(self.query)
            # 在唯讀的子交易中執行：查詢若寫入資料會直接報錯，結束後一律回復。
            with self._conn.transaction(force_rollback=True):
                self._conn.execute("SET LOCAL transaction_read_only = on")
                result = execute_sql(self._conn, self.query, params)
            check_columns(self.query, result.columns, result.type_oids)
            return result.dicts()
        check_placeholders(self.query)
        documents = list(self._collection.aggregate(render_pipeline(self.query, params)))
        check_documents(self.query, documents)
        return [
            {name: document[name] for name in self.query.column_names} for document in documents
        ]

    def check(
        self,
        *,
        approx: Mapping[str, str] | None = None,
        transform: Callable[[Row], Row] | None = None,
        **given: Any,
    ) -> list[Row]:
        rows = self(**given)
        expected = self.expected(**given)
        if transform is not None:
            rows = [transform(dict(row)) for row in rows]
            expected = [transform(dict(row)) for row in expected]
        assert_rows(self.query.query_id, rows, expected, params=self.last_params, approx=approx)
        # 比對通過後，把 JSON 裡的時間字串與數字換成和預期相同的 Python 型態，
        # 測試接著用 == 與手寫的已知答案比較時，兩種執行方式的結果才一致。
        return [conform(got, want) for got, want in zip(rows, expected, strict=True)]


def one(rows: list[Row]) -> Row:
    assert len(rows) == 1, f"預期恰好一列，實際 {len(rows)} 列"
    return rows[0]


def column(rows: list[Row], name: str) -> list[Any]:
    return [row[name] for row in rows]
