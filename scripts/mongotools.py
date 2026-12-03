"""MongoDB 腳本共用（mongo_setup.py、gen_behavior.py、mongo_backup.py、mongo_restore.py）。

集合的 validator 與索引定義在 `backend/app/behavior.py`（nosql_spec.md 第 2、4、5 節），
這裡只負責連線與建立。連線字串只從設定檔讀，不放在命令列、也不印出來。
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from pymongo import MongoClient  # noqa: E402
from pymongo.database import Database  # noqa: E402

from app.behavior import COLLECTIONS, INDEXES, SCHEMAS  # noqa: E402
from app.config import Settings, load_settings, resolve_env_file  # noqa: E402

# 目標 → （MongoDB 資料庫名稱的設定, PostgreSQL direct 端點的設定）
TARGETS = {
    "dev": ("mongodb_db", "database_url_direct"),
    "test": ("mongodb_test_db", "test_database_url_direct"),
}

# Atlas 免費叢集上限 512 MB；超過 350 MB 先減少合成資料再回報（nosql_spec.md 第 6 節）
ATLAS_LIMIT_MB = 512
WARN_MB = 350


class ToolError(Exception):
    """給使用者看的錯誤訊息；不包含連線字串。"""


def configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


@dataclass(frozen=True)
class Target:
    settings: Settings
    env_path: Path
    mongo_uri: str
    db_name: str
    name: str = "dev"

    @property
    def pg_conninfo(self) -> str | None:
        return getattr(self.settings, TARGETS[self.name][1])


def load_target(target: str, env_file: str | None = None) -> Target:
    try:
        path = resolve_env_file(env_file)
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from None
    settings = load_settings(path)
    if not settings.mongodb_uri:
        raise ToolError(f"缺少環境變數 MONGODB_URI，請在 {path.name} 填入（格式見 .env.example）。")
    db_name = getattr(settings, TARGETS[target][0])
    return Target(settings, path, settings.mongodb_uri, db_name, name=target)


def connect(uri: str) -> MongoClient:
    return MongoClient(uri, serverSelectionTimeoutMS=15000, tz_aware=True)


def setup_collections(
    db: Database,
    names: Mapping[str, str] | None = None,
    *,
    indexes: bool = True,
) -> list[str]:
    """建立三個集合（已存在時更新 validator）與第 5 節的索引；可重複執行。

    `names` 把規格的集合名稱對應到實際名稱（測試用隨機名稱）。回傳做了什麼。
    """
    names = dict(names or {})
    existing = set(db.list_collection_names())
    done: list[str] = []
    for collection in COLLECTIONS:
        actual = names.get(collection, collection)
        options: dict[str, Any] = {
            "validator": {"$jsonSchema": SCHEMAS[collection]},
            "validationLevel": "strict",
            "validationAction": "warn",
        }
        if actual in existing:
            db.command("collMod", actual, **options)
            done.append(f"{actual}：更新 validator")
        else:
            db.create_collection(actual, **options)
            done.append(f"{actual}：建立集合與 validator")
        if indexes:
            done.extend(create_indexes(db, collection, actual))
    return done


def create_indexes(db: Database, collection: str, actual: str | None = None) -> list[str]:
    actual = actual or collection
    done = []
    for name, keys in INDEXES[collection]:
        db[actual].create_index(keys, name=name)
        done.append(f"{actual}：索引 {name}")
    return done


def size_report(db: Database, names: Mapping[str, str] | None = None) -> dict[str, Any]:
    """各集合的筆數與大小（MB），以及整個叢集所有資料庫的儲存量。"""
    names = dict(names or {})
    report: dict[str, Any] = {"collections": {}}
    for collection in COLLECTIONS:
        actual = names.get(collection, collection)
        stats = db.command("collStats", actual)
        report["collections"][actual] = {
            "count": stats.get("count", 0),
            "data_mb": round(stats.get("size", 0) / 2**20, 1),
            "storage_mb": round(stats.get("storageSize", 0) / 2**20, 1),
            "index_mb": round(stats.get("totalIndexSize", 0) / 2**20, 1),
            "avg_doc_bytes": round(stats.get("avgObjSize", 0)),
        }
    stats = db.command("dbStats")
    report["database_mb"] = {
        "data": round(stats.get("dataSize", 0) / 2**20, 1),
        "storage": round(stats.get("storageSize", 0) / 2**20, 1),
        "index": round(stats.get("indexSize", 0) / 2**20, 1),
    }
    cluster = 0.0
    for name in db.client.list_database_names():
        if name in {"admin", "local", "config"}:
            continue
        s = db.client[name].command("dbStats")
        cluster += s.get("storageSize", 0) + s.get("indexSize", 0)
    report["cluster_storage_mb"] = round(cluster / 2**20, 1)
    return report


# --------------------------------------------------------------------------
# mongodump／mongorestore（MongoDB Database Tools）
# --------------------------------------------------------------------------


def find_tool(name: str) -> str:
    """在 MONGO_TOOLS_BIN（若有設定）與 PATH 中找 mongodump、mongorestore。"""
    tools_bin = os.environ.get("MONGO_TOOLS_BIN")
    path = shutil.which(name, path=tools_bin) if tools_bin else None
    path = path or shutil.which(name)
    if path is None:
        raise ToolError(
            f"找不到 {name}。請安裝 MongoDB Database Tools（100.3 版以上），並加入 PATH，"
            "或把 MONGO_TOOLS_BIN 設為它所在的目錄。"
        )
    return path


def config_text(uri: str) -> str:
    """`--config` 的 YAML：連線字串放在檔案裡，不出現在命令列（其他程序看得到命令列）。"""
    return f"uri: {json.dumps(uri)}\n"


@contextlib.contextmanager
def private_config(uri: str) -> Iterator[Path]:
    """只有自己讀得到的暫存設定檔，用完即刪。"""
    directory = Path(tempfile.mkdtemp(prefix="ntucdb-mongo-"))
    path = directory / "tools.yaml"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(config_text(uri))
        yield path
    finally:
        path.unlink(missing_ok=True)
        directory.rmdir()
