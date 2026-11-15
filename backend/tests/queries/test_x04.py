"""X04 審核時效與待審積壓（docs/spec/query_catalog.md）。時間都是台北時間。

站內評價（建立 → 第一筆 Approve／Reject）：
    A  03-01 20:00 → 03-02 08:00 核准（12 小時）
    B  03-01 22:00 → 03-02 16:00 退回（18 小時）
    C  03-02 23:30 → 03-03 00:30 核准（1 小時；UTC 仍是 03-02）
    D  03-02 12:00 → 尚未審核（待審）
    E  03-03 09:00 → 尚未審核，作者已撤回（不算積壓）
    F  03-01 10:00 → 03-02 09:00 核准（23 小時）；修改後 03-04 10:00 再被退回（不計入）
    G  03-04 08:00 → 03-06 09:00 核准（49 小時）
成績（送出 → 審核）：
    g1 第一份直接公開、g4 Admin 投稿直接公開：都不計入
    g2 03-02 06:00 → 03-02 18:00 通過（12 小時）
    g3 03-02 08:00 → 03-03 08:00 退回（24 小時）
    g5 03-03 12:00 → 待審
    g6 03-01 00:00 → 03-03 12:00 通過（60 小時）
    g7 03-04 01:00 → 03-04 05:00 通過（4 小時；投稿者是 Admin，但由另一位 Admin 審核）
"""

from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import Dataset, ts
from tests.queries.support.harness import Runner

QUERY_ID = "X04"


def build() -> Dataset:
    ds = Dataset()
    ds.user("system", status="Suspended")
    alice = ds.user("alice", admin=True)
    bob = ds.user("bob", admin=True)
    admin_alice, admin_bob = ds.admin_id_of(alice), ds.admin_id_of(bob)
    carol = ds.user("carol")
    ds.dept("DEPT", "測試學系", "測試學院")
    teacher = ds.instructor("林老師", "DEPT")
    ds.course("XD1", "課程", "DEPT")
    offering = ds.offering("XD1", 114, 1, "10001", [teacher])
    other = ds.offering("XD1", 114, 2, "20001", [teacher])

    def review(created: str, status: str, *logs: tuple[str, str], **kw: Any) -> int:
        remark = ds.internal(offering, carol, status=status, created_at=ts(created), **kw)
        for action, at in logs:
            ds.log(remark, admin_bob, action, ts(at))
        return remark

    review("2026-03-01 20:00", "Published", ("Approve", "2026-03-02 08:00"))
    review("2026-03-01 22:00", "Rejected", ("Reject", "2026-03-02 16:00"))
    review("2026-03-02 23:30", "Published", ("Approve", "2026-03-03 00:30"))
    review("2026-03-02 12:00", "Pending")
    review("2026-03-03 09:00", "Deleted")
    review(
        "2026-03-01 10:00", "Rejected",
        ("Approve", "2026-03-02 09:00"), ("Reject", "2026-03-04 10:00"),
        published_at=ts("2026-03-02 09:00"),
    )  # fmt: skip
    review("2026-03-04 08:00", "Published", ("Approve", "2026-03-06 09:00"))
    # 站外評價的建立與隱藏不是審核。
    article = ds.article("[評價] 課程")
    external = ds.external(offering, article, source="Admin", created_at=ts("2026-03-02 10:00"))
    ds.log(external, admin_alice, "Create", ts("2026-03-02 10:00"))
    ds.log(external, admin_alice, "Hide", ts("2026-03-03 10:00"))

    def grade(submitter: int, submitted: str, status: str, reviewer: int | None = None,
              reviewed: str | None = None, target: int = offering) -> int:  # fmt: skip
        return ds.grade(
            target, submitter, {"a": 100}, status=status, reviewer=reviewer,
            submitted_at=ts(submitted), reviewed_at=ts(reviewed) if reviewed else None,
        )  # fmt: skip

    grade(carol, "2026-03-01 08:00", "Published")  # g1
    grade(carol, "2026-03-02 06:00", "Published", admin_alice, "2026-03-02 18:00")  # g2
    grade(carol, "2026-03-02 08:00", "Rejected", admin_alice, "2026-03-03 08:00")  # g3
    grade(alice, "2026-03-02 09:00", "Published", admin_alice, "2026-03-02 09:00")  # g4
    grade(carol, "2026-03-03 12:00", "Pending")  # g5
    grade(carol, "2026-03-01 00:00", "Published", admin_bob, "2026-03-03 12:00", other)  # g6
    grade(alice, "2026-03-04 01:00", "Published", admin_bob, "2026-03-04 05:00")  # g7
    return ds


DATASET = build()

DAYS = {"from_time": ts("2026-03-02 00:00"), "to_time": ts("2026-03-05 00:00"), "bucket": "day"}


def summary(rows: list[dict[str, Any]]) -> list[tuple]:
    return [tuple(row.values()) for row in rows]


def test_daily_buckets(run: Runner) -> None:
    rows = run.check(**DAYS)
    assert list(rows[0]) == [
        "period_start", "item_type", "decided_count", "approved_count", "approve_rate",
        "median_latency_hours", "p90_latency_hours", "backlog_at_end",
    ]  # fmt: skip
    d = Decimal
    assert summary(rows) == [
        (ts("2026-03-02 00:00"), "grade", 1, 1, d("1"), d("12"), d("12"), 2),
        (ts("2026-03-02 00:00"), "remark", 3, 2, d("0.6667"), d("18"), d("22"), 2),
        (ts("2026-03-03 00:00"), "grade", 2, 1, d("0.5"), d("42"), d("56.4"), 1),
        (ts("2026-03-03 00:00"), "remark", 1, 1, d("1"), d("1"), d("1"), 1),
        (ts("2026-03-04 00:00"), "grade", 1, 1, d("1"), d("4"), d("4"), 1),
        (ts("2026-03-04 00:00"), "remark", 0, 0, None, None, None, 2),
    ]


def test_taipei_day_boundary(run: Runner) -> None:
    # C 在台北時間 03-03 00:30 核准（UTC 是 03-02 16:30），算在 03-03。
    rows = run.check(**DAYS)
    assert (rows[1]["decided_count"], rows[3]["decided_count"]) == (3, 1)


def test_only_the_first_decision_counts(run: Runner) -> None:
    # F 在 03-04 的第二次審核不計入，所以 03-04 沒有任何評價審核。
    assert run.check(**DAYS)[5]["decided_count"] == 0


def test_buckets_without_decisions_are_returned(run: Runner) -> None:
    rows = run.check(from_time=ts("2026-03-07 00:00"), to_time=ts("2026-03-09 00:00"), bucket="day")
    assert summary(rows) == [
        (ts("2026-03-07 00:00"), "grade", 0, 0, None, None, None, 1),
        (ts("2026-03-07 00:00"), "remark", 0, 0, None, None, None, 1),
        (ts("2026-03-08 00:00"), "grade", 0, 0, None, None, None, 1),
        (ts("2026-03-08 00:00"), "remark", 0, 0, None, None, None, 1),
    ]


def test_direct_publications_are_not_reviews(run: Runner) -> None:
    rows = run.check(from_time=ts("2026-03-01 00:00"), to_time=ts("2026-03-02 00:00"), bucket="day")
    # 03-01：g1 直接公開不算審核也不算積壓；g6 已送出、尚未審核。
    assert summary(rows) == [
        (ts("2026-03-01 00:00"), "grade", 0, 0, None, None, None, 1),
        (ts("2026-03-01 00:00"), "remark", 0, 0, None, None, None, 3),
    ]


def test_weekly_buckets_start_on_monday(run: Runner) -> None:
    rows = run.check(
        from_time=ts("2026-03-02 00:00"), to_time=ts("2026-03-16 00:00"), bucket="week"
    )
    d = Decimal
    assert summary(rows) == [
        # 評價時效 1、12、18、23、49 小時：中位數 18，第 90 百分位 23 + 0.6 × 26 = 38.6。
        (ts("2026-03-02 00:00"), "grade", 4, 3, d("0.75"), d("18"), d("49.2"), 1),
        (ts("2026-03-02 00:00"), "remark", 5, 4, d("0.8"), d("18"), d("38.6"), 1),
        (ts("2026-03-09 00:00"), "grade", 0, 0, None, None, None, 1),
        (ts("2026-03-09 00:00"), "remark", 0, 0, None, None, None, 1),
    ]
