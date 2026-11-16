#!/usr/bin/env python3
"""把資料庫備份成一個純文字的 SQL 檔（pg_dump）。

用法（在專案根目錄）：

    uv run --project backend python scripts/backup.py                     # 開發 branch
    uv run --project backend python scripts/backup.py --target test
    uv run --project backend python scripts/backup.py --output data/backups/final.sql
    uv run --project backend python scripts/backup.py --env-file .env.prod   # production

預設輸出到 data/backups/ntucdb_<UTC 時間>.sql（data/ 下的檔案不進版控）。
備份內容是整個資料庫的結構與資料（自動測試用的 schema_test* 除外），不含擁有者與權限
設定，所以可以還原到任何空的 PostgreSQL 資料庫（scripts/restore.py，或直接用 psql 執行
這個檔案）。

需要 PostgreSQL 的用戶端工具 pg_dump，主版本不得低於資料庫的版本。連線走 direct 端點。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

import pgtools


def server_major_version(conninfo: str) -> int:
    with psycopg.connect(conninfo, connect_timeout=15) as conn:
        return conn.info.server_version // 10000


def default_output() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return pgtools.REPO_ROOT / "data" / "backups" / f"ntucdb_{stamp}.sql"


def dump_command(pg_dump: str, output: Path) -> list[str]:
    return [
        pg_dump,
        "--format=plain",
        "--no-owner",
        "--no-privileges",
        "--encoding=UTF8",
        # 自動測試在 test branch 建立的暫用 schema（backend/tests/schema/）。
        "--exclude-schema=schema_test*",
        f"--file={output}",
    ]


def backup(target: str, output: Path, env_file: str | None = None) -> Path:
    conninfo = pgtools.target_conninfo(target, env_file)
    pg_dump = pgtools.find_tool("pg_dump")
    tool_version = pgtools.tool_major_version(pg_dump)
    server_version = server_major_version(conninfo)
    if tool_version < server_version:
        raise pgtools.ToolError(
            f"pg_dump 是 {tool_version} 版，資料庫是 {server_version} 版；"
            "pg_dump 不能備份比自己新的資料庫，請安裝較新的用戶端工具。"
        )
    if output.exists():
        raise pgtools.ToolError(f"{output} 已經存在，不覆寫；請換一個檔名。")
    output.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        dump_command(pg_dump, output),
        env=pgtools.libpq_env(conninfo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        output.unlink(missing_ok=True)
        raise pgtools.ToolError(f"pg_dump 失敗（結束碼 {result.returncode}）：\n{result.stderr}")
    return output


def main(argv: list[str] | None = None) -> int:
    pgtools.configure_output()
    parser = argparse.ArgumentParser(description="把資料庫備份成純文字的 SQL 檔")
    parser.add_argument("--target", choices=sorted(pgtools.TARGETS), default="dev")
    parser.add_argument("--output", type=Path, help="輸出檔，預設 data/backups/ntucdb_<時間>.sql")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)
    try:
        output = backup(args.target, args.output or default_output(), args.env_file)
    except pgtools.ToolError as exc:
        print(f"備份失敗：{exc}", file=sys.stderr)
        return 1
    print(f"已備份到 {output}（{output.stat().st_size:,} bytes）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
