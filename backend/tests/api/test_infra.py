"""不依賴特定端點的部分：密碼與 token、登入次數限制、SSE、資料庫錯誤對應、501、背景工作。"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.api.stream import event_stream
from app.dberrors import map_db_error
from app.events import EventBroker
from app.jobs import clean_ai_tags, extract_remark_tags
from app.queries import QueryCatalog
from app.security import (
    LoginLimiter,
    TokenCodec,
    TokenError,
    hash_cost,
    hash_password,
    needs_rehash,
    verify_password,
)

# ----------------------------------------------------------------------
# 密碼、token、登入次數限制
# ----------------------------------------------------------------------


def test_password_hash_and_cost() -> None:
    hashed = hash_password("hunter2-long", 4)
    assert hash_cost(hashed) == 4
    assert verify_password("hunter2-long", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("x", "!")  # 種子帳號的佔位值
    assert not verify_password("密" * 25, hashed)  # 超過 72 bytes
    assert needs_rehash(hashed, 12) and not needs_rehash(hashed, 4)
    assert not needs_rehash("!", 12)


def test_token_roundtrip_and_expiry() -> None:
    codec = TokenCodec("s" * 40, 86_400)
    assert codec.decode(codec.encode(42)) == 42
    old = codec.encode(42, now=datetime.now(UTC) - timedelta(days=2))
    with pytest.raises(TokenError):
        codec.decode(old)
    with pytest.raises(TokenError):
        TokenCodec("other" * 10, 86_400).decode(codec.encode(42))
    with pytest.raises(TokenError):
        codec.decode("garbage")


def test_login_limiter_window() -> None:
    now = [1000.0]
    limiter = LoginLimiter(5, 900, clock=lambda: now[0])
    for _ in range(4):
        limiter.record_failure("Alice", "1.1.1.1")
        now[0] += 10
    assert limiter.retry_after(" alice ", "1.1.1.1") is None
    limiter.record_failure("alice", "1.1.1.1")
    wait = limiter.retry_after("alice", "1.1.1.1")
    assert wait == 900 - 40  # 最早一次失敗滿 15 分鐘後解除
    assert limiter.retry_after("alice", "2.2.2.2") is None  # 不同 IP 分開計數
    now[0] += wait
    assert limiter.retry_after("alice", "1.1.1.1") is None
    limiter.record_failure("alice", "1.1.1.1")
    limiter.clear("ALICE", "1.1.1.1")
    assert limiter.retry_after("alice", "1.1.1.1") is None


# ----------------------------------------------------------------------
# SSE（API-61）
# ----------------------------------------------------------------------


def test_broker_rejects_unknown_events() -> None:
    broker = EventBroker()
    with pytest.raises(ValueError):
        broker.publish("remark.exploded", remark_id=1)


class _FakeRequest:
    def __init__(self, broker: EventBroker) -> None:
        self.app = type("App", (), {"state": type("State", (), {"events": broker})()})()
        self.disconnect_after = 3
        self.calls = 0

    async def is_disconnected(self) -> bool:
        self.calls += 1
        return self.calls > self.disconnect_after


def test_event_stream_sends_events_and_keepalive() -> None:
    broker = EventBroker()
    request = _FakeRequest(broker)

    async def collect() -> list[str]:
        chunks: list[str] = []
        stream = event_stream(request, keepalive=0.2)
        chunks.append(await anext(stream))  # retry 設定
        broker.publish("remark.changed", remark_id=7, course_code="CSIE1212")
        chunks.append(await anext(stream))
        chunks.append(await anext(stream))  # 沒有事件時送出註解行
        await stream.aclose()
        return chunks

    chunks = asyncio.run(collect())
    assert chunks[0].startswith("retry:")
    assert (
        chunks[1] == 'event: remark.changed\ndata: {"remark_id": 7, "course_code": "CSIE1212"}\n\n'
    )
    assert chunks[2] == ": keepalive\n\n"


def test_events_are_published_only_after_commit(world, events) -> None:
    offering = world.offering()
    user = world.user()
    bad = world.client(user).post(
        "/api/remarks",
        json={
            "offering_id": 999,
            "quality": 3,
            "coolness": 3,
            "sweetness": 3,
            "substance": 3,
            "content": "x",
            "is_anonymous": False,
        },
    )
    assert bad.status_code == 422
    assert events == []
    world.client(user).post(
        "/api/remarks",
        json={
            "offering_id": offering["offering_id"],
            "quality": 3,
            "coolness": 3,
            "sweetness": 3,
            "substance": 3,
            "content": "x",
            "is_anonymous": False,
        },
    )
    assert [name for name, _ in events] == ["remark.changed", "queue.changed"]


# ----------------------------------------------------------------------
# 資料庫錯誤（transactions.md 1.1，藍圖 3.0.12 P5-1）
# ----------------------------------------------------------------------


def _error(conn, statement: str, **params) -> psycopg.Error:
    with pytest.raises(psycopg.Error) as info:
        with conn.transaction():
            conn.execute(statement, params)
    return info.value


def test_db_error_mapping(world) -> None:
    offering = world.offering()
    world.internal(offering, world.user())  # 評價以 RESTRICT 參照班次
    conn = world.conn
    restrict = _error(
        conn, "DELETE FROM course_offering WHERE offering_id = %(o)s", o=offering["offering_id"]
    )
    assert restrict.sqlstate in {"23001", "23503"}
    if restrict.sqlstate == "23001":  # PostgreSQL 18：RESTRICT 是程式錯誤
        assert map_db_error(restrict).status_code == 500
    fk = _error(
        conn,
        "INSERT INTO instructor (instructor_name, dept_code, status) VALUES ('x', 'NOPE', "
        "'Active')",
    )
    mapped = map_db_error(fk)
    assert (mapped.status_code, mapped.code, mapped.details[0]["field"]) == (
        422,
        "validation_error",
        "dept_code",
    )
    check = _error(conn, "UPDATE course SET credits = -1")
    assert map_db_error(check).status_code == 422
    dept = world.f.insert("department")
    unique = _error(
        conn, "INSERT INTO department VALUES (%(d)s, 'x', 'y', 'Active')", d=dept["dept_code"]
    )
    assert (map_db_error(unique).status_code, map_db_error(unique).code) == (409, "duplicate")
    a = world.f.insert("course")
    b = world.f.insert("course", merged_into=a["course_code"])
    cycle = _error(
        conn,
        "UPDATE course SET merged_into = %(b)s WHERE course_code = %(a)s",
        a=a["course_code"],
        b=b["course_code"],
    )
    assert (map_db_error(cycle).status_code, map_db_error(cycle).code) == (409, "merge_cycle")


def test_restrict_violation_is_23001_on_postgresql_18(world) -> None:
    """CI 與 Neon 都是 PostgreSQL 18（藍圖 3.0.12 P5-1）。"""
    version = world.row("SHOW server_version_num")["server_version_num"]
    assert int(version) >= 180000


# ----------------------------------------------------------------------
# 查詢檔仍是空白時（藍圖第 4 節）
# ----------------------------------------------------------------------


@pytest.fixture
def blank_queries(app):
    """暫時把指定的查詢檔當成空白，測完還原。"""
    original = app.state.db.catalog

    def blank(*query_ids: str) -> None:
        catalog = QueryCatalog()
        for (query_id, kind), query in list(catalog._files.items()):
            if query_id in query_ids:
                catalog._files[(query_id, kind)] = dataclasses.replace(query, body="")
        app.state.db.catalog = catalog

    yield blank
    app.state.db.catalog = original


def test_blank_a02_gives_501_on_protected_and_visitor_on_public(world, blank_queries) -> None:
    user = world.user()
    blank_queries("A02")
    res = world.client(user).get("/api/me/activity")
    assert res.status_code == 501 and res.json()["error"] == {
        "code": "query_not_implemented",
        "message": "查詢 A02 尚未完成",
        "query_id": "A02",
        "details": [],
    }
    assert world.client(user).get("/api/auth/me").json() == {"user": None}


def test_blank_query_gives_501_with_query_id(world, blank_queries) -> None:
    offering = world.offering()
    blank_queries("U04")
    res = world.client().get(f"/api/courses/{offering['course_code']}/remarks")
    assert res.status_code == 501 and res.json()["error"]["query_id"] == "U04"
    assert world.client().get(f"/api/courses/{offering['course_code']}").status_code == 200


# ----------------------------------------------------------------------
# 標籤抽取（W-28）
# ----------------------------------------------------------------------


def test_clean_ai_tags() -> None:
    assert clean_ai_tags(["甜課", "不在清單", "甜課", 3, "涼課"]) == ["涼課", "甜課"]


def test_tag_extraction_after_approval(world, app, fake_ai) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user(), status="Pending", published_at=None)
    world.client(world.user(admin=True)).post(
        f"/api/admin/remarks/{remark['remark_id']}/approve",
        json={"expected_updated_at": remark["updated_at"].isoformat()},
    )
    app.state.jobs.submit(lambda: None).result(timeout=30)
    tags = [
        r["tag"]
        for r in world.rows(
            "SELECT tag FROM remark_tag WHERE remark_id = %(r)s ORDER BY tag", r=remark["remark_id"]
        )
    ]
    assert tags == ["涼課", "甜課"]
    row = world.row("SELECT updated_at FROM remark WHERE remark_id = %(r)s", r=remark["remark_id"])
    assert row["updated_at"] > remark["updated_at"]  # 讓摘要批次偵測到（S01 要求 3）
    assert world.rows("SELECT 1 FROM moderation_log WHERE action = 'EditTag'") == []


def test_tag_extraction_discarded_when_remark_changed(world, app) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())

    class SlowAi:
        def extract_tags(self, content: str) -> list[str]:
            # 抽取期間作者修改了評價：版本不同，結果要丟棄
            world.conn.execute(
                "UPDATE remark SET updated_at = now() WHERE remark_id = %(r)s",
                {"r": remark["remark_id"]},
            )
            return ["硬課"]

        def summarize(self, course):  # pragma: no cover
            return ""

    assert extract_remark_tags(app.state.db, SlowAi(), remark["remark_id"]) is False
    assert (
        world.rows("SELECT 1 FROM remark_tag WHERE remark_id = %(r)s", r=remark["remark_id"]) == []
    )
    assert extract_remark_tags(app.state.db, None, remark["remark_id"]) is False


def test_summary_batch_picks_courses_that_need_it(world, app, fake_ai) -> None:
    from app.jobs import run_summary_batch

    with_data = world.offering()
    world.internal(with_data, world.user())
    world.offering()  # 沒有任何公開資料的課程不需要摘要
    outcomes = run_summary_batch(app.state.db, fake_ai, limit=20, max_remarks=10)
    assert [(o.course_code, o.written) for o in outcomes] == [(with_data["course_code"], True)]
    # 評價在上一輪的 5 分鐘緩衝內公開，下一輪會再生成一次（S01 要求 3 的已知代價）；
    # 寫回仍以樂觀鎖保護，結果照常寫入。
    again = run_summary_batch(app.state.db, fake_ai, limit=20, max_remarks=10)
    assert [o.course_code for o in again] == [with_data["course_code"]]


def test_failed_tag_extraction_is_retried_in_next_batch(world, app, fake_ai) -> None:
    """P5-8：抽取失敗的評價放進重試清單，下一輪批次開始前先重試。"""
    from app.jobs import TagRetryList, extract_remark_tags, run_batch

    offering = world.offering()
    remark = world.internal(offering, world.user())

    class FailingAi:
        def extract_tags(self, content: str) -> list[str]:
            raise RuntimeError("Gemini 暫時無法使用")

        def summarize(self, course):  # pragma: no cover
            raise RuntimeError("不應呼叫")

    retry = TagRetryList()
    assert extract_remark_tags(app.state.db, FailingAi(), remark["remark_id"], retry) is False
    assert retry.snapshot() == [remark["remark_id"]]
    run_batch(app.state.db, fake_ai, retry, limit=20, max_remarks=10)
    assert retry.snapshot() == []
    tags = world.rows(
        "SELECT tag FROM remark_tag WHERE remark_id = %(r)s ORDER BY tag", r=remark["remark_id"]
    )
    assert [r["tag"] for r in tags] == ["涼課", "甜課"]


def test_retry_list_drops_remarks_that_no_longer_need_tags(world, app, fake_ai) -> None:
    from app.jobs import TagRetryList, run_batch

    offering = world.offering()
    hidden = world.internal(offering, world.user(), status="Hidden")
    retry = TagRetryList()
    retry.add(hidden["remark_id"])
    run_batch(app.state.db, fake_ai, retry, limit=20, max_remarks=10)
    assert retry.snapshot() == []
    assert (
        world.rows("SELECT 1 FROM remark_tag WHERE remark_id = %(r)s", r=hidden["remark_id"]) == []
    )


def test_tag_read_failure_goes_to_retry_list(world, app, fake_ai, monkeypatch) -> None:
    """P5-13：讀取內文失敗也放進重試清單。"""
    from app.errors import ApiError
    from app.jobs import TagRetryList, extract_remark_tags

    offering = world.offering()
    remark = world.internal(offering, world.user())
    db = app.state.db

    def broken_read(fn, *, snapshot=False):
        raise ApiError(503, "service_unavailable", "資料庫暫時無法連線")

    monkeypatch.setattr(db, "read", broken_read)
    retry = TagRetryList()
    assert extract_remark_tags(db, fake_ai, remark["remark_id"], retry) is False
    assert retry.snapshot() == [remark["remark_id"]]


def test_tag_retry_stops_when_quota_exhausted(world, app) -> None:
    """P5-13：重試時遇到配額用盡就停止本輪剩下的重試，留在清單中。"""
    from app.jobs import AiQuotaExhausted, TagRetryList, run_batch

    offering = world.offering()
    first = world.internal(offering, world.user())
    second = world.internal(offering, world.user())

    class QuotaAi:
        calls = 0

        def extract_tags(self, content: str) -> list[str]:
            QuotaAi.calls += 1
            raise AiQuotaExhausted("配額用盡")

        def summarize(self, course):
            raise AiQuotaExhausted("配額用盡")

    retry = TagRetryList()
    retry.add(first["remark_id"])
    retry.add(second["remark_id"])
    run_batch(app.state.db, QuotaAi(), retry, limit=20, max_remarks=10)
    assert QuotaAi.calls == 1
    assert retry.snapshot() == sorted([first["remark_id"], second["remark_id"]])
