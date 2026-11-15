"""X01 評價甜度與實際高分比例的落差（docs/spec/query_catalog.md）。

系所 DA 的五門課（min_remarks = 2 時符合條件）：

    課程   甜度平均  排名百分位   高分比例  排名百分位   gap
    XA1    5.00     1.0000      20.00    0.0000      1.0000
    XA2    4.00     0.5000      40.00    0.2500      0.2500
    XA3    3.00     0.2500      60.00    0.5000     -0.2500
    XA4    2.00     0.0000      80.00    0.7500     -0.7500
    XA5    4.00     0.5000      80.00    0.7500     -0.2500

XA6 只有一份評價；XA7 沒有已公開的成績；XB1 是系所 DB 唯一符合的課。
"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import Dataset, ts
from tests.queries.support.harness import Runner, column, one

QUERY_ID = "X01"


def build() -> Dataset:
    ds = Dataset()
    ds.user("system", status="Suspended")
    admin = ds.admin(ds.user("alice"))
    carol = ds.user("carol")
    ds.dept("DA", "甲系", "測試學院")
    ds.dept("DB", "乙系", "測試學院")
    teacher = ds.instructor("林老師", "DA")
    serial = iter(range(10000, 99999))

    def course(code: str, dept: str, sweetness: list[int], high: list[dict | None]) -> list[int]:
        """`high`：每個班次最新一份已公開成績的比例；None 表示該班次沒有成績。"""
        ds.course(code, f"課程 {code}", dept)
        offerings = []
        for index, pct in enumerate(high):
            offering = ds.offering(code, 114, 1 + index, str(next(serial)), [teacher])
            offerings.append(offering)
            if pct is not None:
                ds.grade(offering, carol, pct, submitted_at=ts("2026-02-01 10:00"))
        for score in sweetness:
            ds.internal(offerings[0], carol, (3, 3, score, 3))
        return offerings

    course("XA1", "DA", [5, 5], [{"a_plus": 20}])
    course("XA2", "DA", [4, 4], [{"a_plus": 10, "a": 10, "a_minus": 20, "b": 60}])
    # XA3：兩個有成績的班次（50 與 70，平均 60），第三個班次沒有成績。
    xa3 = course("XA3", "DA", [3, 3], [{"a": 50, "f": 50}, {"a_minus": 70}, None])
    # 同一班次較舊的一份（高分比例 100）不得計入；待審與退回的也不算。
    ds.grade(xa3[0], carol, {"a_plus": 100}, submitted_at=ts("2026-01-01 10:00"))
    ds.grade(xa3[0], carol, {"a": 100}, status="Pending", submitted_at=ts("2026-03-01 10:00"))
    ds.grade(
        xa3[1], carol, {"a": 100}, status="Rejected", reviewer=admin,
        submitted_at=ts("2026-03-01 10:00"), reviewed_at=ts("2026-03-02 10:00"),
    )  # fmt: skip
    xa4 = course("XA4", "DA", [2, 2], [{"a_plus": 80, "b_plus": 20}])
    ds.internal(xa4[0], carol, (3, 3, 5, 3), status="Hidden")  # 不影響甜度平均
    course("XA5", "DA", [4, 4], [{"a": 40, "a_minus": 40}])
    course("XA6", "DA", [1], [{"a": 100}])
    xa7 = course("XA7", "DA", [1, 1], [None])
    ds.grade(xa7[0], carol, {"a": 100}, status="Pending")
    course("XB1", "DB", [3, 4], [{"a": 55}])
    # 系所 DC：兩門課的高分比例四捨五入後相同（33.335 → 33.34 與 33.34），各只有一份評價。
    ds.dept("DC", "丙系", "測試學院")
    course("XC1", "DC", [2], [{"a": 33.33}, {"a": 33.34}])
    course("XC2", "DC", [4], [{"a": 33.34}])
    # 已併入他課的課程不是最終課程。
    ds.course("XA9", "已併入 XA1", "DA", merged_into="XA1")
    return ds


DATASET = build()


def gaps(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"min_remarks": 2, "dept_code": "DA", "direction": "both", "limit": 50}
    params.update(given)
    return run.check(approx={"gap": "0.0001"}, **params)


def test_known_values(run: Runner) -> None:
    rows = {row["course_code"]: row for row in gaps(run)}
    assert set(rows) == {"XA1", "XA2", "XA3", "XA4", "XA5"}
    assert rows["XA3"] == {
        "course_code": "XA3",
        "course_name": "課程 XA3",
        "dept_code": "DA",
        "remark_count": 2,
        "avg_sweetness": Decimal("3.00"),
        "sweetness_rank_pct": Decimal("0.2500"),
        "graded_offering_count": 2,
        "high_grade_pct": Decimal("60.00"),
        "high_grade_rank_pct": Decimal("0.5000"),
        "gap": Decimal("-0.2500"),
    }
    assert {code: (row["sweetness_rank_pct"], row["high_grade_rank_pct"], row["gap"])
            for code, row in rows.items()} == {
        "XA1": (Decimal("1"), Decimal("0"), Decimal("1")),
        "XA2": (Decimal("0.5"), Decimal("0.25"), Decimal("0.25")),
        "XA3": (Decimal("0.25"), Decimal("0.5"), Decimal("-0.25")),
        "XA4": (Decimal("0"), Decimal("0.75"), Decimal("-0.75")),
        "XA5": (Decimal("0.5"), Decimal("0.75"), Decimal("-0.25")),
    }  # fmt: skip


def test_only_the_latest_report_of_each_offering_counts(run: Runner) -> None:
    row = {row["course_code"]: row for row in gaps(run)}["XA3"]
    assert (row["graded_offering_count"], row["high_grade_pct"]) == (2, Decimal("60.00"))


def test_three_directions(run: Runner) -> None:
    assert column(gaps(run, direction="over"), "course_code") == ["XA1", "XA2"]
    # XA3 與 XA5 的 gap 相同，依課號。
    assert column(gaps(run, direction="under"), "course_code") == ["XA4", "XA3", "XA5"]
    assert column(gaps(run, direction="both"), "course_code") == [
        "XA1", "XA4", "XA2", "XA3", "XA5",
    ]  # fmt: skip


def test_single_course_ranks_zero(run: Runner) -> None:
    row = one(gaps(run, dept_code="DB"))
    assert (row["course_code"], row["sweetness_rank_pct"], row["high_grade_rank_pct"]) == (
        "XB1",
        Decimal("0"),
        Decimal("0"),
    )
    assert row["gap"] == Decimal("0")
    assert gaps(run, dept_code="DB", direction="over") == []
    assert gaps(run, dept_code="DB", direction="under") == []


def test_percentiles_use_only_the_filtered_courses(run: Runner) -> None:
    # 不限系所時多了 XB1（甜度 3.50、高分比例 55），其他課的百分位跟著改變。
    rows = {row["course_code"]: row for row in gaps(run, dept_code=None)}
    assert len(rows) == 6
    assert rows["XA1"]["sweetness_rank_pct"] == Decimal("1")
    assert rows["XA3"]["sweetness_rank_pct"] == Decimal("0.2")
    assert rows["XB1"]["sweetness_rank_pct"] == Decimal("0.4")
    # 門檻降到 1 時 XA6 也進入母體。
    rows = {row["course_code"]: row for row in gaps(run, min_remarks=1)}
    assert set(rows) == {"XA1", "XA2", "XA3", "XA4", "XA5", "XA6"}
    assert rows["XA4"]["sweetness_rank_pct"] == Decimal("0.2")


def test_courses_without_published_grades_or_enough_remarks_are_excluded(run: Runner) -> None:
    codes = column(gaps(run, dept_code=None, min_remarks=1), "course_code")
    assert "XA7" not in codes and "XA9" not in codes
    assert gaps(run, min_remarks=3) == []


def test_ranks_use_the_rounded_values(run: Runner) -> None:
    rows = gaps(run, dept_code="DC", min_remarks=1)
    # 高分比例的回傳值都是 33.34，所以同名次；用四捨五入前的值排名會分出先後。
    assert [
        (r["course_code"], r["high_grade_pct"], r["high_grade_rank_pct"], r["gap"]) for r in rows
    ] == [
        ("XC2", Decimal("33.34"), Decimal("0"), Decimal("1")),
        ("XC1", Decimal("33.34"), Decimal("0"), Decimal("0")),
    ]


def test_limit(run: Runner) -> None:
    assert column(gaps(run, limit=2), "course_code") == ["XA1", "XA4"]
