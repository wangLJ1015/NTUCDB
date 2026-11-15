"""N02 〔MongoDB＋SQL〕高瀏覽但評價少的課程（docs/spec/query_catalog.md）。

MongoDB 部分的瀏覽事件（期間 03-01 到 03-08）：
    MA9000  4 次、4 位訪客（課程已刪除）     CS1010  5 次、3 位訪客
    CS3001  2 次、2 位訪客（已併入 CS3030）  CS3030  3 次、2 位訪客
    EE1000  2 次、2 位訪客                   XX0000  1 次（課號不存在）
SQL 部分的課程與評價見 scenarios.reviews()。
"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column
from tests.queries.support.scenarios import reviews

QUERY_ID = "N02"
DATASET, C = reviews()

SINCE, UNTIL = ts("2026-03-01 00:00"), ts("2026-03-08 00:00")

for code, visitors in {
    "MA9000": ["v1", "v2", "v3", "v4"],
    "CS1010": ["v1", "v1", "v2", "v3", "v3"],
    "CS3001": ["v1", "v4"],
    "CS3030": ["v1", "v2", "v2"],
    "EE1000": ["v5", "v6"],
    "XX0000": ["v1"],
}.items():
    for index, visitor in enumerate(visitors):
        DATASET.view_event(code, ts(f"2026-03-02 10:0{index}"), visitor)
# 期間的兩端與期間之外。
DATASET.view_event("EE1000", UNTIL, "v7")
DATASET.view_event("CS2020", ts("2026-02-20 10:00"), "v1")
DATASET.view_event("CS2020", SINCE, "v1")

MONGO_RESULT = [
    {"course_code": "MA9000", "view_count": 4, "distinct_visitors": 4},
    {"course_code": "CS1010", "view_count": 5, "distinct_visitors": 3},
    {"course_code": "CS3001", "view_count": 2, "distinct_visitors": 2},
    {"course_code": "CS3030", "view_count": 3, "distinct_visitors": 2},
    {"course_code": "EE1000", "view_count": 2, "distinct_visitors": 2},
    {"course_code": "CS2020", "view_count": 1, "distinct_visitors": 1},
    {"course_code": "XX0000", "view_count": 1, "distinct_visitors": 1},
]


# ---- MongoDB 部分 ----------------------------------------------------------


def test_mongo_part_known_rows(run_mongo: Runner) -> None:
    assert run_mongo.check(since=SINCE, until=UNTIL, top_n=50) == MONGO_RESULT


def test_mongo_part_time_range_and_top_n(run_mongo: Runner) -> None:
    rows = run_mongo.check(since=SINCE, until=UNTIL, top_n=2)
    assert column(rows, "course_code") == ["MA9000", "CS1010"]
    rows = run_mongo.check(since=ts("2026-02-01 00:00"), until=SINCE, top_n=50)
    assert rows == [{"course_code": "CS2020", "view_count": 1, "distinct_visitors": 1}]
    rows = run_mongo.check(since=UNTIL, until=ts("2026-03-09 00:00"), top_n=50)
    assert rows == [{"course_code": "EE1000", "view_count": 1, "distinct_visitors": 1}]


# ---- SQL 部分 --------------------------------------------------------------


def sql_part(run: Runner, **given: Any) -> list[dict[str, Any]]:
    """API 把 MongoDB 部分的結果依原順序拆成三個等長陣列（要求 2）。"""
    params = {
        "course_codes": [row["course_code"] for row in MONGO_RESULT],
        "view_counts": [row["view_count"] for row in MONGO_RESULT],
        "visitor_counts": [row["distinct_visitors"] for row in MONGO_RESULT],
        "max_remarks": 10,
        "recent_since": ts("2026-03-01 00:00"),
        "limit": 50,
    }
    params.update(given)
    return run.check(**params)


def test_sql_part_known_rows(run: Runner) -> None:
    rows = sql_part(run)
    d = Decimal
    assert [tuple(row.values()) for row in rows] == [
        # 舊課號 CS3001 的瀏覽併到 CS3030：訪客 2 + 2、瀏覽 2 + 3。
        ("CS3030", "資料庫管理", "資訊工程學系", 4, 5, 3, 1, d("1.33"), 1),
        ("CS1010", "程式設計", "資訊工程學系", 3, 5, 4, 1, d("0.75"), 2),
        ("EE1000", "電路學", "電機工程學系", 2, 2, 1, 0, d("2.00"), 3),
        # 沒有任何已公開評價。
        ("CS2020", "資料結構", "資訊工程學系", 1, 1, 0, 0, None, 4),
    ]
    assert list(rows[0]) == [
        "course_code", "course_name", "dept_name", "distinct_visitors", "view_count",
        "published_remark_count", "recent_remark_count", "visitors_per_remark", "rank",
    ]  # fmt: skip


def test_unknown_and_deleted_courses_are_ignored(run: Runner) -> None:
    codes = column(sql_part(run), "course_code")
    assert "XX0000" not in codes and "MA9000" not in codes and "CS3001" not in codes


def test_max_remarks_and_limit(run: Runner) -> None:
    rows = sql_part(run, max_remarks=1)
    assert [(row["course_code"], row["rank"]) for row in rows] == [("EE1000", 1), ("CS2020", 2)]
    assert column(sql_part(run, limit=2), "course_code") == ["CS3030", "CS1010"]
    assert column(sql_part(run, max_remarks=0), "course_code") == ["CS2020"]


def test_ties_order_by_fewer_remarks_then_code(run: Runner) -> None:
    rows = sql_part(
        run,
        course_codes=["EE1000", "CS2020", "CS4040", "CS1010"],
        view_counts=[9, 9, 9, 9],
        visitor_counts=[7, 7, 7, 7],
    )
    assert [(row["course_code"], row["published_remark_count"], row["rank"]) for row in rows] == [
        ("CS2020", 0, 1),
        ("CS4040", 0, 2),
        ("EE1000", 1, 3),
        ("CS1010", 4, 4),
    ]


def test_recent_remarks_and_empty_input(run: Runner) -> None:
    rows = {row["course_code"]: row for row in sql_part(run, recent_since=ts("2026-02-01 00:00"))}
    # CS1010 的四份評價都在 2 月之後公開；CS3030 的 r10 在 1 月公開。
    assert (rows["CS1010"]["recent_remark_count"], rows["CS3030"]["recent_remark_count"]) == (4, 2)
    assert sql_part(run, course_codes=[], view_counts=[], visitor_counts=[]) == []
