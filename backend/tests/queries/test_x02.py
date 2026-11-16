"""X02 教師跨學期品質趨勢（docs/spec/query_catalog.md）。

三位教師各學期已公開評價的品質分數（min_remarks = 2 時保留的學期標 ✓）：

    P（DA）  113-1 [4,4] ✓   113-2 [2]   113-3 [5,5] ✓   114-1 [3,3,3,3] ✓   114-2 [4,2] ✓
    Q（DA）  114-1 [5,5,5] ✓   114-2 [4,2] ✓（與 P 合授的同一個班次）
    R（DB）  114-1 [1,1] ✓
"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import Dataset
from tests.queries.support.harness import Runner, column

QUERY_ID = "X02"

APPROX = {"delta": "0.01", "moving_avg_3": "0.01"}


def build() -> tuple[Dataset, dict[str, int]]:
    ds = Dataset()
    carol = ds.user("carol")
    ds.dept("DA", "甲系", "測試學院")
    ds.dept("DB", "乙系", "測試學院")
    p = ds.instructor("教師 P", "DA")
    q = ds.instructor("教師 Q", "DA")
    r = ds.instructor("教師 R", "DB")
    ds.instructor("沒有評價的教師", "DA")
    ds.course("XC1", "課程一", "DA")
    ds.course("XC2", "課程二", "DB")
    serial = iter(range(10000, 99999))

    def term(
        course: str,
        year: int,
        term_no: int,
        teachers: list[int],
        quality: list[int],
        class_code: str | None = None,
    ) -> int:
        offering = ds.offering(
            course, year, term_no, str(next(serial)), teachers, class_code=class_code
        )
        for score in quality:
            ds.internal(offering, carol, (score, 3, 3, 3))
        return offering

    first = term("XC1", 113, 1, [p], [4, 4])
    ds.internal(first, carol, (1, 1, 1, 1), status="Hidden")  # 不計入
    term("XC1", 113, 2, [p], [2])
    term("XC1", 113, 3, [p], [5, 5])
    # P 在 114-1 有兩個班次，評價合併計算。
    term("XC1", 114, 1, [p], [3, 3])
    term("XC2", 114, 1, [p], [3, 3])
    term("XC1", 114, 2, [q, p], [4, 2])  # 合授
    # 同課同學期的另一班，分班代碼不同（3.0.4 P4-4 的 Unique）。
    term("XC1", 114, 1, [q], [5, 5, 5], class_code="02")
    term("XC2", 114, 1, [r], [1, 1], class_code="02")
    return ds, {"p": p, "q": q, "r": r}


DATASET, T = build()


def trend(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"min_remarks": 2, "limit": 50}
    params.update(given)
    return run.check(approx=APPROX, **params)


def terms(rows: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    return [(row["instructor_id"], row["academic_year"], row["term"]) for row in rows]


def test_known_values_for_one_instructor(run: Runner) -> None:
    rows = trend(run, instructor_id=T["p"])
    # 113-2 只有一份評價，低於門檻；暑期（3）排在同學年的 2 之後。
    assert terms(rows) == [(T["p"], 113, 1), (T["p"], 113, 3), (T["p"], 114, 1), (T["p"], 114, 2)]
    assert rows[0] == {
        "instructor_id": T["p"],
        "instructor_name": "教師 P",
        "academic_year": 113,
        "term": 1,
        "remark_count": 2,
        "avg_quality": Decimal("4.00"),
        "prev_avg_quality": None,
        "delta": None,
        "moving_avg_3": Decimal("4.00"),
        "cumulative_avg": Decimal("4.00"),
    }
    assert column(rows, "remark_count") == [2, 2, 4, 2]
    assert column(rows, "avg_quality") == [Decimal("4"), Decimal("5"), Decimal("3"), Decimal("3")]
    # 低於門檻的 113-2 不參與前後比較：113-3 的前一學期是 113-1。
    assert column(rows, "prev_avg_quality") == [None, Decimal("4"), Decimal("5"), Decimal("3")]
    assert column(rows, "delta") == [None, Decimal("1"), Decimal("-2"), Decimal("0")]
    # 前兩個學期不足三個時，有幾個算幾個；各學期同權。
    assert column(rows, "moving_avg_3") == [
        Decimal("4.00"), Decimal("4.50"), Decimal("4.00"), Decimal("3.67"),
    ]  # fmt: skip
    # 依評價數加權：8/2、18/4、30/8、36/10。
    assert column(rows, "cumulative_avg") == [
        Decimal("4.00"), Decimal("4.50"), Decimal("3.75"), Decimal("3.60"),
    ]  # fmt: skip


def test_co_taught_offering_counts_for_both_instructors(run: Runner) -> None:
    rows = trend(run, instructor_id=T["q"])
    assert terms(rows) == [(T["q"], 114, 1), (T["q"], 114, 2)]
    assert column(rows, "remark_count") == [3, 2]
    assert column(rows, "avg_quality") == [Decimal("5"), Decimal("3")]
    assert rows[1]["cumulative_avg"] == Decimal("4.20")  # 21 ÷ 5


def test_instructors_are_ordered_by_total_remarks(run: Runner) -> None:
    rows = trend(run)
    # P 共 10 份、Q 5 份、R 2 份；沒有評價的教師不出現。
    assert [row["instructor_id"] for row in rows] == [T["p"]] * 4 + [T["q"]] * 2 + [T["r"]]


def test_limit_applies_to_instructors_not_rows(run: Runner) -> None:
    assert terms(trend(run, limit=1)) == terms(trend(run, instructor_id=T["p"]))
    assert len(trend(run, limit=2)) == 6
    # 指定教師時不受 limit 影響。
    assert len(trend(run, instructor_id=T["q"], limit=1)) == 2


def test_department_filter_uses_the_instructors_department(run: Runner) -> None:
    # R 屬於 DB；P 雖然教過 DB 的課，仍屬於 DA。
    assert terms(trend(run, dept_code="DB")) == [(T["r"], 114, 1)]
    assert {row["instructor_id"] for row in trend(run, dept_code="DA")} == {T["p"], T["q"]}


def test_threshold_changes_the_previous_term(run: Runner) -> None:
    rows = trend(run, min_remarks=3)
    assert terms(rows) == [(T["p"], 114, 1), (T["q"], 114, 1)]
    assert column(rows, "prev_avg_quality") == [None, None]
    rows = trend(run, min_remarks=1, instructor_id=T["p"])
    assert len(rows) == 5
    assert rows[2]["prev_avg_quality"] == Decimal("2.00")
