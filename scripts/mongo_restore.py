#!/usr/bin/env python3
"""把 scripts/mongo_backup.py 產生的封存檔還原到 MongoDB（mongorestore，nosql_spec.md 第 8 節）。

用法（在專案根目錄）：

    uv run --project backend python scripts/mongo_restore.py data/backups/ntucdb_mongo_….archive.gz
    uv run --project backend python scripts/mongo_restore.py <封存檔> --target test

`--target dev` 還原到 MONGODB_DB，`--target test` 還原到 MONGODB_TEST_DB。封存檔中的資料庫
名稱預設為 ntucdb（`--source-db` 可改），還原時改名為目標資料庫。

還原的對象必須是空的：目標資料庫中三個行為資料集合只要有一個已有文件就直接拒絕，不會刪除或
覆寫任何東西。索引與 validator 設定隨封存檔一起還原。

需要 MongoDB Database Tools 的 mongorestore（100.3 版以上）。沒有設定 .env 的環境（例如助教的
機器）也可以直接執行：

    mongorestore --uri=<連線字串> --archive=<封存檔> --gzip --nsInclude="ntucdb.*"
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Any

import mongotools


def restore_command(
    mongorestore: str, config: Path, archive: Path, source_db: str, target_db: str
) -> list[str]:
    command = [
        mongorestore,
        f"--config={config}",
        f"--archive={archive}",
        "--gzip",
        f"--nsInclude={source_db}.*",
    ]
    if source_db != target_db:
        command += [f"--nsFrom={source_db}.*", f"--nsTo={target_db}.*"]
    return command


def non_empty_collections(db: Any) -> dict[str, int]:
    existing = set(db.list_collection_names())
    counts = {
        name: db[name].estimated_document_count()
        for name in mongotools.COLLECTIONS
        if name in existing
    }
    return {name: count for name, count in counts.items() if count}


def restore(archive: Path, target_name: str, source_db: str, env_file: str | None = None) -> str:
    if not archive.is_file():
        raise mongotools.ToolError(f"找不到備份檔 {archive}")
    target = mongotools.load_target(target_name, env_file)
    mongorestore = mongotools.find_tool("mongorestore")
    client = mongotools.connect(target.mongo_uri)
    try:
        found = non_empty_collections(client[target.db_name])
    finally:
        client.close()
    if found:
        raise mongotools.ToolError(
            f"{target.db_name} 已有資料 {found}；還原只能寫入空的資料庫，請換一個目標。"
        )
    with mongotools.private_config(target.mongo_uri) as config:
        result = subprocess.run(
            restore_command(mongorestore, config, archive, source_db, target.db_name),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    if result.returncode != 0:
        raise mongotools.ToolError(
            f"mongorestore 失敗（結束碼 {result.returncode}）：\n{result.stderr}"
        )
    return target.db_name


def main(argv: list[str] | None = None) -> int:
    mongotools.configure_output()
    parser = argparse.ArgumentParser(description="還原 MongoDB 的行為資料（mongorestore）")
    parser.add_argument("archive", type=Path, help="mongo_backup.py 產生的 .archive.gz")
    parser.add_argument("--target", choices=sorted(mongotools.TARGETS), default="dev")
    parser.add_argument("--source-db", default="ntucdb", help="封存檔中的資料庫名稱")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    args = parser.parse_args(argv)
    try:
        db_name = restore(args.archive, args.target, args.source_db, args.env_file)
    except mongotools.ToolError as exc:
        print(f"還原失敗：{exc}", file=sys.stderr)
        return 1
    print(f"已還原到 {db_name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
