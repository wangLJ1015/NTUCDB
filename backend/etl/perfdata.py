"""P11 效能實驗的大量資料（藍圖第 6 節 P11、D-07）。

只寫入從 main 另開的 Neon `perf` branch（`scripts/perf.py load`），主資料庫維持 MVP 的資料量。
做法是在既有資料（P4 的真實課程、站外評價與 `syn_` 合成資料）上再加一批：

1. 以 `synthetic.generate` 產生 `perf_` 使用者與他們的站內評價、標籤、管理紀錄、留言與收藏，
   分布、狀態與時間順序的規則和 P4 的合成資料相同（`docs/report/data_provenance.md` 第 7 節）。
   這一步不產生按讚。
2. 按讚另外以 COPY 串流寫入，補到 `REMARK_LIKE` 總數恰好等於 `target_likes`（預設 300 萬）。
   按讚者只取 `perf_` 使用者（所以不會和既有的按讚重複），評價取所有已公開的站內評價；
   評價與使用者都依冪律抽選，按讚時間不早於評價公開與使用者註冊。300 萬筆不先放進 list，
   只留一個去重用的整數集合。
3. 依 `REMARK_LIKE` 重算 `REMARK.like_count`（資料字典「跨表的衍生資料冗餘」）。

整個過程在呼叫端的一個交易中。亂數種子固定，但產生的列還取決於 `as_of`（資料的「現在」：
決定時間區間、哪些班次是當期、哪些按讚時間會被略過，因而改變亂數的抽取序列）與既有的資料
（代理鍵從既有的最大值往上編）。要重現同一份資料，三者都要相同：從同一份 MVP 資料開 branch、
同一個種子（本檔的程式版本）、同一個 `as_of`（`scripts/perf.py load --as-of`，值記錄在 load.json）。
已經有 `perf_` 使用者時整個略過，所以可以重跑。
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import psycopg

from etl import synthetic

PERF_SEED = 20261207
PERF_PREFIX = "perf_"
TARGET_LIKES = 3_000_000


@dataclass
class PerfVolumes:
    users: int = 50_000
    internal_reviews: int = 150_000
    comments: int = 100_000
    bookmarks: int = 100_000
    target_likes: int = TARGET_LIKES


@dataclass
class PerfResult:
    counts: Counter = field(default_factory=Counter)
    skipped: bool = False


def _like_key(user_id: int, remark_id: int) -> int:
    return (user_id << 32) | remark_id


def generate(
    conn: psycopg.Connection,
    *,
    as_of: datetime,
    volumes: PerfVolumes | None = None,
    seed: int = PERF_SEED,
) -> PerfResult:
    """在目前的交易中寫入大量資料；呼叫端負責提交。"""
    volumes = volumes or PerfVolumes()
    result = PerfResult()
    base = synthetic.generate(
        conn,
        as_of=as_of,
        volumes=synthetic.Volumes(
            users=volumes.users,
            internal_reviews=volumes.internal_reviews,
            comments=volumes.comments,
            likes=0,
            bookmarks=volumes.bookmarks,
        ),
        seed=seed,
        user_prefix=PERF_PREFIX,
    )
    if base.skipped:
        result.skipped = True
        return result
    result.counts.update(base.counts)

    cur = conn.cursor()
    existing = cur.execute("SELECT count(*) FROM remark_like").fetchone()[0]
    wanted = max(volumes.target_likes - existing, 0)
    users = cur.execute(
        "SELECT user_id, created_at FROM app_user "
        "WHERE username LIKE %(p)s AND account_status <> 'Deleted' ORDER BY user_id",
        {"p": PERF_PREFIX.replace("_", "\\_") + "%"},
    ).fetchall()
    remarks = cur.execute(
        "SELECT r.remark_id, r.published_at FROM remark AS r "
        "JOIN internal_review AS i ON i.remark_id = r.remark_id "
        "WHERE r.status = 'Published' ORDER BY r.remark_id"
    ).fetchall()
    if wanted and (not users or not remarks):
        raise RuntimeError("沒有可以按讚的 perf_ 使用者或已公開的站內評價")

    # 亂數接在 synthetic 之後另起一個種子，按讚的抽樣不受上面筆數的影響。
    rng = random.Random(seed + 1)
    remark_pick = synthetic.Zipf(rng, remarks, s=0.8)
    user_pick = synthetic.Zipf(rng, users, s=0.5)
    latest = as_of - timedelta(seconds=1)
    seen: set[int] = set()
    written = attempts = 0
    with cur.copy("COPY remark_like (user_id, remark_id, created_at) FROM STDIN") as copy:
        while written < wanted and attempts < wanted * 5:
            attempts += 1
            remark_id, published_at = remark_pick.draw()
            user_id, user_created = user_pick.draw()
            key = _like_key(user_id, remark_id)
            if key in seen:
                continue
            start = max(published_at, user_created) + timedelta(minutes=1)
            if start >= as_of:
                continue
            seen.add(key)
            copy.write_row((user_id, remark_id, synthetic._between(rng, start, latest)))
            written += 1
    if written < wanted:
        raise RuntimeError(f"按讚只產生 {written} 筆，少於需要的 {wanted} 筆")
    result.counts["remark_like"] = written

    cur.execute(
        """
        UPDATE remark AS r SET like_count = l.n
        FROM (SELECT remark_id, count(*) AS n FROM remark_like GROUP BY remark_id) AS l
        WHERE r.remark_id = l.remark_id AND r.like_count <> l.n
        """
    )
    return result
