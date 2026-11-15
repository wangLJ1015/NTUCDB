"""U03 歷年開課班次與教師（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal

from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U03"
DATASET, C = reviews()
# CS1010 在 114-1 再加一個沒有班次代碼的班次，檢查「空值在前」。
NO_CLASS = DATASET.offering("CS1010", 114, 1, "10000", [C.chang])


def test_order_and_known_rows(run: Runner) -> None:
    rows = run.check(course_code="CS1010")
    assert column(rows, "offering_id") == [C.o3, NO_CLASS, C.o1, C.o2]
    assert rows[2] == {
        "offering_id": C.o1,
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "class_code": "01",
        "offering_course_name": "程式設計",
        "status": "Active",
        "schedule_text": "一 2,3,4",
        "location_text": None,
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
        "remark_count": 2,
        "avg_score": Decimal("3.50"),
        "has_grade_report": True,
    }


def test_co_taught_offering_counts_are_not_inflated(run: Runner) -> None:
    row = run.check(course_code="CS1010")[0]
    assert row["instructor_ids"] == [C.lin, C.chen]
    assert row["instructor_names"] == ["林老師", "陳老師"]
    # 兩位教師、一份已公開評價（另一份已刪除）、一份成績。
    assert (row["remark_count"], row["avg_score"]) == (1, Decimal("3.00"))


def test_only_published_remarks_and_grades_count(run: Runner) -> None:
    rows = {row["offering_id"]: row for row in run.check(course_code="CS1010")}
    # o2 有一份已公開、一份被隱藏的評價，沒有成績。
    assert (rows[C.o2]["remark_count"], rows[C.o2]["has_grade_report"]) == (1, False)
    assert (rows[NO_CLASS]["remark_count"], rows[NO_CLASS]["avg_score"]) == (0, None)
    # o6 有一份公開的成績與一份待審的成績。
    rows = {row["offering_id"]: row for row in run.check(course_code="CS3030")}
    assert rows[C.o6]["has_grade_report"] is True
    assert rows[C.o5]["has_grade_report"] is False


def test_cancelled_and_merged_offerings_are_listed(run: Runner) -> None:
    rows = run.check(course_code="CS3030")
    assert [(r["offering_id"], r["status"]) for r in rows] == [
        (C.o7, "Cancelled"),
        (C.o6, "Active"),
        (C.o5, "Active"),
    ]
    assert rows[2]["offering_course_name"] == "資料庫系統概論"
    assert rows[0]["remark_count"] == 1


def test_summer_term_sorts_after_term_two(run: Runner) -> None:
    assert column(run.check(course_code="MA1000"), "offering_id") == [C.o10, C.o9]


def test_course_without_offerings(run: Runner) -> None:
    assert run.check(course_code="CS4040") == []
    assert run.check(course_code="CS3001") == []
    assert one(run.check(course_code="CS2020"))["avg_score"] is None
