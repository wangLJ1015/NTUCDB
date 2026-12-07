#!/usr/bin/env python3
"""套用 backend/migrations/ 的 SQL migration。

用法（在專案根目錄）：

    uv run --project backend python scripts/migrate.py                # 自己的開發 branch
    uv run --project backend python scripts/migrate.py --target test  # Neon 的 test branch
    uv run --project backend python scripts/migrate.py --env-file .env.prod   # production

連線走 direct 端點（DATABASE_URL_DIRECT 或 TEST_DATABASE_URL_DIRECT，見 .env.example）。
`--env-file` 指定讀哪一份設定檔（預設為專案根目錄的 .env；也可以用環境變數 NTUCDB_ENV_FILE）。
依檔名順序執行每個 `NNNN_*.sql`，一個檔一個交易。每個 migration 都寫成可以重複執行，
所以這裡不記錄已套用的版本，每次都從頭執行全部的檔案。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import psycopg

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "backend" / "migrations"
MIGRATION_NAME_RE = re.compile(r"^\d{4}_[a-z0-9_]+\.sql$")
SCHEMA_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

TARGETS = {
    "dev": "database_url_direct",
    "test": "test_database_url_direct",
    "perf": "perf_database_url_direct",  # P11 的 perf branch（docs/report/performance.md）
}


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    """依檔名排序的 migration；檔名不合規則或編號重複時報錯。"""
    files = sorted(directory.glob("*.sql"))
    for path in files:
        if not MIGRATION_NAME_RE.match(path.name):
            raise ValueError(f"migration 檔名必須是 NNNN_名稱.sql：{path.name}")
    numbers = [path.name[:4] for path in files]
    duplicated = sorted({n for n in numbers if numbers.count(n) > 1})
    if duplicated:
        raise ValueError("migration 編號重複：" + "、".join(duplicated))
    return files


def apply_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """依序執行所有 migration，一個檔一個交易；回傳執行過的檔名。"""
    applied: list[str] = []
    for path in migration_files(directory):
        with conn.transaction():
            # 不帶參數執行：整個檔案以單一請求送出，檔案中的 % 不會被當成參數。
            conn.execute(path.read_text(encoding="utf-8"))
        applied.append(path.name)
    return applied


def use_schema(conn: psycopg.Connection, schema: str) -> None:
    """把這條連線的 search_path 指到單一 schema（只用於 direct 連線）。"""
    if not SCHEMA_NAME_RE.match(schema):
        raise ValueError(f"schema 名稱只能是小寫英數字與底線：{schema!r}")
    conn.execute("SELECT set_config('search_path', %(schema)s, false)", {"schema": schema})


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="套用 backend/migrations/ 的 SQL migration")
    parser.add_argument(
        "--target",
        choices=sorted(TARGETS),
        default="dev",
        help="dev：DATABASE_URL_DIRECT（預設）；test：TEST_DATABASE_URL_DIRECT；"
        "perf：PERF_DATABASE_URL_DIRECT（P11 的 perf branch）",
    )
    parser.add_argument("--schema", help="套用到指定的 schema（預設為連線的 search_path）")
    parser.add_argument(
        "--env-file", help="設定檔路徑（預設為專案根目錄的 .env；相對路徑以專案根目錄為準）"
    )
    args = parser.parse_args(argv)

    sys.path.insert(0, str(REPO_ROOT / "backend"))
    from app.config import load_settings, resolve_env_file

    env_name = TARGETS[args.target].upper()
    try:
        env_file = resolve_env_file(args.env_file)
    except FileNotFoundError as exc:
        print(exc)
        return 2
    conninfo = getattr(load_settings(env_file), TARGETS[args.target])
    if not conninfo:
        print(f"缺少環境變數 {env_name}，請在 {env_file.name} 填入（格式見 .env.example）。")
        return 2
    print(f"設定檔：{env_file.name}")

    with psycopg.connect(conninfo, autocommit=True) as conn:
        if args.schema:
            use_schema(conn, args.schema)
        for name in apply_migrations(conn):
            print(f"已套用 {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
