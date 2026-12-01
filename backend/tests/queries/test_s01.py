"""S01 產生 AI 摘要所需的課程資料（docs/spec/query_catalog.md）。

每門課對應要求 3 的一種情況，課名寫明情況。V 是多數課程目前的 `ai_summary_updated_at`；
緩衝是 5 分鐘，所以「晚於 V − 5 分鐘」的變動才算。
"""

from datetime import timedelta
from decimal import Decimal
from typing import Any

from tests.queries.support.dataset import Dataset, ts
from tests.queries.support.harness import Runner, column, one

QUERY_ID = "S01"

V = ts("2026-03-10 12:00")
BEFORE = ts("2026-03-01 09:00")  # 明顯早於 V 的時間
AFTER = V + timedelta(hours=1)


def build() -> tuple[Dataset, dict[str, Any]]:
    ds = Dataset()
    n: dict[str, Any] = {}
    ds.user("system", status="Suspended")
    n["admin"] = ds.user("alice", admin=True)
    n["admin2"] = ds.user("bob", admin=True)
    n["carol"] = carol = ds.user("carol")
    n["dave"] = dave = ds.user("dave")
    admin_id = ds.admin_id_of(n["admin"])
    ds.dept("DEPT", "測試學系", "測試學院")
    teacher = ds.instructor("林老師", "DEPT")
    serial = iter(range(10000, 99999))

    def course(code: str, name: str, *, version=V, summary: str | None = "舊摘要", **kw) -> int:
        ds.course(code, name, "DEPT", ai_summary=summary, ai_summary_updated_at=version, **kw)
        return ds.offering(code, 115, 1, str(next(serial)), [teacher])

    def remark(offering: int, published_at=BEFORE, **kw) -> int:
        kw.setdefault("created_at", BEFORE - timedelta(days=1))
        return ds.internal(offering, carol, published_at=published_at, **kw)

    # ---- 從未生成（group 0）----
    remark(course("S100", "從未生成、有已公開評價", version=None, summary=None))
    course("S110", "從未生成、沒有任何資料", version=None, summary=None)
    o = course("S120", "從未生成、只有已公開成績", version=None, summary=None)
    ds.grade(o, dave, {"a": 100}, submitted_at=BEFORE)

    # ---- 摘要已失效（group 1）----
    remark(course("S200", "已失效、有已公開評價", summary=None))
    course("S210", "已失效、沒有任何資料", summary=None)
    # 時間比 S200 早、課號比 S200 大：組內只依課號，所以排在 S200 之後
    remark(course("S220", "已失效、較早的時間", version=V - timedelta(days=1), summary=None))

    # ---- 其餘（group 2）----
    remark(course("S300", "沒有變動"))
    remark(course("S310", "新公開的評價"), published_at=AFTER, created_at=BEFORE)
    remark(course("S320", "作者修改已公開評價回到待審"), status="Pending", updated_at=AFTER)
    remark(course("S330", "作者撤回、資料全部撤下"), status="Deleted", updated_at=AFTER)
    remark(course("S340", "寫入標籤"), updated_at=AFTER, tags=("推薦",))
    n["hidden"] = hidden = remark(course("S350", "管理紀錄"), status="Hidden")
    ds.log(hidden, admin_id, "Hide", AFTER)
    o = course("S360", "成績審核通過")
    ds.grade(o, dave, {"a": 100}, submitted_at=BEFORE)
    ds.grade(o, carol, {"a": 90}, reviewer=admin_id, submitted_at=BEFORE, reviewed_at=AFTER)
    o = course("S370", "成績下架")
    ds.grade(
        o, dave, {"a": 100}, status="Rejected", reviewer=admin_id,
        submitted_at=BEFORE, reviewed_at=AFTER,
    )  # fmt: skip
    o = course("S380", "直接公開的第一份成績")
    ds.grade(o, dave, {"a": 100}, submitted_at=AFTER)
    remark(course("S390", "緩衝內：V 前 4 分鐘公開"), published_at=V - timedelta(minutes=4))
    remark(course("S400", "緩衝邊界：恰好 V 前 5 分鐘"), published_at=V - timedelta(minutes=5))
    remark(course("S401", "緩衝外：V 前 6 分鐘"), published_at=V - timedelta(minutes=6))
    remark(
        course("S410", "從未公開的評價被修改"),
        status="Pending", published_at=None, updated_at=AFTER,
    )  # fmt: skip
    r = remark(course("S420", "只有留言的管理紀錄"))
    c = ds.comment(r, dave, status="Hidden", created_at=BEFORE)
    ds.comment_log(c, admin_id, "Hide", AFTER)
    o = course("S430", "新的待審成績")
    ds.grade(o, dave, {"a": 100}, submitted_at=BEFORE)
    ds.grade(o, carol, {"a": 90}, status="Pending", submitted_at=AFTER)
    remark(course("S500", "較舊的摘要、有新評價", version=V - timedelta(days=1)), published_at=V)

    # ---- 內容完整的一門課：兩個班次、站內外評價、多份成績 ----
    o1 = course("S600", "內容完整的課", version=V - timedelta(days=2), credits=4)
    o2 = ds.offering("S600", 114, 2, str(next(serial)), [teacher])
    o3 = ds.offering("S600", 114, 1, str(next(serial)), [teacher])
    article = ds.article("[評價] 內容完整的課")
    ds.internal(
        o1, dave, (5, 4, 3, 2), anonymous=True, content="匿名的內文",
        created_at=BEFORE, published_at=ts("2026-03-09 10:00"), tags=("推薦", "作業多"),
    )  # fmt: skip
    ds.external(
        o2, article, (3, 3, 3, 3),
        created_at=ts("2026-03-08 10:00"), published_at=ts("2026-03-08 10:00"), tags=("推薦",),
    )  # fmt: skip
    ds.internal(
        o2, carol, (1, 2, 3, 4), content="具名的內文",
        created_at=BEFORE, published_at=ts("2026-03-07 10:00"),
    )  # fmt: skip
    ds.internal(o1, carol, (1, 1, 1, 1), status="Hidden", content="被隱藏", created_at=BEFORE)
    ds.grade(o1, dave, {"a_plus": 10, "a": 20, "f": 5}, class_size=40, submitted_at=BEFORE)
    ds.grade(
        o1, carol, {"a_plus": 12.5, "a": 30}, reviewer=admin_id,
        submitted_at=BEFORE + timedelta(days=1), reviewed_at=BEFORE + timedelta(days=2),
    )  # fmt: skip
    ds.grade(o2, dave, {"b": 100}, class_size=25, submitted_at=BEFORE)
    ds.grade(o3, dave, {"c": 100}, status="Pending", submitted_at=BEFORE)

    # ---- 同一時間公開的兩份評價、同一學期的兩個班次（沒有變動，只用 course_code 查）----
    tie_a = course("S610", "同時間的評價與同學期的班次")
    # 同課同學期的兩班要有不同的分班代碼（3.0.4 P4-4 的 Unique）。
    tie_b = ds.offering("S610", 115, 1, str(next(serial)), [teacher], class_code="02")
    n["tie_offerings"] = (tie_a, tie_b)
    remark(tie_a, content="先建立的評價")
    remark(tie_b, content="後建立的評價")
    ds.grade(tie_a, dave, {"a": 10}, submitted_at=BEFORE)
    ds.grade(tie_b, dave, {"a": 20}, submitted_at=BEFORE)

    # ---- 不是最終課程或已刪除 ----
    ds.course("S900", "已併入 S100", "DEPT", merged_into="S100")
    ds.course("S910", "已刪除的課", "DEPT", status="Deleted")
    return ds, n


DATASET, N = build()


def normalize(row: dict[str, Any]) -> dict[str, Any]:
    """查詢目錄沒有規定的兩個 JSON 細節不比對：`recent_remarks` 元素中標籤的順序，
    以及站內評價的 `article_title`、站外評價的 `content` 是省略還是空值。
    其餘（包含 `pct` 的鍵名 a_plus……f）都要與目錄一致。"""
    for remark in row["recent_remarks"]:
        remark["tags"] = sorted(remark.get("tags") or [])
        remark.setdefault("content", None)
        remark.setdefault("article_title", None)
    return row


def batch(run: Runner, **given: Any) -> list[dict[str, Any]]:
    params = {"limit": 50, "max_remarks": 5}
    params.update(given)
    return run.check(transform=normalize, **params)


def test_courses_that_need_a_new_summary_in_order(run: Runner) -> None:
    assert column(batch(run), "course_code") == [
        # 從未生成
        "S100", "S120",
        # 摘要已失效（組內只依課號，不看時間）
        "S200", "S220",
        # 其餘依 ai_summary_updated_at 由舊到新，再依課號
        "S600", "S500",
        "S310", "S320", "S330", "S340", "S350", "S360", "S370", "S380", "S390",
    ]  # fmt: skip


def test_courses_that_do_not_need_a_new_summary(run: Runner) -> None:
    returned = set(column(batch(run), "course_code"))
    not_returned = ["S110", "S210", "S300", "S400", "S401", "S410", "S420", "S430", "S610"]
    not_returned += ["S900", "S910"]
    assert returned.isdisjoint(not_returned)


def test_version_and_data_as_of_come_from_the_same_read(run: Runner) -> None:
    rows = {row["course_code"]: row for row in batch(run)}
    assert rows["S100"]["summary_version"] is None
    assert rows["S200"]["summary_version"] == V
    assert rows["S500"]["summary_version"] == V - timedelta(days=1)
    assert {row["data_as_of"] for row in rows.values()} == {run.world.now}


def test_course_whose_data_was_withdrawn_is_still_returned(run: Runner) -> None:
    row = {row["course_code"]: row for row in batch(run)}["S330"]
    assert (row["internal_count"], row["external_count"]) == (0, 0)
    assert (row["avg_score"], row["top_tags"]) == (None, [])
    assert (row["recent_remarks"], row["grade_summary"]) == ([], [])


def test_limit(run: Runner) -> None:
    assert column(batch(run, limit=4), "course_code") == ["S100", "S120", "S200", "S220"]


def test_single_course_is_returned_even_when_up_to_date(run: Runner) -> None:
    row = one(batch(run, course_code="S300"))
    assert (row["course_name"], row["summary_version"]) == ("沒有變動", V)
    assert one(batch(run, course_code="S110"))["internal_count"] == 0


def test_merged_deleted_and_unknown_courses_return_no_rows(run: Runner) -> None:
    assert batch(run, course_code="S900") == []
    assert batch(run, course_code="S910") == []
    assert batch(run, course_code="NOPE00") == []


def test_full_row(run: Runner) -> None:
    row = one(batch(run, course_code="S600"))
    assert {
        name: row[name]
        for name in row
        if name not in ("data_as_of", "recent_remarks", "grade_summary")
    } == {
        "course_code": "S600",
        "course_name": "內容完整的課",
        "dept_name": "測試學系",
        "credits": 4,
        "summary_version": V - timedelta(days=2),
        # (5,4,3,2)、(3,3,3,3)、(1,2,3,4)
        "avg_quality": Decimal("3.00"),
        "avg_coolness": Decimal("3.00"),
        "avg_sweetness": Decimal("3.00"),
        "avg_substance": Decimal("3.00"),
        "avg_score": Decimal("3.00"),
        "internal_count": 2,
        "external_count": 1,
        "top_tags": ["推薦", "作業多"],
    }
    assert row["recent_remarks"] == [
        {
            "kind": "internal", "academic_year": 115, "term": 1,
            "quality": 5, "coolness": 4, "sweetness": 3, "substance": 2,
            "tags": ["作業多", "推薦"], "content": "匿名的內文", "article_title": None,
        },
        {
            "kind": "external", "academic_year": 114, "term": 2,
            "quality": 3, "coolness": 3, "sweetness": 3, "substance": 3,
            "tags": ["推薦"], "content": None, "article_title": "[評價] 內容完整的課",
        },
        {
            "kind": "internal", "academic_year": 114, "term": 2,
            "quality": 1, "coolness": 2, "sweetness": 3, "substance": 4,
            "tags": [], "content": "具名的內文", "article_title": None,
        },
    ]  # fmt: skip
    empty = dict.fromkeys(
        ["a_plus", "a", "a_minus", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "f"]
    )
    # 每個班次只取最新一份已公開的成績，由新到舊；待審的不算。
    assert row["grade_summary"] == [
        {
            "academic_year": 115, "term": 1, "class_size": None,
            "pct": {**empty, "a_plus": Decimal("12.5"), "a": Decimal("30")},
        },
        {"academic_year": 114, "term": 2, "class_size": 25, "pct": {**empty, "b": Decimal("100")}},
    ]  # fmt: skip


def test_ties_are_broken_by_the_larger_id(run: Runner) -> None:
    row = one(batch(run, course_code="S610"))
    # 兩份評價同一時間公開：remark_id 大的在前。
    assert [remark["content"] for remark in row["recent_remarks"]] == [
        "後建立的評價",
        "先建立的評價",
    ]
    # 兩個班次同一學期：offering_id 大的在前。
    assert [grade["pct"]["a"] for grade in row["grade_summary"]] == [Decimal("20"), Decimal("10")]


def test_grade_keys_are_the_same_as_the_api(run: Runner) -> None:
    row = one(batch(run, course_code="S600"))
    for grade in row["grade_summary"]:
        assert set(grade["pct"]) == {
            "a_plus", "a", "a_minus", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "f",
        }  # fmt: skip


def test_recent_remarks_are_limited_and_contain_no_author_information(run: Runner) -> None:
    row = one(batch(run, course_code="S600", max_remarks=2))
    assert [remark["kind"] for remark in row["recent_remarks"]] == ["internal", "external"]
    row = one(batch(run, course_code="S600"))
    for remark in row["recent_remarks"]:
        assert set(remark) == {
            "kind", "academic_year", "term", "quality", "coolness", "sweetness", "substance",
            "tags", "content", "article_title",
        }  # fmt: skip
    text = repr(row)
    assert "carol" not in text and "dave" not in text
