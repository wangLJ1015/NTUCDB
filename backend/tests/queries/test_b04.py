"""B04 管理紀錄查詢（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from typing import Any

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "B04"
DATASET, C = reviews()
# 留言的管理紀錄再加一筆：時間與評價的 log5（隱藏 r6）相同。
CLOG2 = DATASET.comment_log(C.c3, C.admin_bob, "Restore", ts("2026-02-08 09:00"))
# 兩張表的 log_id 各自從 1 編號：clog1 與 log1、clog2 與 log2 的代號相同。
assert (C.clog1, CLOG2) == (C.log1, C.log2)


def logs(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def keys(rows: list[dict[str, Any]]) -> list[tuple[str, int]]:
    return [(row["target_type"], row["log_id"]) for row in rows]


def test_both_tables_merged_newest_first(run: Runner) -> None:
    assert keys(logs(run)) == [
        ("remark", C.log11),
        ("remark", C.log10),
        ("remark", C.log9),
        ("remark", C.log8),
        ("remark", C.log7),
        ("remark", C.log6),
        ("remark", C.log5),  # 與 clog2 同一時間：remark 在前
        ("comment", CLOG2),
        ("comment", C.clog1),
        ("remark", C.log4),
        ("remark", C.log3),
        ("remark", C.log2),
        ("remark", C.log1),
    ]


def test_remark_log_row(run: Runner) -> None:
    row = one(logs(run, action="Reject"))
    assert row == {
        "target_type": "remark",
        "log_id": C.log10,
        "action": "Reject",
        "reason": "內容空泛",
        "action_at": ts("2026-03-01 09:00"),
        "admin_id": C.admin_bob,
        "admin_username": "bob",
        "remark_id": C.r8,
        "comment_id": None,
        "kind": "internal",
        "course_code": "CS1010",
        "course_name": "程式設計",
    }


def test_comment_log_row(run: Runner) -> None:
    row = logs(run, target_type="comment")[1]
    assert row == {
        "target_type": "comment",
        "log_id": C.clog1,
        "action": "Hide",
        "reason": "人身攻擊",
        "action_at": ts("2026-02-06 12:00"),
        "admin_id": C.admin_alice,
        "admin_username": "alice",
        "remark_id": C.r1,  # 留言所屬的評價
        "comment_id": C.c3,
        "kind": "internal",
        "course_code": "CS1010",
        "course_name": "程式設計",
    }


def test_same_log_id_in_both_tables_both_appear(run: Runner) -> None:
    rows = [row for row in logs(run) if row["log_id"] == C.log1]
    assert keys(rows) == [("comment", C.clog1), ("remark", C.log1)]


def test_target_type_and_action_filters(run: Runner) -> None:
    assert keys(logs(run, target_type="comment")) == [("comment", CLOG2), ("comment", C.clog1)]
    assert len(logs(run, target_type="remark")) == 11
    # Hide 兩種紀錄都有。
    assert keys(logs(run, action="Hide")) == [
        ("remark", C.log9),
        ("remark", C.log5),
        ("comment", C.clog1),
    ]
    assert keys(logs(run, action="Hide", target_type="comment")) == [("comment", C.clog1)]
    assert keys(logs(run, action="Restore")) == [("comment", CLOG2)]
    assert keys(logs(run, action="Create")) == [("remark", C.log8), ("remark", C.log7)]


def test_remark_and_comment_filters(run: Runner) -> None:
    # remark_id 對留言的紀錄以所屬評價比對。
    assert keys(logs(run, remark_id=C.r1)) == [
        ("comment", CLOG2),
        ("comment", C.clog1),
        ("remark", C.log2),
    ]
    assert keys(logs(run, remark_id=C.r6)) == [("remark", C.log5), ("remark", C.log4)]
    assert keys(logs(run, comment_id=C.c3)) == [("comment", CLOG2), ("comment", C.clog1)]
    assert logs(run, comment_id=C.c1) == []
    assert logs(run, comment_id=C.c3, target_type="remark") == []


def test_admin_filter(run: Runner) -> None:
    assert keys(logs(run, admin_id=C.admin_bob)) == [
        ("remark", C.log10),
        ("remark", C.log9),
        ("remark", C.log5),
        ("comment", CLOG2),
        ("remark", C.log2),
    ]


def test_time_range_includes_from_and_excludes_to(run: Runner) -> None:
    rows = logs(run, from_time=ts("2026-02-05 09:00"), to_time=ts("2026-02-08 09:00"))
    assert keys(rows) == [("comment", C.clog1), ("remark", C.log4)]
    rows = logs(run, from_time=ts("2026-03-01 09:00"))
    assert keys(rows) == [("remark", C.log11), ("remark", C.log10)]
    assert keys(logs(run, to_time=ts("2026-02-02 09:00"))) == [("remark", C.log1)]


def test_logs_follow_the_remark_to_its_current_course(run: Runner) -> None:
    # r10 的班次是從舊課程整併移入 CS3030 的：用新課號查得到，舊課號查不到。
    rows = logs(run, course_code="CS3030")
    assert keys(rows) == [("remark", C.log11), ("remark", C.log1)]
    assert rows[1]["remark_id"] == C.r10
    assert logs(run, course_code="CS3001") == []
    assert keys(logs(run, course_code="MA1000")) == [("remark", C.log9), ("remark", C.log8)]
    assert logs(run, course_code="MA1000")[0]["kind"] == "external"


def test_paging(run: Runner) -> None:
    assert keys(logs(run, limit=3, offset=6)) == [
        ("remark", C.log5),
        ("comment", CLOG2),
        ("comment", C.clog1),
    ]
