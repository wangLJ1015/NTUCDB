"""行為紀錄（app.behavior）中不需要資料庫的部分：文件格式、訪客識別碼、背景寫入。

規格見 docs/spec/nosql_spec.md 第 2～4 節。API 的整合測試在 tests/api/test_behavior_events.py，
寫入真的 MongoDB 的測試在 tests/test_behavior_live.py。
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from bson import ObjectId
from bson.int64 import Int64
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.behavior import (
    COURSE_VIEW_EVENTS,
    INTERACTION_EVENTS,
    SEARCH_EVENTS,
    VISITOR_COOKIE,
    MongoBehaviorSink,
    MongoEventWriter,
    NullBehaviorSink,
    is_visitor_id,
    normalize_query,
    validate_event,
)
from app.config import Settings
from app.db import Database
from app.main import create_app

SEARCH_PAYLOAD = {
    "q_raw": "  微積分  ",
    "filters": {
        "dept_code": "EE",
        "academic_year": 115,
        "term": 1,
        "tags": ["涼課"],
        "min_avg": Decimal("3.5"),
        "instructor_id": 7,
    },
    "sort": {"field": "avg_score", "order": "desc"},
    "result_count": 20,
    "has_more": True,
    "latency_ms": 42,
}
INTERACTION_PAYLOAD = {
    "event_type": "like",
    "remark_id": 12,
    "course_code": "EE1001",
}


class RecordingWriter:
    def __init__(self, delay: float = 0.0, fail: bool = False) -> None:
        self.delay = delay
        self.fail = fail
        self.docs: list[tuple[str, dict[str, Any]]] = []
        self.closed = False

    def insert(self, collection: str, document: dict[str, Any]) -> None:
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise ConnectionError("連不上")
        self.docs.append((collection, document))

    def close(self) -> None:
        self.closed = True


class BlockingWriter(RecordingWriter):
    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()

    def insert(self, collection: str, document: dict[str, Any]) -> None:
        self.release.wait(5)
        super().insert(collection, document)


def probe_app(sink: Any) -> FastAPI:
    """不連資料庫的應用程式，另加幾個直接呼叫行為紀錄的端點。"""
    settings = Settings(_env_file=None, jwt_secret="test-secret-" + "x" * 40)
    app = create_app(settings, db=Database(None), behavior=sink, start_jobs=False)

    @app.get("/api/_probe/search")
    def search(request: Request) -> dict[str, Any]:
        event_id = str(ObjectId())
        request.app.state.behavior.search(request, event_id, dict(SEARCH_PAYLOAD))
        return {"event_id": event_id}

    @app.get("/api/_probe/view")
    def view(request: Request, search_event_id: str | None = None) -> dict[str, Any]:
        request.app.state.behavior.course_view(
            request,
            {"course_code": "EE1001", "referrer": "search", "search_event_id": search_event_id},
        )
        return {}

    @app.get("/api/_probe/interaction")
    def interaction(request: Request, event_type: str = "like") -> dict[str, Any]:
        request.app.state.behavior.interaction(
            request, {**INTERACTION_PAYLOAD, "event_type": event_type}
        )
        return {}

    @app.get("/outside")
    def outside() -> dict[str, Any]:
        return {}

    return app


# --------------------------------------------------------------------------
# 欄位
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  微積分  ", "微積分"),
        ("Machine   Learning", "machine learning"),
        ("ＤＳＡ　演算法", "dsa 演算法"),  # 全形英數與全形空白（NFKC）
        ("\t線性\n代數 ", "線性 代數"),
        ("", ""),
        ("   ", ""),
        ("Ä", "Ä"),  # 只有英文轉小寫
    ],
)
def test_normalize_query(raw: str, expected: str) -> None:
    assert normalize_query(raw) == expected


def test_visitor_id_format() -> None:
    assert is_visitor_id("0b6f2a7e-5d1c-4f3a-9b2e-7c1d2e3f4a5b")
    assert not is_visitor_id("0b6f2a7e-5d1c-1f3a-9b2e-7c1d2e3f4a5b")  # 不是 v4
    assert not is_visitor_id("not-a-uuid")
    assert not is_visitor_id(None)


# --------------------------------------------------------------------------
# 訪客識別碼的 cookie（第 3 節）
# --------------------------------------------------------------------------


def test_first_request_gets_a_visitor_cookie() -> None:
    client = TestClient(probe_app(NullBehaviorSink()))
    res = client.get("/api/_probe/view")
    header = res.headers["set-cookie"]
    assert header.startswith(f"{VISITOR_COOKIE}=")
    vid = res.cookies[VISITOR_COOKIE]
    assert is_visitor_id(vid)
    lowered = header.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "path=/api" in lowered
    assert "max-age=15552000" in lowered  # 180 天
    # 之後的請求沿用同一個識別碼，不再發 cookie
    again = client.get("/api/_probe/view")
    assert "set-cookie" not in again.headers
    assert client.cookies[VISITOR_COOKIE] == vid


def test_invalid_visitor_cookie_is_replaced() -> None:
    client = TestClient(probe_app(NullBehaviorSink()))
    client.cookies.set(VISITOR_COOKIE, "tampered", path="/api")
    res = client.get("/api/_probe/view")
    assert is_visitor_id(res.cookies[VISITOR_COOKIE])


def test_paths_outside_api_get_no_visitor_cookie() -> None:
    res = TestClient(probe_app(NullBehaviorSink())).get("/outside")
    assert "set-cookie" not in res.headers


# --------------------------------------------------------------------------
# 文件格式（第 2 節）
# --------------------------------------------------------------------------


def recorded(client: TestClient, writer: RecordingWriter, path: str, **params: Any) -> Any:
    sink: MongoBehaviorSink = client.app.state.behavior  # type: ignore[attr-defined]
    before = len(writer.docs)
    res = client.get(path, params=params)
    assert res.status_code == 200
    assert sink.flush()
    assert len(writer.docs) == before + 1
    return res, writer.docs[-1]


def test_search_document() -> None:
    writer = RecordingWriter()
    client = TestClient(probe_app(MongoBehaviorSink(writer)))
    started = datetime.now(UTC)
    res, (collection, doc) = recorded(client, writer, "/api/_probe/search")
    assert collection == SEARCH_EVENTS
    assert validate_event(collection, doc) == []
    assert doc["_id"] == ObjectId(res.json()["event_id"])
    assert doc["schema_version"] == 1
    assert started <= doc["ts"] <= datetime.now(UTC)
    assert doc["visitor_id"] == res.cookies[VISITOR_COOKIE]
    assert doc["is_registered"] is False
    assert (doc["q_raw"], doc["q_norm"]) == ("  微積分  ", "微積分")
    assert doc["filters"] == {
        "dept_code": "EE",
        "academic_year": 115,
        "term": 1,
        "tags": ["涼課"],
        "min_avg": 3.5,
        "instructor_id": 7,
    }
    assert doc["sort"] == {"field": "avg_score", "order": "desc"}
    assert (doc["result_count"], doc["has_more"], doc["latency_ms"]) == (20, True, 42)
    # 沒有 IP、User-Agent、user_id、email（第 3 節）
    assert set(doc) == set(
        "_id schema_version ts visitor_id is_registered q_raw q_norm filters sort "
        "result_count has_more latency_ms".split()
    )


def test_course_view_document() -> None:
    writer = RecordingWriter()
    client = TestClient(probe_app(MongoBehaviorSink(writer)))
    sid = str(ObjectId())
    _, (collection, doc) = recorded(client, writer, "/api/_probe/view", search_event_id=sid)
    assert collection == COURSE_VIEW_EVENTS
    assert validate_event(collection, doc) == []
    assert doc["search_event_id"] == ObjectId(sid)
    assert (doc["course_code"], doc["referrer"]) == ("EE1001", "search")
    _, (_, plain) = recorded(client, writer, "/api/_probe/view")
    assert "search_event_id" not in plain
    assert validate_event(collection, plain) == []
    assert plain["visitor_id"] == doc["visitor_id"]


def test_interaction_document() -> None:
    writer = RecordingWriter()
    client = TestClient(probe_app(MongoBehaviorSink(writer)))
    _, (collection, doc) = recorded(client, writer, "/api/_probe/interaction")
    assert collection == INTERACTION_EVENTS
    assert validate_event(collection, doc) == []
    assert isinstance(doc["remark_id"], Int64) and doc["remark_id"] == 12
    assert doc["is_registered"] is True
    assert doc["event_type"] == "like"
    assert set(doc) == set(
        "_id schema_version ts event_type visitor_id is_registered remark_id course_code".split()
    )


def test_logged_in_requests_are_marked_registered() -> None:
    writer = RecordingWriter()
    app = probe_app(MongoBehaviorSink(writer))
    client = TestClient(app)
    client.cookies.set("ntucdb_session", app.state.tokens.encode(5), path="/api")
    _, (_, doc) = recorded(client, writer, "/api/_probe/search")
    assert doc["is_registered"] is True
    client.cookies.set("ntucdb_session", "forged", path="/api")
    _, (_, doc) = recorded(client, writer, "/api/_probe/search")
    assert doc["is_registered"] is False


def valid_interaction() -> dict[str, Any]:
    return {
        "_id": ObjectId(),
        "schema_version": 1,
        "ts": datetime.now(UTC),
        "event_type": "unlike",
        "visitor_id": "0b6f2a7e-5d1c-4f3a-9b2e-7c1d2e3f4a5b",
        "is_registered": True,
        "remark_id": Int64(3),
        "course_code": "CSIE1212",
    }


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"remark_id": 3}, "remark_id：型態應為 long"),  # 32 位元的 int 不是 long
        ({"remark_kind": "internal"}, "remark_kind：規格沒有這個欄位"),  # 3.0.13 裁決
        ({"course_code": None}, "course_code：型態應為 string"),
        ({"event_type": "share"}, "event_type：'share' 不在允許的值"),
        ({"is_registered": False}, "is_registered：False 不在允許的值"),
        ({"visitor_id": "abc"}, "visitor_id：格式不符"),
        ({"user_id": 1}, "user_id：規格沒有這個欄位"),
        ({"ts": "2026-12-01"}, "ts：型態應為 date"),
        ({"synthetic": False}, "synthetic：False 不在允許的值"),  # 只有合成資料帶 true（P6-5）
    ],
)
def test_validator_rejects(change: dict[str, Any], message: str) -> None:
    doc = {**valid_interaction(), **change}
    assert validate_event(INTERACTION_EVENTS, valid_interaction()) == []
    assert any(message in p for p in validate_event(INTERACTION_EVENTS, doc))


def test_synthetic_flag_is_optional() -> None:
    assert validate_event(INTERACTION_EVENTS, {**valid_interaction(), "synthetic": True}) == []
    assert validate_event(INTERACTION_EVENTS, valid_interaction()) == []


def test_validator_requires_fields() -> None:
    doc = valid_interaction()
    del doc["course_code"]
    assert validate_event(INTERACTION_EVENTS, doc) == [
        "interaction_events.course_code：缺少必填欄位"
    ]


def test_validator_checks_nested_search_fields() -> None:
    base = {
        "_id": ObjectId(),
        "schema_version": 1,
        "ts": datetime.now(UTC),
        "visitor_id": "0b6f2a7e-5d1c-4f3a-9b2e-7c1d2e3f4a5b",
        "is_registered": False,
        "q_raw": "",
        "q_norm": "",
        "filters": {},
        "sort": {"field": "avg_score", "order": "desc"},
        "result_count": 0,
        "has_more": False,
        "latency_ms": 3,
    }
    assert validate_event(SEARCH_EVENTS, base) == []
    bad = {**base, "filters": {"min_avg": 6.0, "limit": 20}, "sort": {"field": "x"}}
    problems = validate_event(SEARCH_EVENTS, bad)
    assert "search_events.filters.min_avg：大於 5" in problems
    assert "search_events.filters.limit：規格沒有這個欄位" in problems
    assert "search_events.sort.order：缺少必填欄位" in problems
    assert any(p.startswith("search_events.sort.field：") for p in problems)
    assert validate_event(SEARCH_EVENTS, {**base, "q_raw": "x" * 101}) != []


# --------------------------------------------------------------------------
# 背景寫入與失敗處理（第 4 節）
# --------------------------------------------------------------------------


def test_slow_writes_do_not_delay_the_response() -> None:
    writer = RecordingWriter(delay=1.0)
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    started = time.perf_counter()
    assert client.get("/api/_probe/search").status_code == 200
    assert time.perf_counter() - started < 0.5
    assert writer.docs == []  # 回應時還沒寫完
    assert sink.flush(5)
    assert len(writer.docs) == 1


def test_write_failures_are_logged_not_raised(caplog: pytest.LogCaptureFixture) -> None:
    sink = MongoBehaviorSink(RecordingWriter(fail=True))
    client = TestClient(probe_app(sink))
    with caplog.at_level(logging.WARNING, logger="app.behavior"):
        assert client.get("/api/_probe/search").status_code == 200
        assert sink.flush()
    assert "寫入 search_events 失敗" in caplog.text


def test_invalid_documents_are_dropped(caplog: pytest.LogCaptureFixture) -> None:
    writer = RecordingWriter()
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    with caplog.at_level(logging.WARNING, logger="app.behavior"):
        assert (
            client.get("/api/_probe/interaction", params={"event_type": "share"}).status_code == 200
        )
        assert sink.flush()
    assert writer.docs == []
    assert "不符合規格" in caplog.text


def test_full_queue_drops_events(caplog: pytest.LogCaptureFixture) -> None:
    writer = BlockingWriter()
    sink = MongoBehaviorSink(writer, queue_size=1)
    client = TestClient(probe_app(sink))
    with caplog.at_level(logging.WARNING, logger="app.behavior"):
        for _ in range(5):
            assert client.get("/api/_probe/search").status_code == 200
        writer.release.set()
        assert sink.flush()
    assert 1 <= len(writer.docs) < 5
    assert "佇列已滿" in caplog.text


def test_close_drains_and_closes_the_writer() -> None:
    writer = RecordingWriter(delay=0.05)
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    for _ in range(3):
        client.get("/api/_probe/view")
    sink.close()
    assert len(writer.docs) == 3 and writer.closed
    client.get("/api/_probe/view")  # 關閉後不再記錄，也不出錯
    assert len(writer.docs) == 3


def test_unreachable_mongodb_does_not_affect_the_api(caplog: pytest.LogCaptureFixture) -> None:
    writer = MongoEventWriter("mongodb://127.0.0.1:9/?directConnection=true", "ntucdb_test")
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    with caplog.at_level(logging.WARNING, logger="app.behavior"):
        started = time.perf_counter()
        assert client.get("/api/_probe/search").status_code == 200
        assert time.perf_counter() - started < 0.5
        assert sink.flush(5)  # 逾時 500 ms 後放棄
    sink.close()
    assert "寫入 search_events 失敗" in caplog.text


def test_create_app_picks_the_sink_from_settings() -> None:
    # 明確清掉 MONGODB_URI：_env_file=None 只略過 .env，仍會讀環境變數（CI 有設定）
    plain = Settings(_env_file=None, jwt_secret="x" * 40, mongodb_uri=None)
    app = create_app(plain, db=Database(None), start_jobs=False)
    assert isinstance(app.state.behavior, NullBehaviorSink)
    configured = plain.model_copy(
        update={"mongodb_uri": "mongodb://127.0.0.1:9/?directConnection=true"}
    )
    app = create_app(configured, db=Database(None), start_jobs=False)
    assert isinstance(app.state.behavior, MongoBehaviorSink)
    app.state.behavior.close()


def test_request_time_is_taken_when_the_request_arrives() -> None:
    """`ts` 是後端收到請求的時間，不是背景寫入的時間。"""
    writer = RecordingWriter(delay=0.3)
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    sent = datetime.now(UTC)
    client.get("/api/_probe/search")
    assert sink.flush(5)
    assert writer.docs[0][1]["ts"] - sent < timedelta(milliseconds=250)
