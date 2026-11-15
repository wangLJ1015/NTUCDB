"""B05 課程整併影響範圍預覽（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "B05"
DATASET, C = reviews()


def test_one_row_per_offering_of_the_source_course(run: Runner) -> None:
    rows = run.check(from_course_code="CS1010", into_course_code="CS2020")
    assert column(rows, "offering_id") == [C.o3, C.o1, C.o2]
    assert rows[1] == {
        "offering_id": C.o1,
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "class_code": "01",
        "offering_course_name": "程式設計",
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
        # r1、r2 已公開，r5 待審，r8 退回：所有狀態都算。
        "internal_count": 4,
        "external_count": 0,
        "published_remark_count": 2,
        # g1、g2、g8 公開，g3 待審，g4 退回。
        "grade_report_count": 5,
        # r1 的兩則 Visible 留言（另有 Hidden、Deleted 各一則）。
        "comment_count": 2,
        # r1 三個讚、r2 一個。
        "like_count": 4,
    }


def test_counts_do_not_inflate_each_other(run: Runner) -> None:
    rows = {
        row["offering_id"]: row
        for row in run.check(from_course_code="CS1010", into_course_code="CS2020")
    }
    co_taught = rows[C.o3]  # 兩位教師；r3 站外已公開、r7 站內已刪除
    assert co_taught["instructor_ids"] == [C.lin, C.chen]
    assert (co_taught["internal_count"], co_taught["external_count"]) == (1, 1)
    assert (co_taught["published_remark_count"], co_taught["grade_report_count"]) == (1, 1)
    assert (co_taught["comment_count"], co_taught["like_count"]) == (1, 2)
    other = rows[C.o2]  # r4 已公開、r6 已隱藏（有一個讚與一則留言）
    assert (other["internal_count"], other["published_remark_count"]) == (2, 1)
    assert (other["grade_report_count"], other["comment_count"], other["like_count"]) == (0, 1, 1)


def test_totals_match_the_remarks_that_a_merge_would_move(run: Runner) -> None:
    rows = run.check(from_course_code="CS1010", into_course_code="CS2020")
    moved = sum(row["internal_count"] + row["external_count"] for row in rows)
    on_course = [
        remark for remark in DATASET.tables["remark"] if remark["offering_id"] in (C.o1, C.o2, C.o3)
    ]
    assert moved == len(on_course) == 8


def test_cancelled_offerings_are_included(run: Runner) -> None:
    rows = run.check(from_course_code="CS3030", into_course_code="CS1010")
    assert column(rows, "offering_id") == [C.o7, C.o6, C.o5]


def test_source_without_offerings_returns_no_rows(run: Runner) -> None:
    assert run.check(from_course_code="CS4040", into_course_code="CS1010") == []
    assert run.check(from_course_code="CS3001", into_course_code="CS1010") == []


def test_missing_target_returns_no_rows(run: Runner) -> None:
    assert run.check(from_course_code="CS1010", into_course_code="NOPE00") == []
    assert run.check(from_course_code="NOPE00", into_course_code="CS1010") == []


def test_target_is_only_checked_for_existence(run: Runner) -> None:
    row = one(run.check(from_course_code="EE1000", into_course_code="MA9000"))
    assert (row["offering_id"], row["external_count"]) == (C.o8, 1)
