"""U04 評價列表（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from decimal import Decimal
from typing import Any

import pytest

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U04"
DATASET, C = reviews()


def listing(run: Runner, course: str = "CS1010", **given: Any) -> list[dict[str, Any]]:
    params = {"course_code": course, "sort": "newest", "limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def test_only_published_remarks_newest_first(run: Runner) -> None:
    # r5 待審、r6 隱藏、r7 已刪除、r8 退回都不出現。
    assert column(listing(run), "remark_id") == [C.r3, C.r4, C.r2, C.r1]


def test_internal_remark_row(run: Runner) -> None:
    row = listing(run)[3]
    assert row == {
        "remark_id": C.r1,
        "kind": "internal",
        "course_code": "CS1010",
        "course_name": "程式設計",
        "offering_id": C.o1,
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "class_code": "01",
        "offering_course_name": "程式設計",
        "instructor_ids": [C.lin],
        "instructor_names": ["林老師"],
        "quality_score": 5,
        "coolness_score": 4,
        "sweetness_score": 3,
        "substance_score": 4,
        "avg_score": Decimal("4.00"),
        "score_source": "User",
        "tags": ["作業多", "推薦"],
        "like_count": 3,
        "comment_count": 2,
        "liked_by_me": False,
        "bookmarked_by_me": False,
        "is_mine": False,
        "published_at": ts("2026-02-02 09:00"),
        "updated_at": ts("2026-02-01 10:00"),
        "author_display": "carol",
        "content": "老師教得很清楚。" + "作業每週都有。" * 20,
        "article_id": None,
        "platform": None,
        "article_title": None,
        "article_url": None,
        "article_posted_at": None,
        "article_status": None,
    }


def test_external_remark_row(run: Runner) -> None:
    row = listing(run)[0]
    assert (row["kind"], row["author_display"], row["content"]) == ("external", None, None)
    assert row["instructor_ids"] == [C.lin, C.chen]
    assert (row["article_id"], row["platform"]) == (C.a1, "PTT")
    assert row["article_title"] == "[評價] 114-2 程式設計 林陳合授"
    assert row["article_url"] == f"https://forum.example.invalid/post/{C.a1}"
    assert row["article_posted_at"] == ts("2026-02-28 20:00")
    assert (row["article_status"], row["score_source"]) == ("Active", "AI")
    assert (row["like_count"], row["comment_count"], row["tags"]) == (2, 1, ["推薦", "甜"])


def test_broken_article_is_still_listed(run: Runner) -> None:
    row = listing(run, "CS3030", kind="external")[0]
    assert (row["remark_id"], row["article_status"], row["article_posted_at"]) == (
        C.r9,
        "Broken",
        None,
    )


def test_counts_are_not_inflated(run: Runner) -> None:
    # r1 有 2 個標籤、3 個讚、4 則留言（Visible 2 則）、1 位教師；r3 有 2 位教師。
    rows = {row["remark_id"]: row for row in listing(run)}
    assert (rows[C.r1]["like_count"], rows[C.r1]["comment_count"]) == (3, 2)
    assert (rows[C.r3]["like_count"], rows[C.r3]["comment_count"]) == (2, 1)
    assert (rows[C.r4]["like_count"], rows[C.r4]["comment_count"]) == (0, 0)
    for row in rows.values():
        likes = [r for r in DATASET.tables["remark_like"] if r["remark_id"] == row["remark_id"]]
        assert row["like_count"] == len(likes)


def test_anonymous_remark_reveals_nothing_about_the_author(run: Runner) -> None:
    for viewer in (None, C.carol, C.dave, C.alice):
        row = listing(run, viewer_id=viewer)[2]
        assert (row["remark_id"], row["author_display"]) == (C.r2, "匿名")
        assert "dave" not in repr(row)
        # 作者本人看得到 is_mine，但顯示名稱仍是匿名。
        assert row["is_mine"] is (viewer == C.dave)


def test_deleted_author_is_shown_as_deleted_user(run: Runner) -> None:
    row = listing(run)[1]
    assert (row["remark_id"], row["author_display"]) == (C.r4, "已刪除的使用者")


def test_viewer_flags(run: Runner) -> None:
    rows = {row["remark_id"]: row for row in listing(run, viewer_id=C.carol)}
    assert {
        k: (r["liked_by_me"], r["bookmarked_by_me"], r["is_mine"]) for k, r in rows.items()
    } == {
        C.r1: (False, False, True),
        C.r2: (True, True, False),
        C.r3: (True, True, False),
        C.r4: (False, False, False),
    }
    rows = {row["remark_id"]: row for row in listing(run, viewer_id=C.dave)}
    assert (rows[C.r1]["liked_by_me"], rows[C.r1]["bookmarked_by_me"]) == (True, True)
    assert all(not row["liked_by_me"] and not row["is_mine"] for row in listing(run))


def test_filters(run: Runner) -> None:
    assert column(listing(run, kind="internal"), "remark_id") == [C.r4, C.r2, C.r1]
    assert column(listing(run, kind="external"), "remark_id") == [C.r3]
    assert column(listing(run, offering_id=C.o1), "remark_id") == [C.r2, C.r1]
    assert column(listing(run, instructor_id=C.chen), "remark_id") == [C.r3, C.r4]
    assert column(listing(run, instructor_id=C.lin), "remark_id") == [C.r3, C.r2, C.r1]
    assert column(listing(run, tag="推薦"), "remark_id") == [C.r3, C.r1]
    assert column(listing(run, kind="internal", tag="推薦", instructor_id=C.lin), "remark_id") == [
        C.r1
    ]
    assert listing(run, tag="雷") == []
    assert listing(run, offering_id=C.o6) == []


def test_sort_by_likes_and_by_score(run: Runner) -> None:
    assert column(listing(run, sort="likes"), "remark_id") == [C.r1, C.r3, C.r2, C.r4]
    # r3、r4、r2 的平均分數都是 3.00，依公開時間由新到舊。
    assert column(listing(run, sort="avg_score"), "remark_id") == [C.r1, C.r3, C.r4, C.r2]


def test_paging(run: Runner) -> None:
    assert column(listing(run, limit=3), "remark_id") == [C.r3, C.r4, C.r2]
    assert column(listing(run, limit=3, offset=3), "remark_id") == [C.r1]
    assert listing(run, limit=3, offset=4) == []


def test_remarks_follow_the_offering_to_the_final_course(run: Runner) -> None:
    rows = listing(run, "CS3030")
    # r11 在已停開的班次上，照常列出；r10 的班次是整併移入的。
    assert column(rows, "remark_id") == [C.r11, C.r9, C.r10]
    assert rows[2]["offering_course_name"] == "資料庫系統概論"
    assert rows[2]["course_name"] == "資料庫管理"
    assert listing(run, "CS3001") == []
    assert listing(run, "CS2020") == []


@pytest.mark.parametrize("course", ["CS1010", "CS3030", "EE1000", "MA1000"])
@pytest.mark.parametrize("sort", ["newest", "likes", "avg_score"])
def test_every_course_and_sort(run: Runner, course: str, sort: str) -> None:
    for viewer in (None, C.carol, C.dave):
        listing(run, course, sort=sort, viewer_id=viewer)


def test_single_remark_course(run: Runner) -> None:
    assert one(listing(run, "EE1000"))["remark_id"] == C.r12
