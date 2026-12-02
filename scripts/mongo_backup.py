#!/usr/bin/env python3
"""把 MongoDB 的行為資料備份成一個壓縮的封存檔（mongodump，nosql_spec.md 第 8 節）。

用法（在專案根目錄）：

    uv run --project backend python scripts/mongo_backup.py
    uv run --project backend python scripts/mongo_backup.py --output data/backups/final.archive.gz

預設輸出到 data/backups/ntucdb_mongo_<UTC 時間>.archive.gz（data/ 下的檔案不進版控）。
只備份 MONGODB_DB（ntucdb）這個資料庫，內容包含三個集合的文件、索引與 validator 設定，
可以用 scripts/mongo_restore.py 還原。

需要 MongoDB Database Tools 的 mongodump（100.3 版以上，支援 `--config`）。連線字串寫在
只有自己讀得到的暫存設定檔中，不出現在命令列。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import mongotools


def default_output() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return mongotools.REPO_ROOT / "data" / "backups" / f"ntucdb_mongo_{stamp}.archive.gz"


def dump_command(mongodump: str, config: Path, db_name: str, output: Path) -> list[str]:
    return [
        mongodump,
        f"--config={config}",
        f"--db={db_name}",
        f"--archive={output}",
        "--gzip",
    ]


def backup(output: Path, env_file: str | None = None) -> Path:
    target = mongotools.load_target("dev", env_file)
    mongodump = mongotools.find_tool("mongodump")
    if output.exists():
        raise mongotools.ToolError(f"{output} 已經存在，不覆寫；請換一個檔名。")
    output.parent.mkdir(parents=True, exist_ok=True)
    with mongotools.private_config(target.mongo_uri) as config:
        result = subprocess.run(
            dump_command(mongodump, config, target.db_name, output),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    if result.returncode != 0:
        output.unlink(missing_ok=True)
        raise mongotools.ToolError(
            f"mongodump 失敗（結束碼 {result.returncode}）：\n{result.stderr}"
        )
    return output


def main(argv: list[str] | None = None) -> int:
    mongotools.configure_output()
    parser = argparse.ArgumentParser(description="備份 MongoDB 的行為資料（mongodump）")
    parser.add_argument(
        "--output", type=Path, help="輸出檔，預設 data/backups/ntucdb_mongo_<時間>.archive.gz"
    )
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)
    try:
        output = backup(args.output or default_output(), args.env_file)
    except mongotools.ToolError as exc:
        print(f"備份失敗：{exc}", file=sys.stderr)
        return 1
    print(f"已備份到 {output}（{output.stat().st_size:,} bytes）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
