"""X03 各系所評價覆蓋率與互動量（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import ENGINEERING, SCIENCE, reviews

QUERY_ID = "X03"
DATASET, C = reviews()
# 再加一個系所，覆蓋率與 EE 相同（1.0），用來檢查同值同名次、下一名跳號。
DATASET.dept("PHYS", "物理學系", SCIENCE)
HUANG = DATASET.instructor("黃老師", "PHYS")
DATASET.course("PH1000", "普通物理", "PHYS")
PH_OFFERING = DATASET.offering("PH1000", 114, 1, "10099", [HUANG])
DATASET.internal(PH_OFFERING, C.carol, created_at=ts("2026-02-01 10:00"))


def coverage(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"from_year": 114, "to_year": 114}
    params.update(given)
    return run.check(**params)


def test_known_row(run: Runner) -> None:
    row = coverage(run)[2]
    assert row == {
        "dept_code": "CSIE",
        "dept_name": "資訊工程學系",
        "college_name": ENGINEERING,
        # 114 學年有 Active 班次的最終課程：CS1010、CS2020、CS3030（CS4040 沒有班次）。
        "course_count": 3,
        # CS2020 沒有評價。
        "covered_course_count": 2,
        "coverage_ratio": Decimal("0.6667"),
        # CS1010 的 r1～r4，CS3030 的 r9、r11（r10 在 113 學年的班次上）。
        "remark_count": 6,
        "internal_count": 4,
        "external_count": 2,
        "like_count": 6,
        "comment_count": 3,
        "bookmark_count": 3,
        "interactions_per_remark": Decimal("2.00"),
        "coverage_rank": 3,
    }


def test_ties_share_a_rank_and_the_next_rank_is_skipped(run: Runner) -> None:
    rows = coverage(run)
    assert [(r["dept_code"], r["coverage_ratio"], r["coverage_rank"]) for r in rows] == [
        ("EE", Decimal("1"), 1),
        ("PHYS", Decimal("1"), 1),
        ("CSIE", Decimal("0.6667"), 3),
        ("MATH", Decimal("0"), 4),
    ]


def test_department_without_remarks(run: Runner) -> None:
    row = coverage(run)[3]
    # MA1000 唯一的評價已被隱藏。
    assert (row["course_count"], row["covered_course_count"], row["remark_count"]) == (1, 0, 0)
    assert (row["like_count"], row["comment_count"], row["bookmark_count"]) == (0, 0, 0)
    assert row["interactions_per_remark"] is None


def test_departments_without_courses_in_the_period_are_not_returned(run: Runner) -> None:
    codes = column(coverage(run), "dept_code")
    assert "HIST" not in codes and "OLDD" not in codes
    assert coverage(run, from_year=110, to_year=112) == []


def test_offerings_outside_the_period_do_not_count(run: Runner) -> None:
    row = one(coverage(run, from_year=113, to_year=113))
    # 113 學年只有 CS3030 的一個班次，上面有 r10（一個讚、一個收藏）。
    assert (row["dept_code"], row["course_count"], row["covered_course_count"]) == ("CSIE", 1, 1)
    assert (row["remark_count"], row["like_count"], row["bookmark_count"]) == (1, 1, 1)
    assert row["interactions_per_remark"] == Decimal("2.00")
    rows = {row["dept_code"]: row for row in coverage(run, from_year=113, to_year=115)}
    assert rows["CSIE"]["remark_count"] == 7
    assert rows["MATH"]["course_count"] == 1


def test_cancelled_offerings_do_not_make_a_course_offered(run: Runner) -> None:
    # CS3030 在 114-2 只有已停開的班次；115 學年只有 MA1000 有班次。
    assert column(coverage(run, from_year=115, to_year=115), "dept_code") == ["MATH"]


def test_college_filter(run: Runner) -> None:
    rows = coverage(run, college_name=SCIENCE)
    assert [(r["dept_code"], r["coverage_rank"]) for r in rows] == [("PHYS", 1), ("MATH", 2)]
    assert coverage(run, college_name="不存在的學院") == []
