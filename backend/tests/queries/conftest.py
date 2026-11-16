"""查詢合約測試的共用設定（P3）。

每個 `test_<代號>.py` 在模組開頭宣告：

    QUERY_ID = "U04"
    DATASET = build()        # tests.queries.support.dataset.Dataset

測試用 `run`（SQL 查詢）或 `run_mongo`（MongoDB 查詢）這兩個 fixture 執行查詢。每個測試
都會跑兩次：`[fake]` 用 Python 算出的預期結果，`[sql]`／`[mongo]` 執行查詢檔。
查詢檔仍是空白時，後者標記為待完成（xfail）。

資料庫：只連 Neon 的 test branch（TEST_DATABASE_URL_DIRECT；CI 是 service container）。
每次執行 pytest 建立一個專用的 schema（名稱隨機，結束時刪除），套用 migration 後清空；
每個測試模組在一個交易裡寫入自己的 DATASET，模組結束時回滾，所以不會留下任何資料，
多人同時跑測試也不會互相影響。MongoDB 用測試資料庫（MONGODB_TEST_DB）中名稱隨機的
暫時集合，結束時刪除。
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql
from pymongo import MongoClient

from app.config import Settings
from app.queries import QueryCatalog, QueryFile
from tests.queries.support.dataset import T0, Dataset
from tests.queries.support.harness import Runner

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

FAKE_NOW = T0

TRUNCATE_ALL_SQL = """
TRUNCATE TABLE
    app_user, admin, department, instructor, course, course_term, course_offering,
    offering_instructor, remark, remark_tag, internal_review, external_article,
    external_review, comment, bookmark, remark_like, moderation_log,
    comment_moderation_log, grade_report
RESTART IDENTITY CASCADE
"""


@pytest.fixture(scope="session")
def catalog() -> QueryCatalog:
    """正式的查詢目錄（backend/app/sql/queries/）。"""
    return QueryCatalog()


def _missing_env(name: str) -> None:
    pytest.fail(f"缺少環境變數 {name}。請依 .env.example 建立專案根目錄的 .env。", pytrace=False)


@pytest.fixture(scope="session")
def query_schema_conn() -> Iterator[psycopg.Connection]:
    """一條指向專用 schema 的連線；schema 已套用 migration 且沒有任何資料。"""
    url = Settings().test_database_url_direct
    if not url:
        _missing_env("TEST_DATABASE_URL_DIRECT")
    schema = f"query_test_{secrets.token_hex(4)}"
    with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin_conn:
        admin_conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            migrate.use_schema(admin_conn, schema)
            migrate.apply_migrations(admin_conn)
            # 種子資料（system、admin1、admin2）由各測試的 DATASET 自己決定要不要有。
            admin_conn.execute(TRUNCATE_ALL_SQL)
            with psycopg.connect(url, connect_timeout=15) as conn:
                migrate.use_schema(conn, schema)
                conn.commit()
                yield conn
                conn.rollback()
        finally:
            admin_conn.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )


@pytest.fixture(scope="module")
def loaded_db(
    request: pytest.FixtureRequest, query_schema_conn: psycopg.Connection
) -> Iterator[tuple[psycopg.Connection, datetime]]:
    """把這個模組的 DATASET 寫進資料庫（不提交），回傳連線與交易開始的時間。"""
    conn = query_schema_conn
    conn.rollback()
    dataset: Dataset = request.module.DATASET
    dataset.load(conn)
    now = conn.execute("SELECT transaction_timestamp()").fetchone()[0]
    try:
        yield conn, now
    finally:
        conn.rollback()


@pytest.fixture(scope="session")
def mongo_test_db() -> Iterator[Any]:
    settings = Settings()
    if not settings.mongodb_uri:
        _missing_env("MONGODB_URI")
    client: MongoClient = MongoClient(
        settings.mongodb_uri, serverSelectionTimeoutMS=10000, tz_aware=True
    )
    try:
        yield client[settings.mongodb_test_db]
    finally:
        client.close()


@pytest.fixture(scope="module")
def loaded_collection(request: pytest.FixtureRequest, mongo_test_db: Any) -> Iterator[Any]:
    """把這個模組 DATASET 中該查詢的行為資料寫進一個暫時的集合。"""
    name = getattr(request.module, "EVENT_COLLECTION", None)
    if name is None:
        name = QueryCatalog().mongo(request.module.QUERY_ID).collection
    collection = mongo_test_db[f"query_test_{name}_{secrets.token_hex(4)}"]
    documents = [dict(document) for document in request.module.DATASET.events[name]]
    try:
        if documents:
            collection.insert_many(documents)
        yield collection
    finally:
        collection.drop()


def pending(query_id: str) -> None:
    """查詢檔仍是空白：把測試標記為待完成（xfail），不算失敗也不算通過。"""
    pytest.xfail(f"等待 {query_id}：查詢檔仍是空白")


def build_runner(request: pytest.FixtureRequest, query: QueryFile, mode: str) -> Runner:
    """依執行方式建立 Runner；要執行查詢檔而查詢檔是空白時，標記為待完成。"""
    dataset: Dataset = request.module.DATASET
    oracle = getattr(request.module, "ORACLE", None)
    if mode == "fake":
        return Runner(query, "fake", dataset, now=FAKE_NOW, oracle=oracle)
    if query.is_blank:
        pending(query.query_id)
    if mode == "sql":
        conn, now = request.getfixturevalue("loaded_db")
        return Runner(query, "sql", dataset, now=now, conn=conn, oracle=oracle)
    collection = request.getfixturevalue("loaded_collection")
    return Runner(query, "mongo", dataset, now=FAKE_NOW, collection=collection, oracle=oracle)


@pytest.fixture(params=["fake", "sql"])
def run(request: pytest.FixtureRequest, catalog: QueryCatalog) -> Runner:
    """執行這個模組的 SQL 查詢（QUERY_ID）。"""
    return build_runner(request, catalog.sql(request.module.QUERY_ID), request.param)


@pytest.fixture(params=["fake", "mongo"])
def run_mongo(request: pytest.FixtureRequest, catalog: QueryCatalog) -> Runner:
    """執行這個模組的 MongoDB 查詢（QUERY_ID）。"""
    return build_runner(request, catalog.mongo(request.module.QUERY_ID), request.param)
