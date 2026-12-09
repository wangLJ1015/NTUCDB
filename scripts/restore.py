#!/usr/bin/env python3
"""把 scripts/backup.py 產生的 SQL 檔還原到資料庫（psql）。

用法（在專案根目錄）：

    uv run --project backend python scripts/restore.py data/backups/ntucdb_….sql
    uv run --project backend python scripts/restore.py data/backups/ntucdb_….sql --target test
    uv run --project backend python scripts/restore.py backups/ntucdb_pg.sql.gz   # 繳交用的備份

檔名以 .gz 結尾時先以 gzip 解壓縮再交給 psql（不寫出解壓縮後的檔案）。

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
import gzip
import shutil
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


def is_gzip(backup_file: Path) -> bool:
    return backup_file.suffix.lower() == ".gz"


def restore_command(psql: str, backup_file: Path) -> list[str]:
    """.gz 的備份由標準輸入讀入（--file=-），其餘直接讀檔。"""
    source = "-" if is_gzip(backup_file) else str(backup_file)
    return [
        psql,
        "--no-psqlrc",
        "--quiet",
        "--set=ON_ERROR_STOP=1",
        "--single-transaction",
        f"--file={source}",
    ]


def run_psql(command: list[str], env: dict[str, str], backup_file: Path) -> tuple[int, str]:
    if not is_gzip(backup_file):
        result = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return result.returncode, result.stderr
    with subprocess.Popen(
        command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        assert proc.stdin is not None
        try:
            with gzip.open(backup_file, "rb") as source:
                shutil.copyfileobj(source, proc.stdin)
        except BrokenPipeError:
            pass  # psql 已因錯誤結束；錯誤訊息在 stderr
        finally:
            proc.stdin.close()
        _, stderr = proc.communicate()
    return proc.returncode, stderr.decode("utf-8", errors="replace")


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
    returncode, stderr = run_psql(
        restore_command(psql, backup_file), pgtools.libpq_env(conninfo), backup_file
    )
    if returncode != 0:
        raise pgtools.ToolError(f"psql 失敗（結束碼 {returncode}），已全部回滾：\n{stderr}")
    if existing_table_count(conninfo) == 0:
        raise pgtools.ToolError("psql 沒有回報錯誤，但還原後仍沒有任何資料表；請確認備份檔的內容")
    analyze(conninfo)


def main(argv: list[str] | None = None) -> int:
    pgtools.configure_output()
    parser = argparse.ArgumentParser(description="把備份的 SQL 檔還原到空的資料庫")
    parser.add_argument(
        "backup_file", type=Path, help="scripts/backup.py 產生的 SQL 檔（可以是 .sql.gz）"
    )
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
