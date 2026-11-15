"""B03 待審成績與現有資料比對（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column
from tests.queries.support.scenarios import reviews

QUERY_ID = "B03"
DATASET, C = reviews()
# 成績（見 scenarios.reviews）：
#   o1：g1 公開（system 匯入）、g2 公開、g8 公開（與 g2 同時送出，最新）、g3 待審、g4 退回
#   o3：g6 公開；o6：g5 公開（Admin 直接公開）、g7 待審
# 另加一份沒有任何現有成績可比的待審資料（Admin 的投稿在成為 Admin 之前送出，R-13）。
G9 = DATASET.grade(
    C.o4, C.bob, {"a": 60, "b": 40}, status="Pending", submitted_at=ts("2026-03-02 10:00")
)


def reports(run: Runner, status: str = "Pending", **given: Any) -> list[dict[str, Any]]:
    params = {"status": status, "viewer_user_id": C.alice, "limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def test_pending_reports_oldest_first(run: Runner) -> None:
    assert column(reports(run), "report_id") == [C.g3, G9, C.g7]


def test_comparison_with_the_latest_published_report(run: Runner) -> None:
    row = reports(run)[0]
    # g3（A+ 30、A 30、A- 40）對 o1 最新的 g8（A+ 20、A 20、A- 20、B+ 40）。
    assert (row["report_id"], row["current_report_id"], row["current_class_size"]) == (
        C.g3,
        C.g8,
        58,
    )
    assert (row["pct_a_minus"], row["pct_b_plus"]) == (Decimal("40"), None)
    assert (row["current_pct_a_minus"], row["current_pct_b_plus"]) == (
        Decimal("20"),
        Decimal("40"),
    )
    assert row["current_pct_f"] is None
    # 最大差距在 B+：空白當作 0，|0 − 40| = 40。
    assert row["max_abs_diff"] == Decimal("40")
    assert row["published_count"] == 3


def test_known_row(run: Runner) -> None:
    row = reports(run)[2]
    expected = {
        "report_id": C.g7,
        "status": "Pending",
        "offering_id": C.o6,
        "course_code": "CS3030",
        "course_name": "資料庫管理",
        "academic_year": 114,
        "term": 1,
        "serial_no": "10004",
        "class_code": None,
        "offering_course_name": "資料庫管理",
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
        "class_size": None,
        "pct_a_plus": Decimal("40"),
        "pct_a": Decimal("40"),
        "pct_b": Decimal("20"),
        "submitter_username": "dave",
        "is_system_submitter": False,
        "submitted_at": ts("2026-03-04 10:00"),
        "is_own": False,
        "current_report_id": C.g5,
        "current_class_size": 30,
        "current_pct_a_plus": Decimal("50"),
        "current_pct_a": Decimal("50"),
        "current_pct_b": None,
        "max_abs_diff": Decimal("20"),
        "published_count": 1,
    }
    assert {name: row[name] for name in expected} == expected


def test_no_existing_report(run: Runner) -> None:
    row = reports(run)[1]
    assert (row["report_id"], row["current_report_id"], row["current_class_size"]) == (
        G9,
        None,
        None,
    )
    assert all(row[name] is None for name in row if name.startswith("current_pct_"))
    assert (row["max_abs_diff"], row["published_count"]) == (None, 0)


def test_published_reports_exclude_themselves(run: Runner) -> None:
    rows = {row["report_id"]: row for row in reports(run, "Published")}
    assert column(reports(run, "Published"), "report_id") == [C.g1, C.g2, C.g8, C.g5, C.g6]
    # 最新的 g8 排除自己後，對照的是同時送出、代號較小的 g2。
    assert (rows[C.g8]["current_report_id"], rows[C.g8]["published_count"]) == (C.g2, 2)
    assert (rows[C.g2]["current_report_id"], rows[C.g2]["published_count"]) == (C.g8, 2)
    assert (rows[C.g1]["current_report_id"], rows[C.g1]["published_count"]) == (C.g8, 2)
    # 該班次唯一的一份。
    assert (rows[C.g6]["current_report_id"], rows[C.g6]["max_abs_diff"]) == (None, None)
    assert rows[C.g6]["published_count"] == 0
    # g1（A+ 10、A 20、A- 20、B+ 20、B 10、B- 10、C+ 5、C 5）對 g8：最大差距 B+ 20。
    assert rows[C.g1]["max_abs_diff"] == Decimal("20")


def test_system_submitter_and_is_own(run: Runner) -> None:
    rows = {row["report_id"]: row for row in reports(run, "Published")}
    assert (rows[C.g1]["submitter_username"], rows[C.g1]["is_system_submitter"]) == (
        "system",
        True,
    )
    assert rows[C.g5]["is_own"] is True  # alice 自己投稿的
    assert rows[C.g2]["is_system_submitter"] is False
    rows = {row["report_id"]: row for row in reports(run, viewer_user_id=C.bob)}
    assert {k: r["is_own"] for k, r in rows.items()} == {C.g3: False, G9: True, C.g7: False}


def test_rejected_and_course_filter(run: Runner) -> None:
    assert column(reports(run, "Rejected"), "report_id") == [C.g4]
    assert column(reports(run, course_code="CS1010"), "report_id") == [C.g3]
    assert column(reports(run, "Published", course_code="CS3030"), "report_id") == [C.g5]
    assert reports(run, course_code="EE1000") == []


def test_paging(run: Runner) -> None:
    assert column(reports(run, "Published", limit=2, offset=1), "report_id") == [C.g2, C.g8]
