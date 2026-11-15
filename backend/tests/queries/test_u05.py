"""U05 單篇評價與留言（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from typing import Any

import pytest

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U05"
DATASET, C = reviews()

VISITOR = {"viewer_id": None, "viewer_is_admin": False}


def read(run: Runner, remark: int, viewer: int | None = None, admin: bool = False) -> list[Any]:
    return run.check(remark_id=remark, viewer_id=viewer, viewer_is_admin=admin)


def test_published_remark_with_comments(run: Runner) -> None:
    row = one(read(run, C.r1))
    assert (row["remark_id"], row["status"], row["author_display"]) == (C.r1, "Published", "carol")
    assert (row["like_count"], row["comment_count"]) == (3, 2)
    assert row["comments"] == [
        {
            "comment_id": C.c1,
            "user_display": "dave",
            "content": "同意",
            "status": "Visible",
            "created_at": ts("2026-02-05 10:00"),
            "updated_at": ts("2026-02-05 10:00"),
            "is_mine": False,
        },
        {
            "comment_id": C.c2,
            "user_display": "已刪除的使用者",
            "content": "我也修過",
            "status": "Visible",
            "created_at": ts("2026-02-05 11:00"),
            "updated_at": ts("2026-02-05 11:00"),
            "is_mine": False,
        },
    ]


def test_hidden_comments_only_for_admin_and_deleted_never(run: Runner) -> None:
    row = one(read(run, C.r1, C.alice, admin=True))
    assert [(c["comment_id"], c["status"]) for c in row["comments"]] == [
        (C.c1, "Visible"),
        (C.c2, "Visible"),
        (C.c3, "Hidden"),
    ]
    # comment_count 與 U04 相同，只算 Visible。
    assert row["comment_count"] == 2
    # 留言者本人不是 Admin 時也看不到自己被隱藏的留言。
    row = one(read(run, C.r1, C.carol))
    assert column(row["comments"], "comment_id") == [C.c1, C.c2]


def test_comment_is_mine(run: Runner) -> None:
    row = one(read(run, C.r1, C.dave))
    assert column(row["comments"], "is_mine") == [True, False]
    assert (row["liked_by_me"], row["bookmarked_by_me"], row["is_mine"]) == (True, True, False)


def test_remark_without_comments_has_an_empty_array(run: Runner) -> None:
    assert one(read(run, C.r4))["comments"] == []
    assert one(read(run, C.r3))["comments"][0]["updated_at"] == ts("2026-03-02 10:30")


@pytest.mark.parametrize(
    ("remark", "status", "author"),
    [("r5", "Pending", "carol"), ("r6", "Hidden", "dave"), ("r7", "Deleted", "carol"),
     ("r8", "Rejected", "alice")],
)  # fmt: skip
def test_unpublished_remark_visibility(run: Runner, remark: str, status: str, author: str) -> None:
    remark_id, author_id = getattr(C, remark), getattr(C, author)
    other = C.dave if author_id != C.dave else C.carol
    assert read(run, remark_id) == []
    assert read(run, remark_id, other) == []
    mine = one(read(run, remark_id, author_id))
    assert (mine["status"], mine["is_mine"]) == (status, True)
    as_admin = one(read(run, remark_id, C.bob, admin=True))
    assert (as_admin["status"], as_admin["is_mine"]) == (status, False)


def test_published_at_is_null_when_never_published(run: Runner) -> None:
    assert one(read(run, C.r5, C.carol))["published_at"] is None
    assert one(read(run, C.r6, C.dave))["published_at"] == ts("2026-02-05 09:00")


def test_anonymous_author_is_hidden_even_from_admin(run: Runner) -> None:
    for viewer, admin in ((None, False), (C.alice, True), (C.dave, False)):
        row = one(read(run, C.r2, viewer, admin))
        assert row["author_display"] == "匿名"
        assert "dave" not in repr(row)
    assert one(read(run, C.r2, C.dave))["is_mine"] is True


def test_external_remark(run: Runner) -> None:
    row = one(read(run, C.r3, C.carol))
    assert (row["kind"], row["author_display"], row["is_mine"]) == ("external", None, False)
    assert row["comments"][0]["is_mine"] is True
    # 站外評價沒有作者：未公開時只有 Admin 看得到。
    assert read(run, C.r13, C.carol) == []
    assert one(read(run, C.r13, C.alice, admin=True))["status"] == "Hidden"


def test_unknown_remark(run: Runner) -> None:
    assert read(run, 999_999, C.alice, admin=True) == []
