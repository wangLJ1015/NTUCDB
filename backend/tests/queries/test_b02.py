"""B02 站外文章管理與待處理清單（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from typing import Any

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import reviews

QUERY_ID = "B02"
DATASET, C = reviews()
# a1：一份已公開評價；a2（Broken）：一份；a3（多課）：兩份，其中一份已隱藏。
# a4：沒有評價，待處理。
A4 = DATASET.article("找不到學期的心得", crawled_at=ts("2026-03-05 08:00"), posted_at=None)
# a5：已下架，不是待處理。
A5 = DATASET.article("已下架的文章", crawled_at=ts("2026-03-06 08:00"), status="Removed")
# a6：連結失效，唯一的評價已被刪除，回到待處理。
A6 = DATASET.article(
    "評價被刪除的文章", platform="Dcard", crawled_at=ts("2026-02-10 08:00"), status="Broken"
)
R_DELETED = DATASET.external(C.o4, A6, status="Deleted", created_at=ts("2026-02-10 09:00"))
# a7：多課文章，目前只建立了一份評價，不再是待處理。
A7 = DATASET.article("100% 推薦的三門課", crawled_at=ts("2026-03-07 08:00"), multi=True)
R_A7 = DATASET.external(C.o10, A7, source="Admin", created_at=ts("2026-03-07 09:00"))


def articles(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"pending_only": False, "limit": 50, "offset": 0}
    params.update(given)
    return run.check(**params)


def test_all_articles_newest_first(run: Runner) -> None:
    rows = articles(run)
    assert column(rows, "article_id") == [A7, A5, A4, C.a1, C.a3, C.a2, A6]
    assert column(rows, "review_count") == [1, 0, 0, 1, 2, 1, 0]
    assert column(rows, "is_pending") == [False, False, True, False, False, False, True]


def test_known_row(run: Runner) -> None:
    row = articles(run, q="大一必修")[0]
    assert row == {
        "article_id": C.a3,
        "platform": "PTT",
        "original_url": f"https://forum.example.invalid/post/{C.a3}",
        "title": "[評價] 大一必修總整理",
        "posted_at": ts("2026-02-24 21:00"),
        "crawled_at": ts("2026-02-25 08:00"),
        "is_multi_course": True,
        "status": "Active",
        "review_count": 2,
        "reviewed_offerings": [
            {"offering_id": C.o8, "course_code": "EE1000", "academic_year": 114, "term": 1},
            {"offering_id": C.o9, "course_code": "MA1000", "academic_year": 114, "term": 3},
        ],
        "is_pending": False,
    }


def test_pending_list_is_oldest_first(run: Runner) -> None:
    rows = articles(run, pending_only=True)
    assert column(rows, "article_id") == [A6, A4]
    assert all(row["reviewed_offerings"] == [] for row in rows)


def test_article_returns_to_pending_when_all_reviews_are_deleted(run: Runner) -> None:
    row = one(articles(run, q="評價被刪除"))
    assert (row["review_count"], row["reviewed_offerings"], row["is_pending"]) == (0, [], True)


def test_multi_course_article_with_some_reviews_is_not_pending(run: Runner) -> None:
    row = one(articles(run, is_multi_course=True, q="推薦"))
    assert (row["article_id"], row["review_count"], row["is_pending"]) == (A7, 1, False)


def test_removed_article_is_not_pending(run: Runner) -> None:
    row = one(articles(run, status="Removed"))
    assert (row["article_id"], row["review_count"], row["is_pending"]) == (A5, 0, False)
    assert articles(run, pending_only=True, status="Removed") == []


def test_review_count_is_not_inflated_by_instructors(run: Runner) -> None:
    # a1 的評價在合授的班次上（兩位教師）。
    row = one(articles(run, q="合授"))
    assert (row["review_count"], len(row["reviewed_offerings"])) == (1, 1)


def test_filters(run: Runner) -> None:
    assert column(articles(run, platform="Dcard"), "article_id") == [C.a2, A6]
    assert column(articles(run, status="Broken"), "article_id") == [C.a2, A6]
    assert column(articles(run, is_multi_course=True), "article_id") == [A7, C.a3]
    assert column(articles(run, is_multi_course=False, status="Active"), "article_id") == [
        A4,
        C.a1,
    ]
    assert column(articles(run, pending_only=True, platform="Dcard"), "article_id") == [A6]


def test_wildcards_are_literal(run: Runner) -> None:
    assert column(articles(run, q="100%"), "article_id") == [A7]
    assert articles(run, q="_") == []
    assert articles(run, q="%推薦") == []


def test_paging(run: Runner) -> None:
    assert column(articles(run, limit=3, offset=2), "article_id") == [A4, C.a1, C.a3]
