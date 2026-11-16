"""backup.py 與 restore.py 共用：找到 PostgreSQL 的用戶端工具，並準備連線用的環境變數。

連線字串不放在命令列（其他程序看得到命令列），而是拆成 libpq 的環境變數（PGHOST、
PGPASSWORD…）傳給 pg_dump 與 psql。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict

REPO_ROOT = Path(__file__).resolve().parents[1]

TARGETS = {
    "dev": "database_url_direct",
    "test": "test_database_url_direct",
}

# 連線參數 → libpq 環境變數。
CONNINFO_ENV = {
    "host": "PGHOST",
    "hostaddr": "PGHOSTADDR",
    "port": "PGPORT",
    "dbname": "PGDATABASE",
    "user": "PGUSER",
    "password": "PGPASSWORD",
    "sslmode": "PGSSLMODE",
    "sslrootcert": "PGSSLROOTCERT",
    "channel_binding": "PGCHANNELBINDING",
    "options": "PGOPTIONS",
    "connect_timeout": "PGCONNECT_TIMEOUT",
    "application_name": "PGAPPNAME",
}


class ToolError(Exception):
    """給使用者看的錯誤訊息；不包含連線字串。"""


def configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def target_conninfo(target: str, env_file: str | None = None) -> str:
    """讀取設定檔中 direct 端點的連線字串（pg_dump 與還原都不能走 pooled 端點）。

    `env_file` 為空時用環境變數 NTUCDB_ENV_FILE 或專案根目錄的 .env（app.config）。
    """
    sys.path.insert(0, str(REPO_ROOT / "backend"))
    from app.config import load_settings, resolve_env_file

    try:
        path = resolve_env_file(env_file)
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from None
    conninfo = getattr(load_settings(path), TARGETS[target])
    if not conninfo:
        raise ToolError(
            f"缺少環境變數 {TARGETS[target].upper()}，"
            f"請在 {path.name} 填入（格式見 .env.example）。"
        )
    return conninfo


def libpq_env(conninfo: str) -> dict[str, str]:
    """目前的環境變數加上連線參數；原有的 PG* 變數先清掉，避免混到別的資料庫。"""
    params = conninfo_to_dict(conninfo)
    unsupported = sorted(set(params) - set(CONNINFO_ENV))
    if unsupported:
        raise ToolError("連線字串含有不支援的參數：" + "、".join(unsupported))
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
    for key, value in params.items():
        if value is not None:
            env[CONNINFO_ENV[key]] = str(value)
    return env


def find_tool(name: str) -> str:
    """在 PG_BIN（若有設定）與 PATH 中找 pg_dump、psql。"""
    pg_bin = os.environ.get("PG_BIN")
    path = shutil.which(name, path=pg_bin) if pg_bin else None
    path = path or shutil.which(name)
    if path is None:
        raise ToolError(
            f"找不到 {name}。請安裝 PostgreSQL 的用戶端工具（版本不得低於資料庫），"
            "並加入 PATH，或把 PG_BIN 設為它所在的目錄。"
        )
    return path


def major_version(text: str) -> int:
    """從 `pg_dump (PostgreSQL) 17.2` 或 `18.6 (ac70818)` 取出主版本。"""
    match = re.search(r"(\d+)(?:\.\d+|beta\d+|rc\d+|devel)", text)
    if not match:
        raise ToolError(f"看不懂版本字串：{text.strip()!r}")
    return int(match.group(1))


def tool_major_version(tool: str) -> int:
    result = subprocess.run([tool, "--version"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ToolError(f"{tool} --version 執行失敗")
    return major_version(result.stdout)
