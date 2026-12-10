#!/usr/bin/env python3
"""在 MVP 資料量上量測各查詢的效能目標（藍圖 3.0.28 P11-r2-3、query_catalog.md 1.1）。

P11 的 `scripts/perf.py` 只量 `perf` branch 上的調校對象；這支工具量 26 個查詢檔在 MVP
資料量（Neon 的 `main`，也就是 production）上的執行時間，和各查詢檔 `performance` 欄的目標
比較。結果寫進 `docs/report/performance.md` 第 8 節。

用法（在專案根目錄）：

    uv run --project backend python scripts/perf_mvp.py measure --env-file .env.prod
        量測，結果寫到 .perf/mvp/results.json（不進版控）。
    uv run --project backend python scripts/perf_mvp.py export
        把結果與執行計畫匯出到 docs/report/perf/mvp/，並產生 results.md 的表格。

**不寫入任何資料**（藍圖 3.0.28：量測不得寫入 production 的資料）：

* 只讀 `--env-file` 設定檔本身的值（shell 中的環境變數不會蓋過它，同 perf.py）。
* PostgreSQL 連線一開始就 `SET default_transaction_read_only = on`，並確認設定生效後才量測；
  之後任何寫入都會被資料庫拒絕。只執行查詢檔本身（SELECT）與它的 `EXPLAIN ANALYZE`，
  以及挑選案例參數的幾個 SELECT。不建索引、不做 VACUUM／ANALYZE。
* MongoDB 只執行 N01、N02 查詢檔的 aggregation pipeline（唯讀）。

量測方式（query_catalog.md 1.1；和 perf.py 相同）：

* 每個案例先暖機 2 次，再以 `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` 量資料庫端的
  執行時間。目標寫 p95 的查詢連續執行 20 次取 p95；目標寫中位數的分析查詢執行 7 次取中位數。
  另外以 TIMING ON 跑一次留下計畫全文，並不加 EXPLAIN 直接執行 10 次量用戶端時間（含網路）。
* MongoDB 的 pipeline 量用戶端時間（含到 Atlas 的網路往返）：暖機 2 次後執行 7 次取中位數。
  N02 的 SQL 部分以 MongoDB 部分的結果當參數，和 API 相同。
* 案例的參數與 API、後臺分析頁的預設值相同；依資料而定的值（評價最多的課程等）由組員的查詢
  或簡單的 SELECT 取得，記錄在結果中。

長時間執行的原則（AGENTS.md）：開始前先做健康檢查；連線類錯誤立即停止並寫明步驟（結束碼 3），
和查詢本身的錯誤（結束碼 1）分開。整套量測約 5 分鐘，所以不提供接續，中斷時整套重跑。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import perf
import psycopg

REPO_ROOT = perf.REPO_ROOT
OUT_FILE = perf.OUT_DIR / "mvp" / "results.json"
EXPORT_DIR = perf.EXPORT_DIR / "mvp"

MONGO_RUNS = 7
STATEMENT_TIMEOUT = "60s"


# ---------------------------------------------------------------------------
# 目標（各查詢檔的 performance 欄）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    metric: str  # "p95" 或 "median"
    mvp_ms: float | None  # MVP 上的目標；None 表示查詢檔只訂了 perf 上的目標
    text: str  # 查詢檔 performance 欄的原文（摘要）
    perf_ms: float | None = None


TARGETS: dict[str, Target] = {
    "A01": Target("p95", 20, "MVP p95 < 20 ms"),
    "A02": Target("p95", 10, "MVP p95 < 10 ms"),
    "M01": Target("p95", 50, "MVP p95 < 50 ms"),
    "M02": Target("p95", 50, "MVP p95 < 50 ms"),
    "M03": Target("p95", 50, "MVP p95 < 50 ms"),
    "U01": Target("p95", 200, "MVP p95 < 200 ms；perf p95 < 300 ms", 300),
    "U02": Target("p95", 50, "MVP p95 < 50 ms"),
    "U03": Target("p95", 100, "MVP p95 < 100 ms"),
    "U04": Target("p95", None, "perf 前 10 頁 p95 < 300 ms", 300),
    "U05": Target("p95", 50, "MVP p95 < 50 ms"),
    "U06": Target("p95", 100, "MVP p95 < 100 ms"),
    "U07": Target("p95", 100, "MVP p95 < 100 ms"),
    "U08": Target("p95", 100, "MVP p95 < 100 ms"),
    "B01": Target("p95", 200, "MVP p95 < 200 ms"),
    "B02": Target("p95", 200, "MVP p95 < 200 ms"),
    "B03": Target("p95", 200, "MVP p95 < 200 ms"),
    "B04": Target("p95", 200, "MVP p95 < 200 ms"),
    "B05": Target("p95", 200, "MVP p95 < 200 ms"),
    # S01 的目標沒有寫統計量；以較嚴格的 p95 判定。
    "S01": Target("p95", 2000, "MVP 一批 20 門課 < 2 s"),
    "X01": Target("median", None, "perf 中位數 < 2 s", 2000),
    "X02": Target("median", None, "perf 中位數 < 2 s", 2000),
    "X03": Target("median", None, "perf 中位數 < 3 s", 3000),
    "X04": Target("median", 3000, "MVP 中位數 < 3 s"),
    "X05": Target("median", None, "perf 中位數 < 3 s", 3000),
    "N01": Target("median", 1000, "50 萬筆行為資料下中位數 < 1 s"),
    "N02": Target("median", 1000, "MongoDB 部分 < 1 s；SQL 部分 MVP < 300 ms"),
    "N02.sql": Target("p95", 300, "SQL 部分 MVP < 300 ms"),
}


def runs_for(metric: str) -> int:
    return perf.USER_RUNS if metric == "p95" else perf.ANALYSIS_RUNS


def judge(metric_ms: float, target: Target) -> dict[str, Any]:
    """MVP 目標有訂時以它判定；只有 perf 目標的查詢，MVP 的數字只當參考，另外標示是否低於
    perf 的目標（MVP 的資料比 perf 少，低於它不代表 perf 上也達標）。"""
    return {
        "target_mvp_ms": target.mvp_ms,
        "target_perf_ms": target.perf_ms,
        "target_text": target.text,
        "meets_mvp_target": perf.meets_target(metric_ms, target.mvp_ms),
        "below_perf_target": perf.meets_target(metric_ms, target.perf_ms),
    }


# ---------------------------------------------------------------------------
# 案例
# ---------------------------------------------------------------------------


@dataclass
class Context:
    """依資料而定的參數。"""

    now: datetime
    top_course: str
    typical_course: str
    top_instructor: int
    admin_user_id: int
    admin_login: str
    member_user_id: int
    top_remark: int
    dept_code: str
    instructor_q: str = "王"
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in vars(self).items()}


@dataclass(frozen=True)
class Case:
    case_id: str
    query_id: str
    description: str
    params: Callable[[Context], dict[str, Any]]


def _page(limit: int = 20) -> dict[str, Any]:
    # API 以 limit + 1 判斷是否還有下一頁（query_catalog.md 通用要求 8）
    return {"limit": limit + 1, "offset": 0}


def _u01(**extra: Any) -> Callable[[Context], dict[str, Any]]:
    return lambda ctx: {"sort": "avg_score", "order_desc": True, **_page(), **extra}


def _day(ctx: Context, days: int) -> datetime:
    """後臺分析頁的日期預設值（台北日期的 00:00）。"""
    taipei = timedelta(hours=8)
    local = (ctx.now + taipei).date() + timedelta(days=days)
    return datetime(local.year, local.month, local.day, tzinfo=UTC) - taipei


SQL_CASES: tuple[Case, ...] = (
    Case("A01", "A01", "登入：以帳號查詢", lambda ctx: {"login": ctx.admin_login}),
    Case("A02", "A02", "每個需登入的請求：Admin", lambda ctx: {"user_id": ctx.admin_user_id}),
    Case("M01", "M01", "系所列表", lambda ctx: {"include_deleted": False}),
    Case(
        "M02",
        "M02",
        "教師搜尋「王」",
        lambda ctx: {
            "q": ctx.instructor_q,
            "dept_code": None,
            "include_deleted": False,
            "limit": 20,
        },
    ),  # fmt: skip
    Case(
        "M03",
        "M03",
        "115-1 的班次，關鍵字「微積分」",
        lambda ctx: {
            "academic_year": 115,
            "term": 1,
            "course_code": None,
            "instructor_id": None,
            "q": "微積分",
            "limit": 20,
        },
    ),  # fmt: skip
    Case("U01-all", "U01", "不給條件，依平均分數排序第 1 頁（API 預設）", _u01()),
    Case("U01-q", "U01", "關鍵字「微積分」", _u01(q="微積分")),
    Case(
        "U01-tags",
        "U01",
        "標籤「涼課」「甜課」且平均 ≥ 3.5",
        _u01(tags=["涼課", "甜課"], min_avg=3.5),
    ),
    Case("U02", "U02", "評價最多的課程", lambda ctx: {"course_code": ctx.top_course}),
    Case("U03", "U03", "評價最多的課程", lambda ctx: {"course_code": ctx.top_course}),
    Case(
        "U04-top-newest",
        "U04",
        "評價最多的課程，依時間排序第 1 頁（API 預設）",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "newest",
            "viewer_id": ctx.member_user_id,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "U04-top-likes",
        "U04",
        "評價最多的課程，依讚數排序第 1 頁",
        lambda ctx: {
            "course_code": ctx.top_course,
            "sort": "likes",
            "viewer_id": ctx.member_user_id,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "U04-typical-newest",
        "U04",
        "評價數排名第 100 的課程，依時間排序第 1 頁",
        lambda ctx: {
            "course_code": ctx.typical_course,
            "sort": "newest",
            "viewer_id": ctx.member_user_id,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "U05",
        "U05",
        "留言最多的評價，登入的使用者",
        lambda ctx: {
            "remark_id": ctx.top_remark,
            "viewer_id": ctx.member_user_id,
            "viewer_is_admin": False,
        },
    ),  # fmt: skip
    Case(
        "U06",
        "U06",
        "評價最多的課程，所有班次",
        lambda ctx: {"course_code": ctx.top_course, "offering_id": None},
    ),
    Case(
        "U07",
        "U07",
        "收藏最多的使用者，全部類型第 1 頁",
        lambda ctx: {"user_id": ctx.member_user_id, "item_type": None, **_page()},
    ),
    Case(
        "U08",
        "U08",
        "收藏最多的使用者第 1 頁",
        lambda ctx: {"user_id": ctx.member_user_id, **_page()},
    ),
    Case(
        "B01",
        "B01",
        "待審評價佇列（後臺預設）",
        lambda ctx: {
            "status": "Pending",
            "kind": None,
            "course_code": None,
            "viewer_user_id": ctx.admin_user_id,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "B02",
        "B02",
        "站外文章管理（後臺預設）",
        lambda ctx: {
            "pending_only": False,
            "status": None,
            "platform": None,
            "is_multi_course": None,
            "q": None,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "B03",
        "B03",
        "待審成績（後臺預設）",
        lambda ctx: {
            "status": "Pending",
            "course_code": None,
            "viewer_user_id": ctx.admin_user_id,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "B04",
        "B04",
        "管理紀錄（後臺預設，不加條件）",
        lambda ctx: {
            "target_type": None,
            "admin_id": None,
            "action": None,
            "remark_id": None,
            "comment_id": None,
            "course_code": None,
            "from_time": None,
            "to_time": None,
            **_page(),
        },
    ),  # fmt: skip
    Case(
        "B05",
        "B05",
        "整併預覽：評價最多的課程併入評價數排名第 100 的課程（只預覽）",
        lambda ctx: {"from_course_code": ctx.top_course, "into_course_code": ctx.typical_course},
    ),
    Case(
        "S01",
        "S01",
        "AI 摘要批次：一批 20 門課、每門至多 30 篇評價（後端設定的預設值）",
        lambda ctx: {"course_code": None, "limit": 20, "max_remarks": 30},
    ),
    Case(
        "X01",
        "X01",
        "後臺預設：至少 3 篇、兩個方向、前 20 門",
        lambda ctx: {"min_remarks": 3, "dept_code": None, "direction": "both", "limit": 20},
    ),
    Case(
        "X02",
        "X02",
        "後臺預設：每學期至少 3 篇、前 10 位教師",
        lambda ctx: {"instructor_id": None, "dept_code": None, "min_remarks": 3, "limit": 10},
    ),
    Case(
        "X03",
        "X03",
        "後臺預設：113～114 學年度、全部學院",
        lambda ctx: {"from_year": 113, "to_year": 114, "college_name": None},
    ),
    Case(
        "X04",
        "X04",
        "後臺預設：最近 28 天、每週",
        lambda ctx: {"from_time": _day(ctx, -28), "to_time": _day(ctx, 1), "bucket": "week"},
    ),
    Case(
        "X05",
        "X05",
        "後臺預設：至少共現 2 次、全部評價、前 20 組",
        lambda ctx: {"min_pair_count": 2, "kind": None, "limit": 20},
    ),
)

MONGO_CASES: tuple[Case, ...] = (
    Case(
        "N01",
        "N01",
        "後臺預設：最近 30 天、至少 3 次零結果、前 20 個詞",
        lambda ctx: {"since": _day(ctx, -30), "until": _day(ctx, 1), "min_count": 3, "limit": 20},
    ),
    Case(
        "N02",
        "N02",
        "後臺預設：最近 30 天瀏覽最多的 100 門課",
        lambda ctx: {"since": _day(ctx, -30), "until": _day(ctx, 1), "top_n": 100},
    ),
)


def n02_sql_params(ctx: Context, mongo_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """N02 的 SQL 部分：MongoDB 部分的結果加上後臺預設值（API-60，admin.py analytics）。"""
    return {
        "course_codes": [r["course_code"] for r in mongo_rows],
        "view_counts": [r["view_count"] for r in mongo_rows],
        "visitor_counts": [r["distinct_visitors"] for r in mongo_rows],
        "max_remarks": 5,
        "recent_since": _day(ctx, -180),
        "limit": 20,
    }


# ---------------------------------------------------------------------------
# 連線
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Targets:
    env_name: str
    pg_conninfo: str
    mongo_uri: str
    mongo_db: str


def read_settings(env_file: str | None) -> Targets:
    """只讀設定檔本身的值（perf.file_only_settings），不被 shell 中的環境變數蓋過。"""
    from app.config import resolve_env_file

    if not env_file:
        raise perf.UsageError("請以 --env-file 指定 MVP 資料庫的設定檔，例如 --env-file .env.prod")
    try:
        path = resolve_env_file(env_file)
    except FileNotFoundError as exc:
        raise perf.UsageError(str(exc)) from None
    settings = perf.file_only_settings(path)
    if not settings.database_url_direct:
        raise perf.UsageError(f"{path.name} 缺少 DATABASE_URL_DIRECT")
    if not settings.mongodb_uri:
        raise perf.UsageError(f"{path.name} 缺少 MONGODB_URI")
    return Targets(
        path.name, settings.database_url_direct, settings.mongodb_uri, settings.mongodb_db
    )


def connect_read_only(conninfo: str) -> psycopg.Connection:
    """唯讀連線：之後任何寫入都會被資料庫拒絕（藍圖 3.0.28 P11-r2-3）。"""
    conn = perf.connect(conninfo, "健康檢查")
    conn.execute("SET default_transaction_read_only = on")
    conn.execute(f"SET statement_timeout = '{STATEMENT_TIMEOUT}'")
    assert_read_only(conn)
    return conn


def assert_read_only(conn: psycopg.Connection) -> None:
    value = conn.execute("SHOW default_transaction_read_only").fetchone()[0]
    if value != "on":
        raise perf.UsageError("無法把連線設成唯讀，停止量測")


def resolve_context(conn: psycopg.Connection) -> Context:
    from app.queries import QueryCatalog, execute_sql

    catalog = QueryCatalog()

    def run(query_id: str, params: dict[str, Any]) -> list[tuple]:
        query = catalog.implemented(query_id, "sql")
        full = {f.name: None for f in query.params}
        full.update(params)
        return execute_sql(conn, query, full).rows

    def one(sql: str) -> Any:
        row = conn.execute(sql).fetchone()
        if row is None:
            raise perf.UsageError(f"資料不足，無法決定案例參數：{sql}")
        return row[0]

    # 和 perf.py 相同：評價最多的課程、教師取自組員的查詢本身
    by_count = {"sort": "remark_count", "order_desc": True}
    top = run("U01", {**by_count, "limit": 1, "offset": 0})
    typical = run("U01", {**by_count, "limit": 1, "offset": 99})
    instructor = run("X02", {"min_remarks": 1, "limit": 1})
    if not (top and typical and instructor):
        raise perf.UsageError("資料不足，無法決定案例參數")
    admin = conn.execute(
        "SELECT u.user_id, u.username FROM admin AS a JOIN app_user AS u ON u.user_id = a.user_id "
        "WHERE u.account_status = 'Active' ORDER BY a.admin_id LIMIT 1"
    ).fetchone()
    if admin is None:
        raise perf.UsageError("資料不足：沒有 Admin")
    return Context(
        now=one("SELECT now()"),
        top_course=top[0][0],
        typical_course=typical[0][0],
        top_instructor=instructor[0][0],
        admin_user_id=admin[0],
        admin_login=admin[1],
        member_user_id=one(
            "SELECT b.user_id FROM bookmark AS b JOIN app_user AS u ON u.user_id = b.user_id "
            "WHERE u.account_status = 'Active' "
            "GROUP BY b.user_id ORDER BY count(*) DESC, b.user_id LIMIT 1"
        ),
        top_remark=one(
            "SELECT c.remark_id FROM comment AS c JOIN remark AS r ON r.remark_id = c.remark_id "
            "WHERE r.status = 'Published' "
            "GROUP BY c.remark_id ORDER BY count(*) DESC, c.remark_id LIMIT 1"
        ),
        dept_code=one(
            "SELECT dept_code FROM course GROUP BY dept_code ORDER BY count(*) DESC, dept_code "
            "LIMIT 1"
        ),
    )


# ---------------------------------------------------------------------------
# 量測
# ---------------------------------------------------------------------------


def full_params(query_id: str, kind: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.queries import QueryCatalog

    query = QueryCatalog().implemented(query_id, kind)
    full = {f.name: None for f in query.params}
    full.update(params)
    unknown = set(full) - set(query.param_names)
    if unknown:
        raise perf.UsageError(f"{query_id} 沒有這些參數：{'、'.join(sorted(unknown))}")
    return full


def measure_sql(
    conn: psycopg.Connection, case_id: str, query_id: str, target_key: str, params: dict[str, Any]
) -> dict[str, Any]:
    from app.queries import QueryCatalog

    body = QueryCatalog().implemented(query_id, "sql").body
    target = TARGETS[target_key]
    for _ in range(perf.WARMUP):
        rows = conn.execute(body, params).fetchall()
    raw = [perf.explain(conn, body, params) for _ in range(runs_for(target.metric))]
    summaries = [perf.plan_summary(r) for r in raw]
    result = perf.summarize_runs(summaries, target.metric)
    plain = []
    for _ in range(perf.PLAIN_RUNS):
        started = time.perf_counter()
        conn.execute(body, params).fetchall()
        plain.append((time.perf_counter() - started) * 1000)
    plan_text = perf.explain_text(conn, body, params)
    assert_read_only(conn)
    result.update(
        {
            "case": case_id,
            "query_id": query_id,
            "kind": "sql",
            "rows_returned": len(rows),
            "params": params,
            "client_ms_median": round(perf.median(plain), 1),
            "client_ms_p95": round(perf.percentile(plain, 95), 1),
            "explain_runs_ms": [s["execution_ms"] for s in summaries],
            "timing_on_ms": perf.execution_ms_in_text(plan_text),
            "plan_text": plan_text,
            **judge(result["metric_ms"], target),
        }
    )
    return result


def measure_mongo(database: Any, case_id: str, query_id: str, params: dict[str, Any]) -> dict:
    """MongoDB 查詢檔：和 API 一樣交給 MongoQueryRunner（render_pipeline + aggregate）。"""
    from app.queries import MongoQueryRunner, QueryCatalog

    query = QueryCatalog().implemented(query_id, "mongo")
    runner = MongoQueryRunner(database)
    for _ in range(perf.WARMUP):
        rows = runner(query, params)
    times = []
    for _ in range(MONGO_RUNS):
        started = time.perf_counter()
        runner(query, params)
        times.append((time.perf_counter() - started) * 1000)
    target = TARGETS[query_id]
    metric_ms = perf.median(times)
    return {
        "case": case_id,
        "query_id": query_id,
        "kind": "mongo",
        "collection": query.collection,
        "metric": "median",
        "metric_ms": metric_ms,
        "client_ms": [round(t, 1) for t in times],
        "client_ms_median": round(metric_ms, 1),
        "client_ms_min": round(min(times), 1),
        "client_ms_max": round(max(times), 1),
        "rows_returned": len(rows),
        "params": params,
        "rows": rows,
        **judge(metric_ms, target),
    }


def mongo_counts(database: Any) -> dict[str, int]:
    from app.behavior import COLLECTIONS

    return {name: database[name].estimated_document_count() for name in sorted(COLLECTIONS)}


class MongoQueryError(Exception):
    """MongoDB 伺服器回傳的指令錯誤（例如超過記憶體或時間上限、權限、pipeline 錯誤），
    或結果不符合查詢檔的 returns：是查詢的錯誤，不是連線錯誤（AGENTS.md）。"""


def classify_mongo_error(step: str, exc: Exception) -> Exception:
    """只有網路類的錯誤（ConnectionFailure 與它的子類別：AutoReconnect、NetworkTimeout、
    ServerSelectionTimeoutError 等）算連線錯誤；其他都是查詢錯誤，並帶上伺服器的
    code、codeName 與 errmsg。"""
    from pymongo.errors import ConnectionFailure, OperationFailure

    if isinstance(exc, ConnectionFailure):
        return perf.ConnectionLost(f"{step}：{type(exc).__name__}：{exc}")
    if isinstance(exc, OperationFailure):
        details = exc.details or {}
        return MongoQueryError(
            f"{step}：{type(exc).__name__}（code {exc.code}，codeName "
            f"{details.get('codeName')}）：{details.get('errmsg') or exc}"
        )
    return MongoQueryError(f"{step}：{type(exc).__name__}：{exc}")


def cmd_measure(args: argparse.Namespace) -> int:
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError

    from app.queries import MongoResultError

    targets = read_settings(args.env_file)
    commit, dirty = perf.git_state()
    if dirty:
        print("注意：工作目錄有未提交的更動，結果會標記 dirty，不能當作正式數據。")
    started_at = perf.now_iso()
    conn = connect_read_only(targets.pg_conninfo)
    client = MongoClient(targets.mongo_uri, serverSelectionTimeoutMS=15_000, tz_aware=True)
    try:
        database = client[targets.mongo_db]
        info = perf.guarded("健康檢查", lambda: perf.health(conn))
        counts = perf.guarded("健康檢查", lambda: perf.collect_counts(conn))
        try:
            behavior = mongo_counts(database)
        except PyMongoError as exc:
            raise classify_mongo_error("MongoDB 健康檢查", exc) from None
        ctx = perf.guarded("決定案例參數", lambda: resolve_context(conn))
        print(f"案例參數：{json.dumps(ctx.as_dict(), ensure_ascii=False)}", flush=True)
        cases = []
        for case in SQL_CASES:
            print(f"量測 {case.case_id}…", flush=True)
            params = full_params(case.query_id, "sql", case.params(ctx))
            cases.append(
                perf.guarded(
                    case.case_id,
                    lambda c=case, p=params: measure_sql(
                        conn, c.case_id, c.query_id, c.query_id, p
                    ),
                )
            )
        for case in MONGO_CASES:
            print(f"量測 {case.case_id}（MongoDB）…", flush=True)
            params = full_params(case.query_id, "mongo", case.params(ctx))
            try:
                mongo = measure_mongo(database, case.case_id, case.query_id, params)
            except (PyMongoError, MongoResultError) as exc:
                raise classify_mongo_error(case.case_id, exc) from None
            rows = mongo.pop("rows")
            cases.append(mongo)
            if case.query_id == "N02":
                print("量測 N02.sql…", flush=True)
                params = full_params("N02", "sql", n02_sql_params(ctx, rows))
                cases.append(
                    perf.guarded(
                        "N02.sql",
                        lambda p=params: measure_sql(conn, "N02.sql", "N02", "N02.sql", p),
                    )
                )
    finally:
        conn.close()
        client.close()
    perf.write_json(
        OUT_FILE,
        {
            "env_file": targets.env_name,
            "commit": commit,
            "dirty": dirty,
            "started_at": started_at,
            "finished_at": perf.now_iso(),
            "server_version": info["server_version"],
            "database_bytes": info["database_bytes"],
            "counts": counts,
            "behavior_counts": behavior,
            "context": ctx.as_dict(),
            "cases": cases,
        },
    )
    print(f"完成：{OUT_FILE.relative_to(REPO_ROOT).as_posix()}")
    return 0


# ---------------------------------------------------------------------------
# 匯出
# ---------------------------------------------------------------------------


def fmt_ms(value: float | None) -> str:
    return perf.fmt_ms(value)


def verdict(case: dict[str, Any]) -> str:
    if case["target_mvp_ms"] is not None:
        return "是" if case["meets_mvp_target"] else "**否**"
    below = "低於" if case["below_perf_target"] else "**高於**"
    return f"—（只訂 perf 目標；MVP {below}它）"


def render_results(data: dict[str, Any]) -> str:
    lines = [
        "# MVP 資料量的量測結果（scripts/perf_mvp.py export 產生，勿手動修改）",
        "",
        "說明見 [`../../performance.md`](../../performance.md) 第 8 節。時間單位為毫秒。"
        "SQL 查詢的「指標」是資料庫端執行時間（EXPLAIN ANALYZE TIMING OFF 的 Execution Time）："
        "目標寫 p95 的查詢是暖機後連續 20 次的 p95，目標寫中位數的是 7 次的中位數。"
        "「用戶端」是不加 EXPLAIN 直接執行 10 次（含網路往返）的中位數與 p95。"
        "MongoDB 的查詢（N01、N02）只有用戶端時間：暖機後 7 次的中位數，含到 Atlas 的網路往返。",
        "",
        f"- commit：`{data['commit']}`（dirty：{data['dirty']}）",
        f"- 量測時間：{data['started_at']}～{data['finished_at']}（UTC）",
        f"- 資料庫：`{data['env_file']}` 的 Neon branch，PostgreSQL {data['server_version']}，"
        f"`pg_database_size` {data['database_bytes']:,} bytes；唯讀連線",
        f"- 案例參數：`{json.dumps(data['context'], ensure_ascii=False)}`",
        "",
        "## 結果",
        "",
        "| 案例 | 查詢 | 說明 | 指標 | 目標（查詢檔） | 達到 MVP 目標 | 中位數 | 最小～最大 | "
        "用戶端中位數 | 用戶端 p95 | 回傳列數 | shared hit | shared read | temp read |",
        "|---|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    descriptions = {c.case_id: c.description for c in (*SQL_CASES, *MONGO_CASES)}
    descriptions["N02.sql"] = "N02 的 SQL 部分（參數取自 MongoDB 部分的結果）"
    for case in data["cases"]:
        metric = "p95" if case["metric"] == "p95" else "中位數"
        if case["kind"] == "mongo":
            cells = [
                fmt_ms(case["client_ms_median"]),
                f"{fmt_ms(case['client_ms_min'])}～{fmt_ms(case['client_ms_max'])}",
                fmt_ms(case["client_ms_median"]),
                "—",
                f"{case['rows_returned']:,}",
                "—",
                "—",
                "—",
            ]
            metric += "（用戶端）"
        else:
            cells = [
                fmt_ms(case["execution_ms_median"]),
                f"{fmt_ms(case['execution_ms_min'])}～{fmt_ms(case['execution_ms_max'])}",
                fmt_ms(case["client_ms_median"]),
                fmt_ms(case["client_ms_p95"]),
                f"{case['rows_returned']:,}",
                f"{case['shared_hit_median']:,.0f}",
                f"{case['shared_read_median']:,.0f}",
                f"{case['temp_read_median']:,.0f}",
            ]
        lines.append(
            f"| {case['case']} | {case['query_id']} | {descriptions.get(case['case'], '')} | "
            f"{metric} {fmt_ms(case['metric_ms'])} | {case['target_text']} | {verdict(case)} | "
            + " | ".join(cells)
            + " |"
        )
    lines += [
        "",
        "## 資料量",
        "",
        "| 表或集合 | 筆數 | 大小（MiB） |",
        "|---|---:|---:|",
    ]
    for table in perf.TABLES:
        row = data["counts"]["tables"].get(table)
        if row:
            lines.append(f"| `{table}` | {row['rows']:,} | {row['total_bytes'] / 2**20:,.1f} |")
    for name, count in data["behavior_counts"].items():
        lines.append(f"| MongoDB `{name}` | {count:,} | — |")
    return "\n".join(lines) + "\n"


def cmd_export(args: argparse.Namespace) -> int:
    if not OUT_FILE.exists():
        raise perf.UsageError("還沒有量測結果，請先執行 measure")
    data = json.loads(OUT_FILE.read_text(encoding="utf-8"))
    if data.get("dirty") and not args.allow_dirty:
        raise perf.UsageError("這份結果是在有未提交更動時量的，不能匯出")
    plans = EXPORT_DIR / "plans"
    plans.mkdir(parents=True, exist_ok=True)
    slim = json.loads(json.dumps(data))
    for case in slim["cases"]:
        text = case.pop("plan_text", None)
        case.pop("plan_json", None)
        if text is not None:
            (plans / f"{case['case']}.txt").write_text(text + "\n", encoding="utf-8")
    perf.write_json(EXPORT_DIR / "results.json", slim)
    (EXPORT_DIR / "results.md").write_text(render_results(slim), encoding="utf-8")
    print(f"已匯出到 {EXPORT_DIR.relative_to(REPO_ROOT).as_posix()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="在 MVP 資料量上量測各查詢的效能目標（唯讀）")
    parser.add_argument("command", choices=("measure", "export"))
    parser.add_argument("--env-file", help="measure：MVP 資料庫的設定檔（例如 .env.prod）")
    parser.add_argument("--allow-dirty", action="store_true", help="export：允許匯出 dirty 的結果")
    args = parser.parse_args(argv)
    try:
        return cmd_measure(args) if args.command == "measure" else cmd_export(args)
    except perf.UsageError as exc:
        print(exc, file=sys.stderr)
        return perf.EXIT_USAGE
    except perf.ConnectionLost as exc:
        print(f"連線錯誤（不是程式或查詢的錯誤）：{exc}", file=sys.stderr)
        return perf.EXIT_CONNECTION
    except psycopg.Error as exc:
        print(f"查詢錯誤：{type(exc).__name__}：{exc}", file=sys.stderr)
        return perf.EXIT_QUERY_ERROR
    except MongoQueryError as exc:
        print(f"查詢錯誤（MongoDB）：{exc}", file=sys.stderr)
        return perf.EXIT_QUERY_ERROR


if __name__ == "__main__":
    sys.exit(main())
