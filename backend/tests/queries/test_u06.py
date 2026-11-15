"""U06 各班次成績分布（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U06"
DATASET, C = reviews()


def test_order_and_latest_flag(run: Runner) -> None:
    rows = run.check(course_code="CS1010")
    # o3（114-2）在前；o1 內最新的一份在前，其餘由新到舊。g3 待審、g4 退回不出現。
    assert [(r["offering_id"], r["report_id"], r["is_latest"]) for r in rows] == [
        (C.o3, C.g6, True),
        (C.o1, C.g8, True),
        (C.o1, C.g2, False),
        (C.o1, C.g1, False),
    ]


def test_same_submitted_at_takes_the_larger_report_id(run: Runner) -> None:
    rows = run.check(course_code="CS1010", offering_id=C.o1)
    assert column(rows, "report_id") == [C.g8, C.g2, C.g1]
    assert rows[0]["submitted_at"] == rows[1]["submitted_at"] == ts("2026-02-15 10:00")
    assert column(rows, "is_latest") == [True, False, False]


def test_known_row(run: Runner) -> None:
    row = run.check(course_code="CS1010", offering_id=C.o1)[2]
    assert row == {
        "offering_id": C.o1,
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "class_code": "01",
        "offering_course_name": "程式設計",
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
        "report_id": C.g1,
        "class_size": 60,
        "pct_a_plus": Decimal("10"),
        "pct_a": Decimal("20"),
        "pct_a_minus": Decimal("20"),
        "pct_b_plus": Decimal("20"),
        "pct_b": Decimal("10"),
        "pct_b_minus": Decimal("10"),
        "pct_c_plus": Decimal("5"),
        "pct_c": Decimal("5"),
        "pct_c_minus": None,
        "pct_f": None,
        "submitted_at": ts("2026-01-10 10:00"),
        "is_latest": False,
    }


def test_reports_are_not_merged_and_teachers_do_not_duplicate_rows(run: Runner) -> None:
    row = one(run.check(course_code="CS1010", offering_id=C.o3))
    assert row["instructor_ids"] == [C.lin, C.chen]
    assert (row["pct_a"], row["pct_a_plus"], row["class_size"]) == (Decimal("100"), None, None)


def test_pending_reports_are_excluded(run: Runner) -> None:
    row = one(run.check(course_code="CS3030"))
    assert (row["report_id"], row["is_latest"]) == (C.g5, True)


def test_offerings_without_published_reports_are_not_returned(run: Runner) -> None:
    assert run.check(course_code="CS1010", offering_id=C.o2) == []
    assert run.check(course_code="CS2020") == []
    # 班次不屬於這門課。
    assert run.check(course_code="CS3030", offering_id=C.o1) == []
