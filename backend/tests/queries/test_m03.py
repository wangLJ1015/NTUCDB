"""M03 學期、課程、教師對應到班次（docs/spec/query_catalog.md）。"""

from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import campus

QUERY_ID = "M03"
DATASET, C = campus()
# 同一門課、同一學期再加一個沒有班次代碼的班次，用來檢查「空值在前」。
NO_CLASS = DATASET.offering("CS1010", 114, 1, "10000", [C.chang])


def test_by_course(run: Runner) -> None:
    rows = run.check(academic_year=114, term=1, course_code="CS1010", limit=50)
    assert [(r["offering_id"], r["class_code"], r["serial_no"]) for r in rows] == [
        (NO_CLASS, None, "10000"),
        (C.o1, "01", "10001"),
        (C.o2, "02", "10002"),
    ]
    assert rows[1] == {
        "offering_id": C.o1,
        "course_code": "CS1010",
        "course_name": "程式設計",
        "offering_course_name": "程式設計",
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "class_code": "01",
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
    }


def test_by_instructor(run: Runner) -> None:
    rows = run.check(academic_year=114, term=1, instructor_id=C.lin, limit=50)
    assert column(rows, "offering_id") == [C.o1, C.o6]


def test_by_keyword_matches_current_or_offering_name(run: Runner) -> None:
    rows = run.check(academic_year=114, term=1, q="資料", limit=50)
    assert column(rows, "course_code") == ["CS2020", "CS3030"]
    # 113-2 的班次當期課名是「資料庫系統概論」，目前課名是「資料庫管理」：兩者都能命中。
    by_old_name = one(run.check(academic_year=113, term=2, q="概論", limit=50))
    assert (by_old_name["offering_id"], by_old_name["course_name"]) == (C.o5, "資料庫管理")
    assert by_old_name["offering_course_name"] == "資料庫系統概論"
    rows = run.check(academic_year=113, term=2, q="管理", limit=50)
    assert column(rows, "offering_id") == [C.o5]


def test_conditions_are_combined(run: Runner) -> None:
    rows = run.check(
        academic_year=114, term=1, course_code="CS1010", instructor_id=C.chen, limit=50
    )
    assert column(rows, "offering_id") == [C.o2]
    assert run.check(academic_year=114, term=1, course_code="CS2020", q="程式", limit=50) == []
    rows = run.check(academic_year=114, term=1, instructor_id=C.lin, q="資料庫", limit=50)
    assert column(rows, "offering_id") == [C.o6]


def test_co_taught_offering_appears_once_with_all_instructors(run: Runner) -> None:
    for instructor in (C.lin, C.chen):
        row = one(run.check(academic_year=114, term=2, instructor_id=instructor, limit=50))
        assert row["offering_id"] == C.o3
        assert row["instructor_ids"] == [C.lin, C.chen]
        assert row["instructor_names"] == ["林老師", "陳老師"]


def test_cancelled_offerings_are_excluded(run: Runner) -> None:
    assert run.check(academic_year=114, term=2, course_code="CS3030", limit=50) == []


def test_merged_offering_is_listed_under_the_new_course(run: Runner) -> None:
    rows = run.check(academic_year=113, term=2, course_code="CS3030", limit=50)
    assert column(rows, "offering_id") == [C.o5]
    assert run.check(academic_year=113, term=2, course_code="CS3001", limit=50) == []


def test_wildcards_are_literal(run: Runner) -> None:
    assert run.check(academic_year=114, term=1, q="%", limit=50) == []
    assert run.check(academic_year=114, term=1, q="_", limit=50) == []


def test_limit(run: Runner) -> None:
    rows = run.check(academic_year=114, term=1, course_code="CS1010", limit=2)
    assert column(rows, "offering_id") == [NO_CLASS, C.o1]
