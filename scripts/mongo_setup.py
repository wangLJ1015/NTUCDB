#!/usr/bin/env python3
"""建立 MongoDB 的行為資料集合、`$jsonSchema` validator 與索引（nosql_spec.md 第 2、4、5 節）。

用法（在專案根目錄）：

    uv run --project backend python scripts/mongo_setup.py                 # MONGODB_DB（ntucdb）
    uv run --project backend python scripts/mongo_setup.py --target test   # MONGODB_TEST_DB
    uv run --project backend python scripts/mongo_setup.py --stats         # 另外列出資料量

可以重複執行：集合已存在時只更新 validator（validationAction: "warn"），索引名稱固定，已存在
就不重建。不刪除、不修改任何文件。
"""

from __future__ import annotations

import argparse
import json
import sys

import mongotools


def main(argv: list[str] | None = None) -> int:
    mongotools.configure_output()
    parser = argparse.ArgumentParser(description="建立行為資料集合、validator 與索引")
    parser.add_argument("--target", choices=sorted(mongotools.TARGETS), default="dev")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    parser.add_argument("--stats", action="store_true", help="列出各集合的筆數與大小")
    args = parser.parse_args(argv)
    try:
        target = mongotools.load_target(args.target, args.env_file)
    except mongotools.ToolError as exc:
        print(f"失敗：{exc}", file=sys.stderr)
        return 1
    client = mongotools.connect(target.mongo_uri)
    try:
        db = client[target.db_name]
        for line in mongotools.setup_collections(db):
            print(line)
        if args.stats:
            print(json.dumps(mongotools.size_report(db), ensure_ascii=False, indent=2))
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
