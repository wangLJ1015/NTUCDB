"""P5 API 測試的共用設定。

資料庫：只連 Neon 的 test branch（TEST_DATABASE_URL_DIRECT；CI 是 service container）。
每次執行 pytest 建立一個名稱隨機的專用 schema，套用 migration，結束時刪除。API 的連線池
以 `configure` 把每條連線的 search_path 指到這個 schema（direct 端點才支援 session 設定，
正式環境的 pooled 連線不會這樣做）。API 的寫入會真的提交，所以每個測試開始前清空所有表並
重新寫入種子資料（system、admin1、admin2）。

測試資料以 `tests.schema.factory.Factory` 直接寫入（代理鍵從 1,000,000 起跳），不經 API；
API 以身分 cookie 呼叫；預期結果由測試自己寫出，不用另一段 SQL 算出查詢的答案
（transactions.md 4.1）。
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.security import hash_password
from tests.schema.factory import Factory

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

ORIGIN = "http://localhost:5173"
OTHER_ORIGIN = "http://localhost:5174"
PASSWORD = "correct-horse-1"
TEST_COST = 4
MIGRATIONS = Path(migrate.MIGRATIONS_DIR)

TRUNCATE_ALL_SQL = """
TRUNCATE TABLE
    app_user, admin, department, instructor, course, course_term, course_offering,
    offering_instructor, remark, remark_tag, internal_review, external_article,
    external_review, comment, bookmark, remark_like, moderation_log,
    comment_moderation_log, grade_report
RESTART IDENTITY CASCADE
"""


class FakeAi:
    """不呼叫 Gemini：摘要回傳固定格式的文字，標籤回傳固定的一個。"""

    def __init__(self) -> None:
        self.summaries: list[str] = []
        self.tag_calls: list[str] = []

    def summarize(self, course: dict[str, Any]) -> str:
        self.summaries.append(course["course_name"])
        counts = f"{course['internal_count']}+{course['external_count']}"
        return f"摘要：{course['course_name']}（{counts}）"

    def extract_tags(self, content: str) -> list[str]:
        self.tag_calls.append(content)
        return ["涼課", "甜課"]


@pytest.fixture(scope="session")
def api_db() -> Iterator[tuple[str, str]]:
    url = Settings().test_database_url_direct
    if not url:
        pytest.fail(
            "缺少環境變數 TEST_DATABASE_URL_DIRECT。請依 .env.example 建立專案根目錄的 .env。",
            pytrace=False,
        )
    schema = f"api_test_{secrets.token_hex(4)}"
    with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin_conn:
        admin_conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            migrate.use_schema(admin_conn, schema)
            migrate.apply_migrations(admin_conn)
            yield url, schema
        finally:
            admin_conn.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )


def connect(url: str, schema: str, *, autocommit: bool = True) -> psycopg.Connection:
    conn = psycopg.connect(url, autocommit=autocommit, row_factory=dict_row, connect_timeout=15)
    migrate.use_schema(conn, schema)
    if not autocommit:
        conn.commit()
    return conn


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        bcrypt_cost=TEST_COST,
        jwt_secret="test-secret-" + "x" * 40,
        frontend_origins=f"{ORIGIN},{OTHER_ORIGIN}",
        ai_jobs_enabled=False,
        current_academic_year=115,
        current_term=1,
        # API 測試的 app 不連 MongoDB：需要 MongoDB 的測試自己換上暫時集合
        # （test_analytics_mongo.py）或記憶體中的 sink。_env_file=None 擋不住環境變數，
        # CI 有設 MONGODB_URI，所以明確關掉，本機與 CI 的結果才會一致
        mongodb_uri=None,
    )


@pytest.fixture(scope="session")
def fake_ai() -> FakeAi:
    return FakeAi()


@pytest.fixture(scope="session")
def app(api_db: tuple[str, str], fake_ai: FakeAi) -> Iterator[FastAPI]:
    url, schema = api_db

    def configure(conn: psycopg.Connection) -> None:
        migrate.use_schema(conn, schema)
        conn.commit()

    db = Database(url, max_size=16, configure=configure)
    application = create_app(make_settings(), db=db, ai=fake_ai, start_jobs=False)
    db.open()
    try:
        yield application
    finally:
        application.state.jobs.close()
        db.close()


@pytest.fixture(scope="session")
def setup_conn(api_db: tuple[str, str]) -> Iterator[psycopg.Connection]:
    """整個測試期間共用的直接連線（autocommit）：每次連線要約 1 秒，所以只連一次。"""
    url, schema = api_db
    connection = connect(url, schema)
    try:
        yield connection
    finally:
        connection.close()


SEED_SQL = (MIGRATIONS / "0003_seed.sql").read_text(encoding="utf-8")


@pytest.fixture
def conn(setup_conn: psycopg.Connection) -> psycopg.Connection:
    """每個測試開始前清空資料並重新寫入種子。"""
    if setup_conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        setup_conn.rollback()  # 前一個測試留下未結束的交易
    setup_conn.execute(TRUNCATE_ALL_SQL)
    setup_conn.execute(SEED_SQL)
    return setup_conn


@pytest.fixture
def factory(conn: psycopg.Connection) -> Factory:
    return Factory(conn)


class World:
    """建立測試資料與各種身分的 client。"""

    def __init__(self, app: FastAPI, conn: psycopg.Connection, factory: Factory) -> None:
        self.app = app
        self.conn = conn
        self.f = factory
        self._hash = hash_password(PASSWORD, TEST_COST)

    # --- 身分 ---------------------------------------------------------

    def user(
        self, *, admin: bool = False, status: str = "Active", **overrides: Any
    ) -> dict[str, Any]:
        row = self.f.insert(
            "app_user", password_hash=self._hash, account_status=status, **overrides
        )
        if admin:
            row = {**row, "admin_id": self.f.insert("admin", user_id=row["user_id"])["admin_id"]}
        else:
            row = {**row, "admin_id": None}
        return row

    def client(
        self, user: dict[str, Any] | None = None, *, origin: str | None = ORIGIN
    ) -> TestClient:
        headers = {"Origin": origin} if origin else {}
        client = TestClient(self.app, headers=headers)
        if user is not None:
            client.cookies.set("ntucdb_session", self.app.state.tokens.encode(user["user_id"]))
        return client

    def seed_admins(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """種子的 admin1、admin2（migration 0003），寫入可登入的密碼雜湊。"""
        rows = self.conn.execute(
            "UPDATE app_user SET password_hash = %(h)s WHERE username IN ('admin1', 'admin2') "
            "RETURNING user_id, username",
            {"h": self._hash},
        ).fetchall()
        admins = []
        for row in sorted(rows, key=lambda r: r["username"]):
            admin_row = self.conn.execute(
                "SELECT admin_id FROM admin WHERE user_id = %(u)s", {"u": row["user_id"]}
            ).fetchone()
            admins.append({**row, "admin_id": admin_row["admin_id"]})
        return admins[0], admins[1]

    # --- 主檔 ---------------------------------------------------------

    def offering(self, **overrides: Any) -> dict[str, Any]:
        """一個 Active 的班次（含課程、課程學期、系所與一位教師）。"""
        offering = self.f.insert("course_offering", **overrides)
        instructor = self.f.insert("instructor")
        self.f.insert(
            "offering_instructor",
            offering_id=offering["offering_id"],
            instructor_id=instructor["instructor_id"],
        )
        return {**offering, "instructor_id": instructor["instructor_id"]}

    def internal(
        self, offering: dict[str, Any], author: dict[str, Any], **remark: Any
    ) -> dict[str, Any]:
        with self.conn.transaction():  # G-01 在提交時檢查特化完整
            row = self.f.insert("remark", offering_id=offering["offering_id"], **remark)
            self.f.insert(
                "internal_review", remark_id=row["remark_id"], author_id=author["user_id"]
            )
        return row

    def external(
        self, offering: dict[str, Any], article: dict[str, Any] | None = None, **remark: Any
    ) -> dict[str, Any]:
        article = article or self.f.insert("external_article")
        remark.setdefault("score_source", "AI")
        with self.conn.transaction():
            row = self.f.insert("remark", offering_id=offering["offering_id"], **remark)
            self.f.insert(
                "external_review", remark_id=row["remark_id"], article_id=article["article_id"]
            )
        return {**row, "article_id": article["article_id"]}

    # --- 讀回資料庫（只用來確認寫入結果，不重做查詢清單的功能） ---------

    def row(self, query: str, **params: Any) -> dict[str, Any] | None:
        return self.conn.execute(query, params).fetchone()

    def rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.conn.execute(query, params).fetchall()


@pytest.fixture
def world(app: FastAPI, conn: psycopg.Connection, factory: Factory) -> World:
    return World(app, conn, factory)


@pytest.fixture
def events(app: FastAPI) -> Iterator[list[tuple[str, dict[str, Any]]]]:
    """收集這個測試期間廣播的 SSE 事件。"""
    received: list[tuple[str, dict[str, Any]]] = []
    unsubscribe = app.state.events.subscribe(lambda e: received.append((e.name, e.data)))
    try:
        yield received
    finally:
        unsubscribe()


Caller = Callable[..., Any]
