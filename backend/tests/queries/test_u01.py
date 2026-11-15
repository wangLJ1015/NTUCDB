"""U01 課程搜尋（docs/spec/query_catalog.md）。資料見 support/scenarios.py 的 reviews()。"""

from decimal import Decimal
from itertools import product
from typing import Any

import pytest

from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U01"
DATASET, C = reviews()

ALL = ["CS1010", "CS2020", "CS3030", "CS4040", "EE1000", "MA1000"]


def search(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"sort": "course_code", "order_desc": False, "limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def test_no_keyword_returns_every_final_active_course(run: Runner) -> None:
    # 已併入他課的 CS3001、CS3002 與已刪除的 MA9000 不出現。
    assert column(search(run), "course_code") == ALL


def test_known_row(run: Runner) -> None:
    row = one(search(run, q="CS1010"))
    assert row == {
        "course_code": "CS1010",
        "course_identifier": "ID CS1010",
        "course_name": "程式設計",
        "credits": 3,
        "dept_code": "CSIE",
        "dept_name": "資訊工程學系",
        "avg_quality": Decimal("3.50"),
        "avg_coolness": Decimal("3.50"),
        "avg_sweetness": Decimal("3.75"),
        "avg_substance": Decimal("2.25"),
        "avg_score": Decimal("3.25"),
        "internal_count": 3,
        "external_count": 1,
        "top_tags": ["作業多", "推薦", "甜"],
        "matched_old_name": None,
        "last_offered_year": 114,
        "last_offered_term": 2,
    }


def test_scores_ignore_unpublished_remarks_and_are_not_inflated(run: Runner) -> None:
    # CS1010 另有 Pending、Hidden、Deleted、Rejected 的評價，且評價帶有多個標籤、讚與留言。
    row = one(search(run, q="程式設計"))
    assert (row["internal_count"], row["external_count"]) == (3, 1)
    # CS3030：三份評價 (4,4,4,4)、(5,5,5,5)、(3,2,2,3)，其中一份在已停開的班次上。
    row = one(search(run, q="CS3030"))
    assert row["avg_coolness"] == Decimal("3.67")
    assert row["avg_score"] == Decimal("3.83")  # 46 ÷ 12，不是四個已四捨五入的平均再平均


def test_keyword_matches_code_identifier_and_names(run: Runner) -> None:
    assert column(search(run, q="CS"), "course_code") == ["CS1010", "CS2020", "CS3030", "CS4040"]
    assert column(search(run, q="ID EE"), "course_code") == ["EE1000"]
    rows = search(run, q="資料")
    assert [(r["course_code"], r["matched_old_name"]) for r in rows] == [
        ("CS2020", None),
        ("CS3030", None),
    ]


def test_old_course_name_leads_to_the_final_course(run: Runner) -> None:
    # 「資料庫系統」只出現在併入 CS3030 的兩門舊課與 113-2 的當期課名。
    row = one(search(run, q="資料庫系統"))
    assert (row["course_code"], row["matched_old_name"]) == ("CS3030", "資料庫系統")
    row = one(search(run, q="概論"))
    assert (row["course_code"], row["matched_old_name"]) == ("CS3030", "資料庫系統概論")
    # 被併入的舊課號本身不會命中，也不會出現在結果中。
    assert search(run, q="CS3001") == []


def test_wildcards_are_literal(run: Runner) -> None:
    assert search(run, q="%") == []
    assert search(run, q="_") == []
    assert search(run, q="CS%") == []


def test_department_instructor_and_term_filters(run: Runner) -> None:
    assert column(search(run, dept_code="MATH"), "course_code") == ["MA1000"]
    assert column(search(run, instructor_id=C.lin), "course_code") == ["CS1010", "CS3030"]
    assert column(search(run, academic_year=114, term=2), "course_code") == ["CS1010"]
    assert column(search(run, academic_year=114), "course_code") == [
        "CS1010",
        "CS2020",
        "CS3030",
        "EE1000",
        "MA1000",
    ]
    # 兩個條件各自成立即可：張老師教 114-3 的班次，115-1 另有班次。
    rows = search(run, instructor_id=C.chang, academic_year=115, term=1)
    assert column(rows, "course_code") == ["MA1000"]
    assert search(run, instructor_id=C.retired) == []


def test_cancelled_offerings_do_not_count_as_offered(run: Runner) -> None:
    row = one(search(run, q="CS3030"))
    assert (row["last_offered_year"], row["last_offered_term"]) == (114, 1)
    row = one(search(run, q="CS4040"))
    assert (row["last_offered_year"], row["last_offered_term"]) == (None, None)


def test_tags_must_all_be_present(run: Runner) -> None:
    assert column(search(run, tags=["推薦"]), "course_code") == ["CS1010", "CS3030"]
    assert column(search(run, tags=["推薦", "作業多"]), "course_code") == ["CS1010"]
    assert search(run, tags=["推薦", "不存在的標籤"]) == []
    # 「雷」只出現在被隱藏的評價上。
    assert search(run, tags=["雷"]) == []


def test_minimum_scores_exclude_courses_without_remarks(run: Runner) -> None:
    assert column(search(run, min_quality=Decimal("4")), "course_code") == ["CS3030", "EE1000"]
    assert column(search(run, min_avg=Decimal("3.5")), "course_code") == ["CS3030", "EE1000"]
    assert column(search(run, min_sweetness=Decimal("1")), "course_code") == [
        "CS1010",
        "CS3030",
        "EE1000",
    ]
    assert search(run, min_substance=Decimal("4.5"), min_coolness=Decimal("3.5")) == []


def test_minimum_scores_compare_the_rounded_value(run: Runner) -> None:
    # CS3030 的 avg_coolness 是 11 / 3 = 3.666…，回傳值 3.67：門檻 3.67 時仍要回傳。
    assert column(search(run, min_coolness=Decimal("3.67")), "course_code") == ["CS3030"]
    assert search(run, min_coolness=Decimal("3.68")) == []
    # avg_score 是 46 / 12 = 3.8333…，回傳值 3.83。
    assert column(search(run, min_avg=Decimal("3.83")), "course_code") == ["CS3030"]
    assert search(run, min_avg=Decimal("3.84")) == []


def test_sort_by_score_puts_nulls_last_in_both_directions(run: Runner) -> None:
    rows = search(run, sort="avg_score", order_desc=True)
    assert column(rows, "course_code") == [
        "CS3030", "EE1000", "CS1010", "CS2020", "CS4040", "MA1000",
    ]  # fmt: skip
    rows = search(run, sort="avg_score", order_desc=False)
    assert column(rows, "course_code") == [
        "CS1010", "EE1000", "CS3030", "CS2020", "CS4040", "MA1000",
    ]  # fmt: skip


def test_sort_by_remark_count_and_course_code(run: Runner) -> None:
    rows = search(run, sort="remark_count", order_desc=True)
    assert column(rows, "course_code") == [
        "CS1010", "CS3030", "EE1000", "CS2020", "CS4040", "MA1000",
    ]  # fmt: skip
    assert column(search(run, sort="course_code", order_desc=True), "course_code") == ALL[::-1]


def test_paging(run: Runner) -> None:
    assert column(search(run, limit=2, offset=0), "course_code") == ALL[:2]
    assert column(search(run, limit=2, offset=4), "course_code") == ALL[4:]
    assert search(run, limit=2, offset=6) == []


@pytest.mark.parametrize(
    ("sort", "order_desc"),
    product(
        ["avg_score", "quality", "coolness", "sweetness", "substance", "remark_count"],
        [True, False],
    ),
)
def test_every_sort_key(run: Runner, sort: str, order_desc: bool) -> None:
    search(run, sort=sort, order_desc=order_desc)
    search(run, sort=sort, order_desc=order_desc, q="資料", dept_code="CSIE")
