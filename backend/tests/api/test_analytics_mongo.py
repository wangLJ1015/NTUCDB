"""API-60 執行 N01、N02 的 MongoDB 部分（AL-23，藍圖 3.0.21 P9-1）。

MongoDB 用測試資料庫（MONGODB_TEST_DB）中名稱隨機的暫時集合，結束時刪除；查詢目錄換成
集合名稱指向暫時集合的複本，查詢本體不變。預期結果由測試自己寫出（transactions.md 4.1）。
"""

from __future__ import annotations

import dataclasses
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.database import Database as MongoDatabase

from app.config import Settings
from app.queries import MongoQueryRunner, QueryCatalog

N01_PARAMS = {
    "since": "2026-01-01T00:00:00+08:00",
    "until": "2026-02-01T00:00:00+08:00",
    "min_count": 2,
    "limit": 10,
}

N02_PARAMS = {
    "since": "2026-01-01T00:00:00+08:00",
    "until": "2026-02-01T00:00:00+08:00",
    "top_n": 10,
    "max_remarks": 5,
    "recent_since": "2026-01-15T00:00:00+08:00",
    "limit": 10,
}


def taipei(day: int, hour: int = 12, month: int = 1) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC) - timedelta(hours=8)


@pytest.fixture
def mongo_db(app: FastAPI) -> Iterator[tuple[MongoDatabase, dict[str, str]]]:
    settings = Settings()
    if not settings.mongodb_uri:
        pytest.fail("缺少環境變數 MONGODB_URI。請依 .env.example 建立專案根目錄的 .env。")
    client: MongoClient = MongoClient(
        settings.mongodb_uri, serverSelectionTimeoutMS=15000, tz_aware=True
    )
    db = client[settings.mongodb_test_db]
    suffix = secrets.token_hex(4)
    names = {
        "search_events": f"p9_test_search_{suffix}",
        "course_view_events": f"p9_test_view_{suffix}",
    }
    catalog = QueryCatalog()
    for (query_id, kind), query in list(catalog._files.items()):
        if kind == "mongo":
            catalog._files[(query_id, kind)] = dataclasses.replace(
                query, collection=names[query.collection]
            )
    original_catalog, original_runner = app.state.db.catalog, app.state.mongo_runner
    app.state.db.catalog = catalog
    app.state.mongo_runner = MongoQueryRunner(db)
    try:
        yield db, names
    finally:
        app.state.db.catalog, app.state.mongo_runner = original_catalog, original_runner
        for name in names.values():
            db.drop_collection(name)
        client.close()


def search(q_norm: str, result_count: int, visitor: str, ts: datetime) -> dict[str, Any]:
    return {"ts": ts, "q_norm": q_norm, "result_count": result_count, "visitor_id": visitor}


def test_n01_runs_member_pipeline(world, mongo_db) -> None:
    db, names = mongo_db
    db[names["search_events"]].insert_many(
        [
            search("量子", 0, "v1", taipei(5)),
            search("量子", 0, "v2", taipei(6)),
            search("量子", 0, "v9", taipei(1, 0, month=2)),  # until 不含
            search("線代", 0, "v1", taipei(3)),
            search("線代", 0, "v1", taipei(4)),
            search("線代", 5, "v3", taipei(10)),  # 最近一次有結果：排除
            search("古文", 0, "v1", taipei(7)),
            search("古文", 3, "v2", taipei(2)),
            search("古文", 0, "v3", taipei(8)),
            search("", 0, "v4", taipei(9)),  # 空字串：排除
            search("", 0, "v5", taipei(9)),
            search("微積", 0, "v1", taipei(1, 0)),  # since 含；只有一次零結果
        ]
    )
    client = world.client(world.user(admin=True))
    res = client.get("/api/admin/analytics/N01", params=N01_PARAMS)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["query_id"] == "N01"
    items = body["items"]
    for item in items:
        item["last_searched_at"] = datetime.fromisoformat(item["last_searched_at"])
    assert items == [
        {
            "q_norm": "古文",
            "zero_result_count": 2,
            "search_count": 3,
            "zero_ratio": 0.6667,
            "distinct_visitors": 2,
            "last_searched_at": taipei(8),
            "last_result_count": 0,
        },
        {
            "q_norm": "量子",
            "zero_result_count": 2,
            "search_count": 2,
            "zero_ratio": 1.0,
            "distinct_visitors": 2,
            "last_searched_at": taipei(6),
            "last_result_count": 0,
        },
    ]
    # limit 套用在排序之後
    res = client.get("/api/admin/analytics/N01", params={**N01_PARAMS, "limit": 1})
    assert [item["q_norm"] for item in res.json()["items"]] == ["古文"]


def test_n02_passes_mongo_result_to_sql_part(world, mongo_db) -> None:
    db, names = mongo_db
    a = world.offering()["course_code"]
    b_offering = world.offering()
    b = b_offering["course_code"]
    world.internal(b_offering, world.user(), published_at=taipei(20))
    old = world.f.insert("course", merged_into=a)["course_code"]  # 已併入 a 的舊課號
    views = [
        (a, "v1"),
        (a, "v2"),
        (old, "v3"),
        (old, "v1"),
        (b, "v1"),
        ("ZZ99999", "v1"),  # COURSE 沒有的課號：SQL 部分忽略
        ("ZZ99999", "v2"),
        ("ZZ99999", "v3"),
        ("ZZ99999", "v4"),
    ]
    db[names["course_view_events"]].insert_many(
        [{"ts": taipei(10), "course_code": code, "visitor_id": v} for code, v in views]
        + [{"ts": taipei(2, month=2), "course_code": b, "visitor_id": "late"}]  # 期間外
    )
    client = world.client(world.user(admin=True))
    res = client.get(
        "/api/admin/analytics/N02",
        params={
            "since": "2026-01-01T00:00:00+08:00",
            "until": "2026-02-01T00:00:00+08:00",
            "top_n": 10,
            "max_remarks": 5,
            "recent_since": "2026-01-15T00:00:00+08:00",
            "limit": 10,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    # MongoDB 部分依原順序拆成三個陣列交給 SQL 部分
    assert body["params"]["course_codes"] == ["ZZ99999", a, old, b]
    assert body["params"]["view_counts"] == [4, 2, 2, 1]
    assert body["params"]["visitor_counts"] == [4, 2, 2, 1]
    rows = [
        (
            item["course_code"],
            item["view_count"],
            item["distinct_visitors"],
            item["published_remark_count"],
            item["recent_remark_count"],
            None if item["visitors_per_remark"] is None else float(item["visitors_per_remark"]),
            item["rank"],
        )
        for item in body["items"]
    ]
    assert rows == [(a, 4, 4, 0, 0, None, 1), (b, 1, 1, 1, 1, 1.0, 2)]


def test_mongo_result_outside_contract_is_an_error(app, world, mongo_db) -> None:
    """回傳前檢查欄位：結果不符合檔頭的 returns 時回 500，不把錯誤的資料交給前端。"""
    db, names = mongo_db
    db[names["search_events"]].insert_many(
        [search("量子", 0, "v1", taipei(5)), search("量子", 0, "v2", taipei(6))]
    )
    catalog = app.state.db.catalog
    query = catalog.mongo("N01")
    body = query.body.rstrip().removesuffix("]") + ', {"$addFields": {"extra": 1}}]'
    catalog._files[("N01", "mongo")] = dataclasses.replace(query, body=body)
    admin = world.user(admin=True)
    client = TestClient(app, raise_server_exceptions=False)
    client.cookies.set("ntucdb_session", app.state.tokens.encode(admin["user_id"]))
    res = client.get("/api/admin/analytics/N01", params=N01_PARAMS)
    assert res.status_code == 500 and res.json()["error"]["code"] == "internal_error"


def test_blank_mongo_query_is_501_even_with_runner(app, world, mongo_db) -> None:
    catalog = app.state.db.catalog
    query = catalog.mongo("N01")
    catalog._files[("N01", "mongo")] = dataclasses.replace(query, body="")
    client = world.client(world.user(admin=True))
    res = client.get("/api/admin/analytics/N01", params=N01_PARAMS)
    assert res.status_code == 501 and res.json()["error"]["query_id"] == "N01"


@pytest.mark.parametrize(
    "change",
    [
        {"max_remarks": None},  # SQL 部分的必填參數缺少
        {"recent_since": "2026-01-15"},  # 時間沒有時區
        {"limit": "abc"},
        {"top_n": None},  # MongoDB 部分的參數
    ],
)
def test_n02_bad_params_are_422_before_any_query(app, world, change) -> None:
    """N02 的兩部分參數都先檢查完，有誤時回 422，不呼叫 MongoDB（藍圖 3.0.23 P9-4）。"""
    calls: list[str] = []

    def runner(query: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
        calls.append(query.query_id)
        return []

    params = {key: value for key, value in {**N02_PARAMS, **change}.items() if value is not None}
    original = app.state.mongo_runner
    app.state.mongo_runner = runner
    try:
        client = world.client(world.user(admin=True))
        res = client.get("/api/admin/analytics/N02", params=params)
        assert res.status_code == 422, res.text
        assert calls == []
        # 參數正確時才呼叫 MongoDB
        assert client.get("/api/admin/analytics/N02", params=N02_PARAMS).status_code == 200
        assert calls == ["N02"]
    finally:
        app.state.mongo_runner = original
