"""N01 〔MongoDB〕零結果搜尋詞排行（docs/spec/query_catalog.md）。

期間 03-01（含）到 03-08（不含）的搜尋事件（0 表示查無結果）：
    演算法    v1:0、v2:0、v3:5、v3:0             → 零結果 3 次、3 位訪客、共 4 次
    機器學習  v1:0、v2:0、v1:0                   → 零結果 3 次、2 位訪客
    微積分    v1:0、v2:0、v1:8（最近一次有結果）  → 排除
    量子      v4:0                               → 零結果 1 次
    邊界      恰在 03-01 00:00 一次、恰在 03-08 00:00 一次（不含）→ 零結果 1 次
    舊資料    只在期間之前                        → 不在期間內
    （空字串）v1:0、v2:0                          → 排除
"""

from datetime import UTC
from typing import Any

from tests.queries.support.dataset import Dataset, ts
from tests.queries.support.harness import Runner, column

QUERY_ID = "N01"

SINCE, UNTIL = ts("2026-03-01 00:00"), ts("2026-03-08 00:00")


def build() -> Dataset:
    ds = Dataset()
    for q, at, visitor, count in [
        ("演算法", "2026-03-02 10:00", "v1", 0),
        ("演算法", "2026-03-03 10:00", "v2", 0),
        ("演算法", "2026-03-04 10:00", "v3", 5),
        ("演算法", "2026-03-05 10:00", "v3", 0),
        ("機器學習", "2026-03-02 11:00", "v1", 0),
        ("機器學習", "2026-03-03 11:00", "v2", 0),
        ("機器學習", "2026-03-06 11:00", "v1", 0),
        ("微積分", "2026-03-02 12:00", "v1", 0),
        ("微積分", "2026-03-03 12:00", "v2", 0),
        ("微積分", "2026-03-07 12:00", "v1", 8),
        ("量子", "2026-03-04 09:00", "v4", 0),
        ("邊界", "2026-03-01 00:00", "v5", 0),
        ("邊界", "2026-03-08 00:00", "v6", 0),
        ("舊資料", "2026-02-20 10:00", "v1", 0),
        ("舊資料", "2026-02-21 10:00", "v2", 0),
        ("", "2026-03-02 13:00", "v1", 0),
        ("", "2026-03-03 13:00", "v2", 0),
    ]:
        ds.search_event(q, ts(at), visitor, count)
    return ds


DATASET = build()


def ranking(run_mongo: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"since": SINCE, "until": UNTIL, "min_count": 2, "limit": 20}
    params.update(given)
    return run_mongo.check(**params)


def test_known_rows(run_mongo: Runner) -> None:
    rows = ranking(run_mongo)
    assert rows == [
        {
            "q_norm": "演算法",
            "zero_result_count": 3,
            "search_count": 4,
            "zero_ratio": 0.75,
            "distinct_visitors": 3,
            "last_searched_at": ts("2026-03-05 10:00"),
            "last_result_count": 0,
        },
        {
            "q_norm": "機器學習",
            "zero_result_count": 3,
            "search_count": 3,
            "zero_ratio": 1.0,
            "distinct_visitors": 2,
            "last_searched_at": ts("2026-03-06 11:00"),
            "last_result_count": 0,
        },
    ]
    assert rows[0]["last_searched_at"].astimezone(UTC).hour == 2


def test_terms_whose_latest_search_found_results_are_excluded(run_mongo: Runner) -> None:
    assert "微積分" not in column(ranking(run_mongo, min_count=1), "q_norm")


def test_empty_keyword_is_excluded(run_mongo: Runner) -> None:
    assert "" not in column(ranking(run_mongo, min_count=1), "q_norm")


def test_time_range_includes_since_and_excludes_until(run_mongo: Runner) -> None:
    rows = {row["q_norm"]: row for row in ranking(run_mongo, min_count=1)}
    assert (rows["邊界"]["search_count"], rows["邊界"]["distinct_visitors"]) == (1, 1)
    assert rows["邊界"]["last_searched_at"] == SINCE
    assert "舊資料" not in rows
    earlier = ranking(run_mongo, since=ts("2026-02-01 00:00"), until=SINCE)
    assert column(earlier, "q_norm") == ["舊資料"]


def test_order_and_minimum_count(run_mongo: Runner) -> None:
    # 訪客數相同時依零結果次數，再依關鍵字。
    assert column(ranking(run_mongo, min_count=1), "q_norm") == [
        "演算法",
        "機器學習",
        "邊界",
        "量子",
    ]
    assert ranking(run_mongo, min_count=4) == []


def test_limit(run_mongo: Runner) -> None:
    assert column(ranking(run_mongo, min_count=1, limit=3), "q_norm") == [
        "演算法",
        "機器學習",
        "邊界",
    ]
