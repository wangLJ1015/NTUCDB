"""B01 待審評價佇列（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from typing import Any

import pytest

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "B01"
DATASET, C = reviews()
# 再加兩份待審的評價：r14 是匿名、修改時間比 r5 早；r15 與 r5 的修改時間相同。
R14 = DATASET.internal(
    C.o6, C.dave, (2, 3, 2, 3), status="Pending", anonymous=True, created_at=ts("2026-03-04 10:00")
)
R15 = DATASET.internal(
    C.o1, C.bob, (4, 4, 4, 4), status="Pending", created_at=ts("2026-03-05 10:00")
)
# r16 曾經公開、作者修改後回到待審：published_at 保留，最近一筆紀錄是核准。
R16 = DATASET.internal(
    C.o4,
    C.carol,
    (3, 3, 3, 3),
    status="Pending",
    created_at=ts("2026-02-11 10:00"),
    updated_at=ts("2026-03-08 10:00"),
    published_at=ts("2026-02-12 09:00"),
)
LOG_R16 = DATASET.log(R16, C.admin_bob, "Approve", ts("2026-02-12 09:00"))


def queue(run: Runner, status: str = "Pending", **given: Any) -> list[dict[str, Any]]:
    params = {"status": status, "viewer_user_id": C.alice, "limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def test_pending_queue_is_first_in_first_out(run: Runner) -> None:
    # 依 updated_at 由舊到新；r5 與 r15 相同時依 remark_id。
    assert column(queue(run), "remark_id") == [R14, C.r5, R15, R16]


def test_other_statuses_are_newest_first(run: Runner) -> None:
    assert column(queue(run, "Hidden"), "remark_id") == [C.r13, C.r6]
    assert column(queue(run, "Rejected"), "remark_id") == [C.r8]
    assert column(queue(run, "Deleted"), "remark_id") == [C.r7]
    assert len(queue(run, "Published")) == 8


def test_pending_row(run: Runner) -> None:
    row = queue(run)[1]
    assert (row["remark_id"], row["status"], row["kind"]) == (C.r5, "Pending", "internal")
    assert (row["created_at"], row["published_at"]) == (ts("2026-03-05 10:00"), None)
    assert (row["author_display"], row["course_code"]) == ("carol", "CS1010")
    assert (row["last_log_action"], row["last_log_at"], row["last_log_reason"]) == (
        None,
        None,
        None,
    )
    assert (row["is_own"], row["is_mine"]) == (False, False)


def test_is_own_follows_the_viewer(run: Runner) -> None:
    rows = {row["remark_id"]: row for row in queue(run, viewer_user_id=C.bob)}
    assert {k: (r["is_own"], r["is_mine"]) for k, r in rows.items()} == {
        R14: (False, False),
        C.r5: (False, False),
        R15: (True, True),
        R16: (False, False),
    }
    # 站外評價沒有作者。
    assert all(not row["is_own"] for row in queue(run, "Hidden", kind="external"))


def test_anonymous_author_is_hidden_from_admin(run: Runner) -> None:
    row = queue(run)[0]
    assert (row["remark_id"], row["author_display"]) == (R14, "匿名")
    assert "dave" not in repr(row)


def test_last_log_is_the_most_recent_one(run: Runner) -> None:
    rows = {row["remark_id"]: row for row in queue(run, "Hidden")}
    assert (rows[C.r6]["last_log_action"], rows[C.r6]["last_log_reason"]) == ("Hide", "不當內容")
    assert rows[C.r6]["last_log_at"] == ts("2026-02-08 09:00")
    assert (rows[C.r13]["last_log_action"], rows[C.r13]["last_log_reason"]) == (
        "Hide",
        "對應錯班次",
    )
    row = one(queue(run, "Rejected"))
    assert (row["last_log_action"], row["last_log_reason"]) == ("Reject", "內容空泛")


def test_published_at_is_kept_when_a_published_remark_returns_to_pending(run: Runner) -> None:
    row = queue(run)[3]
    assert (row["remark_id"], row["published_at"]) == (R16, ts("2026-02-12 09:00"))
    assert (row["last_log_action"], row["last_log_reason"]) == ("Approve", None)


def test_filters(run: Runner) -> None:
    assert column(queue(run, course_code="CS1010"), "remark_id") == [C.r5, R15]
    assert column(queue(run, course_code="CS3030"), "remark_id") == [R14]
    assert queue(run, kind="external") == []
    assert column(queue(run, "Hidden", kind="external"), "remark_id") == [C.r13]
    assert column(queue(run, "Hidden", kind="internal", course_code="CS1010"), "remark_id") == [
        C.r6
    ]


def test_counts_and_viewer_flags_follow_u04(run: Runner) -> None:
    rows = {row["remark_id"]: row for row in queue(run, "Published", viewer_user_id=C.carol)}
    assert (rows[C.r1]["like_count"], rows[C.r1]["comment_count"]) == (3, 2)
    assert (rows[C.r1]["is_mine"], rows[C.r1]["is_own"]) == (True, True)
    assert (rows[C.r3]["liked_by_me"], rows[C.r3]["bookmarked_by_me"]) == (True, True)


@pytest.mark.parametrize("status", ["Pending", "Published", "Rejected", "Hidden", "Deleted"])
def test_paging(run: Runner, status: str) -> None:
    everything = column(queue(run, status), "remark_id")
    assert column(queue(run, status, limit=2, offset=1), "remark_id") == everything[1:3]
