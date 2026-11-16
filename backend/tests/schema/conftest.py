"""P2 schema 測試的共用設定。

測試只連 Neon 的 test branch（TEST_DATABASE_URL_DIRECT；CI 是 service container）。
migration 套用在專用的 schema `schema_test`，每次測試開始時重建，不動 public 與其他資料。
用 direct 端點是因為要以 session 層級設定 search_path（pooled 端點不支援）。
"""

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from app.config import Settings
from tests.schema import catalog
from tests.schema.factory import Factory

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

TEST_SCHEMA = "schema_test"

RESET_SCHEMA_SQL = """
DROP SCHEMA IF EXISTS schema_test CASCADE;
CREATE SCHEMA schema_test;
"""

# 有些測試必須真的提交（提交時才檢查的 trigger、兩條連線之間的鎖）。這些測試結束後
# 清空所有表並重新寫入種子資料，讓其他測試看到的仍是剛 migration 完的狀態。
TRUNCATE_ALL_SQL = """
TRUNCATE TABLE
    app_user, admin, department, instructor, course, course_term, course_offering,
    offering_instructor, remark, remark_tag, internal_review, external_article,
    external_review, comment, bookmark, remark_like, moderation_log,
    comment_moderation_log, grade_report
RESTART IDENTITY CASCADE
"""


def connect(conninfo: str, schema: str) -> psycopg.Connection:
    conn = psycopg.connect(conninfo, row_factory=dict_row, connect_timeout=15)
    migrate.use_schema(conn, schema)
    conn.commit()
    return conn


@pytest.fixture(scope="session")
def direct_url() -> str:
    url = Settings().test_database_url_direct
    if not url:
        pytest.fail(
            "缺少環境變數 TEST_DATABASE_URL_DIRECT。請依 .env.example 建立專案根目錄的 .env。",
            pytrace=False,
        )
    return url


@pytest.fixture(scope="session")
def session_conn(direct_url: str) -> Iterator[psycopg.Connection]:
    """整個測試期間共用的連線；schema_test 在這裡重建並套用 migration。"""
    with psycopg.connect(direct_url, autocommit=True, connect_timeout=15) as admin_conn:
        admin_conn.execute(RESET_SCHEMA_SQL)
        migrate.use_schema(admin_conn, TEST_SCHEMA)
        migrate.apply_migrations(admin_conn)
    conn = connect(direct_url, TEST_SCHEMA)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def db(session_conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """每個測試一個交易，結束時回滾。"""
    session_conn.rollback()
    try:
        yield session_conn
    finally:
        session_conn.rollback()


@pytest.fixture
def factory(db: psycopg.Connection) -> Factory:
    return Factory(db)


@pytest.fixture
def committed_db(db: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """允許提交的測試用；結束後清空資料並重新寫入種子。"""
    try:
        yield db
    finally:
        db.rollback()
        db.execute(TRUNCATE_ALL_SQL)
        db.commit()
        migrate.apply_migrations(db)


@pytest.fixture
def other_conn(direct_url: str, session_conn: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """第二條連線，用來測試兩個交易之間的行為。"""
    conn = connect(direct_url, TEST_SCHEMA)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture(scope="session")
def schema_catalog(session_conn: psycopg.Connection) -> dict[str, list[dict[str, Any]]]:
    """schema_test 的系統目錄（欄位、約束、trigger、索引、函式）。"""
    try:
        return catalog.snapshot(session_conn)
    finally:
        session_conn.rollback()
