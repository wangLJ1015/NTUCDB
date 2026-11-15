#!/usr/bin/env python3
"""把某個查詢的測試資料放進自己開發 branch 的 `query_sandbox` schema，方便邊看資料邊寫查詢。

用法（在專案根目錄；說明見 docs/team/sql_guide.md）：

    uv run --project backend python scripts/query_sandbox.py U04
        重建 schema `query_sandbox`，套用 migration，寫入 backend/tests/queries/test_u04.py
        的 DATASET 並提交。之後可以在 Neon 的 SQL Editor 或 psql 先執行
        `SET search_path TO query_sandbox;` 再查看資料、試寫查詢。

    uv run --project backend python scripts/query_sandbox.py U04 --run params.json
        不重建資料，直接執行 backend/app/sql/queries/U04.sql，參數取自 JSON 檔
        （鍵是查詢檔 params 列出的名稱；沒列出的參數視為空值），印出結果。

只連 DATABASE_URL_DIRECT（自己的開發 branch），只動 `query_sandbox` 這個 schema，
不會碰 public 的資料，也不會連到 test branch。
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

import psycopg
from psycopg import sql

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import migrate  # noqa: E402

SCHEMA = "query_sandbox"


def load(conn: psycopg.Connection, query_id: str) -> dict[str, int]:
    module = importlib.import_module(f"tests.queries.test_{query_id.lower()}")
    conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(SCHEMA)))
    conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(SCHEMA)))
    migrate.use_schema(conn, SCHEMA)
    migrate.apply_migrations(conn)
    with conn.transaction():
        # 種子資料（system、admin1、admin2）換成測試資料自己的使用者。
        conn.execute("TRUNCATE TABLE app_user RESTART IDENTITY CASCADE")
        module.DATASET.load(conn)
    return {name: len(rows) for name, rows in module.DATASET.tables.items() if rows}


def run(conn: psycopg.Connection, query_id: str, params_path: Path) -> None:
    from app.queries import QueryCatalog, execute_sql

    query = QueryCatalog().implemented(query_id, "sql")
    params = {field.name: None for field in query.params}
    params.update(json.loads(params_path.read_text(encoding="utf-8")))
    migrate.use_schema(conn, SCHEMA)
    result = execute_sql(conn, query, params)
    print(" | ".join(result.columns))
    for row in result.rows:
        print(" | ".join("NULL" if value is None else str(value) for value in row))
    print(f"（{len(result.rows)} 列）")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="把查詢的測試資料放進 query_sandbox schema")
    parser.add_argument("query_id", help="查詢代號，例如 U04")
    parser.add_argument("--run", metavar="PARAMS_JSON", type=Path, help="執行查詢檔並印出結果")
    args = parser.parse_args(argv)
    query_id = args.query_id.upper()

    from app.config import Settings
    from app.queries import QueryNotImplemented

    conninfo = Settings().database_url_direct
    if not conninfo:
        print("缺少環境變數 DATABASE_URL_DIRECT，請依 .env.example 建立專案根目錄的 .env。")
        return 2
    with psycopg.connect(conninfo, autocommit=True) as conn:
        if args.run is None:
            for table, count in load(conn, query_id).items():
                print(f"{table}: {count} 列")
            print(f"已寫入 schema {SCHEMA}。查看資料前先執行：SET search_path TO {SCHEMA};")
            return 0
        try:
            run(conn, query_id, args.run)
        except QueryNotImplemented:
            print(f"{query_id} 的查詢檔還是空白。")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
