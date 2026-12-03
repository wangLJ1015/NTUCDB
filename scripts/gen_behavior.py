#!/usr/bin/env python3
"""合成行為資料（nosql_spec.md 第 6 節「合成資料的要求」，藍圖 P6）。

用法（在專案根目錄）：

    uv run --project backend python scripts/gen_behavior.py --dry-run     # 只產生並列出統計
    uv run --project backend python scripts/gen_behavior.py               # 寫入 MONGODB_DB
    uv run --project backend python scripts/gen_behavior.py --replace     # 先刪掉舊的合成資料再寫入
    uv run --project backend python scripts/gen_behavior.py --target test # 測試用的資料庫

資料來源是同一份設定檔的 PostgreSQL（`--target dev` 讀 DATABASE_URL_DIRECT，`--target test`
讀 TEST_DATABASE_URL_DIRECT）：課程、課名、系所、標籤、教師與學期當作搜尋條件與瀏覽對象；
`REMARK_LIKE`、`BOOKMARK` 決定按讚與收藏事件，讓事件與關聯式資料庫一致。這些讀取只取主檔
與互動列，不重做 query_catalog.md 的任何查詢（H-03）。

可重現：同一份關聯式資料、同樣的 `--seed` 與 `--end` 產生同樣的文件（含 `_id`）。
`--end` 預設為今天 00:00（UTC），時間分布在它之前的 `--days` 天。

每筆合成文件都帶 `synthetic: true`（nosql_spec.md 第 2 節，藍圖 3.0.13 P6-5）。集合中已有合成
資料時拒絕寫入；`--replace` 先刪除 `synthetic: true` 的文件再寫入，後端記錄的真實事件不帶這個
欄位，不會被刪除；刪除後集合變空時整個刪除重建，先寫資料、後建索引（P6-6）。

對應到註冊使用者的事件不早於註冊時間，搜尋、瀏覽與取消事件對只用 Active 的帳號（第 6 節）。
寫入前每份文件都以 `app.behavior.validate_event` 檢查，有任何一份不符合
第 2 節就不寫入。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import struct
import sys
import time
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import accumulate
from typing import Any

import mongotools  # 也把 backend/ 加進 sys.path
from bson import ObjectId  # noqa: E402
from bson.int64 import Int64  # noqa: E402

from app.behavior import (  # noqa: E402
    COLLECTIONS,
    COURSE_VIEW_EVENTS,
    INTERACTION_EVENTS,
    SCHEMA_VERSION,
    SEARCH_EVENTS,
    SORT_FIELDS,
    normalize_query,
    validate_event,
)

DEFAULT_SEED = 20261125
SEARCH_LIMIT = 20  # API-10 的預設 limit；result_count 是第一頁筆數
# 臺大學期開始日（約略）。開學前後兩週是加退選期間，事件明顯較多。
SEMESTER_STARTS = (date(2026, 2, 23), date(2026, 9, 7))
SELECTION_DAYS = 14
SELECTION_BOOST = 3.0
# 臺灣時間每小時的相對活躍度：白天多、深夜少。
HOUR_WEIGHTS = (
    6, 3, 1.5, 0.8, 0.5, 0.5, 1, 2, 4, 6, 7, 7,
    8, 8, 8, 8, 8, 7, 7, 8, 9, 10, 10, 9,
)  # fmt: skip
TAIPEI = timedelta(hours=8)

# 查無結果的關鍵字：英文俗稱、縮寫與舊稱。寫入前會確認不出現在任何課名中。
ALIAS_TERMS = (
    "calculus", "linear algebra", "algorithm", "data structure", "machine learning",
    "deep learning", "dsa", "ml", "os", "ntu cool", "pe", "general physics",
    "普物實驗課", "大一英文", "大二體育", "大學國文", "軍訓", "服務學習二", "計概實習",
    "線性代數導論", "資料結構概論", "演算法導讀", "經濟學概要", "會計學概要", "微積分甲上",
    "普通化學丙上", "法學緒論甲", "心理學導讀", "社會學概要", "通識涼課", "營養學分",
    "期中考考古題", "教授很甜", "不點名", "電機導論", "資工導論", "財金導論",
)  # fmt: skip
# 課名的舊稱：常見詞換成另一種說法。
RENAMES = (
    ("概論", "導論"), ("導論", "概論"), ("原理", "概論"), ("（一）", "一"), ("（二）", "二"),
    ("上", "（上）"), ("下", "（下）"), ("學", "學概要"), ("實驗", "實習"), ("專題", "專討"),
)  # fmt: skip
SIMILAR_CHARS = "學論理概程計導化物經濟法管工電資"


# --------------------------------------------------------------------------
# 資料來源
# --------------------------------------------------------------------------


@dataclass
class Course:
    code: str
    name: str
    dept_code: str
    merged_into: str | None = None
    status: str = "Active"
    old_names: list[str] = field(default_factory=list)


@dataclass
class Remark:
    remark_id: int
    published_at: datetime
    status: str
    course_code: str


@dataclass
class Source:
    courses: list[Course]
    dept_names: dict[str, str]
    tags: list[str]
    instructor_ids: list[int]
    terms: list[tuple[int, int]]  # 由新到舊
    user_ids: list[int]  # 帳號狀態為 Active 的使用者
    remarks: dict[int, Remark]
    likes: list[tuple[int, int, datetime]]  # (user_id, remark_id, created_at)
    bookmarks: list[tuple[int, int, datetime]]
    registered_at: dict[int, datetime] = field(default_factory=dict)  # 所有使用者的註冊時間


SOURCE_SQL = {
    "courses": """
        SELECT c.course_code, c.course_name, c.dept_code, c.merged_into, c.status,
               coalesce(array_agg(DISTINCT t.course_name ORDER BY t.course_name)
                        FILTER (WHERE t.course_name <> c.course_name), '{}') AS old_names
        FROM course AS c
        LEFT JOIN course_term AS t ON t.course_code = c.course_code
        GROUP BY c.course_code
        ORDER BY c.course_code
    """,
    "departments": "SELECT dept_code, dept_name FROM department WHERE status = 'Active' "
    "ORDER BY dept_code",
    "tags": "SELECT DISTINCT tag FROM remark_tag ORDER BY tag",
    "instructors": "SELECT DISTINCT instructor_id FROM offering_instructor ORDER BY 1",
    "terms": "SELECT DISTINCT academic_year, term FROM course_offering ORDER BY 1 DESC, 2 DESC",
    "users": "SELECT user_id, account_status, created_at FROM app_user "
    "WHERE username <> 'system' ORDER BY user_id",
    "remarks": """
        SELECT r.remark_id, r.published_at, r.status, o.course_code
        FROM remark AS r
        JOIN course_offering AS o ON o.offering_id = r.offering_id
        WHERE r.published_at IS NOT NULL
        ORDER BY r.remark_id
    """,
    "likes": "SELECT user_id, remark_id, created_at FROM remark_like ORDER BY user_id, remark_id",
    "bookmarks": "SELECT user_id, remark_id, created_at FROM bookmark ORDER BY user_id, remark_id",
}


def load_source(conninfo: str) -> Source:
    import psycopg

    with psycopg.connect(conninfo, connect_timeout=20) as conn:

        def rows(name: str) -> list[tuple[Any, ...]]:
            return conn.execute(SOURCE_SQL[name]).fetchall()

        users = rows("users")
        return Source(
            courses=[
                Course(code, name, dept, merged, status, list(old))
                for code, name, dept, merged, status, old in rows("courses")
            ],
            dept_names=dict(rows("departments")),
            tags=[r[0] for r in rows("tags")],
            instructor_ids=[r[0] for r in rows("instructors")],
            terms=[(y, t) for y, t in rows("terms")],
            user_ids=[uid for uid, status, _ in users if status == "Active"],
            remarks={
                rid: Remark(rid, published, status, code)
                for rid, published, status, code in rows("remarks")
            },
            likes=[tuple(r) for r in rows("likes")],
            bookmarks=[tuple(r) for r in rows("bookmarks")],
            registered_at={uid: created for uid, _, created in users},
        )


# --------------------------------------------------------------------------
# 產生
# --------------------------------------------------------------------------


@dataclass
class Config:
    end: datetime
    seed: int = DEFAULT_SEED
    days: int = 120
    searches: int = 200_000
    views: int = 300_000
    visitors: int = 20_000
    zero_share: float = 0.035  # 從查無結果的詞中抽的比例（另有篩選條件造成的零結果）
    empty_query_share: float = 0.12
    cancel_share: float = 0.10  # 按讚後取消的事件對，相對於現存列數
    semester_starts: Sequence[date] = SEMESTER_STARTS

    @property
    def start(self) -> datetime:
        return self.end - timedelta(days=self.days)


@dataclass
class Generated:
    searches: list[dict[str, Any]]
    views: list[dict[str, Any]]
    interactions: list[dict[str, Any]]

    def by_collection(self) -> dict[str, list[dict[str, Any]]]:
        return {
            SEARCH_EVENTS: self.searches,
            COURSE_VIEW_EVENTS: self.views,
            INTERACTION_EVENTS: self.interactions,
        }


def visitor_for_user(user_id: int) -> str:
    """使用者對應到固定的識別碼（UUID v4 格式，由 user_id 的雜湊決定）。"""
    digest = hashlib.sha256(f"ntucdb-synthetic-visitor:{user_id}".encode()).digest()[:16]
    return str(uuid.UUID(bytes=digest, version=4))


def _ms(ts: datetime) -> datetime:
    """MongoDB 的日期只到毫秒。"""
    return ts.replace(microsecond=ts.microsecond // 1000 * 1000)


def _uniform_time(rng: random.Random, low: datetime, high: datetime) -> datetime:
    return _ms(low + (high - low) * rng.random())


class Weighted:
    """依權重抽樣（累積權重，抽很多次時比 random.choices 每次重算快）。"""

    def __init__(self, items: Sequence[Any], weights: Iterable[float]) -> None:
        self.items = list(items)
        self.cum = list(accumulate(weights))
        if not self.items:
            raise ValueError("沒有可抽樣的項目")

    def pick(self, rng: random.Random) -> Any:
        return rng.choices(self.items, cum_weights=self.cum)[0]

    def sample(self, rng: random.Random, k: int) -> list[Any]:
        return rng.choices(self.items, cum_weights=self.cum, k=k)


def zipf(rng: random.Random, items: Sequence[Any], s: float) -> Weighted:
    """冪律：打亂順序後，第 i 名的權重為 1 / i^s。"""
    shuffled = list(items)
    rng.shuffle(shuffled)
    return Weighted(shuffled, (1 / (i + 1) ** s for i in range(len(shuffled))))


class TimeSampler:
    """近 `days` 天：白天多、深夜少，學期初兩週（加退選）明顯較多。"""

    def __init__(self, config: Config) -> None:
        slots: list[datetime] = []
        weights: list[float] = []
        for hour in range(config.days * 24):
            slot = config.start + timedelta(hours=hour)
            local = slot + TAIPEI
            weight = HOUR_WEIGHTS[local.hour]
            if local.weekday() >= 5:
                weight *= 0.8
            if any(
                s <= local.date() < s + timedelta(days=SELECTION_DAYS)
                for s in config.semester_starts
            ):
                weight *= SELECTION_BOOST
            slots.append(slot)
            weights.append(weight)
        self._slots = Weighted(slots, weights)

    def sample(self, rng: random.Random, k: int) -> list[datetime]:
        return [
            _ms(slot + timedelta(seconds=rng.random() * 3600))
            for slot in self._slots.sample(rng, k)
        ]


def object_id(rng: random.Random, ts: datetime) -> ObjectId:
    """時間部分等於事件時間，其餘 8 bytes 由亂數產生（可重現）。"""
    return ObjectId(struct.pack(">I", int(ts.timestamp())) + rng.randbytes(8))


@dataclass
class Visitors:
    ids: list[str]
    registered_at: list[datetime | None]  # 對應到使用者時為其註冊時間；匿名訪客為 None
    activity: Weighted  # 每位訪客的事件數呈冪律（Pareto）

    def pick(self, rng: random.Random, ts: datetime) -> tuple[str, bool]:
        index = self.activity.pick(rng)
        registered_at = self.registered_at[index]
        # 使用者偶爾在登出狀態下瀏覽，註冊前也以訪客身分瀏覽過；識別碼不變（第 3 節）
        logged_in = rng.random() < 0.8
        is_registered = registered_at is not None and ts >= registered_at and logged_in
        return self.ids[index], is_registered


def make_visitors(rng: random.Random, source: Source, total: int) -> Visitors:
    """Active 的使用者各對應一個固定的識別碼，其餘是隨機的匿名訪客。"""
    ids = [visitor_for_user(u) for u in source.user_ids]
    registered_at: list[datetime | None] = [source.registered_at[u] for u in source.user_ids]
    for _ in range(max(0, total - len(ids))):
        ids.append(str(uuid.UUID(int=rng.getrandbits(128), version=4)))
        registered_at.append(None)
    activity = [min(rng.paretovariate(1.3), 300.0) for _ in ids]
    return Visitors(ids, registered_at, Weighted(range(len(ids)), activity))


# ---- 搜尋 -----------------------------------------------------------------


@dataclass
class Keywords:
    popular: Weighted  # 有結果的詞
    zero: Weighted  # 查無結果的詞（錯字、舊稱、俗稱）
    fixed_at: dict[str, datetime]  # 之後有了結果的零結果詞：這個時間之後查得到
    counts: dict[str, int]  # 有結果的詞出現在幾個課名（含舊課名）中，當作結果數
    courses_by_term: dict[str, list[str]]


def _typos(rng: random.Random, term: str) -> list[str]:
    chars = list(term)
    out = []
    if len(chars) >= 3:
        i = rng.randrange(len(chars) - 1)
        swapped = chars[:]
        swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
        out.append("".join(swapped))
        j = rng.randrange(len(chars))
        out.append("".join(chars[:j] + [rng.choice(SIMILAR_CHARS)] + chars[j + 1 :]))
        out.append("".join(chars[:j] + chars[j + 1 :]))
    return out


def make_keywords(rng: random.Random, source: Source, config: Config) -> Keywords:
    names: list[str] = []
    courses_by_term: dict[str, list[str]] = {}
    for course in source.courses:
        for name in [course.name, *course.old_names]:
            norm = normalize_query(name)
            names.append(norm)
            courses_by_term.setdefault(norm, []).append(course.code)
    haystack = "\n".join(names)
    terms: set[str] = set(courses_by_term)
    for name in list(courses_by_term):
        for size in (2, 3, 4):
            if len(name) > size:
                terms.add(name[:size])
    terms.update(normalize_query(d) for d in source.dept_names.values())
    # U01 以課名比對關鍵字：只保留出現在課名中的詞（系所名稱多半也是課名的一部分）
    counts = {t: haystack.count(t) for t in sorted(terms) if t.strip()}
    counts = {t: n for t, n in counts.items() if n > 0}
    popular = zipf(rng, list(counts), 0.9)

    zero_terms: set[str] = set()
    for term in popular.items[:400]:
        zero_terms.update(_typos(rng, term))
    for name in sorted(courses_by_term)[:: max(1, len(courses_by_term) // 300)]:
        for old, new in RENAMES:
            if old in name:
                zero_terms.add(name.replace(old, new, 1))
                break
    zero_terms.update(normalize_query(a) for a in ALIAS_TERMS)
    zero_list = sorted(t for t in zero_terms if len(t) >= 2 and t not in haystack)
    zero = zipf(rng, zero_list, 0.9)
    fixed_at = {
        term: _uniform_time(rng, config.start, config.end)
        for term in zero.items
        if rng.random() < 0.1
    }
    return Keywords(popular, zero, fixed_at, counts, courses_by_term)


_FULLWIDTH = {c: chr(ord(c) + 0xFEE0) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}


def _raw_variant(rng: random.Random, term: str) -> str:
    """使用者實際輸入的樣子：大小寫、全形英數、多餘空白；正規化後等於 term。"""
    raw = term
    if raw.isascii() and rng.random() < 0.3:
        raw = raw.title() if rng.random() < 0.5 else raw.upper()
    if rng.random() < 0.05:
        raw = "".join(_FULLWIDTH.get(c, c) for c in raw)
    if " " in raw and rng.random() < 0.2:
        raw = raw.replace(" ", "  ", 1)
    if rng.random() < 0.08:
        raw = " " + raw
    if rng.random() < 0.08:
        raw = raw + " "
    return raw


def _filters(rng: random.Random, source: Source, force: bool) -> dict[str, Any]:
    filters: dict[str, Any] = {}
    while True:
        if source.dept_names and rng.random() < 0.2:
            filters["dept_code"] = rng.choice(sorted(source.dept_names))
        if source.instructor_ids and rng.random() < 0.03:
            filters["instructor_id"] = rng.choice(source.instructor_ids)
        if source.terms and rng.random() < 0.15:
            recent = source.terms[:4]
            year, term = rng.choices(recent, weights=[8, 4, 2, 1][: len(recent)])[0]
            filters["academic_year"] = year
            if rng.random() < 0.8:
                filters["term"] = term
        if source.tags and rng.random() < 0.1:
            filters["tags"] = rng.sample(source.tags, k=min(len(source.tags), rng.choice([1, 2])))
        for name, p in (
            ("min_quality", 0.05),
            ("min_coolness", 0.06),
            ("min_sweetness", 0.06),
            ("min_substance", 0.03),
            ("min_avg", 0.08),
        ):
            if rng.random() < p:
                filters[name] = rng.choice([3.0, 3.5, 4.0, 4.5])
        if filters or not force:
            return filters


def _sort(rng: random.Random) -> dict[str, str]:
    field_name = rng.choices(SORT_FIELDS, weights=[60, 10, 8, 8, 4, 6, 4])[0]
    order = "asc" if field_name == "course_code" or rng.random() < 0.05 else "desc"
    return {"field": field_name, "order": order}


def make_searches(
    rng: random.Random,
    source: Source,
    config: Config,
    visitors: Visitors,
    times: TimeSampler,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """回傳搜尋事件，以及「課名 → 課號」（給從搜尋結果點進來的瀏覽事件用）。"""
    keywords = make_keywords(rng, source, config)
    docs = []
    for ts in times.sample(rng, config.searches):
        visitor_id, is_registered = visitors.pick(rng, ts)
        roll = rng.random()
        if roll < config.empty_query_share:
            term = ""
            count = rng.randint(30, 500)
        elif roll < config.empty_query_share + config.zero_share:
            term = keywords.zero.pick(rng)
            fixed = keywords.fixed_at.get(term)
            count = rng.randint(1, 5) if fixed is not None and ts >= fixed else 0
        else:
            term = keywords.popular.pick(rng)
            count = keywords.counts[term]
        filters = _filters(rng, source, force=term == "")
        # 每多一個篩選條件，結果少一些；結果本來就少的詞有機會因此變成零結果
        count = round(count * rng.uniform(0.6, 1.0) ** len(filters))
        q_raw = _raw_variant(rng, term)[:100] if term else ""
        docs.append(
            {
                "_id": object_id(rng, ts),
                "schema_version": SCHEMA_VERSION,
                "synthetic": True,
                "ts": ts,
                "visitor_id": visitor_id,
                "is_registered": is_registered,
                "q_raw": q_raw,
                "q_norm": normalize_query(q_raw),
                "filters": filters,
                "sort": _sort(rng),
                "result_count": min(count, SEARCH_LIMIT),
                "has_more": count > SEARCH_LIMIT,
                "latency_ms": int(rng.lognormvariate(math.log(80), 0.5)) + 15 * len(filters),
            }
        )
    return docs, keywords.courses_by_term


# ---- 課程瀏覽 -------------------------------------------------------------


def make_views(
    rng: random.Random,
    source: Source,
    config: Config,
    visitors: Visitors,
    times: TimeSampler,
    searches: list[dict[str, Any]],
    courses_by_term: dict[str, list[str]],
) -> list[dict[str, Any]]:
    viewable = [c for c in source.courses if c.status == "Active" or c.merged_into]
    viewable_codes = {c.code for c in viewable}
    merged = {c.code for c in viewable if c.merged_into}
    popularity = zipf(rng, [c.code for c in viewable], 0.8)
    midpoint = config.start + (config.end - config.start) / 2

    def when(code: str, ts: datetime) -> datetime:
        # 已併入他課的舊課號只在整併前被瀏覽：放在期間的前半段
        if code in merged and ts >= midpoint:
            return _ms(config.start + (ts - config.start) / 2)
        return ts

    docs: list[dict[str, Any]] = []

    def add(ts: datetime, visitor: tuple[str, bool], code: str, referrer: str, sid=None) -> None:
        doc = {
            "_id": object_id(rng, ts),
            "schema_version": SCHEMA_VERSION,
            "synthetic": True,
            "ts": ts,
            "visitor_id": visitor[0],
            "is_registered": visitor[1],
            "course_code": code,
            "referrer": referrer,
        }
        if sid is not None:
            doc["search_event_id"] = sid
        docs.append(doc)

    # 從搜尋結果點進來：同一位訪客，搜尋後幾秒到幾分鐘
    for search in searches:
        if len(docs) >= config.views or search["result_count"] == 0:
            continue
        clicks = rng.choices([0, 1, 2], weights=[45, 42, 13])[0]
        for _ in range(clicks):
            ts = _ms(search["ts"] + timedelta(seconds=rng.uniform(3, 300)))
            if ts >= config.end:
                continue
            # 搜尋結果中的課：已刪除的不會出現；已併入他課的舊課號只在整併前（前半段）出現
            candidates = [
                code
                for code in courses_by_term.get(search["q_norm"], ())
                if code in viewable_codes and (code not in merged or ts < midpoint)
            ]
            code = rng.choice(candidates) if candidates else popularity.pick(rng)
            if code in merged and ts >= midpoint:
                continue
            add(ts, (search["visitor_id"], search["is_registered"]), code, "search", search["_id"])
    # 其餘：直接開啟、從評價或收藏點進來
    rest = max(0, config.views - len(docs))
    for ts in times.sample(rng, rest):
        code = popularity.pick(rng)
        referrer = rng.choices(
            ["direct", "remark", "bookmark", "other", "search"], [40, 25, 15, 15, 5]
        )[0]
        ts = when(code, ts)
        add(ts, visitors.pick(rng, ts), code, referrer)
    return docs


# ---- 按讚與收藏 -----------------------------------------------------------


def make_interactions(
    rng: random.Random, source: Source, config: Config, now: datetime
) -> list[dict[str, Any]]:
    """現存的每一列，該使用者對該評價的最後一筆事件是 like／bookmark；另有部分取消的事件對。

    事件時間不早於評價公開時間與使用者的註冊時間。現存的列不論帳號狀態都要有最後一筆事件
    （與關聯式資料庫一致）；之前多出的一組 like、unlike 與取消事件對只用 Active 的使用者。
    """
    published = [r for r in source.remarks.values() if r.status == "Published"]
    docs: list[dict[str, Any]] = []
    limit = min(now, config.end)
    active = set(source.user_ids)
    epoch = datetime.min.replace(tzinfo=UTC)

    def earliest(user_id: int, remark: Remark) -> datetime:
        return max(remark.published_at, source.registered_at.get(user_id, epoch))

    def add(ts: datetime, kind: str, user_id: int, remark: Remark) -> None:
        docs.append(
            {
                "_id": object_id(rng, ts),
                "schema_version": SCHEMA_VERSION,
                "synthetic": True,
                "ts": ts,
                "event_type": kind,
                "visitor_id": visitor_for_user(user_id),
                "is_registered": True,
                "remark_id": Int64(remark.remark_id),
                "course_code": remark.course_code,
            }
        )

    for rows, on, off in (
        (source.likes, "like", "unlike"),
        (source.bookmarks, "bookmark", "unbookmark"),
    ):
        existing = {(u, r) for u, r, _ in rows}
        for user_id, remark_id, created_at in rows:
            remark = source.remarks.get(remark_id)
            if remark is None:
                continue  # 沒有公開時間的評價不會有讚或收藏
            low = earliest(user_id, remark)
            final = _ms(max(created_at, low))
            # 少數人先按過、取消過，最後才是現在這一列
            if rng.random() < 0.05 and user_id in active and final - low > timedelta(hours=2):
                first = _uniform_time(rng, low, final - timedelta(hours=1))
                add(first, on, user_id, remark)
                add(_uniform_time(rng, first, final), off, user_id, remark)
            add(final, on, user_id, remark)
        # 按讚後又取消：取消後關聯式資料庫中不存在該列
        if not published or not source.user_ids:
            continue
        used: set[tuple[int, int]] = set()
        target = round(len(rows) * config.cancel_share)
        attempts = 0
        while len(used) < target and attempts < target * 20:
            attempts += 1
            remark = rng.choice(published)
            user_id = rng.choice(source.user_ids)
            key = (user_id, remark.remark_id)
            if key in existing or key in used:
                continue
            low = max(earliest(user_id, remark), config.start)
            if low >= limit:
                continue
            first = _uniform_time(rng, low, limit)
            later = first + timedelta(seconds=rng.expovariate(1 / (2 * 86400)))
            second = _ms(min(later, limit)) if later < limit else _uniform_time(rng, first, limit)
            used.add(key)
            add(first, on, user_id, remark)
            add(second, off, user_id, remark)
    return docs


def generate(source: Source, config: Config, now: datetime | None = None) -> Generated:
    rng = random.Random(config.seed)
    times = TimeSampler(config)
    visitors = make_visitors(rng, source, config.visitors)
    searches, courses_by_term = make_searches(rng, source, config, visitors, times)
    views = make_views(rng, source, config, visitors, times, searches, courses_by_term)
    interactions = make_interactions(rng, source, config, now or datetime.now(UTC))
    return Generated(searches, views, interactions)


# --------------------------------------------------------------------------
# 統計與寫入
# --------------------------------------------------------------------------


def summarize(generated: Generated) -> dict[str, Any]:
    searches = generated.searches
    keyword_searches = [d for d in searches if d["q_norm"]]
    zero = [d for d in searches if d["result_count"] == 0]
    visitors = {d["visitor_id"] for d in searches} | {d["visitor_id"] for d in generated.views}
    view_counts = Counter(d["course_code"] for d in generated.views)
    return {
        "search_events": len(searches),
        "course_view_events": len(generated.views),
        "views_from_search": sum(1 for d in generated.views if "search_event_id" in d),
        "registered_events": sum(
            1 for d in generated.searches + generated.views if d["is_registered"]
        ),
        "interaction_events": len(generated.interactions),
        "total": len(searches) + len(generated.views) + len(generated.interactions),
        "zero_result_share": round(len(zero) / max(1, len(searches)), 4),
        "empty_keyword_share": round(1 - len(keyword_searches) / max(1, len(searches)), 4),
        "distinct_keywords": len({d["q_norm"] for d in keyword_searches}),
        "distinct_visitors": len(visitors),
        "viewed_courses": len(view_counts),
        "top_course_views": view_counts.most_common(1)[0][1] if view_counts else 0,
        "interaction_types": dict(Counter(d["event_type"] for d in generated.interactions)),
    }


def validation_problems(generated: Generated, limit: int = 10) -> list[str]:
    problems: list[str] = []
    for collection, docs in generated.by_collection().items():
        for doc in docs:
            found = validate_event(collection, doc)
            if found:
                problems.append(f"{doc['_id']}：" + "；".join(found))
                if len(problems) >= limit:
                    return problems
    return problems


SYNTHETIC = {"synthetic": True}
REAL = {"synthetic": {"$ne": True}}


def write(db: Any, generated: Generated, *, replace: bool, batch: int = 5000) -> None:
    """先寫資料，再設定 validator 與建立索引（P6-6）。

    已刪除或原本不存在的集合由第一次寫入建立；寫完後 `setup_collections` 以 collMod 加上
    validator、建立第 5 節的索引。保留了真實事件的集合，validator 與索引原本就在，重設不影響。
    索引在寫入後一次建立，比寫入時逐筆更新的索引小。
    """
    clear_synthetic(db, replace=replace)
    for collection, docs in generated.by_collection().items():
        started = time.perf_counter()
        for i in range(0, len(docs), batch):
            db[collection].insert_many(docs[i : i + batch], ordered=False)
        print(f"{collection}：寫入 {len(docs):,} 筆（{time.perf_counter() - started:.0f} 秒）")
    started = time.perf_counter()
    for line in mongotools.setup_collections(db):
        print(line)
    print(f"validator 與索引完成（{time.perf_counter() - started:.0f} 秒）")


def clear_synthetic(db: Any, *, replace: bool) -> dict[str, int]:
    """只刪除 `synthetic: true` 的文件，後端記錄的真實事件不動（P6-5）。回傳刪除的筆數。

    集合因此變空時整個刪除，由 `write` 重建 validator 與索引（P6-6）。
    """
    names = set(db.list_collection_names())
    existing = {name: db[name].count_documents(SYNTHETIC) for name in COLLECTIONS if name in names}
    existing = {name: count for name, count in existing.items() if count}
    if existing and not replace:
        raise mongotools.ToolError(
            f"已有合成資料 {existing}；要刪除舊的合成資料再寫入時加上 --replace。"
        )
    deleted = {}
    for name, count in existing.items():
        started = time.perf_counter()
        real = db[name].count_documents(REAL)
        if real == 0:
            # 刪掉合成文件後集合就空了：整個刪除，之後重建 validator 與索引，先寫資料、
            # 後建索引，避免刪除留下的空間與逐筆更新的索引讓儲存量膨脹（P6-6）
            db.drop_collection(name)
            deleted[name] = count
            action = "集合只有合成資料，整個刪除"
        else:
            deleted[name] = db[name].delete_many(SYNTHETIC).deleted_count
            action = f"保留 {real:,} 筆真實事件，刪除合成資料"
        elapsed = time.perf_counter() - started
        print(f"{name}：{action} {deleted[name]:,} 筆（{elapsed:.0f} 秒）")
    return deleted


def parse_end(text: str | None) -> datetime:
    if text is None:
        today = datetime.now(UTC).date()
        return datetime(today.year, today.month, today.day, tzinfo=UTC)
    day = date.fromisoformat(text)
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def main(argv: list[str] | None = None) -> int:
    mongotools.configure_output()
    parser = argparse.ArgumentParser(description="合成搜尋、瀏覽、按讚與收藏事件")
    parser.add_argument("--target", choices=sorted(mongotools.TARGETS), default="dev")
    parser.add_argument("--env-file", help="設定檔路徑（預設為專案根目錄的 .env）")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--end", help="時間範圍的結束日（YYYY-MM-DD，UTC），預設今天")
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--searches", type=int, default=200_000)
    parser.add_argument("--views", type=int, default=300_000)
    parser.add_argument("--visitors", type=int, default=20_000)
    parser.add_argument(
        "--replace", action="store_true", help="先刪除 synthetic: true 的文件再寫入"
    )
    parser.add_argument("--dry-run", action="store_true", help="只產生並列出統計，不寫入")
    args = parser.parse_args(argv)
    try:
        target = mongotools.load_target(args.target, args.env_file)
        if not target.pg_conninfo:
            raise mongotools.ToolError("缺少 PostgreSQL 的 direct 端點設定（見 .env.example）。")
        config = Config(
            end=parse_end(args.end),
            seed=args.seed,
            days=args.days,
            searches=args.searches,
            views=args.views,
            visitors=args.visitors,
        )
        started = time.perf_counter()
        source = load_source(target.pg_conninfo)
        generated = generate(source, config)
        elapsed = time.perf_counter() - started
        print(f"產生完成（{elapsed:.0f} 秒），期間 {config.start} ～ {config.end}")
        print(json.dumps(summarize(generated), ensure_ascii=False, indent=2))
        problems = validation_problems(generated)
        if problems:
            raise mongotools.ToolError(
                "有文件不符合 nosql_spec.md 第 2 節：\n" + "\n".join(problems)
            )
        if args.dry_run:
            return 0
        client = mongotools.connect(target.mongo_uri)
        try:
            db = client[target.db_name]
            write(db, generated, replace=args.replace)
            report = mongotools.size_report(db)
        finally:
            client.close()
    except mongotools.ToolError as exc:
        print(f"失敗：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["cluster_storage_mb"] > mongotools.WARN_MB:
        print(
            f"警告：叢集儲存量 {report['cluster_storage_mb']} MB 超過 {mongotools.WARN_MB} MB"
            f"（上限 {mongotools.ATLAS_LIMIT_MB} MB），請減少合成資料筆數。",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
