#!/usr/bin/env python3
"""把 scripts/backup.py 產生的 SQL 檔還原到資料庫（psql）。

用法（在專案根目錄）：

    uv run --project backend python scripts/restore.py data/backups/ntucdb_….sql
    uv run --project backend python scripts/restore.py data/backups/ntucdb_….sql --target test

還原的對象必須是空的：public schema 中已經有資料表時直接拒絕，不會刪除或覆寫任何東西。
整個檔案在單一交易中執行，任何一個語句失敗就全部回滾。還原成功後對整個資料庫執行
`ANALYZE`：pg_dump 的備份不含統計資訊，不更新的話 planner 會以空表的估計選擇計畫
（藍圖 3.0.11 P4-32）。

需要 PostgreSQL 的用戶端工具 psql。連線走 direct 端點。
沒有設定 .env 的環境（例如助教的機器）也可以直接用 psql：

    psql --set ON_ERROR_STOP=1 --single-transaction --file=<備份檔> <連線字串>
    psql --command=ANALYZE <連線字串>
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import psycopg

import pgtools

# 還原前確認對象是空的；只看系統目錄。
EXISTING_TABLES_SQL = """
SELECT count(*)
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
"""


def existing_table_count(conninfo: str) -> int:
    with psycopg.connect(conninfo, connect_timeout=15) as conn:
        row = conn.execute(EXISTING_TABLES_SQL).fetchone()
        assert row is not None
        return row[0]


def restore_command(psql: str, backup_file: Path) -> list[str]:
    return [
        psql,
        "--no-psqlrc",
        "--quiet",
        "--set=ON_ERROR_STOP=1",
        "--single-transaction",
        f"--file={backup_file}",
    ]


def analyze(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True, connect_timeout=15) as conn:
        conn.execute("ANALYZE")


def restore(target: str, backup_file: Path, env_file: str | None = None) -> None:
    if not backup_file.is_file():
        raise pgtools.ToolError(f"找不到備份檔 {backup_file}")
    conninfo = pgtools.target_conninfo(target, env_file)
    psql = pgtools.find_tool("psql")
    tables = existing_table_count(conninfo)
    if tables:
        raise pgtools.ToolError(
            f"目標資料庫的 public schema 已經有 {tables} 張資料表。"
            "還原只能在空的資料庫上進行，請換一個空的資料庫或 Neon branch。"
        )
    result = subprocess.run(
        restore_command(psql, backup_file),
        env=pgtools.libpq_env(conninfo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise pgtools.ToolError(
            f"psql 失敗（結束碼 {result.returncode}），已全部回滾：\n{result.stderr}"
        )
    analyze(conninfo)


def main(argv: list[str] | None = None) -> int:
    pgtools.configure_output()
    parser = argparse.ArgumentParser(description="把備份的 SQL 檔還原到空的資料庫")
    parser.add_argument("backup_file", type=Path, help="scripts/backup.py 產生的 SQL 檔")
    parser.add_argument("--target", choices=sorted(pgtools.TARGETS), default="dev")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)
    try:
        restore(args.target, args.backup_file, args.env_file)
    except pgtools.ToolError as exc:
        print(f"還原失敗：{exc}", file=sys.stderr)
        return 1
    print(f"已還原 {args.backup_file}，並已執行 ANALYZE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
