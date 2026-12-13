#!/usr/bin/env python3
"""繳交用的資料庫備份（藍圖 P12）：產生 backups/ 的兩個檔案，並核對還原後的筆數。

用法（在專案根目錄）：

    # 由 production 產生 backups/ntucdb_pg.sql.gz、backups/ntucdb_mongo.archive.gz 與 manifest.json
    uv run --project backend python scripts/submission_backup.py create --env-file .env.prod

    # 還原後核對：比對 .env 指向的資料庫（例如 Docker Compose 還原的本機資料庫）與 manifest
    uv run --project backend python scripts/submission_backup.py verify

create 的步驟：

1. `pg_dump`（scripts/backup.py，純文字、不含擁有者與權限）到暫存檔，再逐行寫成 gzip。
   寫入時遮蔽 `app_user` 的兩個欄位（藍圖 3.0.35；repo 會公開）：
   * `password_hash` 不是 `!` 的一律換成 `!`（和種子、合成資料相同，bcrypt 的雜湊以 `$2`
     開頭，所以任何密碼都比對不上）。還原後以 scripts/set_password.py 設定 Admin 的密碼。
   * `email` 不是 `<username>@ntucdb.invalid` 的一律換成這個值。合成資料本來就是這個格式，
     所以實際改到的是合成資料以外的帳號（包括 admin1、admin2）。
   只改這兩欄，筆數不變。各表的筆數直接由備份檔中 COPY 區塊的列數算出。
   另外刪掉 Neon 匯出的欄位設定 `ALTER TABLE ONLY … ALTER COLUMN … SET (pg_attver=…);`：
   這是 Neon 自己的設定，`postgres:18.7` 映像檔接受，但 18.6 以前的 PostgreSQL 不認得，
   以單一交易還原時整個停下來。刪掉不影響結構與資料，助教用任何版本的 psql 都能還原。
   `--original-dir` 另外保留一份未遮蔽的備份（純文字 SQL 與同一份 MongoDB 封存檔），作為
   production 的災難復原用；這個目錄必須不進版控（例如 wangLJ1015 本機的 data/backups/）。
2. `mongodump --archive --gzip`（scripts/mongo_backup.py）。本機沒有 MongoDB Database Tools 時，
   改用 compose.yaml 同一個 mongo 映像檔中的 mongodump（Docker）；連線字串一樣寫在只有自己
   讀得到的暫存設定檔，不出現在命令列。dump 前後各數一次各集合的筆數，兩次相同才寫入
   manifest（後端仍在記錄事件時兩次會不同，此時停下來重跑）。
3. manifest.json：時間、來源、PostgreSQL 版本、各表與各集合的筆數、清除的密碼數、檔案的
   SHA-256 與大小。backups/README.md 依這份 manifest 撰寫。

只讀來源資料庫，不寫入（pg_dump、mongodump 與 count）。
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mongo_backup
import mongotools

import backup
import pgtools

REPO_ROOT = pgtools.REPO_ROOT
BACKUP_DIR = REPO_ROOT / "backups"
PG_FILE = "ntucdb_pg.sql.gz"
MONGO_FILE = "ntucdb_mongo.archive.gz"
MANIFEST = "manifest.json"
# compose.yaml 的 mongo 服務用同一個映像檔（測試核對兩者一致）
MONGO_IMAGE = "mongo:8.0.20"
REDACTED = "!"
EMAIL_DOMAIN = "@ntucdb.invalid"

COPY_RE = re.compile(r"^COPY public\.(\w+) \((.*)\) FROM stdin;$")
# Neon 匯出的欄位設定，vanilla PostgreSQL（18.6 以前）不認得
NEON_OPTION_RE = re.compile(
    r"^ALTER TABLE ONLY public\.\S+ ALTER COLUMN \S+ SET \(pg_attver=\d+\);$"
)


class BackupError(Exception):
    """給使用者看的錯誤訊息；不包含連線字串。"""


# ---------------------------------------------------------------------------
# PostgreSQL：清除密碼雜湊並計算筆數（純函式，有單元測試）
# ---------------------------------------------------------------------------


def redact_dump(lines: Iterable[str]) -> Iterator[str | dict[str, Any]]:
    """逐行處理 pg_dump 的純文字輸出。產生處理後的每一行，最後產生一個統計 dict：
    {"tables": {表: 列數}, "redacted_passwords": n, "redacted_emails": n,
    "dropped_neon_options": n}。"""
    counts: dict[str, int] = {}
    redacted = 0
    redacted_emails = 0
    dropped = 0
    table: str | None = None
    hash_index: int | None = None
    user_index = email_index = 0
    for line in lines:
        content = line.rstrip("\r\n")
        if table is None:
            if NEON_OPTION_RE.match(content):
                dropped += 1
                continue
            if "pg_attver" in content:
                raise BackupError(f"無法處理的 Neon 欄位設定：{content[:120]}")
            match = COPY_RE.match(content)
            if match:
                table = match.group(1)
                columns = [c.strip().strip('"') for c in match.group(2).split(",")]
                hash_index = columns.index("password_hash") if table == "app_user" else None
                if table == "app_user":
                    user_index = columns.index("username")
                    email_index = columns.index("email")
                counts[table] = 0
            yield line
            continue
        if content == "\\.":
            table = None
            hash_index = None
            yield line
            continue
        counts[table] += 1
        if hash_index is not None:
            ending = line[len(content) :]
            fields = content.split("\t")
            if fields[hash_index] not in (REDACTED, "\\N"):
                fields[hash_index] = REDACTED
                redacted += 1
            email = f"{fields[user_index]}{EMAIL_DOMAIN}"
            if fields[email_index] != email:
                fields[email_index] = email
                redacted_emails += 1
            line = "\t".join(fields) + ending
        yield line
    if table is not None:
        raise BackupError(f"備份檔在 {table} 的 COPY 區塊中途結束")
    yield {
        "tables": counts,
        "redacted_passwords": redacted,
        "redacted_emails": redacted_emails,
        "dropped_neon_options": dropped,
    }


def write_redacted_gzip(source: Path, output: Path) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    with (
        source.open("r", encoding="utf-8", newline="") as src,
        output.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as dst,
    ):
        for item in redact_dump(src):
            if isinstance(item, dict):
                stats = item
            else:
                dst.write(item.encode("utf-8"))
    return stats


def dump_versions(source: Path) -> dict[str, str]:
    versions = {}
    with source.open("r", encoding="utf-8") as src:
        for _, line in zip(range(20), src, strict=False):
            for key, label in (
                ("server", "Dumped from database version"),
                ("pg_dump", "Dumped by pg_dump version"),
            ):
                if line.startswith(f"-- {label} "):
                    versions[key] = line.split(label, 1)[1].strip()
    return versions


# ---------------------------------------------------------------------------
# MongoDB
# ---------------------------------------------------------------------------


def docker_mongodump_command(config_dir: Path, output: Path, db_name: str) -> list[str]:
    return [
        "docker", "run", "--rm",
        "-v", f"{config_dir.resolve()}:/cfg:ro",
        "-v", f"{output.parent.resolve()}:/out",
        MONGO_IMAGE,
        "mongodump", "--config=/cfg/tools.yaml", f"--db={db_name}",
        f"--archive=/out/{output.name}", "--gzip",
    ]  # fmt: skip


def mongo_dump(output: Path, env_file: str | None) -> str:
    """回傳使用的方式。本機有 mongodump 時用 scripts/mongo_backup.py，否則用 Docker。"""
    try:
        mongotools.find_tool("mongodump")
    except mongotools.ToolError:
        pass
    else:
        mongo_backup.backup(output, env_file)
        return "mongodump（本機）"
    target = mongotools.load_target("dev", env_file)
    if shutil.which("docker") is None:
        raise BackupError("找不到 mongodump，也找不到 docker；請安裝 MongoDB Database Tools")
    with mongotools.private_config(target.mongo_uri) as config:
        result = subprocess.run(
            docker_mongodump_command(config.parent, output, target.db_name),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    if result.returncode != 0 or not output.exists():
        output.unlink(missing_ok=True)
        raise BackupError(
            f"mongodump（Docker）失敗（結束碼 {result.returncode}）：\n{result.stderr}"
        )
    return f"mongodump（Docker {MONGO_IMAGE}）"


def mongo_counts(env_file: str | None) -> dict[str, int]:
    from pymongo.errors import PyMongoError

    from app.behavior import COLLECTIONS

    target = mongotools.load_target("dev", env_file)
    client = mongotools.connect(target.mongo_uri)
    try:
        db = client[target.db_name]
        return {name: db[name].count_documents({}) for name in sorted(COLLECTIONS)}
    except PyMongoError as exc:
        raise BackupError(f"無法讀取 MongoDB（{type(exc).__name__}）") from None
    finally:
        client.close()


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_info(path: Path) -> dict[str, Any]:
    return {"file": path.name, "bytes": path.stat().st_size, "sha256": sha256(path)}


def is_versioned_location(path: Path) -> bool:
    """path 在這個 repo 裡、而且沒有被 .gitignore 忽略時為 True（不在 repo 裡為 False）。"""
    probe = path / "ntucdb_probe.sql"
    try:
        relative = probe.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return False
    result = subprocess.run(
        ["git", "check-ignore", "-q", relative.as_posix()],
        cwd=REPO_ROOT,
        capture_output=True,
        check=False,
    )
    return result.returncode != 0


def cmd_create(args: argparse.Namespace) -> int:
    if not args.env_file:
        raise BackupError("請以 --env-file 指定來源的設定檔，例如 --env-file .env.prod")
    original_dir = Path(args.original_dir).resolve() if args.original_dir else None
    if original_dir is not None and is_versioned_location(original_dir):
        raise BackupError(f"{original_dir} 會進版控；未遮蔽的備份只能放在不進版控的目錄")
    BACKUP_DIR.mkdir(exist_ok=True)
    pg_out, mongo_out = BACKUP_DIR / PG_FILE, BACKUP_DIR / MONGO_FILE
    existing = [p.name for p in (pg_out, mongo_out) if p.exists()]
    if existing and not args.replace:
        raise BackupError("backups/ 已有 " + "、".join(existing) + "；要換成新的備份時加 --replace")
    started = datetime.now(UTC)
    with tempfile.TemporaryDirectory(prefix="ntucdb-submission-") as tmp:
        tmp_dir = Path(tmp)
        plain = backup.backup("dev", tmp_dir / "dump.sql", args.env_file)
        print("pg_dump 完成，清除密碼雜湊並壓縮…", flush=True)
        versions = dump_versions(plain)
        tmp_pg = tmp_dir / PG_FILE
        stats = write_redacted_gzip(plain, tmp_pg)
        if "app_user" not in stats["tables"]:
            raise BackupError("備份中沒有 app_user 的資料，無法確認已遮蔽帳號資料")
        before = mongo_counts(args.env_file)
        tmp_mongo = tmp_dir / MONGO_FILE
        how = mongo_dump(tmp_mongo, args.env_file)
        after = mongo_counts(args.env_file)
        if before != after:
            raise BackupError(
                f"mongodump 期間集合的筆數有變動（{before} → {after}）；請停止後端的寫入後重跑"
            )
        originals = []
        if original_dir is not None:
            stamp = started.strftime("%Y%m%dT%H%M%SZ")
            original_dir.mkdir(parents=True, exist_ok=True)
            for src, name in (
                (plain, f"ntucdb_pg_unredacted_{stamp}.sql"),
                (tmp_mongo, f"ntucdb_mongo_{stamp}.archive.gz"),
            ):
                shutil.copyfile(src, original_dir / name)
                originals.append(str(original_dir / name))
        shutil.move(tmp_pg, pg_out)
        shutil.move(tmp_mongo, mongo_out)
    manifest = {
        "created_at": started.isoformat(timespec="seconds"),
        "source_env_file": Path(args.env_file).name,
        "postgres": {
            **file_info(pg_out),
            "server_version": versions.get("server"),
            "pg_dump_version": versions.get("pg_dump"),
            "tables": stats["tables"],
            "redacted_passwords": stats["redacted_passwords"],
            "redacted_emails": stats["redacted_emails"],
            "dropped_neon_options": stats["dropped_neon_options"],
        },
        "mongodb": {
            **file_info(mongo_out),
            "tool": how,
            "database": mongotools.load_target("dev", args.env_file).db_name,
            "collections": after,
        },
    }
    (BACKUP_DIR / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    for path in originals:
        print(f"未遮蔽的備份（不進版控，災難復原用）：{path}")
    return 0


def restored_counts(env_file: str | None) -> tuple[dict[str, int], dict[str, int]]:
    """還原後的筆數：只數 manifest 列出的表與集合（count(*)，不重做任何查詢檔的功能）。"""
    import psycopg
    from psycopg import sql

    conninfo = pgtools.target_conninfo("dev", env_file)
    manifest = load_manifest()
    tables = {}
    with psycopg.connect(conninfo, connect_timeout=15) as conn:
        for table in manifest["postgres"]["tables"]:
            query = sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table))
            tables[table] = conn.execute(query).fetchone()[0]
    return tables, mongo_counts(env_file)


def load_manifest() -> dict[str, Any]:
    path = BACKUP_DIR / MANIFEST
    if not path.exists():
        raise BackupError("找不到 backups/manifest.json")
    return json.loads(path.read_text(encoding="utf-8"))


def compare(expected: dict[str, int], actual: dict[str, int]) -> list[str]:
    problems = []
    for name in sorted(set(expected) | set(actual)):
        if expected.get(name) != actual.get(name):
            problems.append(f"{name}：備份 {expected.get(name)}，還原後 {actual.get(name)}")
    return problems


def cmd_verify(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    problems = []
    for key in ("postgres", "mongodb"):
        info = manifest[key]
        path = BACKUP_DIR / info["file"]
        if not path.exists() or sha256(path) != info["sha256"]:
            problems.append(f"{info['file']}：檔案不存在或 SHA-256 與 manifest 不同")
    tables, collections = restored_counts(args.env_file)
    problems += compare(manifest["postgres"]["tables"], tables)
    problems += compare(manifest["mongodb"]["collections"], collections)
    print("| 表或集合 | 備份 | 還原後 |")
    print("|---|---:|---:|")
    for name, count in manifest["postgres"]["tables"].items():
        print(f"| `{name}` | {count:,} | {tables.get(name, 0):,} |")
    for name, count in manifest["mongodb"]["collections"].items():
        print(f"| MongoDB `{name}` | {count:,} | {collections.get(name, 0):,} |")
    if problems:
        print("\n不一致：\n" + "\n".join(f"- {p}" for p in problems), file=sys.stderr)
        return 1
    print(
        f"\n一致：{len(tables)} 張表、{len(collections)} 個集合的筆數都和備份相同，SHA-256 相符。"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    pgtools.configure_output()
    parser = argparse.ArgumentParser(description="繳交用的資料庫備份（backups/）")
    parser.add_argument("command", choices=("create", "verify"))
    parser.add_argument(
        "--env-file", help="create：來源（例如 .env.prod）；verify：還原的對象（預設 .env）"
    )
    parser.add_argument("--replace", action="store_true", help="create：取代 backups/ 中既有的備份")
    parser.add_argument(
        "--original-dir",
        help="create：另外保留未遮蔽的備份的目錄（必須不進版控，例如 data/backups）",
    )
    args = parser.parse_args(argv)
    try:
        return cmd_create(args) if args.command == "create" else cmd_verify(args)
    except (BackupError, pgtools.ToolError, mongotools.ToolError) as exc:
        print(f"失敗：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
