"""X05 標籤共現與分數關聯（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。

母體（至少有一個標籤的已公開評價）與平均分數：
    r1  作業多、推薦  4.00（站內）      r2  作業多  3.00（站內）
    r3  推薦、甜      3.00（站外）      r9  扎實    4.00（站外）
    r10 扎實、推薦    5.00（站內）
r6 的標籤「雷」在被隱藏的評價上；r4、r11、r12 沒有標籤。
標籤的位元組順序：作業多 < 扎實 < 推薦 < 甜。
"""

from decimal import Decimal
from typing import Any

from tests.queries.support.harness import Runner, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "X05"
DATASET, C = reviews()

APPROX = {"score_diff": "0.01"}


def pairs(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"min_pair_count": 1, "limit": 50}
    params.update(given)
    return run.check(approx=APPROX, **params)


def test_known_pairs(run: Runner) -> None:
    rows = pairs(run)
    d = Decimal
    assert [tuple(row.values()) for row in rows] == [
        # tag_a, tag_b, pair, a, b, lift = pair × 5 ÷ (a × b), 有這一對的平均, 母體平均, 差
        ("推薦", "甜", 1, 3, 1, d("1.6667"), d("3.00"), d("3.80"), d("-0.80")),
        ("作業多", "推薦", 1, 2, 3, d("0.8333"), d("4.00"), d("3.80"), d("0.20")),
        ("扎實", "推薦", 1, 2, 3, d("0.8333"), d("5.00"), d("3.80"), d("1.20")),
    ]
    assert list(rows[0]) == [
        "tag_a", "tag_b", "pair_count", "tag_a_count", "tag_b_count", "lift",
        "avg_score_with_pair", "avg_score_overall", "score_diff",
    ]  # fmt: skip


def test_each_pair_appears_once_in_byte_order(run: Runner) -> None:
    for row in pairs(run):
        assert row["tag_a"].encode() < row["tag_b"].encode()
    seen = [(row["tag_a"], row["tag_b"]) for row in pairs(run)]
    assert len(seen) == len(set(seen))


def test_untagged_and_unpublished_remarks_are_outside_the_population(run: Runner) -> None:
    rows = pairs(run)
    assert all("雷" not in (row["tag_a"], row["tag_b"]) for row in rows)
    # 母體平均只算有標籤的五份：(4 + 3 + 3 + 4 + 5) ÷ 5。
    assert {row["avg_score_overall"] for row in rows} == {Decimal("3.80")}


def test_kind_filter_changes_population_and_counts(run: Runner) -> None:
    rows = pairs(run, kind="internal")
    d = Decimal
    # 站內的母體是 r1、r2、r10：N = 3，平均 4.00。
    assert [tuple(row.values()) for row in rows] == [
        ("扎實", "推薦", 1, 1, 2, d("1.5"), d("5.00"), d("4.00"), d("1.00")),
        ("作業多", "推薦", 1, 2, 2, d("0.75"), d("4.00"), d("4.00"), d("0.00")),
    ]
    row = one(pairs(run, kind="external"))
    assert (row["tag_a"], row["tag_b"], row["lift"]) == ("推薦", "甜", Decimal("2"))
    assert (row["tag_a_count"], row["avg_score_overall"]) == (1, Decimal("3.50"))


def test_minimum_pair_count_and_limit(run: Runner) -> None:
    assert pairs(run, min_pair_count=2) == []
    assert len(pairs(run, limit=2)) == 2
