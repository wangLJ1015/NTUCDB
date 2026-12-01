#!/usr/bin/env python3
"""設定帳號的密碼（藍圖 3.0.12 P5-2）：種子的 admin1、admin2 要先設定密碼才能登入。

用法（在專案根目錄）：

    # 自己的開發 branch（DATABASE_URL_DIRECT）
    uv run --project backend python scripts/set_password.py admin1
    # Neon 的 test branch（TEST_DATABASE_URL_DIRECT）
    uv run --project backend python scripts/set_password.py admin1 --target test
    # production（只由 wangLJ1015 執行）
    uv run --project backend python scripts/set_password.py admin1 --env-file .env.prod

- 密碼只以 getpass 從終端機讀入（輸入兩次），不接受命令列參數或環境變數，版控與 shell 紀錄中
  都不會出現密碼。
- 產生 cost 12 的 bcrypt 雜湊（R-08，api_spec.md 1.2），經 direct 端點寫入指定帳號的
  `password_hash`；不新增 migration。
- agent 只對 test 與開發 branch 使用；production 由 wangLJ1015 手動執行（--env-file .env.prod）。
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

import psycopg
from psycopg.rows import tuple_row

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from app.security import hash_password, password_bytes_ok  # noqa: E402
from migrate import TARGETS, use_schema  # noqa: E402

COST = 12
SYSTEM_USERNAME = "system"

UPDATE_SQL = """
UPDATE app_user SET password_hash = %(password_hash)s
WHERE username = %(username)s
RETURNING user_id
"""


class PasswordError(ValueError):
    pass


def check_password(password: str) -> None:
    """與 API-01 相同的規則：8 個字元以上，UTF-8 編碼後不超過 72 bytes。"""
    if len(password) < 8:
        raise PasswordError("密碼至少 8 個字元")
    if not password_bytes_ok(password):
        raise PasswordError("密碼以 UTF-8 編碼後不得超過 72 bytes")


def set_password(conn: psycopg.Connection, username: str, password: str, cost: int = COST) -> int:
    """寫入密碼雜湊，回傳 user_id；找不到帳號時丟出 LookupError。"""
    if username == SYSTEM_USERNAME:
        raise PasswordError("system 使用者不能登入，不設定密碼（BR-47）")
    check_password(password)
    with conn.cursor(row_factory=tuple_row) as cur:
        row = cur.execute(
            UPDATE_SQL, {"username": username, "password_hash": hash_password(password, cost)}
        ).fetchone()
    if row is None:
        raise LookupError(f"找不到帳號：{username}")
    return row[0]


def read_password() -> str:
    first = getpass.getpass("新密碼：")
    second = getpass.getpass("再輸入一次：")
    if first != second:
        raise PasswordError("兩次輸入的密碼不同")
    return first


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="以 getpass 讀入密碼，寫入帳號的 bcrypt 雜湊")
    parser.add_argument("username", help="帳號（例如 admin1）")
    parser.add_argument("--target", choices=sorted(TARGETS), default="dev")
    parser.add_argument("--schema", help="指定 schema（預設為連線的 search_path）")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)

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
    print(f"設定檔：{env_file.name}，帳號：{args.username}")
    try:
        password = read_password()
        check_password(password)
        with psycopg.connect(conninfo) as conn:
            if args.schema:
                use_schema(conn, args.schema)
            user_id = set_password(conn, args.username, password)
            conn.commit()
    except (PasswordError, LookupError) as exc:
        print(exc)
        return 1
    print(f"已設定 user_id {user_id} 的密碼")
    return 0


if __name__ == "__main__":
    sys.exit(main())
