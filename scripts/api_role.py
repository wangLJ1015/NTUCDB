#!/usr/bin/env python3
"""API 專用的資料庫角色（藍圖 3.0.12 P5-5）。

API 改用只有 DML 權限的角色連 pooled 端點：資料表的 SELECT、INSERT、UPDATE、DELETE 與
序列的 USAGE，不能執行任何 DDL。migration、COPY、pg_dump、ETL 仍用 owner 角色走 direct 端點。

用法（在專案根目錄，以 owner 角色經 direct 端點執行）：

    # 開發 branch；加 --target test 改為 test branch
    uv run --project backend python scripts/api_role.py ntucdb_api
    # 角色還不存在時先建立（getpass 讀入密碼）
    uv run --project backend python scripts/api_role.py ntucdb_api --create

- 角色在 Neon 主控台建立最簡單（主控台會產生密碼）；建立後執行本腳本授權即可。用 --create
  時以 getpass 讀入密碼，不接受命令列參數，版控中不出現任何密碼。
- 授權可以重複執行。ALTER DEFAULT PRIVILEGES 讓 owner 之後新增的資料表與序列自動授權。
- production 的角色由 wangLJ1015 在 Neon 建立並執行本腳本（--env-file .env.prod）。
- 建立後把 `.env` 的 DATABASE_URL 改為這個角色的 pooled 連線字串（見 .env.example）。
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys
from pathlib import Path

import psycopg
from psycopg import sql

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from migrate import TARGETS  # noqa: E402

ROLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

CREATE_ROLE = "CREATE ROLE {role} LOGIN PASSWORD {password}"

# 只給 DML；不給 CREATE、TRUNCATE、REFERENCES、TRIGGER，也不改擁有者。
GRANTS = (
    "REVOKE ALL ON SCHEMA {schema} FROM {role}",
    "GRANT USAGE ON SCHEMA {schema} TO {role}",
    "REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM {role}",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role}",
    "GRANT USAGE ON ALL SEQUENCES IN SCHEMA {schema} TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT USAGE ON SEQUENCES TO {role}",
)


def grant(conn: psycopg.Connection, role: str, schema: str = "public") -> None:
    """授權 role 使用 schema 中的資料表與序列（只有 DML）。"""
    for template in GRANTS:
        conn.execute(
            sql.SQL(template).format(schema=sql.Identifier(schema), role=sql.Identifier(role))
        )


def create_role(conn: psycopg.Connection, role: str, password: str) -> None:
    conn.execute(
        sql.SQL(CREATE_ROLE).format(role=sql.Identifier(role), password=sql.Literal(password))
    )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="建立 API 專用的資料庫角色並授予 DML 權限")
    parser.add_argument("role", help="角色名稱，例如 ntucdb_api")
    parser.add_argument("--target", choices=sorted(TARGETS), default="dev")
    parser.add_argument("--schema", default="public")
    parser.add_argument(
        "--create", action="store_true", help="角色不存在時先建立（getpass 讀入密碼）"
    )
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)
    if not ROLE_RE.match(args.role):
        print("角色名稱只能是小寫英數字與底線")
        return 2

    from app.config import load_settings, resolve_env_file

    try:
        env_file = resolve_env_file(args.env_file)
    except FileNotFoundError as exc:
        print(exc)
        return 2
    conninfo = getattr(load_settings(env_file), TARGETS[args.target])
    if not conninfo:
        print(f"缺少環境變數 {TARGETS[args.target].upper()}（格式見 .env.example）")
        return 2
    print(f"設定檔：{env_file.name}，角色：{args.role}，schema：{args.schema}")
    with psycopg.connect(conninfo) as conn:
        if args.create:
            password = getpass.getpass("新角色的密碼：")
            if len(password) < 16:
                print("密碼至少 16 個字元")
                return 1
            create_role(conn, args.role, password)
        grant(conn, args.role, args.schema)
        conn.commit()
    print("已授權：資料表 SELECT、INSERT、UPDATE、DELETE；序列 USAGE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
