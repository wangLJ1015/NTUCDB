"""U02 課程基本資料與併入鏈（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, one
from tests.queries.support.scenarios import ENGINEERING, reviews

QUERY_ID = "U02"
DATASET, C = reviews()
SUMMARY_AT = ts("2026-03-12 03:00")
DATASET._row("course", "course_code", "CS2020").update(
    ai_summary="這門課著重實作。", ai_summary_updated_at=SUMMARY_AT
)


def test_course_with_remarks(run: Runner) -> None:
    assert one(run.check(course_code="CS1010")) == {
        "course_code": "CS1010",
        "course_identifier": "ID CS1010",
        "course_name": "程式設計",
        "credits": 3,
        "status": "Active",
        "dept_code": "CSIE",
        "dept_name": "資訊工程學系",
        "college_name": ENGINEERING,
        "final_course_code": "CS1010",
        "merged_from_codes": [],
        "merged_from_names": [],
        "avg_quality": Decimal("3.50"),
        "avg_coolness": Decimal("3.50"),
        "avg_sweetness": Decimal("3.75"),
        "avg_substance": Decimal("2.25"),
        "avg_score": Decimal("3.25"),
        "internal_count": 3,
        "external_count": 1,
        "ai_summary": None,
        "ai_summary_updated_at": None,
        "last_offered_year": 114,
        "last_offered_term": 2,
    }


def test_multi_level_merge_chain(run: Runner) -> None:
    # CS3001 → CS3002 → CS3030
    first = one(run.check(course_code="CS3001"))
    assert (first["final_course_code"], first["merged_from_codes"]) == ("CS3030", [])
    middle = one(run.check(course_code="CS3002"))
    assert middle["final_course_code"] == "CS3030"
    assert (middle["merged_from_codes"], middle["merged_from_names"]) == (
        ["CS3001"],
        ["資料庫系統概論"],
    )
    final = one(run.check(course_code="CS3030"))
    assert final["final_course_code"] == "CS3030"
    assert final["merged_from_codes"] == ["CS3001", "CS3002"]
    assert final["merged_from_names"] == ["資料庫系統概論", "資料庫系統"]


def test_merged_course_has_no_offerings_and_no_scores(run: Runner) -> None:
    row = one(run.check(course_code="CS3001"))
    assert row["avg_score"] is None and row["avg_quality"] is None
    assert (row["internal_count"], row["external_count"]) == (0, 0)
    assert (row["last_offered_year"], row["last_offered_term"]) == (None, None)


def test_scores_of_the_final_course(run: Runner) -> None:
    row = one(run.check(course_code="CS3030"))
    assert (row["avg_quality"], row["avg_coolness"]) == (Decimal("4.00"), Decimal("3.67"))
    assert row["avg_score"] == Decimal("3.83")
    assert (row["internal_count"], row["external_count"]) == (2, 1)
    # 114-2 的班次已停開，最近開課學期是 114-1。
    assert (row["last_offered_year"], row["last_offered_term"]) == (114, 1)


def test_course_without_remarks_and_summary(run: Runner) -> None:
    row = one(run.check(course_code="CS2020"))
    assert row["avg_score"] is None
    assert (row["ai_summary"], row["ai_summary_updated_at"]) == ("這門課著重實作。", SUMMARY_AT)
    row = one(run.check(course_code="CS4040"))
    assert (row["ai_summary"], row["last_offered_year"]) == (None, None)


def test_deleted_course_is_returned_with_its_status(run: Runner) -> None:
    assert one(run.check(course_code="MA9000"))["status"] == "Deleted"


def test_unknown_course_returns_no_rows(run: Runner) -> None:
    assert run.check(course_code="NOPE00") == []
