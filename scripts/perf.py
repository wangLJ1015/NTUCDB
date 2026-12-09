#!/usr/bin/env python3
"""P11 效能分析的量測工具（藍圖第 6 節 P11、D-03、D-07；結果見 docs/report/performance.md）。

只連 `--env-file` 指定的設定檔（例如 `.env.perf`，不進版控）中的 DATABASE_URL_DIRECT，也就是
從 main 另開的 Neon `perf` branch（direct 端點、owner 角色；藍圖 3.0.3 P4-1 的 --env-file 慣例）。
只讀設定檔本身的值，shell 中的環境變數不會蓋過它。沒有指定設定檔，或它和 .env、.env.prod、
環境變數中任何一個資料庫相同時拒絕執行，避免把大量資料灌進其他資料庫。

用法（在專案根目錄；以下每個子命令都要加 --env-file .env.perf）：

    uv run --project backend python scripts/perf.py check --env-file .env.perf
        健康檢查：連得上、PostgreSQL 版本、目前的資料量。其他子命令開始前也會先做一次。
    uv run --project backend python scripts/perf.py load --env-file .env.perf [--as-of TIME]
        以固定亂數種子產生大量資料（backend/etl/perfdata.py），一個交易以 COPY 寫入，
        之後 VACUUM ANALYZE。已經有 perf_ 使用者時略過。產生的資料取決於 MVP 資料、種子與
        as_of（資料的「現在」）；--as-of 沒給時用資料庫的 now()，重現時給 load.json 記錄的值。
    uv run --project backend python scripts/perf.py counts --env-file .env.perf
        各表筆數與儲存量，寫到 .perf/counts.json。
    uv run --project backend python scripts/perf.py measure --env-file .env.perf [--resume]
        依序套用每一組索引設定（CONFIGS；--config NAME 只量指定的設定），每組都先
        VACUUM ANALYZE，再量讀取（CASES）與寫入（WRITES）；每組一個結果檔
        .perf/results/<設定>.json。
    uv run --project backend python scripts/perf.py export [--config NAME ...] [--export-dir DIR]
        把 .perf/ 的結果複製到 docs/report/perf/（或它之下的 --export-dir），並產生 results.md
        的表格。--config 只匯出指定的設定；要匯出的結果必須是同一個 commit 量的，否則拒絕。
    uv run --project backend python scripts/perf.py reset --env-file .env.perf
        拿掉所有候選索引、補回被暫時拿掉的外鍵基本索引（回到 migration 的狀態）。

量測程序（docs/report/performance.md 第 2 節）：

* 每組索引設定套用後先 `VACUUM ANALYZE`：更新統計資訊（planner 依統計選計畫），也更新
  visibility map（index-only scan 要靠它才不必回表）。
* 讀取（query_catalog.md 1.1）：每個案例先暖機 WARMUP 次，再以
  `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` 量資料庫端的執行時間（Execution
  Time）。使用者操作的查詢（U）連續跑 USER_RUNS 次取 p95，分析查詢（X）跑 ANALYSIS_RUNS 次
  取中位數，並以這個指標判定是否達到查詢檔的目標。TIMING OFF 不量每個節點的時間，避免
  EXPLAIN ANALYZE 本身的計時開銷；另外以 TIMING ON 跑一次留下含各節點時間的計畫全文，並
  不加 EXPLAIN 直接執行 PLAIN_RUNS 次量用戶端看到的時間（含網路往返）。第一次執行超過
  SLOW_MS 的案例不另外直接執行。案例的參數與 API 相同，查詢本體直接取自
  backend/app/sql/queries/。
* 寫入：在交易中以 EXPLAIN ANALYZE 執行批次的按讚寫入與 like_count 更新，讀
  pg_stat_xact_user_tables 的 HOT 更新數，然後 ROLLBACK，資料不變。重複 WRITE_RUNS 次取中位數，
  並記錄最小～最大值，取捨時不拿變動範圍內的差異當依據。
* 儲存量：每組設定記錄建立索引後、寫入交易中（ROLLBACK 前）與量完時的
  pg_database_size，取峰值（免費額度是整個專案共用 1 GB，藍圖 3.0.27 P11-3）。

長時間執行的原則（AGENTS.md「長時間執行的檢查腳本」）：開始前先做健康檢查；連線類錯誤
立即停止並寫明步驟（結束碼 3），和查詢本身的錯誤（結束碼 1）分開；每組設定一個結果檔，
`--resume` 只重跑缺少的設定，條件是 commit 相同且工作目錄沒有未提交的更動。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

OUT_DIR = REPO_ROOT / ".perf"
RESULTS_DIR = OUT_DIR / "results"
EXPORT_DIR = REPO_ROOT / "docs" / "report" / "perf"
MIGRATION_0005 = REPO_ROOT / "backend" / "migrations" / "0005_perf_indexes.sql"

WARMUP = 2
USER_RUNS = 20  # query_catalog.md 1.1：使用者操作的查詢連續執行 20 次取 p95
ANALYSIS_RUNS = 7  # query_catalog.md 1.1、藍圖 P11：分析查詢至少 5 次取中位數
PLAIN_RUNS = 10
SLOW_MS = 5_000
WRITE_RUNS = 7
STATEMENT_TIMEOUT = "300s"

EXIT_QUERY_ERROR = 1
EXIT_USAGE = 2
EXIT_CONNECTION = 3


class ConnectionLost(Exception):
    """連線類錯誤：和查詢本身的錯誤分開回報（AGENTS.md）。"""


class UsageError(Exception):
    pass


# ---------------------------------------------------------------------------
# 索引
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IndexCandidate:
    key: str
    name: str
    table: str
    ddl: str
    purpose: str


# 候選索引。名稱依 migration 的命名規則 ix_<表>_<欄位>。是否採用由量測決定（ADOPTED）。
CANDIDATES: dict[str, IndexCandidate] = {
    c.key: c
    for c in (
        IndexCandidate(
            key="I1",
            name="ix_remark_published_offering_scores",
            table="remark",
            ddl=(
                "CREATE INDEX IF NOT EXISTS ix_remark_published_offering_scores "
                "ON remark (offering_id) "
                "INCLUDE (remark_id, quality_score, coolness_score, sweetness_score, "
                "substance_score) "
                "WHERE status = 'Published'"
            ),
            purpose=(
                "partial + covering：只收已公開的評價，帶四項分數與 remark_id，"
                "讓 U01、X01、X02 彙總分數時可以 index-only scan，不必讀 remark 的資料頁"
            ),
        ),
        IndexCandidate(
            key="I2",
            name="ix_remark_published_offering_time",
            table="remark",
            ddl=(
                "CREATE INDEX IF NOT EXISTS ix_remark_published_offering_time "
                "ON remark (offering_id, published_at DESC, remark_id DESC) "
                "WHERE status = 'Published'"
            ),
            purpose="partial + 多欄：U04 依公開時間由新到舊排序，看能不能省掉排序",
        ),
        IndexCandidate(
            key="I3",
            name="ix_remark_published_offering_likes",
            table="remark",
            ddl=(
                "CREATE INDEX IF NOT EXISTS ix_remark_published_offering_likes "
                "ON remark (offering_id, like_count DESC) "
                "WHERE status = 'Published'"
            ),
            purpose=(
                "partial + 多欄：U04 依讚數排序；like_count 進了索引，按讚時的 "
                "like_count 更新就不能 HOT，用來量寫入成本"
            ),
        ),
    )
}

# 採用的索引：寫在 backend/migrations/0005_perf_indexes.sql，依據見 performance.md 第 4 節。
ADOPTED: tuple[str, ...] = ("I1",)

# migration 建立的外鍵基本索引；只有寫入成本的對照會暫時拿掉，量完補回。
BASE_INDEXES: dict[str, str] = {
    "ix_remark_like_remark_id": (
        "CREATE INDEX IF NOT EXISTS ix_remark_like_remark_id ON remark_like (remark_id)"
    ),
}


@dataclass(frozen=True)
class Config:
    name: str
    add: tuple[str, ...] = ()
    drop: tuple[str, ...] = ()
    reads: bool = True
    writes: bool = True
    note: str = ""


CONFIGS: tuple[Config, ...] = (
    Config("baseline", note="只有 migration 0001～0004 的索引（主鍵、Unique、外鍵基本索引）"),
    Config("I1", add=("I1",)),
    Config("I2", add=("I2",)),
    Config("I3", add=("I3",)),
    Config("adopted", add=ADOPTED, note="0005_perf_indexes.sql 採用的索引"),
    Config(
        "no_like_remark_idx",
        drop=("ix_remark_like_remark_id",),
        reads=False,
        note="暫時拿掉 remark_like (remark_id) 的外鍵基本索引，只量寫入成本",
    ),
)


def config_by_name(name: str) -> Config:
    for config in CONFIGS:
        if config.name == name:
            return config
    raise UsageError(f"沒有這組設定：{name}（可用：{'、'.join(c.name for c in CONFIGS)}）")


def migration_index_ddls(text: str) -> list[str]:
    """0005 中的 CREATE INDEX 語句（去掉註解、合併空白），用來和 ADOPTED 比對。"""
    lines = [line.split("--", 1)[0] for line in text.splitlines()]
    statements = " ".join(lines).split(";")
    return [" ".join(s.split()) for s in statements if "CREATE INDEX" in s.upper()]


# ---------------------------------------------------------------------------
# 案例
# ---------------------------------------------------------------------------


@dataclass
class Context:
    """案例參數中依資料而定的值：熱門課程、一般課程、評價最多的教師、檢視者。"""

    top_course: str
    typical_course: str
    top_instructor: int
    viewer_id: int

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class Case:
    case_id: str
    query_id: str
    description: str
    params: Callable[[Context], dict[str, Any]]
    target_ms: float | None = None  # 查詢檔 performance 欄的目標（perf branch）

    @property
    def metric(self) -> str:
        """query_catalog.md 1.1：使用者操作的查詢（U）取 p95，分析查詢（X）取中位數。"""
        return "p95" if self.query_id.startswith("U") else "median"


def _u01(**extra: Any) -> Callable[[Context], dict[str, Any]]:
    return lambda ctx: {"sort": "avg_score", "order_desc": True, "limit": 21, "offset": 0, **extra}


CASES: tuple[Case, ...] = (
    Case(
        "U04-top-newest",
        "U04",
        "評價最多的課程，依時間排序第 1 頁（API 預設）",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "newest",
            "viewer_id": ctx.viewer_id,
            "limit": 21,
            "offset": 0,
        },  # fmt: skip
        target_ms=300,
    ),
    Case(
        "U04-top-likes-p10",
        "U04",
        "評價最多的課程，依讚數排序第 10 頁",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "likes",
            "viewer_id": ctx.viewer_id,
            "limit": 21,
            "offset": 180,
        },  # fmt: skip
        target_ms=300,
    ),
    Case(
        "U04-top-score-p10",
        "U04",
        "評價最多的課程，依平均分數排序第 10 頁",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "avg_score",
            "viewer_id": ctx.viewer_id,
            "limit": 21,
            "offset": 180,
        },  # fmt: skip
        target_ms=300,
    ),
    Case(
        "U04-top-newest-p100",
        "U04",
        "評價最多的課程，依時間排序第 100 頁（超過前 10 頁，不設目標；比較 keyset 分頁）",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "newest",
            "viewer_id": ctx.viewer_id,
            "limit": 21,
            "offset": 1980,
        },  # fmt: skip
    ),
    Case(
        "U04-typical-newest",
        "U04",
        "評價數排名第 500 的課程，依時間排序第 1 頁",
        lambda ctx: {
            "course_code": ctx.typical_course,
            "sort": "newest",
            "viewer_id": ctx.viewer_id,
            "limit": 21,
            "offset": 0,
        },  # fmt: skip
        target_ms=300,
    ),
    Case("U01-all", "U01", "不給條件，依平均分數排序第 1 頁（API 預設）", _u01(), 300),
    Case("U01-q", "U01", "關鍵字「微積分」", _u01(q="微積分"), 300),
    Case(
        "U01-tags",
        "U01",
        "標籤「涼課」「甜課」且平均 ≥ 3.5",
        _u01(tags=["涼課", "甜課"], min_avg=3.5),
        300,
    ),
    Case(
        "X01-both",
        "X01",
        "後臺預設：至少 3 篇、兩個方向、前 20 門",
        lambda ctx: {"min_remarks": 3, "direction": "both", "limit": 20},
        2000,
    ),
    Case(
        "X02-all",
        "X02",
        "後臺預設：每學期至少 3 篇、前 10 位教師",
        lambda ctx: {"min_remarks": 3, "limit": 10},
        2000,
    ),
    Case(
        "X02-one",
        "X02",
        "指定評價最多的教師",
        lambda ctx: {"instructor_id": ctx.top_instructor, "min_remarks": 1, "limit": 10},
        2000,
    ),
)


# ---------------------------------------------------------------------------
# 組員的替代寫法（J28）
# ---------------------------------------------------------------------------

# 替代寫法由組員本人撰寫（H-01、D-03），放在這個目錄，一個寫法一個檔：
#   檔名 <查詢代號>_<寫法名稱>.sql，第一行 `-- variant-of: <查詢代號>`，
#   本體寫在 `-- BEGIN SQL` 與 `-- END SQL` 之間，參數與原查詢相同。
#   keyset 分頁的寫法另外以 `-- cursor: <回傳欄位>=<參數>, ...` 宣告游標：量測時用原查詢取得
#   上一頁最後一列（offset - 1）的這些欄位當作參數；offset 為 0 時游標參數都是空值。
# measure 會在每組量讀取的索引設定下，用原查詢的案例量測，並確認結果與原查詢相同。
# 放在 backend/app/ 之外：這些查詢不會被 API 執行（H-03 的查詢邊界只涵蓋 backend/app/）。
VARIANTS_DIR = REPO_ROOT / "scripts" / "perf_variants"


@dataclass(frozen=True)
class Variant:
    name: str
    query_id: str
    body: str
    path: Path
    cursor: tuple[tuple[str, str], ...] = ()


def parse_variant(path: Path, text: str) -> Variant:
    lines = text.splitlines()
    of = None
    cursor: list[tuple[str, str]] = []
    for line in lines:
        stripped = line.strip()
        if stripped == "-- BEGIN SQL":
            break
        if stripped.lower().startswith("-- variant-of:") and of is None:
            of = stripped.split(":", 1)[1].strip()
        elif stripped.lower().startswith("-- cursor:"):
            for item in stripped.split(":", 1)[1].split(","):
                column, sep, param = item.strip().partition("=")
                if not (sep and column.strip() and param.strip()):
                    raise UsageError(f"{path.name}：cursor 的格式是 <回傳欄位>=<參數>, ...")
                cursor.append((column.strip(), param.strip()))
    if not of:
        raise UsageError(f"{path.name}：缺少 `-- variant-of: <查詢代號>`")
    if not path.stem.startswith(of + "_"):
        raise UsageError(f"{path.name}：檔名要以 {of}_ 開頭")
    try:
        begin = next(i for i, x in enumerate(lines) if x.strip() == "-- BEGIN SQL")
        end = next(i for i, x in enumerate(lines) if x.strip() == "-- END SQL")
    except StopIteration:
        raise UsageError(f"{path.name}：缺少 -- BEGIN SQL 或 -- END SQL") from None
    body = "\n".join(lines[begin + 1 : end]).strip()
    if end < begin or not body:
        raise UsageError(f"{path.name}：BEGIN SQL 與 END SQL 之間沒有查詢")
    return Variant(name=path.stem, query_id=of, body=body, path=path, cursor=tuple(cursor))


def load_variants(directory: Path = VARIANTS_DIR) -> list[Variant]:
    if not directory.is_dir():
        return []
    return [
        parse_variant(path, path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.sql"))
    ]


# ---------------------------------------------------------------------------
# 寫入
# ---------------------------------------------------------------------------

LIKE_BATCH = 20_000
UPDATE_BATCH = 5_000

# 要寫入的列先放進暫存表，EXPLAIN ANALYZE 只量寫入本身。暫存表在 direct 連線上可用。
# 挑選規則：前 200 位 perf_ 使用者 × 最新的 200 份已公開站內評價中，還沒按讚的組合。
WRITE_SETUP = (
    "CREATE TEMP TABLE IF NOT EXISTS perf_like_batch "
    "(user_id bigint, remark_id bigint) ON COMMIT PRESERVE ROWS",
    "TRUNCATE perf_like_batch",
    f"""
    INSERT INTO perf_like_batch (user_id, remark_id)
    SELECT u.user_id, r.remark_id
    FROM (SELECT user_id FROM app_user WHERE username LIKE 'perf\\_%%'
          AND account_status = 'Active' ORDER BY user_id LIMIT 200) AS u
    CROSS JOIN (SELECT r.remark_id FROM remark AS r
                JOIN internal_review AS i ON i.remark_id = r.remark_id
                WHERE r.status = 'Published' ORDER BY r.remark_id DESC LIMIT 200) AS r
    WHERE NOT EXISTS (SELECT 1 FROM remark_like AS l
                      WHERE l.user_id = u.user_id AND l.remark_id = r.remark_id)
    ORDER BY u.user_id, r.remark_id
    LIMIT {LIKE_BATCH}
    """,
    "CREATE TEMP TABLE IF NOT EXISTS perf_update_batch (remark_id bigint) ON COMMIT PRESERVE ROWS",
    "TRUNCATE perf_update_batch",
    f"""
    INSERT INTO perf_update_batch (remark_id)
    SELECT remark_id FROM remark WHERE status = 'Published'
    ORDER BY remark_id LIMIT {UPDATE_BATCH}
    """,
    "ANALYZE perf_like_batch",
    "ANALYZE perf_update_batch",
)


@dataclass(frozen=True)
class Write:
    write_id: str
    description: str
    sql: str
    table: str


WRITES: tuple[Write, ...] = (
    Write(
        "W1-insert-likes",
        f"新增 {LIKE_BATCH:,} 筆按讚（REMARK_LIKE，含外鍵檢查）",
        "INSERT INTO remark_like (user_id, remark_id, created_at) "
        "SELECT user_id, remark_id, now() FROM perf_like_batch",
        "remark_like",
    ),
    Write(
        "W2-update-like-count",
        f"{UPDATE_BATCH:,} 份評價的 like_count + 1（按讚交易中的第二步）",
        "UPDATE remark SET like_count = like_count + 1 "
        "WHERE remark_id IN (SELECT remark_id FROM perf_update_batch)",
        "remark",
    ),
)


# ---------------------------------------------------------------------------
# 純函式（有單元測試）
# ---------------------------------------------------------------------------


def median(values: Iterable[float]) -> float:
    return float(statistics.median(list(values)))


def percentile(values: Iterable[float], pct: float) -> float:
    """最近秩法（nearest-rank）：n 筆中第 ceil(pct/100 × n) 小的值。"""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("沒有資料")
    rank = max(1, -(-int(pct * len(ordered)) // 100))
    return float(ordered[min(rank, len(ordered)) - 1])


def plan_summary(explain: list[dict[str, Any]] | dict[str, Any]) -> dict[str, Any]:
    """從 EXPLAIN (FORMAT JSON) 的結果取出量測用的數字與用到的索引、掃描方式。"""
    root = explain[0] if isinstance(explain, list) else explain
    plan = root["Plan"]
    indexes: set[str] = set()
    scans: set[str] = set()
    heap_fetches = 0

    def walk(node: dict[str, Any]) -> None:
        nonlocal heap_fetches
        node_type = node.get("Node Type", "")
        if "Scan" in node_type:
            relation = node.get("Relation Name") or node.get("Index Name") or ""
            scans.add(f"{node_type}:{relation}" if relation else node_type)
        if node.get("Index Name"):
            indexes.add(node["Index Name"])
        heap_fetches += int(node.get("Heap Fetches", 0) or 0)
        for child in node.get("Plans", []):
            walk(child)

    walk(plan)
    return {
        "execution_ms": float(root.get("Execution Time", 0.0)),
        "planning_ms": float(root.get("Planning Time", 0.0)),
        "shared_hit": int(plan.get("Shared Hit Blocks", 0)),
        "shared_read": int(plan.get("Shared Read Blocks", 0)),
        "temp_read": int(plan.get("Temp Read Blocks", 0)),
        "temp_written": int(plan.get("Temp Written Blocks", 0)),
        "top_node": plan.get("Node Type", ""),
        "indexes": sorted(indexes),
        "scans": sorted(scans),
        "heap_fetches": heap_fetches,
        "rows": int(plan.get("Actual Rows", 0)),
    }


def summarize_runs(summaries: list[dict[str, Any]], metric: str = "median") -> dict[str, Any]:
    """多次 EXPLAIN ANALYZE 的統計；metric（p95 或 median）是判定目標用的指標。
    計畫取執行時間為中位數的那一次。"""
    times = [s["execution_ms"] for s in summaries]
    mid = sorted(range(len(times)), key=lambda i: times[i])[(len(times) - 1) // 2]
    chosen = summaries[mid]
    p95 = percentile(times, 95)
    return {
        "runs": len(summaries),
        "metric": metric,
        "metric_ms": p95 if metric == "p95" else median(times),
        "execution_ms_median": median(times),
        "execution_ms_p95": p95,
        "execution_ms_min": min(times),
        "execution_ms_max": max(times),
        "planning_ms_median": median(s["planning_ms"] for s in summaries),
        "shared_hit_median": median(s["shared_hit"] for s in summaries),
        "shared_read_median": median(s["shared_read"] for s in summaries),
        "temp_read_median": median(s.get("temp_read", 0) for s in summaries),
        "temp_written_median": median(s.get("temp_written", 0) for s in summaries),
        "plan_run": mid,
        "plan": {k: chosen[k] for k in ("top_node", "indexes", "scans", "heap_fetches", "rows")},
    }


def meets_target(metric_ms: float, target_ms: float | None) -> bool | None:
    return None if target_ms is None else metric_ms < target_ms


def spread(values: list[float]) -> float:
    """變動範圍佔中位數的比例：(最大 - 最小) / 中位數。"""
    mid = median(values)
    return (max(values) - min(values)) / mid if mid else 0.0


def same_database(a: str, b: str | None) -> bool:
    """兩個連線字串是否指向同一個資料庫（主機與資料庫名稱相同）。"""
    if not b:
        return False
    da, db = conninfo_to_dict(a), conninfo_to_dict(b)
    host_a = (da.get("host") or "").replace("-pooler", "")
    host_b = (db.get("host") or "").replace("-pooler", "")
    return host_a == host_b and da.get("dbname") == db.get("dbname")


def can_resume(saved: dict[str, Any], commit: str | None, dirty: bool) -> bool:
    """AGENTS.md：commit 相同、工作目錄乾淨、上次也是乾淨的，才能沿用先前的結果。"""
    return bool(commit) and not dirty and saved.get("commit") == commit and not saved.get("dirty")


# ---------------------------------------------------------------------------
# 連線與 git
# ---------------------------------------------------------------------------


def git_state() -> tuple[str | None, bool]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None, True
    return commit, bool(status.strip())


def reference_env_files() -> list[Path]:
    """perf branch 不可以和這些設定檔中的資料庫相同：開發用的 .env 與 production 的 .env.prod。"""
    from app.config import DEFAULT_ENV_FILE

    return [p for p in (DEFAULT_ENV_FILE, REPO_ROOT / ".env.prod") if p.is_file()]


DATABASE_VARS = (
    "DATABASE_URL_DIRECT",
    "DATABASE_URL",
    "TEST_DATABASE_URL_DIRECT",
    "TEST_DATABASE_URL",
)


def file_only_settings(path: Path) -> Any:
    """只讀設定檔本身的值。

    app.config 的 Settings 讓環境變數優先於設定檔，shell 中的 DATABASE_URL_DIRECT 等會默默蓋過
    --env-file 的值（P11-r3 建議 1）。這裡沿用同一個 Settings 的欄位與解析，但只留設定檔一個來源。
    """
    from app.config import Settings

    class FileOnlySettings(Settings):
        @classmethod
        def settings_customise_sources(
            cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
        ):
            return (init_settings, dotenv_settings)

    return FileOnlySettings(_env_file=path)


def environment_databases() -> list[tuple[str, str, str | None]]:
    """shell 中設定的資料庫環境變數。後端與其他腳本會用它們蓋過設定檔，
    所以 perf 也不可以和它們相同。"""
    environ = {key.upper(): value for key, value in os.environ.items()}
    return [("環境變數", name, environ.get(name)) for name in DATABASE_VARS]


def perf_conninfo(env_file: str | None, references: list[Path] | None = None) -> str:
    """perf branch 的設定檔（藍圖 3.0.3 P4-1 的 --env-file 慣例，例如 .env.perf）中的
    DATABASE_URL_DIRECT。必須明確指定，只讀設定檔本身的值（不被環境變數蓋過），且不可以和
    開發、test、production 的資料庫相同，也不可以和環境變數中的資料庫相同。"""
    from app.config import resolve_env_file

    if not env_file:
        raise UsageError("請以 --env-file 指定 perf branch 的設定檔，例如 --env-file .env.perf")
    try:
        path = resolve_env_file(env_file)
    except FileNotFoundError as exc:
        raise UsageError(str(exc)) from None
    settings = file_only_settings(path)
    conninfo = settings.database_url_direct
    if not conninfo:
        raise UsageError(f"{path.name} 缺少 DATABASE_URL_DIRECT（perf branch 的 direct 端點）")
    others = [(path.name, "TEST_DATABASE_URL_DIRECT", settings.test_database_url_direct)]
    others.append((path.name, "TEST_DATABASE_URL", settings.test_database_url))
    for ref in reference_env_files() if references is None else references:
        if ref.resolve() == path.resolve():
            raise UsageError(f"{ref.name} 不是 perf branch 的設定檔；請另外準備（例如 .env.perf）")
        ref_settings = file_only_settings(ref)
        for name in DATABASE_VARS:
            others.append((ref.name, name, getattr(ref_settings, name.lower())))
    others.extend(environment_databases())
    for file_name, var, other in others:
        if same_database(conninfo, other):
            raise UsageError(
                f"{path.name} 的 DATABASE_URL_DIRECT 和 {file_name} 的 {var} 指向同一個資料庫；"
                "大量資料只能寫入另開的 perf branch。"
            )
    return conninfo


def connect(conninfo: str, step: str) -> psycopg.Connection:
    try:
        conn = psycopg.connect(conninfo, connect_timeout=20, autocommit=True)
        conn.execute(f"SET statement_timeout = '{STATEMENT_TIMEOUT}'")
        return conn
    except psycopg.OperationalError as exc:
        raise ConnectionLost(f"{step}：無法連線（{type(exc).__name__}）") from None


def guarded(step: str, func: Callable[[], Any]) -> Any:
    """執行一個步驟；連線類錯誤轉成 ConnectionLost，寫明是哪個步驟。"""
    try:
        return func()
    except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
        if isinstance(exc, psycopg.errors.QueryCanceled):
            raise
        raise ConnectionLost(f"{step}：連線中斷（{type(exc).__name__}：{exc}）") from None


def health(conn: psycopg.Connection) -> dict[str, Any]:
    version = conn.execute("SHOW server_version").fetchone()[0]
    size = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    perf_users = conn.execute(
        "SELECT count(*) FROM app_user WHERE username LIKE 'perf\\_%%'"
    ).fetchone()[0]
    likes = conn.execute("SELECT count(*) FROM remark_like").fetchone()[0]
    return {
        "server_version": version,
        "database_bytes": size,
        "perf_users": perf_users,
        "remark_like": likes,
    }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------

TABLES = (
    "app_user", "admin", "department", "instructor", "course", "course_term", "course_offering",
    "offering_instructor", "remark", "remark_tag", "internal_review", "external_article",
    "external_review", "comment", "bookmark", "remark_like", "moderation_log",
    "comment_moderation_log", "grade_report",
)  # fmt: skip


def cmd_check(conninfo: str, args: argparse.Namespace) -> int:
    with connect(conninfo, "健康檢查") as conn:
        info = guarded("健康檢查", lambda: health(conn))
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_load(conninfo: str, args: argparse.Namespace) -> int:
    from etl import perfdata

    with connect(conninfo, "健康檢查") as conn:
        before = guarded("健康檢查", lambda: health(conn))
    print("灌入前：" + json.dumps(before, ensure_ascii=False))
    if before["perf_users"]:
        print("已經有 perf_ 使用者，略過（要重來請刪掉 perf branch 再從 main 開一個）。")
        return 0

    started = time.perf_counter()
    with connect(conninfo, "灌入資料") as conn:
        conn.autocommit = False

        def run() -> Any:
            as_of = args.as_of or conn.execute("SELECT now()").fetchone()[0]
            result = perfdata.generate(conn, as_of=as_of)
            conn.commit()
            return as_of, result

        as_of, result = guarded("灌入資料", run)
        conn.autocommit = True
        loaded = time.perf_counter() - started
        print(f"寫入完成（{loaded:.0f} 秒），VACUUM ANALYZE 中…")
        guarded("VACUUM ANALYZE", lambda: conn.execute("VACUUM ANALYZE"))
        after = guarded("健康檢查", lambda: health(conn))
    summary = {
        "loaded_at": now_iso(),
        "as_of": as_of,
        "seed": perfdata.PERF_SEED,
        "volumes": perfdata.PerfVolumes().__dict__,
        "added": dict(result.counts),
        "seconds": round(time.perf_counter() - started, 1),
        "before": before,
        "after": after,
    }
    write_json(OUT_DIR / "load.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return 0


def collect_counts(conn: psycopg.Connection) -> dict[str, Any]:
    tables = {}
    for table in TABLES:
        rows = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        total, heap = conn.execute(
            "SELECT pg_total_relation_size(%(t)s::regclass), pg_relation_size(%(t)s::regclass)",
            {"t": table},
        ).fetchone()
        tables[table] = {"rows": rows, "total_bytes": total, "heap_bytes": heap}
    indexes = conn.execute(
        "SELECT c.relname, t.relname, pg_relation_size(c.oid) "
        "FROM pg_index AS i JOIN pg_class AS c ON c.oid = i.indexrelid "
        "JOIN pg_class AS t ON t.oid = i.indrelid "
        "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE n.nspname = current_schema() ORDER BY t.relname, c.relname"
    ).fetchall()
    return {
        "collected_at": now_iso(),
        "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        "tables": tables,
        "indexes": [{"index": i, "table": t, "bytes": b} for i, t, b in indexes],
    }


def cmd_counts(conninfo: str, args: argparse.Namespace) -> int:
    with connect(conninfo, "筆數") as conn:
        data = guarded("筆數", lambda: collect_counts(conn))
    write_json(OUT_DIR / "counts.json", data)
    for table, info in data["tables"].items():
        print(f"{table:24} {info['rows']:>10,} 列 {info['total_bytes'] / 2**20:>8.1f} MB")
    print(f"資料庫合計 {data['database_bytes'] / 2**20:.1f} MB")
    return 0


def existing_indexes(conn: psycopg.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
    ).fetchall()
    return {r[0] for r in rows}


def apply_config(conn: psycopg.Connection, config: Config) -> list[dict[str, Any]]:
    """回到 migration 的狀態，再套用這組設定；回傳新建索引的建立時間與大小。"""
    for candidate in CANDIDATES.values():
        conn.execute(f"DROP INDEX IF EXISTS {candidate.name}")
    present = existing_indexes(conn)
    for name, ddl in BASE_INDEXES.items():
        if name not in present:
            conn.execute(ddl)
    built = []
    for key in config.add:
        candidate = CANDIDATES[key]
        started = time.perf_counter()
        conn.execute(candidate.ddl)
        seconds = time.perf_counter() - started
        size = conn.execute(
            "SELECT pg_relation_size(%(n)s::regclass)", {"n": candidate.name}
        ).fetchone()[0]
        built.append(
            {"key": key, "name": candidate.name, "build_seconds": round(seconds, 2), "bytes": size}
        )
    for name in config.drop:
        conn.execute(f"DROP INDEX IF EXISTS {name}")
    conn.execute("VACUUM ANALYZE")
    return built


def resolve_context(conn: psycopg.Connection) -> Context:
    """案例參數取自組員的查詢本身（U01 依評價數排序、X02 依評價數選教師），不另寫查詢。"""
    from app.queries import QueryCatalog, execute_sql

    catalog = QueryCatalog()

    def run(query_id: str, params: dict[str, Any]) -> list[tuple]:
        query = catalog.implemented(query_id, "sql")
        full = {f.name: None for f in query.params}
        full.update(params)
        return execute_sql(conn, query, full).rows

    by_count = {"sort": "remark_count", "order_desc": True}
    top = run("U01", {**by_count, "limit": 1, "offset": 0})
    typical = run("U01", {**by_count, "limit": 1, "offset": 499})
    instructor = run("X02", {"min_remarks": 1, "limit": 1})
    viewer = conn.execute("SELECT user_id FROM app_user WHERE username = 'perf_u00001'").fetchone()
    if not (top and typical and instructor and viewer):
        raise UsageError("perf branch 的資料不足，請先執行 load")
    return Context(
        top_course=top[0][0],
        typical_course=typical[0][0],
        top_instructor=instructor[0][0],
        viewer_id=viewer[0],
    )


def explain(conn: psycopg.Connection, body: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """資料庫端的執行時間：TIMING OFF 不量每個節點的時間，避免 EXPLAIN ANALYZE 的計時開銷。"""
    sql = "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + body
    return conn.execute(sql, params).fetchone()[0]


def explain_text(conn: psycopg.Connection, body: str, params: dict[str, Any]) -> str:
    """計畫全文，含每個節點的時間（TIMING ON）。"""
    rows = conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + body, params).fetchall()
    return "\n".join(r[0] for r in rows)


def execution_ms_in_text(text: str) -> float | None:
    match = re.search(r"Execution Time: ([0-9.]+) ms", text)
    return float(match.group(1)) if match else None


def case_params(case: Case, ctx: Context) -> dict[str, Any]:
    from app.queries import QueryCatalog

    query = QueryCatalog().implemented(case.query_id, "sql")
    params = {f.name: None for f in query.params}
    params.update(case.params(ctx))
    return params


def runs_for(metric: str, first_ms: float) -> tuple[int, int]:
    """量資料庫端時間（EXPLAIN）與直接執行的次數。次數依 query_catalog.md 1.1，不因查詢慢而
    減少；第一次執行超過 SLOW_MS 的案例不另外直接執行：時間幾乎都在伺服器，網路往返可以忽略。"""
    explain_runs = USER_RUNS if metric == "p95" else ANALYSIS_RUNS
    return explain_runs, 0 if first_ms > SLOW_MS else PLAIN_RUNS


def cursor_params(
    conn: psycopg.Connection, original: str, params: dict[str, Any], variant: Variant
) -> dict[str, Any]:
    """keyset 分頁的游標：原查詢在 offset - 1 的那一列（上一頁的最後一列）的排序欄位。"""
    values: dict[str, Any] = {param: None for _, param in variant.cursor}
    offset = int(params.get("offset") or 0)
    if offset <= 0:
        return values
    cur = conn.execute(original, {**params, "limit": 1, "offset": offset - 1})
    row = cur.fetchone()
    if row is None:
        raise UsageError(f"{variant.name}：offset {offset} 超出資料範圍，取不到游標")
    names = [d.name for d in cur.description]
    for column, param in variant.cursor:
        if column not in names:
            raise UsageError(f"{variant.name}：原查詢沒有回傳欄位 {column}")
        values[param] = row[names.index(column)]
    return values


def measure_case(
    conn: psycopg.Connection, case: Case, ctx: Context, variant: Variant | None = None
) -> dict[str, Any]:
    from app.queries import QueryCatalog

    original = QueryCatalog().implemented(case.query_id, "sql").body
    body = variant.body if variant else original
    original_params = case_params(case, ctx)
    params = dict(original_params)
    if variant and variant.cursor:
        params.update(cursor_params(conn, original, original_params, variant))
    first_ms = None
    for i in range(WARMUP):
        started = time.perf_counter()
        rows = conn.execute(body, params).fetchall()
        if i == 0:
            first_ms = (time.perf_counter() - started) * 1000
    same_result = None
    if variant:
        # 替代寫法必須和組員的原查詢回傳完全相同的結果（含順序），否則速度沒有比較的意義。
        same_result = rows == conn.execute(original, original_params).fetchall()
    explain_runs, plain_runs = runs_for(case.metric, first_ms or 0.0)
    raw = [explain(conn, body, params) for _ in range(explain_runs)]
    summaries = [plan_summary(r) for r in raw]
    result = summarize_runs(summaries, case.metric)
    plain = []
    for _ in range(plain_runs):
        started = time.perf_counter()
        conn.execute(body, params).fetchall()
        plain.append((time.perf_counter() - started) * 1000)
    plan_text = explain_text(conn, body, params)
    result.update(
        {
            "case": case.case_id,
            "query_id": case.query_id,
            "variant": variant.name if variant else None,
            "same_result": same_result,
            "rows_returned": len(rows),
            "params": params,
            "first_run_ms": round(first_ms or 0.0, 1),
            "slow": plain_runs == 0,
            "client_ms": [round(x, 1) for x in plain],
            "client_ms_median": round(median(plain), 1) if plain else None,
            "client_ms_p95": round(percentile(plain, 95), 1) if plain else None,
            "target_ms": case.target_ms,
            "meets_target": meets_target(result["metric_ms"], case.target_ms),
            "explain_runs_ms": [s["execution_ms"] for s in summaries],
            "timing_on_ms": execution_ms_in_text(plan_text),
            "plan_json": raw[result["plan_run"]],
            "plan_text": plan_text,
        }
    )
    return result


def measure_write(conn: psycopg.Connection, write: Write) -> dict[str, Any]:
    runs = []
    for _ in range(WRITE_RUNS):
        with conn.transaction(force_rollback=True):
            explain_json = conn.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + write.sql
            ).fetchone()[0]
            stats = conn.execute(
                "SELECT n_tup_ins, n_tup_upd, n_tup_hot_upd FROM pg_stat_xact_user_tables "
                "WHERE relid = %(t)s::regclass",
                {"t": write.table},
            ).fetchone()
            in_txn_bytes = database_bytes(conn)
        # ROLLBACK 留下的死列立刻清掉：每次都從相同的狀態開始，branch 的儲存量也不會累積
        # （免費額度是整個專案共用 1 GB，藍圖 3.0.27 P11-3）。
        conn.execute(f"VACUUM {write.table}")
        root = explain_json[0]
        triggers = sum(float(t.get("Time", 0.0)) for t in root.get("Triggers", []))
        runs.append(
            {
                "execution_ms": float(root["Execution Time"]),
                "trigger_ms": round(triggers, 2),
                "rows": int(root["Plan"].get("Actual Rows", 0)),
                "inserted": stats[0] if stats else None,
                "updated": stats[1] if stats else None,
                "hot_updated": stats[2] if stats else None,
                "shared_dirtied": int(root["Plan"].get("Shared Dirtied Blocks", 0)),
                "shared_written": int(root["Plan"].get("Shared Written Blocks", 0)),
                "database_bytes_in_txn": in_txn_bytes,
            }
        )
    times = [r["execution_ms"] for r in runs]
    return {
        "write": write.write_id,
        "runs": runs,
        "execution_ms_median": median(times),
        "execution_ms_min": min(times),
        "execution_ms_max": max(times),
        "spread": round(spread(times), 3),
        "per_row_us_median": round(
            median(times) * 1000 / max(runs[0]["inserted"] or runs[0]["updated"] or 1, 1), 2
        ),
    }


def database_bytes(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]


def run_config(conninfo: str, config: Config, ctx_holder: dict[str, Context]) -> dict[str, Any]:
    commit, dirty = git_state()
    result: dict[str, Any] = {
        "config": config.name,
        "add": list(config.add),
        "drop": list(config.drop),
        "note": config.note,
        "commit": commit,
        "dirty": dirty,
        "started_at": now_iso(),
        "settings": {
            "warmup": WARMUP,
            "user_runs": USER_RUNS,
            "analysis_runs": ANALYSIS_RUNS,
            "plain_runs": PLAIN_RUNS,
            "write_runs": WRITE_RUNS,
            "slow_ms": SLOW_MS,
        },  # fmt: skip
    }
    with connect(conninfo, f"設定 {config.name}") as conn:
        step = f"設定 {config.name}：建立索引與 VACUUM ANALYZE"
        result["built"] = guarded(step, lambda: apply_config(conn, config))
        result["indexes_present"] = sorted(guarded(step, lambda: existing_indexes(conn)))
        storage = {"after_build": guarded(step, lambda: database_bytes(conn))}
        result["work_mem"] = conn.execute("SHOW work_mem").fetchone()[0]
        if "ctx" not in ctx_holder:
            ctx_holder["ctx"] = guarded("決定案例參數", lambda: resolve_context(conn))
        ctx = ctx_holder["ctx"]
        result["context"] = ctx.as_dict()
        result["server_version"] = conn.execute("SHOW server_version").fetchone()[0]
        cases = []
        if config.reads:
            for case in CASES:
                print(f"  {config.name} / {case.case_id}", flush=True)
                cases.append(
                    guarded(
                        f"設定 {config.name}、案例 {case.case_id}",
                        lambda case=case: measure_case(conn, case, ctx),
                    )
                )
        result["cases"] = cases
        variant_cases = []
        if config.reads:
            for variant in load_variants():
                for case in CASES:
                    if case.query_id != variant.query_id:
                        continue
                    print(f"  {config.name} / {case.case_id} / {variant.name}", flush=True)
                    variant_cases.append(
                        guarded(
                            f"設定 {config.name}、案例 {case.case_id}、寫法 {variant.name}",
                            lambda case=case, variant=variant: measure_case(
                                conn, case, ctx, variant
                            ),
                        )
                    )
        result["variant_cases"] = variant_cases
        writes = []
        if config.writes:
            for statement in WRITE_SETUP:
                guarded(f"設定 {config.name}：準備寫入", lambda s=statement: conn.execute(s))
            for write in WRITES:
                print(f"  {config.name} / {write.write_id}", flush=True)
                writes.append(
                    guarded(
                        f"設定 {config.name}、寫入 {write.write_id}",
                        lambda write=write: measure_write(conn, write),
                    )
                )
            guarded(f"設定 {config.name}：清理", lambda: conn.execute("VACUUM remark, remark_like"))
        result["writes"] = writes
        storage["write_peak"] = max(
            (r["database_bytes_in_txn"] for w in writes for r in w["runs"]), default=None
        )
        storage["after"] = guarded(f"設定 {config.name}：儲存量", lambda: database_bytes(conn))
        storage["peak"] = max(v for v in storage.values() if v is not None)
        result["storage"] = storage
    result["finished_at"] = now_iso()
    return result


def cmd_measure(conninfo: str, args: argparse.Namespace) -> int:
    configs = [config_by_name(n) for n in args.config] if args.config else list(CONFIGS)
    commit, dirty = git_state()
    if dirty:
        print("注意：工作目錄有未提交的更動，結果會標記 dirty，不能接續，也不能當作正式數據。")
    with connect(conninfo, "健康檢查") as conn:
        info = guarded("健康檢查", lambda: health(conn))
    if not info["perf_users"]:
        raise UsageError("perf branch 還沒有大量資料，請先執行 load")
    ctx_holder: dict[str, Context] = {}
    reused = []
    for config in configs:
        path = RESULTS_DIR / f"{config.name}.json"
        if args.resume and path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if can_resume(saved, commit, dirty):
                reused.append(config.name)
                print(f"沿用先前的結果：{config.name}（{saved.get('finished_at')}）")
                continue
        print(f"量測設定 {config.name}…", flush=True)
        data = run_config(conninfo, config, ctx_holder)
        if args.resume and reused:
            data["resumed_with"] = reused
        write_json(path, data)
    with connect(conninfo, "回復索引") as conn:
        guarded("回復索引", lambda: apply_config(conn, config_by_name("adopted")))
    print("完成；perf branch 目前套用的是 adopted 的索引。")
    return 0


def cmd_reset(conninfo: str, args: argparse.Namespace) -> int:
    with connect(conninfo, "回復索引") as conn:
        guarded("回復索引", lambda: apply_config(conn, config_by_name("baseline")))
    print("已回到 migration 的索引。")
    return 0


def fmt_ms(value: float | None) -> str:
    return "—" if value is None else f"{value:,.1f}"


def render_results(
    results: dict[str, dict[str, Any]], report_link: str = "../performance.md"
) -> str:
    lines = [
        "# P11 量測結果（scripts/perf.py export 產生，勿手動修改）",
        "",
        f"說明與結論見 [`{report_link}`]({report_link})。時間單位為毫秒。"
        "「指標」依 query_catalog.md 1.1：使用者操作的查詢（U）是暖機後連續 20 次資料庫端"
        "執行時間（EXPLAIN ANALYZE TIMING OFF 的 Execution Time）的 p95，分析查詢（X）是 7 次的"
        "中位數，「達標」以指標和目標比較。「中位數」「最小～最大」也是資料庫端時間；"
        "「TIMING ON」是另外一次含各節點計時的 EXPLAIN ANALYZE；"
        "「用戶端」是不加 EXPLAIN 直接執行（含網路往返）的中位數與 p95。"
        "shared 與 temp 的頁數（每頁 8 KiB）是各次的中位數。",
        "",
    ]
    first = next(iter(results.values()))
    lines += [
        f"- commit：`{first.get('commit')}`（dirty：{first.get('dirty')}）",
        f"- PostgreSQL：{first.get('server_version')}",
        f"- 案例參數：`{json.dumps(first.get('context'), ensure_ascii=False)}`",
        "",
        "## 讀取",
        "",
        "| 案例 | 設定 | 寫法 | 指標 | 目標 | 達標 | 中位數 | 最小～最大 | TIMING ON | "
        "用戶端中位數 | 用戶端 p95 | shared hit | shared read | temp read | temp written | "
        "用到的索引 | heap fetches |",
        "|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    case_ids = [c.case_id for c in CASES]
    for case_id in case_ids:
        for name, data in results.items():
            for case in [*data.get("cases", []), *data.get("variant_cases", [])]:
                if case["case"] != case_id:
                    continue
                how = "原查詢"
                if case.get("variant"):
                    same = "結果相同" if case.get("same_result") else "**結果不同**"
                    how = f"`{case['variant']}`（{same}）"
                metric = "p95" if case["metric"] == "p95" else "中位數"
                met = {True: "是", False: "**否**", None: "—"}[case.get("meets_target")]
                lines.append(
                    f"| {case_id} | {name} | {how} | {metric} {fmt_ms(case['metric_ms'])} | "
                    f"{fmt_ms(case['target_ms'])} | {met} | "
                    f"{fmt_ms(case['execution_ms_median'])} | "
                    f"{fmt_ms(case['execution_ms_min'])}～{fmt_ms(case['execution_ms_max'])} | "
                    f"{fmt_ms(case.get('timing_on_ms'))} | "
                    f"{fmt_ms(case['client_ms_median'])} | {fmt_ms(case['client_ms_p95'])} | "
                    f"{case['shared_hit_median']:,.0f} | {case['shared_read_median']:,.0f} | "
                    f"{case['temp_read_median']:,.0f} | {case['temp_written_median']:,.0f} | "
                    f"{'、'.join(case['plan']['indexes']) or '—'} | "
                    f"{case['plan']['heap_fetches']:,} |"
                )
    lines += [
        "",
        "## 寫入",
        "",
        f"每組設定重複 {WRITE_RUNS} 次；「變動」是 (最大 - 最小) / 中位數。",
        "",
        "| 寫入 | 設定 | 中位數 | 最小～最大 | 變動 | 每列（µs） | 外鍵檢查 | 更新列數 | "
        "HOT 更新 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for write in WRITES:
        for name, data in results.items():
            for w in data.get("writes", []):
                if w["write"] != write.write_id:
                    continue
                run = w["runs"][0]
                trig = median(r["trigger_ms"] for r in w["runs"])
                lines.append(
                    f"| {write.write_id} | {name} | {fmt_ms(w['execution_ms_median'])} | "
                    f"{fmt_ms(w['execution_ms_min'])}～{fmt_ms(w['execution_ms_max'])} | "
                    f"{w['spread']:.0%} | {w['per_row_us_median']:,.2f} | {fmt_ms(trig)} | "
                    f"{run['updated'] or 0:,} | {run['hot_updated'] or 0:,} |"
                )
    lines += [
        "",
        "## 建立的索引",
        "",
        "| 設定 | 索引 | 建立時間（秒） | 大小（MB） |",
        "|---|---|---:|---:|",
    ]
    for name, data in results.items():
        for built in data.get("built", []):
            lines.append(
                f"| {name} | `{built['name']}` | {built['build_seconds']:.1f} | "
                f"{built['bytes'] / 2**20:.1f} |"
            )
    lines += [
        "",
        "## 儲存量（pg_database_size）",
        "",
        "單位為 10⁶ bytes（MB）；括號內為 2²⁰ bytes（MiB）。寫入交易中是 ROLLBACK 前的大小。",
        "",
        "| 設定 | 建立索引後 | 寫入交易中（最大） | 量完 | 峰值 |",
        "|---|---:|---:|---:|---:|",
    ]
    peaks = []
    for name, data in results.items():
        storage = data.get("storage")
        if not storage:
            continue
        peaks.append(storage["peak"])
        cells = [fmt_bytes(storage.get(k)) for k in ("after_build", "write_peak", "after", "peak")]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    if peaks:
        lines += ["", f"量測期間的峰值：{fmt_bytes(max(peaks))}。"]
    return "\n".join(lines) + "\n"


def fmt_bytes(value: int | None) -> str:
    if value is None:
        return "—"
    return f"{value / 1e6:,.1f}（{value / 2**20:,.1f}）"


def select_results(
    results_dir: Path, names: list[str] | None, allow_dirty: bool = False
) -> dict[str, dict[str, Any]]:
    """export 要匯出的結果（藍圖 3.0.32 J28-variants-r1-3）。

    `names` 有給時只取這些設定，缺少任何一個就拒絕；沒給時取 results_dir 中所有設定。
    只量部分設定時，results_dir 可能還留著先前其他 commit 的結果，所以不同 commit 的結果
    一律拒絕一起匯出，避免混進舊數據、標題卻寫成這次的 commit。
    """
    wanted = [config_by_name(n).name for n in names] if names else [c.name for c in CONFIGS]
    results: dict[str, dict[str, Any]] = {}
    missing = []
    for name in dict.fromkeys(wanted):
        path = results_dir / f"{name}.json"
        if path.exists():
            results[name] = json.loads(path.read_text(encoding="utf-8"))
        elif names:
            missing.append(name)
    if missing:
        raise UsageError(f"{results_dir.name}/ 沒有這些設定的量測結果：" + "、".join(missing))
    if not results:
        raise UsageError(f"還沒有量測結果（{results_dir.name}/）")
    dirty = [n for n, d in results.items() if d.get("dirty")]
    if dirty and not allow_dirty:
        raise UsageError("這些結果是在有未提交更動時量的，不能匯出：" + "、".join(dirty))
    commits = {d.get("commit") for d in results.values()}
    if len(commits) != 1 or None in commits:
        listed = "、".join(f"{n}（{d.get('commit')}）" for n, d in results.items())
        raise UsageError(
            f"這些結果不是同一個 commit 量的，不能一起匯出：{listed}。"
            "請以 --config 只匯出同一次量測的設定。"
        )
    return results


def resolve_export_dir(export_dir: str | None) -> Path:
    """預設匯出到 docs/report/perf/；只量部分設定時另外匯出到它之下的子目錄
    （例如 docs/report/perf/j28），不覆蓋 P11 的完整結果。"""
    if not export_dir:
        return EXPORT_DIR
    path = (REPO_ROOT / export_dir).resolve()
    if not path.is_relative_to(EXPORT_DIR):
        raise UsageError(f"--export-dir 要在 {EXPORT_DIR.relative_to(REPO_ROOT).as_posix()} 之下")
    return path


def cmd_export(conninfo: str | None, args: argparse.Namespace) -> int:
    results = select_results(RESULTS_DIR, args.config, args.allow_dirty)
    export_dir = resolve_export_dir(args.export_dir)
    report = REPO_ROOT / "docs" / "report" / "performance.md"
    report_link = Path(os.path.relpath(report, export_dir)).as_posix()
    export_dir.mkdir(parents=True, exist_ok=True)
    plans = export_dir / "plans"
    plans.mkdir(exist_ok=True)
    for name, data in results.items():
        slim = json.loads(json.dumps(data))
        for case in [*slim.get("cases", []), *slim.get("variant_cases", [])]:
            text = case.pop("plan_text")
            case.pop("plan_json")
            label = f"{case['case']}__{name}"
            if case.get("variant"):
                label += f"__{case['variant']}"
            (plans / f"{label}.txt").write_text(text + "\n", encoding="utf-8")
        write_json(export_dir / f"{name}.json", slim)
    for extra in ("load.json", "counts.json"):
        if (OUT_DIR / extra).exists():
            shutil.copyfile(OUT_DIR / extra, export_dir / extra)
    (export_dir / "results.md").write_text(render_results(results, report_link), encoding="utf-8")
    print(f"已匯出到 {export_dir.relative_to(REPO_ROOT).as_posix()}")
    return 0


def parse_as_of(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise argparse.ArgumentTypeError("--as-of 要含時區，例如 2026-12-07T07:11:02+00:00")
    return value


COMMANDS = {
    "check": cmd_check,
    "load": cmd_load,
    "counts": cmd_counts,
    "measure": cmd_measure,
    "reset": cmd_reset,
    "export": cmd_export,
}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="P11 效能分析的量測工具（只連 perf branch）")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument(
        "--env-file", help="perf branch 的設定檔（例如 .env.perf；export 以外必填）"
    )
    parser.add_argument("--resume", action="store_true", help="measure：沿用同一 commit 的結果")
    parser.add_argument(
        "--config",
        action="append",
        help="measure：只量指定的設定；export：只匯出指定的設定（都可重複）",
    )
    parser.add_argument(
        "--allow-dirty", action="store_true", help="export：允許匯出有未提交更動時的結果"
    )
    parser.add_argument(
        "--export-dir",
        help="export：匯出的目錄（相對於專案根目錄，在 docs/report/perf 之下；"
        "預設 docs/report/perf）",
    )
    parser.add_argument(
        "--as-of",
        type=parse_as_of,
        help="load：資料的「現在」（ISO 8601，含時區），重現時給 load.json 記錄的 as_of",
    )
    args = parser.parse_args(argv)
    try:
        conninfo = None if args.command == "export" else perf_conninfo(args.env_file)
        return COMMANDS[args.command](conninfo, args)
    except UsageError as exc:
        print(exc, file=sys.stderr)
        return EXIT_USAGE
    except ConnectionLost as exc:
        print(f"連線錯誤（不是程式或查詢的錯誤）：{exc}", file=sys.stderr)
        print("確認網路與 Neon 狀態後，以 --resume 從中斷的設定接續。", file=sys.stderr)
        return EXIT_CONNECTION
    except psycopg.Error as exc:
        print(f"查詢錯誤：{type(exc).__name__}：{exc}", file=sys.stderr)
        return EXIT_QUERY_ERROR


if __name__ == "__main__":
    sys.exit(main())
