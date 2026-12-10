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
import contextlib
import gzip
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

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
    # 解壓縮後經標準輸入交給 psql。為了不和 psql 互相等待：stdout 不接管線（DEVNULL），
    # stderr 寫到暫存檔，所以 psql 輸出再多也不會塞住；寫完後只關閉 stdin 再 wait，
    # 不呼叫 communicate()（它在 POSIX 上會再 flush 已關閉的 stdin）。
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(
            command, env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors
        )
        assert proc.stdin is not None
        try:
            with gzip.open(backup_file, "rb") as source:
                _stream(source, proc)
        except BaseException as exc:
            # 讀備份檔中途失敗：在 psql 讀到結尾（並提交交易）之前結束它，不留下一半的資料。
            proc.kill()
            proc.wait()
            with contextlib.suppress(OSError):
                proc.stdin.close()
            if isinstance(exc, Exception):
                raise pgtools.ToolError(
                    f"讀取備份檔失敗（{type(exc).__name__}：{exc}），已中止 psql，沒有寫入任何資料"
                ) from None
            raise
        with contextlib.suppress(OSError):  # psql 已因錯誤先結束時，flush 會遇到已關閉的管線
            proc.stdin.close()
        returncode = proc.wait()
        errors.seek(0)
        return returncode, errors.read().decode("utf-8", errors="replace")


def _stream(source: Any, proc: subprocess.Popen) -> None:
    """把解壓縮的內容寫進 psql 的標準輸入。讀取的錯誤照常丟出；寫入時 psql 已經結束
    （例如 ON_ERROR_STOP 停在某個語句）就停止寫入，結束碼與錯誤訊息由呼叫者取得。"""
    assert proc.stdin is not None
    while chunk := source.read(1 << 20):
        try:
            proc.stdin.write(chunk)
        except OSError as exc:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                raise exc from None  # psql 還在執行，寫入失敗是別的原因
            return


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
