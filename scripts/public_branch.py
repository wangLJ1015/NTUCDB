#!/usr/bin/env python3
"""公開網站的 Neon `public` branch：刪除合成資料、清空 AI 摘要、重新匯入成績（藍圖 3.0.40）。

做法與驗收見 backend/etl/public_branch.py；操作步驟見 docs/deploy/public_site.md。

只連 `--env-file` 指定的設定檔（例如 `.env.public`，不進版控）中的 DATABASE_URL_DIRECT，
也就是從 production 另開的 Neon `public` branch（direct 端點、owner 角色）。只讀設定檔本身的
值，shell 中的環境變數不會蓋過它。沒有指定設定檔，或它和 .env、.env.prod、.env.perf、
設定檔中的 test 資料庫、環境變數中任何一個資料庫相同時拒絕執行（比照 scripts/perf.py）。

用法（在有 data/grades/ 與 data/cache/nol/ 的專案根目錄；只由 wangLJ1015 執行）：

    uv run --project backend python scripts/public_branch.py --env-file .env.public --dry-run
        整理並驗收後整個回滾，不改變資料庫；印出結果與提交時要用的確認參數。
    uv run --project backend python scripts/public_branch.py --env-file .env.public \\
        --confirm <端點 ID>
        整理並驗收，全部通過才提交，之後更新統計資訊（ANALYZE）。<端點 ID> 是連線字串主機名稱
        的第一段（例如 ep-xxx-123456），試跑時會印出。

結果寫到 data/etl/public_branch_<設定檔>.json（不進版控）。結束代碼：0 通過（試跑或已提交）、
1 驗收不通過（已回滾）、2 設定或參數錯誤、3 連線錯誤（已回滾）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from perf import (  # noqa: E402
    DATABASE_VARS,
    environment_databases,
    file_only_settings,
    same_database,
)

from app.config import resolve_env_file  # noqa: E402

PUBLIC_MONGODB_DB = "ntucdb_public"


class UsageError(Exception):
    pass


def reference_env_files() -> list[Path]:
    """`public` branch 不可以和這些設定檔中的資料庫相同：開發、production 與 perf。"""
    from app.config import DEFAULT_ENV_FILE

    candidates = (DEFAULT_ENV_FILE, REPO_ROOT / ".env.prod", REPO_ROOT / ".env.perf")
    return [p for p in candidates if p.is_file()]


def public_target(env_file: str | None, references: list[Path] | None = None) -> tuple[str, Path]:
    """`public` branch 的 DATABASE_URL_DIRECT 與設定檔路徑；不符合條件時丟出 UsageError。"""
    if not env_file:
        raise UsageError("請以 --env-file 指定 public branch 的設定檔，例如 --env-file .env.public")
    try:
        path = resolve_env_file(env_file)
    except FileNotFoundError as exc:
        raise UsageError(str(exc)) from None
    settings = file_only_settings(path)
    conninfo = settings.database_url_direct
    if not conninfo:
        raise UsageError(f"{path.name} 缺少 DATABASE_URL_DIRECT（public branch 的 direct 端點）")
    others = [
        (path.name, "TEST_DATABASE_URL_DIRECT", settings.test_database_url_direct),
        (path.name, "TEST_DATABASE_URL", settings.test_database_url),
    ]
    for ref in reference_env_files() if references is None else references:
        if ref.resolve() == path.resolve():
            raise UsageError(
                f"{ref.name} 不是 public branch 的設定檔；請另外準備（例如 .env.public）"
            )
        ref_settings = file_only_settings(ref)
        for name in DATABASE_VARS:
            others.append((ref.name, name, getattr(ref_settings, name.lower())))
    others.extend(environment_databases())
    for file_name, var, other in others:
        if same_database(conninfo, other):
            raise UsageError(
                f"{path.name} 的 DATABASE_URL_DIRECT 和 {file_name} 的 {var} 指向同一個資料庫；"
                "這個腳本只能對另開的 public branch 執行。"
            )
    return conninfo, path


def endpoint_id(conninfo: str) -> str:
    """連線字串主機名稱的第一段，去掉 `-pooler`（Neon 的端點 ID，例如 ep-xxx-123456）。"""
    host = conninfo_to_dict(conninfo).get("host") or ""
    return host.split(".")[0].removesuffix("-pooler")


def check_confirm(conninfo: str, confirm: str | None, dry_run: bool) -> None:
    if dry_run:
        if confirm:
            raise UsageError("--dry-run 與 --confirm 只能擇一")
        return
    expected = endpoint_id(conninfo)
    if not confirm:
        raise UsageError(
            "會刪除資料並提交，必須加上確認參數 --confirm <端點 ID>（先用 --dry-run 試跑會印出）"
        )
    if confirm != expected:
        raise UsageError(f"--confirm 的值和設定檔的端點 ID 不同（應為 {expected}）")


def run_label(path: Path) -> str:
    return path.name.lstrip(".").replace(".", "-") or "env"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="public branch 的整理（藍圖 3.0.40）")
    parser.add_argument("--env-file", help="public branch 的設定檔（例如 .env.public；必填）")
    parser.add_argument("--dry-run", action="store_true", help="整理並驗收後整個回滾")
    parser.add_argument("--confirm", help="提交時必填：public branch 的端點 ID")
    parser.add_argument("--grades-dir", help="成績表單 CSV 的目錄（預設為 data/grades）")
    parser.add_argument(
        "--nol-cache-dir", help="課程網查詢結果的快取目錄（預設為 data/cache/nol；只讀，不連網）"
    )
    args = parser.parse_args(argv)

    try:
        conninfo, path = public_target(args.env_file)
        check_confirm(conninfo, args.confirm, args.dry_run)
    except UsageError as exc:
        print(f"拒絕執行：{exc}", file=sys.stderr)
        return 2

    from etl.cli import CACHE_DIR, GRADES_DIR, OUTPUT_DIR
    from etl.fetch import Fetcher, FetchError
    from etl.grades import read_forms
    from etl.nol import NolClient
    from etl.public_branch import ANALYZE_TABLES, run

    mongo_db = file_only_settings(path).mongodb_db
    if mongo_db != PUBLIC_MONGODB_DB:
        print(
            f"注意：{path.name} 的 MONGODB_DB 是 {mongo_db}，公開網站應使用 {PUBLIC_MONGODB_DB}"
            "（這個腳本不碰 MongoDB，只提醒）"
        )

    directory = Path(args.grades_dir) if args.grades_dir else GRADES_DIR
    rows = read_forms(directory) if directory.is_dir() else []
    if not rows:
        print(f"拒絕執行：{directory} 沒有成績表單的 CSV", file=sys.stderr)
        return 2
    # 課程網的查詢只讀快取（3.0.40）；快取沒有的頁面丟出 FetchError，整個回滾
    cache_dir = Path(args.nol_cache_dir) if args.nol_cache_dir else CACHE_DIR / "nol"
    nol = NolClient(Fetcher(offline=True), cache_dir)
    try:
        departments, programs = nol.departments(), nol.programs()
    except FetchError as exc:
        print(f"拒絕執行：{exc}", file=sys.stderr)
        return 2

    print(f"設定檔：{path.name}；端點 ID：{endpoint_id(conninfo)}；")
    print("模式：試跑（結束時回滾）" if args.dry_run else "模式：驗收通過就提交")
    step = "連線"
    try:
        with psycopg.connect(conninfo, connect_timeout=20) as conn:
            step = "健康檢查"
            conn.execute("SELECT 1").fetchone()
            conn.rollback()
            step = "整理與驗收（同一個交易）"
            result = run(
                conn,
                rows,
                commit=not args.dry_run,
                by_teacher=nol.teacher_offerings,
                by_course=nol.course_offerings,
                departments=departments,
                programs=programs,
            )
            if result.committed:
                step = "更新統計資訊（ANALYZE；資料已提交）"
                conn.autocommit = True
                for table in ANALYZE_TABLES:
                    conn.execute(f"ANALYZE {table}")
    except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
        print(f"連線錯誤（{step}）：{type(exc).__name__}：{exc}", file=sys.stderr)
        print("交易沒有提交的部分都已回滾；確認連線後重跑即可。", file=sys.stderr)
        return 3
    except FetchError as exc:
        print(f"失敗（{step}）：{exc}；已回滾。", file=sys.stderr)
        return 1

    data = {"env_file": path.name, "endpoint": endpoint_id(conninfo), **result.as_dict()}
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTPUT_DIR / f"public_branch_{run_label(path)}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    print(f"已寫入 {out.relative_to(REPO_ROOT)}")
    if not result.passed:
        print("驗收不通過，已整個回滾：", file=sys.stderr)
        for failure in result.failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    if result.committed:
        print("驗收全部通過，已提交。")
    else:
        print(f"試跑的驗收全部通過，已回滾。提交時加上 --confirm {endpoint_id(conninfo)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
