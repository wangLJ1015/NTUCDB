"""寫入真的 MongoDB（MONGODB_TEST_DB）：集合設定、索引，以及後端寫入的文件符合 validator。

每次執行用名稱隨機的三個集合，結束時刪除，多人同時跑測試也不會互相影響。這裡讀回文件只是
確認寫入結果（H-03 允許測試讀取），不重做查詢清單的功能。
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.behavior import (
    COLLECTIONS,
    COURSE_VIEW_EVENTS,
    INDEXES,
    INTERACTION_EVENTS,
    SCHEMAS,
    SEARCH_EVENTS,
    MongoBehaviorSink,
    MongoEventWriter,
)
from app.config import Settings
from tests.test_behavior import probe_app

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import mongotools  # noqa: E402


@pytest.fixture(scope="module")
def mongo(live_settings: Settings) -> Iterator[tuple[Any, dict[str, str]]]:
    assert live_settings.mongodb_uri is not None
    client: MongoClient = MongoClient(
        live_settings.mongodb_uri, serverSelectionTimeoutMS=15000, tz_aware=True
    )
    db = client[live_settings.mongodb_test_db]
    suffix = secrets.token_hex(4)
    names = {name: f"p6_test_{name}_{suffix}" for name in COLLECTIONS}
    try:
        mongotools.setup_collections(db, names)
        yield db, names
    finally:
        for actual in names.values():
            db.drop_collection(actual)
        client.close()


def test_collections_have_validator_and_indexes(mongo) -> None:
    db, names = mongo
    # 重複執行不出錯（collMod）
    assert any("更新 validator" in line for line in mongotools.setup_collections(db, names))
    for collection in COLLECTIONS:
        [info] = db.list_collections(filter={"name": names[collection]})
        options = info["options"]
        assert options["validator"] == {"$jsonSchema": SCHEMAS[collection]}
        assert options["validationAction"] == "warn"
        indexes = db[names[collection]].index_information()
        for name, keys in INDEXES[collection]:
            assert indexes[name]["key"] == keys


def test_backend_writes_documents_that_pass_the_validator(mongo, live_settings) -> None:
    db, names = mongo
    writer = MongoEventWriter(
        live_settings.mongodb_uri, live_settings.mongodb_test_db, collections=names, timeout_ms=5000
    )
    sink = MongoBehaviorSink(writer)
    client = TestClient(probe_app(sink))
    event_id = client.get("/api/_probe/search").json()["event_id"]
    client.get("/api/_probe/view", params={"search_event_id": event_id})
    client.get("/api/_probe/interaction")
    assert sink.flush(20)
    sink.close()

    search = db[names[SEARCH_EVENTS]].find_one({"_id": ObjectId(event_id)})
    assert search is not None and search["q_norm"] == "微積分"
    view = db[names[COURSE_VIEW_EVENTS]].find_one({"search_event_id": ObjectId(event_id)})
    assert view is not None and view["visitor_id"] == search["visitor_id"]
    interaction = db[names[INTERACTION_EVENTS]].find_one({})
    assert interaction is not None
    # remark_id 存成 BSON long（bsonType "long"）
    assert db[names[INTERACTION_EVENTS]].count_documents({"remark_id": {"$type": "long"}}) == 1

    # 伺服器端以同一份 $jsonSchema 檢查：寫入的文件全部符合，故意寫錯的文件被找出來
    for collection in COLLECTIONS:
        schema = {"$jsonSchema": SCHEMAS[collection]}
        assert db[names[collection]].count_documents({"$nor": [schema]}) == 0
    db[names[INTERACTION_EVENTS]].insert_one({"event_type": "share"})  # warn：仍會寫入
    schema = {"$jsonSchema": SCHEMAS[INTERACTION_EVENTS]}
    assert db[names[INTERACTION_EVENTS]].count_documents({"$nor": [schema]}) == 1
