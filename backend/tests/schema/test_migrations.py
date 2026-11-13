"""P2 關卡：在空資料庫上 migration 可重複執行；種子資料符合資料字典的要求。

重複執行的測試用自己的空 schema（schema_test_rerun），從零套用兩次再比對系統目錄。
"""

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from tests.schema import catalog

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

RERUN_SCHEMA = "schema_test_rerun"

RESET_RERUN_SCHEMA_SQL = """
DROP SCHEMA IF EXISTS schema_test_rerun CASCADE;
CREATE SCHEMA schema_test_rerun;
"""

# 種子資料的驗證：兩張表各自整張讀出，對應關係在 Python 中比對。
SEED_USERS_SQL = "SELECT * FROM app_user ORDER BY user_id"
SEED_ADMINS_SQL = "SELECT * FROM admin ORDER BY admin_id"


def seed_rows(conn: psycopg.Connection) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """（app_user 的所有列, admin 的所有列）。"""
    return conn.execute(SEED_USERS_SQL).fetchall(), conn.execute(SEED_ADMINS_SQL).fetchall()


@pytest.fixture
def empty_schema_conn(direct_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        direct_url, autocommit=True, row_factory=dict_row, connect_timeout=15
    ) as conn:
        conn.execute(RESET_RERUN_SCHEMA_SQL)
        migrate.use_schema(conn, RERUN_SCHEMA)
        try:
            yield conn
        finally:
            conn.execute("DROP SCHEMA IF EXISTS schema_test_rerun CASCADE")


def test_migrations_build_an_empty_database_and_can_be_rerun(
    empty_schema_conn: psycopg.Connection,
) -> None:
    conn = empty_schema_conn
    assert catalog.load_columns(conn) == []  # 從空的 schema 開始

    first_run = migrate.apply_migrations(conn)
    assert first_run == [path.name for path in migrate.migration_files()]
    assert len(first_run) >= 3
    after_first = catalog.snapshot(conn)
    seed_after_first = seed_rows(conn)
    assert len({column["table_name"] for column in after_first["columns"]}) == 18

    second_run = migrate.apply_migrations(conn)
    assert second_run == first_run
    assert catalog.snapshot(conn) == after_first
    # 種子資料沒有重複寫入，代號也沒有改變。
    assert seed_rows(conn) == seed_after_first


def test_rerun_does_not_overwrite_existing_accounts(
    empty_schema_conn: psycopg.Connection,
) -> None:
    """已經設定過密碼雜湊的 Admin，重跑 migration 後不會被種子資料蓋回去。"""
    conn = empty_schema_conn
    migrate.apply_migrations(conn)
    conn.execute("UPDATE app_user SET password_hash = '$2b$12$changed' WHERE username = 'admin1'")
    migrate.apply_migrations(conn)
    row = conn.execute("SELECT password_hash FROM app_user WHERE username = 'admin1'").fetchone()
    assert row == {"password_hash": "$2b$12$changed"}


def test_seed_has_system_user_that_cannot_log_in(db: psycopg.Connection) -> None:
    """BR-47：system 使用者不可登入，只作為成績匯入的投稿者。"""
    users, admins = seed_rows(db)
    rows = [row for row in users if row["username"] == "system"]
    assert len(rows) == 1
    system = rows[0]
    assert system["account_status"] == "Suspended"
    assert system["user_id"] not in {row["user_id"] for row in admins}
    # bcrypt 的雜湊值以 $2 開頭、長度 60；這個固定值不可能是任何密碼的雜湊。
    assert not system["password_hash"].startswith("$2")
    assert len(system["password_hash"]) != 60


def test_seed_has_at_least_two_admins(db: psycopg.Connection) -> None:
    """Admin 不能審自己的評價與成績，所以種子至少要有兩位。"""
    users, admins = seed_rows(db)
    status_by_user = {row["user_id"]: row["account_status"] for row in users}
    assert len(admins) >= 2
    assert len({row["user_id"] for row in admins}) == len(admins)
    assert len({row["admin_id"] for row in admins}) == len(admins)
    assert all(status_by_user[row["user_id"]] == "Active" for row in admins)


def test_seed_emails_are_lowercase(db: psycopg.Connection) -> None:
    """email 一律以小寫儲存（資料字典 USER 的註）。"""
    users, _admins = seed_rows(db)
    for row in users:
        assert row["email"] == row["email"].lower()


def test_seed_contains_no_password_hash(db: psycopg.Connection) -> None:
    """種子資料不含任何可用的密碼雜湊（H-05）。"""
    users, _admins = seed_rows(db)
    assert users
    for row in users:
        assert not row["password_hash"].startswith("$")


def write(directory: Path, name: str) -> None:
    (directory / name).write_text("SELECT 1;\n", encoding="utf-8")


def test_migration_files_are_ordered_by_number(tmp_path: Path) -> None:
    for name in ("0002_b.sql", "0010_c.sql", "0001_a.sql"):
        write(tmp_path, name)
    (tmp_path / "README.md").write_text("說明\n", encoding="utf-8")
    names = [path.name for path in migrate.migration_files(tmp_path)]
    assert names == ["0001_a.sql", "0002_b.sql", "0010_c.sql"]


@pytest.mark.parametrize(
    "name", ["schema.sql", "1_schema.sql", "0001-schema.sql", "0001_Schema.sql"]
)
def test_migration_file_name_must_follow_the_convention(tmp_path: Path, name: str) -> None:
    write(tmp_path, name)
    with pytest.raises(ValueError, match="NNNN"):
        migrate.migration_files(tmp_path)


def test_duplicate_migration_number_is_rejected(tmp_path: Path) -> None:
    write(tmp_path, "0001_a.sql")
    write(tmp_path, "0001_b.sql")
    with pytest.raises(ValueError, match="重複"):
        migrate.migration_files(tmp_path)


@pytest.mark.parametrize("schema", ["Public", "a-b", "x; DROP SCHEMA public", ""])
def test_use_schema_rejects_unsafe_names(schema: str) -> None:
    with pytest.raises(ValueError):
        migrate.use_schema(None, schema)  # type: ignore[arg-type]
