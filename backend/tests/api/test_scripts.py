"""scripts/set_password.py（P5-2）與 scripts/api_role.py（P5-5）。"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from app.security import hash_cost, verify_password
from tests.api.conftest import connect

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import api_role  # noqa: E402
import set_password  # noqa: E402


def test_set_password_for_seed_admin(world) -> None:
    user_id = set_password.set_password(world.conn, "admin1", "a-strong-pass", cost=4)
    row = world.row("SELECT user_id, password_hash FROM app_user WHERE username = 'admin1'")
    assert row["user_id"] == user_id
    assert verify_password("a-strong-pass", row["password_hash"])
    assert hash_cost(set_password.hash_password("x" * 8, set_password.COST)) == 12
    res = world.client().post(
        "/api/auth/login", json={"login": "admin1", "password": "a-strong-pass"}
    )
    assert res.status_code == 200 and res.json()["is_admin"] is True


def test_set_password_rules(world) -> None:
    with pytest.raises(set_password.PasswordError):
        set_password.set_password(world.conn, "system", "a-strong-pass", cost=4)
    with pytest.raises(set_password.PasswordError):
        set_password.set_password(world.conn, "admin1", "short", cost=4)
    with pytest.raises(LookupError):
        set_password.set_password(world.conn, "nobody", "a-strong-pass", cost=4)


def test_set_password_has_no_password_argument() -> None:
    with pytest.raises(SystemExit):
        set_password.main(["admin1", "--password", "x"])


def test_api_role_has_dml_but_no_ddl(api_db, conn) -> None:
    url, schema = api_db
    role = f"ntucdb_api_test_{secrets.token_hex(3)}"
    owner = conn.execute("SELECT current_user AS u").fetchone()["u"]
    conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
    try:
        api_role.grant(conn, role, schema)
        conn.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), sql.Identifier(owner)))
        with connect(url, schema, autocommit=False) as session:
            session.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
            row = session.execute(
                "INSERT INTO department (dept_code, dept_name, college_name, status) "
                "VALUES ('R1', '角色測試系', '學院', 'Active') RETURNING dept_code"
            ).fetchone()
            assert row["dept_code"] == "R1"
            session.execute(
                "INSERT INTO app_user (username, email, password_hash, account_status, created_at) "
                "VALUES ('role_test', 'role@example.com', '!', 'Active', now())"
            )  # 序列的 USAGE
            session.execute("UPDATE department SET dept_name = '改' WHERE dept_code = 'R1'")
            session.execute("DELETE FROM department WHERE dept_code = 'R1'")
            for ddl in (
                "CREATE TABLE should_fail (x int)",
                "ALTER TABLE department ADD COLUMN x int",
                "DROP TABLE comment",
                "TRUNCATE remark_like",
            ):
                session.execute("SAVEPOINT s")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    session.execute(ddl)
                session.execute("ROLLBACK TO SAVEPOINT s")
            session.rollback()
    finally:
        conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
        conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
