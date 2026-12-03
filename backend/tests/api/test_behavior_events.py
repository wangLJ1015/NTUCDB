"""API 產生的行為事件（nosql_spec.md 第 2～4 節，藍圖 P6）。

把 app.state.behavior 換成寫入記憶體的 MongoBehaviorSink，經由真的 API 請求確認：事件只在
規格指定的時機產生、文件符合第 2 節、寫入很慢時 API 的回應時間不受影響（P6 關卡）。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from bson import ObjectId
from fastapi import FastAPI

from app.behavior import (
    COURSE_VIEW_EVENTS,
    INTERACTION_EVENTS,
    SEARCH_EVENTS,
    VISITOR_COOKIE,
    MongoBehaviorSink,
    validate_event,
)


class MemoryWriter:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.docs: list[tuple[str, dict[str, Any]]] = []

    def insert(self, collection: str, document: dict[str, Any]) -> None:
        if self.delay:
            time.sleep(self.delay)
        self.docs.append((collection, document))

    def close(self) -> None:
        pass

    def of(self, collection: str) -> list[dict[str, Any]]:
        return [doc for name, doc in self.docs if name == collection]


def install(app: FastAPI, writer: MemoryWriter) -> Iterator[MongoBehaviorSink]:
    original = app.state.behavior
    sink = MongoBehaviorSink(writer)
    app.state.behavior = sink
    try:
        yield sink
    finally:
        app.state.behavior = original
        sink.close()


@pytest.fixture
def writer() -> MemoryWriter:
    return MemoryWriter()


@pytest.fixture
def sink(app: FastAPI, writer: MemoryWriter) -> Iterator[MongoBehaviorSink]:
    yield from install(app, writer)


def assert_valid(writer: MemoryWriter) -> None:
    for collection, doc in writer.docs:
        assert validate_event(collection, doc) == [], doc


def test_search_events_only_on_the_first_page(world, sink, writer) -> None:
    for _ in range(3):
        world.offering()
    client = world.client()
    started = datetime.now(UTC)
    first = client.get("/api/courses", params={"q": " Test  ", "limit": 2, "min_avg": "3.5"})
    client.get("/api/courses", params={"q": " Test  ", "limit": 2, "offset": 2})
    assert sink.flush()
    assert_valid(writer)
    [doc] = writer.of(SEARCH_EVENTS)
    assert doc["_id"] == ObjectId(first.json()["search_event_id"])
    assert doc["visitor_id"] == first.cookies[VISITOR_COOKIE]
    assert started <= doc["ts"] <= datetime.now(UTC)
    assert (doc["q_raw"], doc["q_norm"]) == (" Test  ", "test")
    assert doc["filters"] == {"min_avg": 3.5}
    assert doc["sort"] == {"field": "avg_score", "order": "desc"}
    assert doc["result_count"] == len(first.json()["items"])
    assert doc["has_more"] is first.json()["has_more"]
    assert doc["is_registered"] is False


def test_search_by_a_logged_in_user(world, sink, writer) -> None:
    world.offering()
    world.client(world.user()).get("/api/courses")
    assert sink.flush()
    [doc] = writer.of(SEARCH_EVENTS)
    assert doc["is_registered"] is True
    assert "user_id" not in doc


def test_course_view_events(world, sink, writer) -> None:
    offering = world.offering()
    code = offering["course_code"]
    client = world.client()
    search = client.get("/api/courses").json()["search_event_id"]
    client.get(f"/api/courses/{code}", params={"referrer": "search", "search_event_id": search})
    client.get(f"/api/courses/{code}")
    client.get("/api/courses/NOPE404")  # 404 不記錄
    assert sink.flush()
    assert_valid(writer)
    from_search, direct = writer.of(COURSE_VIEW_EVENTS)
    assert from_search["course_code"] == code and from_search["referrer"] == "search"
    assert from_search["search_event_id"] == ObjectId(search)
    assert direct["referrer"] == "direct" and "search_event_id" not in direct
    # 同一個瀏覽器的事件都是同一位訪客
    assert {d["visitor_id"] for _, d in writer.docs} == {client.cookies[VISITOR_COOKIE]}


def test_merged_course_redirect_is_not_recorded(world, sink, writer) -> None:
    target = world.offering()
    source = world.offering()
    world.conn.execute(
        "UPDATE course SET merged_into = %(t)s WHERE course_code = %(s)s",
        {"t": target["course_code"], "s": source["course_code"]},
    )
    res = world.client().get(f"/api/courses/{source['course_code']}")
    assert res.json()["redirect_to"] == target["course_code"]
    assert sink.flush()
    assert writer.of(COURSE_VIEW_EVENTS) == []


def test_like_and_bookmark_events(world, sink, writer) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    client = world.client(world.user())
    rid = remark["remark_id"]
    client.put(f"/api/remarks/{rid}/like")
    client.put(f"/api/remarks/{rid}/like")  # 重複按讚不記錄（T-01）
    client.put(f"/api/remarks/{rid}/bookmark")
    client.delete(f"/api/remarks/{rid}/like")
    client.delete(f"/api/remarks/{rid}/like")  # 取消不存在的讚不記錄
    client.delete(f"/api/remarks/{rid}/bookmark")
    assert sink.flush()
    assert_valid(writer)
    docs = writer.of(INTERACTION_EVENTS)
    assert [d["event_type"] for d in docs] == ["like", "bookmark", "unlike", "unbookmark"]
    for doc in docs:
        assert doc["remark_id"] == rid and "remark_kind" not in doc
        assert doc["course_code"] == offering["course_code"]
        assert doc["is_registered"] is True
        assert doc["visitor_id"] == client.cookies[VISITOR_COOKIE]


def test_slow_event_writes_do_not_delay_the_api(app, world) -> None:
    """P6 關卡：API 延遲不受記錄影響。每筆事件要寫 3 秒，API 仍立即回應。"""
    world.offering()
    client = world.client()
    client.get("/api/courses")  # 暖機：建立連線
    writer = MemoryWriter(delay=3.0)
    for sink in install(app, writer):
        started = time.perf_counter()
        res = client.get("/api/courses")
        elapsed = time.perf_counter() - started
        assert res.status_code == 200
        assert elapsed < 3.0
        assert writer.docs == []  # 回應時事件還在背景寫入
        assert sink.flush(10)
        assert len(writer.of(SEARCH_EVENTS)) == 1
