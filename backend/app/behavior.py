"""行為紀錄：搜尋、課程瀏覽、按讚與收藏事件寫入 MongoDB（nosql_spec.md，藍圖 P6）。

API 在規格指定的時機呼叫 `BehaviorSink`：搜尋與瀏覽在產生回應時，按讚與收藏在交易提交後、
而且真的新增或刪除了一列時（R-03、T-01）。`MongoBehaviorSink` 只在請求的執行緒中組出文件，
驗證與寫入交給背景執行緒，不延遲回應（nosql_spec.md 第 4 節）。連線失敗、逾時或寫入錯誤只
記錄到日誌，不重試、不回錯誤給前端。

本模組只新增文件（`insert_one`），不讀取 MongoDB（H-03）。集合的 `$jsonSchema` validator
與索引定義也放在這裡，由 `scripts/mongo_setup.py` 建立，後端寫入前以同一份定義檢查。
"""

from __future__ import annotations

import logging
import queue
import re
import threading
import unicodedata
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from bson import ObjectId
from bson.int64 import Int64
from fastapi import Request, Response
from pymongo import MongoClient
from pymongo.write_concern import WriteConcern

from app.auth import SESSION_COOKIE
from app.security import TokenError

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

SEARCH_EVENTS = "search_events"
COURSE_VIEW_EVENTS = "course_view_events"
INTERACTION_EVENTS = "interaction_events"
COLLECTIONS = (SEARCH_EVENTS, COURSE_VIEW_EVENTS, INTERACTION_EVENTS)

# 第 3 節：匿名訪客識別碼
VISITOR_COOKIE = "ntucdb_vid"
VISITOR_COOKIE_PATH = "/api"
VISITOR_MAX_AGE = 180 * 24 * 3600
_UUID4_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

# 第 4 節：連線失敗、逾時（500 ms）只記錄到日誌
WRITE_TIMEOUT_MS = 500
QUEUE_SIZE = 10_000

Q_RAW_MAX = 100
REFERRERS = ("search", "remark", "bookmark", "direct", "other")
INTERACTION_TYPES = ("like", "unlike", "bookmark", "unbookmark")
SORT_FIELDS = (
    "avg_score",
    "quality",
    "coolness",
    "sweetness",
    "substance",
    "remark_count",
    "course_code",
)
SCORE_FILTERS = ("min_quality", "min_coolness", "min_sweetness", "min_substance", "min_avg")

# --------------------------------------------------------------------------
# 集合定義（第 2 節）。`$jsonSchema` 由 scripts/mongo_setup.py 設成 validator
# （validationAction: "warn"）；validate_event 以同一份定義在寫入前檢查。
# --------------------------------------------------------------------------

_INT = ["int", "long"]
_SCORE = {"bsonType": "double", "minimum": 1, "maximum": 5}
_VISITOR = {"bsonType": "string", "pattern": _UUID4_RE.pattern}

_COMMON = {
    "_id": {"bsonType": "objectId"},
    "schema_version": {"bsonType": "int", "enum": [SCHEMA_VERSION]},
    "ts": {"bsonType": "date"},
    "visitor_id": _VISITOR,
    "is_registered": {"bsonType": "bool"},
    # 只有合成資料帶這個欄位；重新產生時只刪除它們（第 2 節，藍圖 3.0.13 P6-5）
    "synthetic": {"bsonType": "bool", "enum": [True]},
}

SCHEMAS: dict[str, dict[str, Any]] = {
    SEARCH_EVENTS: {
        "bsonType": "object",
        "required": [
            "_id",
            "schema_version",
            "ts",
            "visitor_id",
            "is_registered",
            "q_raw",
            "q_norm",
            "filters",
            "sort",
            "result_count",
            "has_more",
            "latency_ms",
        ],
        "additionalProperties": False,
        "properties": {
            **_COMMON,
            "q_raw": {"bsonType": "string", "maxLength": Q_RAW_MAX},
            # NFKC 可能把一個字元展開成多個，所以 q_norm 不限長度。
            "q_norm": {"bsonType": "string"},
            "filters": {
                "bsonType": "object",
                "additionalProperties": False,
                "properties": {
                    "dept_code": {"bsonType": "string", "maxLength": 10},
                    "instructor_id": {"bsonType": _INT},
                    "academic_year": {"bsonType": "int", "minimum": 1, "maximum": 999},
                    "term": {"bsonType": "int", "enum": [1, 2, 3]},
                    "tags": {
                        "bsonType": "array",
                        "maxItems": 10,
                        "items": {"bsonType": "string"},
                    },
                    **{name: _SCORE for name in SCORE_FILTERS},
                },
            },
            "sort": {
                "bsonType": "object",
                "required": ["field", "order"],
                "additionalProperties": False,
                "properties": {
                    "field": {"bsonType": "string", "enum": list(SORT_FIELDS)},
                    "order": {"bsonType": "string", "enum": ["desc", "asc"]},
                },
            },
            "result_count": {"bsonType": "int", "minimum": 0},
            "has_more": {"bsonType": "bool"},
            "latency_ms": {"bsonType": "int", "minimum": 0},
        },
    },
    COURSE_VIEW_EVENTS: {
        "bsonType": "object",
        "required": [
            "_id",
            "schema_version",
            "ts",
            "visitor_id",
            "is_registered",
            "course_code",
            "referrer",
        ],
        "additionalProperties": False,
        "properties": {
            **_COMMON,
            "course_code": {"bsonType": "string", "maxLength": 10},
            "referrer": {"bsonType": "string", "enum": list(REFERRERS)},
            "search_event_id": {"bsonType": "objectId"},
        },
    },
    INTERACTION_EVENTS: {
        "bsonType": "object",
        "required": [
            "_id",
            "schema_version",
            "ts",
            "event_type",
            "visitor_id",
            "is_registered",
            "remark_id",
            "course_code",
        ],
        "additionalProperties": False,
        "properties": {
            **_COMMON,
            "is_registered": {"bsonType": "bool", "enum": [True]},
            "event_type": {"bsonType": "string", "enum": list(INTERACTION_TYPES)},
            "remark_id": {"bsonType": "long", "minimum": 1},
            "course_code": {"bsonType": "string", "maxLength": 10},
        },
    },
}

# 第 5 節：索引（名稱固定，重複執行 scripts/mongo_setup.py 不會重建）
INDEXES: dict[str, list[tuple[str, list[tuple[str, int]]]]] = {
    SEARCH_EVENTS: [
        ("ts_desc", [("ts", -1)]),
        ("q_norm_ts", [("q_norm", 1), ("ts", -1)]),
    ],
    COURSE_VIEW_EVENTS: [
        ("ts_desc", [("ts", -1)]),
        ("course_code_ts", [("course_code", 1), ("ts", -1)]),
    ],
    INTERACTION_EVENTS: [
        ("ts_desc", [("ts", -1)]),
        ("remark_id_ts", [("remark_id", 1), ("ts", -1)]),
    ],
}


# --------------------------------------------------------------------------
# 驗證：$jsonSchema 中用到的關鍵字的 Python 版本
# --------------------------------------------------------------------------

_INT32_MIN, _INT32_MAX = -(2**31), 2**31 - 1


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _matches_bson_type(value: Any, bson_type: str) -> bool:
    """PyMongo 編碼後的 BSON 型態：int 在 32 位元範圍內為 int，Int64 或超出範圍為 long。"""
    if bson_type == "int":
        return _is_int(value) and not isinstance(value, Int64) and _INT32_MIN <= value <= _INT32_MAX
    if bson_type == "long":
        return isinstance(value, Int64) or (
            _is_int(value) and not _INT32_MIN <= value <= _INT32_MAX
        )
    checks: dict[str, Callable[[Any], bool]] = {
        "string": lambda v: isinstance(v, str),
        "bool": lambda v: isinstance(v, bool),
        "double": lambda v: isinstance(v, float),
        "date": lambda v: isinstance(v, datetime),
        "objectId": lambda v: isinstance(v, ObjectId),
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
    }
    return checks[bson_type](value)


def _check(value: Any, schema: Mapping[str, Any], path: str, problems: list[str]) -> None:
    bson_type = schema.get("bsonType")
    if bson_type is not None:
        allowed = [bson_type] if isinstance(bson_type, str) else bson_type
        if not any(_matches_bson_type(value, t) for t in allowed):
            problems.append(f"{path}：型態應為 {'／'.join(allowed)}，實際是 {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path}：{value!r} 不在允許的值 {schema['enum']}")
    if "minimum" in schema and value < schema["minimum"]:
        problems.append(f"{path}：小於 {schema['minimum']}")
    if "maximum" in schema and value > schema["maximum"]:
        problems.append(f"{path}：大於 {schema['maximum']}")
    if "maxLength" in schema and len(value) > schema["maxLength"]:
        problems.append(f"{path}：超過 {schema['maxLength']} 個字元")
    if "pattern" in schema and not re.search(schema["pattern"], value):
        problems.append(f"{path}：格式不符")
    if "maxItems" in schema and len(value) > schema["maxItems"]:
        problems.append(f"{path}：超過 {schema['maxItems']} 個元素")
    if "items" in schema:
        for i, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{i}]", problems)
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                problems.append(f"{path}.{name}：缺少必填欄位")
        for name, item in value.items():
            if name in properties:
                _check(item, properties[name], f"{path}.{name}", problems)
            elif schema.get("additionalProperties") is False:
                problems.append(f"{path}.{name}：規格沒有這個欄位")


def validate_event(collection: str, document: Mapping[str, Any]) -> list[str]:
    """回傳不符合第 2 節的地方；空串列表示通過。"""
    problems: list[str] = []
    _check(dict(document), SCHEMAS[collection], collection, problems)
    return problems


# --------------------------------------------------------------------------
# 欄位的計算
# --------------------------------------------------------------------------

_SPACES_RE = re.compile(r"\s+")


def normalize_query(text: str) -> str:
    """2.1 的 `q_norm`：NFKC、去掉前後空白、連續空白合併為一個、英文轉小寫。"""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _SPACES_RE.sub(" ", normalized).strip()
    return "".join(ch.lower() if ch.isascii() else ch for ch in normalized)


def is_visitor_id(value: str | None) -> bool:
    return value is not None and _UUID4_RE.match(value) is not None


def new_visitor_id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


def _received_at(request: Request) -> datetime:
    """2.1、2.2 的 `ts`：後端收到請求的時間（由 middleware 記下）。"""
    value = getattr(request.state, "received_at", None)
    return value if isinstance(value, datetime) else _now()


def _visitor_id(request: Request) -> str:
    value = getattr(request.state, "visitor_id", None)
    if is_visitor_id(value):
        return value
    cookie = request.cookies.get(VISITOR_COOKIE)
    return cookie if is_visitor_id(cookie) else new_visitor_id()


def _is_registered(request: Request) -> bool:
    """這次請求是否為已登入的使用者。

    端點已經判斷過身分（`app.auth` 的快取）時沿用其結果，停權的帳號也算已登入；沒有判斷過
    時只驗證登入 cookie 的簽章與期限，不為了記錄而多查一次資料庫（不延遲回應）。
    """
    cached = getattr(request.state, "viewer_resolution", None)
    if cached is not None:
        return cached[1] in {"ok", "suspended"}
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return False
    try:
        request.app.state.tokens.decode(token)
    except TokenError:
        return False
    return True


def _filter_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return value


def search_document(request: Request, event_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    q_raw = str(payload.get("q_raw") or "")[:Q_RAW_MAX]
    return {
        "_id": ObjectId(event_id),
        "schema_version": SCHEMA_VERSION,
        "ts": _received_at(request),
        "visitor_id": _visitor_id(request),
        "is_registered": _is_registered(request),
        "q_raw": q_raw,
        "q_norm": normalize_query(q_raw),
        "filters": {
            key: _filter_value(value)
            for key, value in payload.get("filters", {}).items()
            if value is not None
        },
        "sort": dict(payload["sort"]),
        "result_count": int(payload["result_count"]),
        "has_more": bool(payload["has_more"]),
        "latency_ms": int(payload["latency_ms"]),
    }


def course_view_document(request: Request, payload: Mapping[str, Any]) -> dict[str, Any]:
    document: dict[str, Any] = {
        "_id": ObjectId(),
        "schema_version": SCHEMA_VERSION,
        "ts": _received_at(request),
        "visitor_id": _visitor_id(request),
        "is_registered": _is_registered(request),
        "course_code": payload["course_code"],
        "referrer": payload["referrer"],
    }
    if payload.get("search_event_id"):
        document["search_event_id"] = ObjectId(payload["search_event_id"])
    return document


def interaction_document(request: Request, payload: Mapping[str, Any]) -> dict[str, Any]:
    """2.3：交易提交後才呼叫，所以 `ts` 是寫入事件時的時間。

    不存評價種類（nosql_spec.md 2.3，藍圖 3.0.13 P6-1）：需要時以 `remark_id` 對回
    PostgreSQL，評價種類不會變。
    """
    return {
        "_id": ObjectId(),
        "schema_version": SCHEMA_VERSION,
        "ts": _now(),
        "event_type": payload["event_type"],
        "visitor_id": _visitor_id(request),
        "is_registered": True,
        "remark_id": Int64(payload["remark_id"]),
        "course_code": payload["course_code"],
    }


# --------------------------------------------------------------------------
# 訪客識別碼的 middleware 輔助（main.py）
# --------------------------------------------------------------------------


def begin_request(request: Request) -> bool:
    """記下收到請求的時間與訪客識別碼；回傳是否需要發新的 cookie。"""
    request.state.received_at = _now()
    cookie = request.cookies.get(VISITOR_COOKIE)
    if is_visitor_id(cookie):
        request.state.visitor_id = cookie
        return False
    request.state.visitor_id = new_visitor_id()
    return True


def set_visitor_cookie(request: Request, response: Response, *, secure: bool) -> None:
    response.set_cookie(
        VISITOR_COOKIE,
        request.state.visitor_id,
        max_age=VISITOR_MAX_AGE,
        path=VISITOR_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )


# --------------------------------------------------------------------------
# Sink
# --------------------------------------------------------------------------


class BehaviorSink(Protocol):
    def search(self, request: Request, event_id: str, payload: dict[str, Any]) -> None: ...

    def course_view(self, request: Request, payload: dict[str, Any]) -> None: ...

    def interaction(self, request: Request, payload: dict[str, Any]) -> None: ...

    def close(self) -> None: ...


class NullBehaviorSink:
    """沒有設定 MongoDB 時：不記錄。"""

    def search(self, request: Request, event_id: str, payload: dict[str, Any]) -> None:
        return None

    def course_view(self, request: Request, payload: dict[str, Any]) -> None:
        return None

    def interaction(self, request: Request, payload: dict[str, Any]) -> None:
        return None

    def close(self) -> None:
        return None


class EventWriter(Protocol):
    def insert(self, collection: str, document: dict[str, Any]) -> None: ...

    def close(self) -> None: ...


class MongoEventWriter:
    """寫入確認 `w: 1`、不用交易、不重試；連線與寫入逾時 500 ms（第 4 節）。"""

    def __init__(
        self,
        uri: str,
        db_name: str,
        *,
        collections: Mapping[str, str] | None = None,
        timeout_ms: int = WRITE_TIMEOUT_MS,
    ) -> None:
        # MongoClient 建立後在背景連線，第一筆事件通常不必等握手。
        self._client: MongoClient = MongoClient(
            uri,
            serverSelectionTimeoutMS=timeout_ms,
            connectTimeoutMS=timeout_ms,
            socketTimeoutMS=timeout_ms,
            retryWrites=False,
            tz_aware=True,
        )
        self._db = self._client.get_database(db_name, write_concern=WriteConcern(w=1))
        self._names = dict(collections or {})

    def insert(self, collection: str, document: dict[str, Any]) -> None:
        self._db[self._names.get(collection, collection)].insert_one(document)

    def close(self) -> None:
        self._client.close()


_STOP = object()


class MongoBehaviorSink:
    """請求的執行緒只組出文件並放進佇列；背景執行緒驗證後寫入。

    任何錯誤（組文件、佇列已滿、驗證不通過、連線或寫入失敗）都只記到日誌，不影響回應。
    """

    def __init__(self, writer: EventWriter, *, queue_size: int = QUEUE_SIZE) -> None:
        self._writer = writer
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=queue_size)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._closed = False

    # ---- BehaviorSink ----------------------------------------------------

    def search(self, request: Request, event_id: str, payload: dict[str, Any]) -> None:
        self._submit(SEARCH_EVENTS, lambda: search_document(request, event_id, payload))

    def course_view(self, request: Request, payload: dict[str, Any]) -> None:
        self._submit(COURSE_VIEW_EVENTS, lambda: course_view_document(request, payload))

    def interaction(self, request: Request, payload: dict[str, Any]) -> None:
        self._submit(INTERACTION_EVENTS, lambda: interaction_document(request, payload))

    # ---- 背景寫入 --------------------------------------------------------

    def _submit(self, collection: str, build: Callable[[], dict[str, Any]]) -> None:
        try:
            document = build()
        except Exception:
            logger.warning("行為紀錄：無法組出 %s 的文件，略過", collection, exc_info=True)
            return
        if self._closed:
            return
        self._ensure_started()
        try:
            self._queue.put_nowait((collection, document))
        except queue.Full:
            logger.warning("行為紀錄：佇列已滿，略過一筆 %s", collection)

    def _ensure_started(self) -> None:
        if self._thread is not None:
            return
        with self._lock:
            if self._thread is None:
                thread = threading.Thread(target=self._run, name="behavior-writer", daemon=True)
                thread.start()
                self._thread = thread

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is _STOP:
                    return
                collection, document = item
                problems = validate_event(collection, document)
                if problems:
                    logger.warning(
                        "行為紀錄：%s 的文件不符合規格，略過：%s", collection, "；".join(problems)
                    )
                    continue
                try:
                    self._writer.insert(collection, document)
                except Exception as exc:
                    logger.warning("行為紀錄：寫入 %s 失敗，略過：%s", collection, exc)
            finally:
                self._queue.task_done()

    def flush(self, timeout: float = 5.0) -> bool:
        """等佇列清空（測試用）；逾時回傳 False。"""
        if self._thread is None:
            return True
        done = threading.Event()

        def wait() -> None:
            self._queue.join()
            done.set()

        threading.Thread(target=wait, daemon=True).start()
        return done.wait(timeout)

    def close(self, timeout: float = 2.0) -> None:
        """停止接受新事件，最多等 `timeout` 秒把佇列寫完，再關閉連線。"""
        self._closed = True
        thread = self._thread
        if thread is not None:
            try:
                self._queue.put(_STOP, timeout=timeout)
            except queue.Full:
                pass
            thread.join(timeout)
        try:
            self._writer.close()
        except Exception:
            logger.warning("行為紀錄：關閉連線失敗", exc_info=True)
