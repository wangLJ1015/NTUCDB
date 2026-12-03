"""合成行為資料（scripts/gen_behavior.py）：nosql_spec.md 第 6 節「合成資料的要求」。

用記憶體中的小型資料來源產生，不連資料庫。
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import gen_behavior as g
import mongotools
import pytest

END = datetime(2026, 12, 2, tzinfo=UTC)
NOW = datetime(2026, 12, 2, 8, tzinfo=UTC)
SUBJECTS = [
    "微積分", "線性代數", "普通物理學", "普通化學", "經濟學原理", "會計學", "統計學",
    "資料結構", "演算法", "計算機概論", "作業系統", "機器學習", "心理學導論", "社會學",
    "法學緒論", "民法總則", "國文", "英文", "日文", "體育", "電路學", "電子學", "訊號與系統",
    "財務管理", "行銷管理", "組織行為", "有機化學", "生物學", "植物學", "地質學",
]  # fmt: skip


def make_source() -> g.Source:
    courses = []
    for i, subject in enumerate(SUBJECTS):
        for level, suffix in enumerate(["", "（一）", "（二）", "實驗", "專題"]):
            code = f"C{i:03d}{level}"
            courses.append(g.Course(code, subject + suffix, f"D{i % 6}"))
    courses[0].old_names = ["微積分甲"]
    courses[1].merged_into = courses[0].code  # 已併入他課的舊課號
    courses[2].status = "Deleted"  # 已刪除的課不會被瀏覽
    published = datetime(2026, 6, 1, tzinfo=UTC)
    remarks = {
        rid: g.Remark(
            rid,
            published + timedelta(days=rid),
            "Published" if rid % 10 else "Hidden",
            courses[rid % len(courses)].code,
        )
        for rid in range(1, 81)
    }
    users = list(range(100, 160))
    inactive = [160, 161, 162]  # 停權或刪除的帳號：只保留現存列的最後一筆事件
    # 部分使用者在期間中才註冊（期間是 2026-08-04 起的 120 天）
    registered_at = {
        u: datetime(2026, 5, 1, tzinfo=UTC) + timedelta(days=2 * (u - 100))
        for u in users + inactive
    }
    likes = [
        (u, r, max(remarks[r].published_at, registered_at[u]) + timedelta(days=3, hours=u % 7))
        for u in users + inactive
        for r in range(1 + u % 5, 81, 9)
    ]
    bookmarks = [(u, r, remarks[r].published_at + timedelta(hours=5)) for u, r, _ in likes[::4]]
    return g.Source(
        courses=courses,
        dept_names={f"D{i}": f"系所{i}" for i in range(6)},
        tags=["涼課", "甜課", "硬課"],
        instructor_ids=[1, 2, 3],
        terms=[(115, 1), (114, 2), (114, 1)],
        user_ids=users,
        remarks=remarks,
        likes=likes,
        bookmarks=bookmarks,
        registered_at=registered_at,
    )


SOURCE = make_source()
CONFIG = g.Config(end=END, searches=20_000, views=30_000, visitors=2_000)


@pytest.fixture(scope="module")
def generated() -> g.Generated:
    return g.generate(SOURCE, CONFIG, now=NOW)


def test_every_document_passes_the_spec(generated: g.Generated) -> None:
    assert g.validation_problems(generated) == []
    for docs in generated.by_collection().values():
        assert all(d["synthetic"] is True for d in docs)  # P6-5
    assert len(generated.searches) == CONFIG.searches
    assert len(generated.views) == CONFIG.views


def test_reproducible(generated: g.Generated) -> None:
    again = g.generate(SOURCE, CONFIG, now=NOW)
    for collection, docs in generated.by_collection().items():
        assert again.by_collection()[collection] == docs
    other = g.generate(SOURCE, g.Config(end=END, seed=1, searches=50, views=50), now=NOW)
    assert other.searches[0]["_id"] != generated.searches[0]["_id"]


def test_ids_are_unique_and_follow_the_time(generated: g.Generated) -> None:
    for docs in generated.by_collection().values():
        assert len({d["_id"] for d in docs}) == len(docs)
        for doc in docs[:200]:
            assert doc["_id"].generation_time == doc["ts"].replace(microsecond=0)


def test_time_window_daytime_and_course_selection(generated: g.Generated) -> None:
    docs = generated.searches + generated.views
    assert all(CONFIG.start <= d["ts"] < CONFIG.end for d in generated.searches)
    assert all(CONFIG.start <= d["ts"] < CONFIG.end for d in generated.views)
    assert all(d["ts"].microsecond % 1000 == 0 for d in docs)  # MongoDB 只存到毫秒
    hours = Counter((d["ts"] + g.TAIPEI).hour for d in docs)
    assert hours[21] > 5 * hours[4]  # 白天多、深夜少
    days = Counter((d["ts"] + g.TAIPEI).date() for d in docs)
    start = date(2026, 9, 7)
    selection = [days[start + timedelta(days=i)] for i in range(14)]
    later = [days[date(2026, 10, 12) + timedelta(days=i)] for i in range(14)]
    assert statistics.mean(selection) > 2 * statistics.mean(later)


def test_zero_result_searches(generated: g.Generated) -> None:
    zero = [d for d in generated.searches if d["result_count"] == 0]
    share = len(zero) / len(generated.searches)
    assert 0.05 <= share <= 0.10
    keywords = {d["q_norm"] for d in zero if d["q_norm"]}
    names = "\n".join(c.name for c in SOURCE.courses)
    assert any(k not in names for k in keywords)  # 錯字、舊稱或俗稱
    assert {d["has_more"] for d in zero} == {False}
    # 有些零結果的詞後來查得到（N01 要排除最近一次有結果的詞）
    by_term: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for doc in generated.searches:
        by_term[doc["q_norm"]].append(doc)
    fixed = [
        term for term in keywords if max(by_term[term], key=lambda d: d["ts"])["result_count"] > 0
    ]
    assert fixed


def test_keywords_and_courses_follow_a_power_law(generated: g.Generated) -> None:
    terms = Counter(d["q_norm"] for d in generated.searches if d["q_norm"])
    counts = sorted(terms.values(), reverse=True)
    assert counts[0] > 10 * statistics.median(counts)
    views = Counter(d["course_code"] for d in generated.views)
    counts = sorted(views.values(), reverse=True)
    assert counts[0] > 5 * statistics.median(counts)


def test_query_normalization(generated: g.Generated) -> None:
    from app.behavior import normalize_query

    assert all(d["q_norm"] == normalize_query(d["q_raw"]) for d in generated.searches)
    assert any(d["q_raw"] != d["q_norm"] for d in generated.searches)
    empty = [d for d in generated.searches if d["q_raw"] == ""]
    assert empty and all(d["filters"] for d in empty)


def test_views_use_existing_courses(generated: g.Generated) -> None:
    codes = Counter(d["course_code"] for d in generated.views)
    existing = {c.code for c in SOURCE.courses}
    assert set(codes) <= existing
    assert SOURCE.courses[2].code not in codes  # 已刪除
    merged = SOURCE.courses[1].code
    assert codes[merged] > 0  # 包含已併入他課的舊課號
    midpoint = CONFIG.start + (CONFIG.end - CONFIG.start) / 2
    assert all(d["ts"] < midpoint for d in generated.views if d["course_code"] == merged)


def test_views_from_search_results_point_to_the_search(generated: g.Generated) -> None:
    searches = {d["_id"]: d for d in generated.searches}
    linked = [d for d in generated.views if "search_event_id" in d]
    assert len(linked) > len(generated.views) // 5
    for view in linked:
        search = searches[view["search_event_id"]]
        assert view["referrer"] == "search"
        assert view["visitor_id"] == search["visitor_id"]
        assert search["ts"] < view["ts"] and search["result_count"] > 0


def test_visitors(generated: g.Generated) -> None:
    docs = generated.searches + generated.views
    per_visitor = Counter(d["visitor_id"] for d in docs)
    assert len(per_visitor) > 0.9 * CONFIG.visitors
    counts = sorted(per_visitor.values(), reverse=True)
    assert counts[0] > 10 * statistics.median(counts)  # 每位訪客的事件數呈冪律
    users = {g.visitor_for_user(u): u for u in SOURCE.user_ids}
    registered = [d for d in docs if d["is_registered"]]
    assert registered and all(d["visitor_id"] in users for d in registered)
    assert g.visitor_for_user(100) == g.visitor_for_user(100) != g.visitor_for_user(101)
    # 註冊前以訪客身分瀏覽（同一個識別碼），註冊後的事件才是 is_registered
    for doc in registered:
        assert doc["ts"] >= SOURCE.registered_at[users[doc["visitor_id"]]]
    late = {v for v, u in users.items() if SOURCE.registered_at[u] > CONFIG.start}
    assert any(d["visitor_id"] in late and not d["is_registered"] for d in docs)
    # 停權或刪除的帳號不產生搜尋與瀏覽事件
    inactive = {g.visitor_for_user(u) for u in (160, 161, 162)}
    assert not any(d["visitor_id"] in inactive for d in docs)


@pytest.mark.parametrize(
    ("rows", "on", "off"),
    [(SOURCE.likes, "like", "unlike"), (SOURCE.bookmarks, "bookmark", "unbookmark")],
)
def test_interactions_match_the_relational_database(
    generated: g.Generated, rows: list[Any], on: str, off: str
) -> None:
    users = {g.visitor_for_user(u): u for u in SOURCE.registered_at}
    history: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for doc in generated.interactions:
        if doc["event_type"] in {on, off}:
            history[(users[doc["visitor_id"]], int(doc["remark_id"]))].append(doc)
    existing = {(u, r) for u, r, _ in rows}
    # 每一列現存的關係，最後一筆事件是 like／bookmark
    for key in existing:
        events = sorted(history[key], key=lambda d: d["ts"])
        assert events[-1]["event_type"] == on
        assert [d["event_type"] for d in events] in ([on], [on, off, on])
        if key[0] not in SOURCE.user_ids:  # 非 Active：只有現存列的最後一筆
            assert len(events) == 1
    # 按讚後取消的事件對：關聯式資料庫中不存在該列
    cancelled = [key for key in history if key not in existing]
    assert len(cancelled) == round(len(rows) * CONFIG.cancel_share)
    for key in cancelled:
        events = sorted(history[key], key=lambda d: d["ts"])
        assert [d["event_type"] for d in events] == [on, off]
        assert SOURCE.remarks[key[1]].status == "Published"
        assert key[0] in SOURCE.user_ids  # 只用 Active 的使用者
    for events in history.values():
        for doc in events:
            remark = SOURCE.remarks[int(doc["remark_id"])]
            assert doc["ts"] >= remark.published_at  # 不早於評價公開時間
            assert doc["ts"] >= SOURCE.registered_at[users[doc["visitor_id"]]]  # 不早於註冊時間
            assert doc["ts"] <= NOW
            assert "remark_kind" not in doc
            assert doc["course_code"] == remark.course_code
            assert doc["is_registered"] is True


def test_summary(generated: g.Generated) -> None:
    summary = g.summarize(generated)
    assert summary["total"] == sum(len(d) for d in generated.by_collection().values())
    assert summary["distinct_visitors"] > 0.9 * CONFIG.visitors


class FakeCollection:
    """文件只記 synthetic 與否；delete_many 只接受「synthetic: true」的條件。"""

    def __init__(self, synthetic: int, real: int) -> None:
        self.synthetic = synthetic
        self.real = real

    def count_documents(self, query: dict[str, Any]) -> int:
        if query == {"synthetic": True}:
            return self.synthetic
        assert query == {"synthetic": {"$ne": True}}
        return self.real

    def delete_many(self, query: dict[str, Any]) -> Any:
        assert query == {"synthetic": True}
        deleted, self.synthetic = self.synthetic, 0
        return type("Result", (), {"deleted_count": deleted})()


class FakeDb(dict):
    def list_collection_names(self) -> list[str]:
        return list(self)

    def drop_collection(self, name: str) -> None:
        assert self[name].real == 0  # 只有合成資料的集合才整個刪除
        del self[name]


def test_existing_synthetic_data_needs_replace() -> None:
    db = FakeDb(search_events=FakeCollection(3, 5), course_view_events=FakeCollection(0, 2))
    with pytest.raises(mongotools.ToolError, match="--replace"):
        g.write(db, g.Generated([], [], []), replace=False)
    assert db["search_events"].synthetic == 3


def test_replace_deletes_only_synthetic_documents() -> None:
    db = FakeDb(search_events=FakeCollection(3, 5), course_view_events=FakeCollection(0, 2))
    assert g.clear_synthetic(db, replace=True) == {"search_events": 3}
    assert (db["search_events"].synthetic, db["search_events"].real) == (0, 5)
    assert db["course_view_events"].real == 2


def test_collections_with_only_synthetic_data_are_dropped() -> None:
    db = FakeDb(search_events=FakeCollection(3, 0), interaction_events=FakeCollection(4, 1))
    assert g.clear_synthetic(db, replace=True) == {"search_events": 3, "interaction_events": 4}
    assert "search_events" not in db  # 之後由 write 重建 validator 與索引
    assert (db["interaction_events"].synthetic, db["interaction_events"].real) == (0, 1)


def test_real_events_alone_do_not_block_writing() -> None:
    db = FakeDb(search_events=FakeCollection(0, 5))
    assert g.clear_synthetic(db, replace=False) == {}


def test_parse_end() -> None:
    assert g.parse_end("2026-12-02") == END
    assert g.parse_end(None).tzinfo is UTC
