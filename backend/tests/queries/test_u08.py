"""U08 我的收藏（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "U08"
DATASET, C = reviews()


def test_order(run: Runner) -> None:
    rows = run.check(user_id=C.carol, limit=50, offset=0)
    # r3 與 r2 的收藏時間相同，remark_id 大的在前。
    assert column(rows, "remark_id") == [C.r3, C.r2, C.r6, C.r10]
    assert column(rows, "is_available") == [True, True, False, True]
    assert rows[0]["bookmarked_at"] == rows[1]["bookmarked_at"] == ts("2026-03-02 10:00")


def test_available_remark_follows_u04_rules(run: Runner) -> None:
    row = run.check(user_id=C.carol, limit=50, offset=0)[0]
    assert (row["kind"], row["course_code"], row["article_id"]) == ("external", "CS1010", C.a1)
    assert (row["liked_by_me"], row["bookmarked_by_me"], row["is_mine"]) == (True, True, False)
    assert (row["like_count"], row["comment_count"]) == (2, 1)
    assert row["instructor_ids"] == [C.lin, C.chen]


def test_hidden_remark_is_listed_without_content(run: Runner) -> None:
    row = run.check(user_id=C.carol, limit=50, offset=0)[2]
    assert row["bookmarked_at"] == ts("2026-02-06 10:00")
    assert (row["is_available"], row["remark_id"]) == (False, C.r6)
    for name, value in row.items():
        if name in ("bookmarked_at", "is_available", "remark_id"):
            continue
        if name in ("instructor_ids", "instructor_names", "tags"):
            assert value == [], name
        elif name in ("liked_by_me", "bookmarked_by_me", "is_mine"):
            assert value is False, name
        else:
            assert value is None, name


def test_anonymous_remarks_stay_anonymous(run: Runner) -> None:
    rows = run.check(user_id=C.carol, limit=50, offset=0)
    assert rows[1]["author_display"] == "匿名"
    assert "dave" not in repr(rows[1])
    # 自己的匿名評價：is_mine 為真，顯示名稱仍是匿名。
    assert (rows[3]["author_display"], rows[3]["is_mine"]) == ("匿名", True)


def test_other_users_and_paging(run: Runner) -> None:
    assert one(run.check(user_id=C.dave, limit=50, offset=0))["remark_id"] == C.r1
    assert run.check(user_id=C.alice, limit=50, offset=0) == []
    assert column(run.check(user_id=C.carol, limit=2, offset=1), "remark_id") == [C.r2, C.r6]
