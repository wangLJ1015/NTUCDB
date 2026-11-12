"""P1 實測（docs/plan/roadmap.md P1「實測」）：

1. capacity：寫入 100 萬筆與 REMARK_LIKE 相同結構的資料，估算每筆含索引的大小。
2. latency ：從本機到 Neon 的來回延遲（pooled 與 direct 端點）。
3. trgm    ：pg_trgm 對中文課名的效果（G-18），特別是兩個字的關鍵字。

用法（在專案根目錄，連線資訊讀 .env）：

    uv run --project backend python scripts/spike/p1_spike.py --write docs/reviews/P1-spike.md

所有物件都建立在獨立的 schema `p1_spike` 裡，結束時整個刪除，不碰其他資料。
連線預設用 TEST_DATABASE_URL_DIRECT（test branch 的 direct 端點）；延遲另外量
TEST_DATABASE_URL（pooled 端點）。這是一次性的量測腳本，不屬於應用程式。
"""

from __future__ import annotations

import argparse
import io
import json
import random
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.config import Settings  # noqa: E402

SCHEMA = "p1_spike"
LIKE_ROWS = 1_000_000
TARGET_ROWS = 3_000_000  # D-07：P11 的按讚筆數
COURSE_ROWS = 20_000
LATENCY_ROUNDS = 50

# 合成課名用的詞：實際課名常見的學門與修飾語。
SUBJECTS = [
    "微積分", "線性代數", "資料庫管理", "資料結構", "演算法", "作業系統", "計算機網路",
    "機率", "統計學", "經濟學原理", "個體經濟學", "總體經濟學", "會計學", "財務管理",
    "普通物理學", "普通化學", "有機化學", "普通生物學", "工程數學", "離散數學",
    "機器學習", "人工智慧", "計算機概論", "程式設計", "管理學", "行銷管理", "作業研究",
    "民法總則", "刑法總則", "憲法", "國文", "英文", "日文", "中國文學史", "台灣史",
    "哲學概論", "心理學", "社會學", "政治學", "國際關係", "微分方程", "複變函數",
    "電路學", "電子學", "電磁學", "訊號與系統", "熱力學", "流體力學", "材料力學",
]  # fmt: skip
SUFFIXES = ["", "一", "二", "上", "下", "甲", "乙", "導論", "專題", "實習", "實驗", "特論"]
PREFIXES = ["", "", "", "高等", "進階", "應用", "基礎", "現代"]

SEARCH_TERMS = ["微積", "微積分", "資料", "資料庫", "資料庫管理", "機率", "經濟學原理"]


def median_ms(samples: list[float]) -> float:
    return round(statistics.median(samples) * 1000, 2)


def p95_ms(samples: list[float]) -> float:
    ordered = sorted(samples)
    return round(ordered[max(0, int(len(ordered) * 0.95) - 1)] * 1000, 2)


def host_of(conninfo: str) -> str:
    """只取主機名稱的型態（是否為 pooler），不輸出完整主機名稱或帳密。"""
    host = psycopg.conninfo.conninfo_to_dict(conninfo).get("host", "") or ""
    return "pooled（-pooler）" if "-pooler" in host else "direct"


# ------------------------------------------------------------------ capacity


def spike_capacity(conn: psycopg.Connection) -> dict:
    conn.execute(
        f"""
        CREATE TABLE {SCHEMA}.remark_like (
            user_id    bigint      NOT NULL,
            remark_id  bigint      NOT NULL,
            created_at timestamptz NOT NULL,
            PRIMARY KEY (user_id, remark_id)
        )
        """
    )
    # 冪律分布的 remark_id（少數評價拿到多數的讚），user_id 遞增以避免重複。
    rng = random.Random(1151)
    buffer = io.StringIO()
    for i in range(LIKE_ROWS):
        remark_id = int(200_000 * rng.random() ** 3) + 1
        buffer.write(f"{i // 20 + 1}\t{remark_id * 100 + i % 20}\t2026-11-12 00:00:00+08\n")
    payload = buffer.getvalue()

    started = time.perf_counter()
    with conn.cursor() as cur:
        with cur.copy(
            f"COPY {SCHEMA}.remark_like (user_id, remark_id, created_at) FROM STDIN"
        ) as copy:
            copy.write(payload)
    copy_seconds = time.perf_counter() - started

    started = time.perf_counter()
    conn.execute(f"CREATE INDEX remark_like_remark_idx ON {SCHEMA}.remark_like (remark_id)")
    index_seconds = time.perf_counter() - started
    conn.execute(f"ANALYZE {SCHEMA}.remark_like")

    row = conn.execute(
        f"""
        SELECT count(*),
               pg_relation_size('{SCHEMA}.remark_like'),
               pg_indexes_size('{SCHEMA}.remark_like'),
               pg_total_relation_size('{SCHEMA}.remark_like'),
               pg_database_size(current_database())
        FROM {SCHEMA}.remark_like
        """
    ).fetchone()
    rows, heap, indexes, total, database = row
    per_row = total / rows
    return {
        "rows": rows,
        "copy_seconds": round(copy_seconds, 2),
        "index_seconds": round(index_seconds, 2),
        "heap_mb": round(heap / 2**20, 1),
        "indexes_mb": round(indexes / 2**20, 1),
        "total_mb": round(total / 2**20, 1),
        "bytes_per_row": round(per_row, 1),
        "projected_mb_at_target": round(per_row * TARGET_ROWS / 2**20, 1),
        "database_mb_during_spike": round(database / 2**20, 1),
    }


# ------------------------------------------------------------------ latency


def spike_latency(conninfo: str) -> dict:
    started = time.perf_counter()
    conn = psycopg.connect(conninfo, autocommit=True, prepare_threshold=None, connect_timeout=30)
    first_connect = time.perf_counter() - started
    try:
        conn.execute("SELECT 1")  # 暖機（Neon 閒置後第一次請求有冷啟動）
        samples = []
        for _ in range(LATENCY_ROUNDS):
            started = time.perf_counter()
            conn.execute("SELECT 1").fetchone()
            samples.append(time.perf_counter() - started)
    finally:
        conn.close()
    connects = []
    for _ in range(5):
        started = time.perf_counter()
        psycopg.connect(conninfo, connect_timeout=30).close()
        connects.append(time.perf_counter() - started)
    return {
        "endpoint": host_of(conninfo),
        "first_connect_ms": round(first_connect * 1000, 1),
        "connect_median_ms": median_ms(connects),
        "roundtrip_median_ms": median_ms(samples),
        "roundtrip_p95_ms": p95_ms(samples),
        "rounds": LATENCY_ROUNDS,
    }


# ------------------------------------------------------------------ trgm


def explain(conn: psycopg.Connection, sql: str, params: dict) -> dict:
    plan = conn.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params).fetchone()[0][0]
    text = json.dumps(plan["Plan"])
    timings = []
    for _ in range(5):
        started = time.perf_counter()
        rows = conn.execute(sql, params).fetchall()
        timings.append(time.perf_counter() - started)
    return {
        "uses_trgm_index": "course_name_trgm" in text,
        "top_node": plan["Plan"]["Node Type"],
        "execution_ms": round(plan["Execution Time"], 2),
        "client_median_ms": median_ms(timings),
        "rows": len(rows),
    }


def spike_trgm(conn: psycopg.Connection) -> dict:
    conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    locale = conn.execute(
        "SELECT datcollate, datctype, pg_encoding_to_char(encoding) "
        "FROM pg_database WHERE datname = current_database()"
    ).fetchone()
    conn.execute(f"CREATE TABLE {SCHEMA}.course (course_code text PRIMARY KEY, course_name text)")
    rng = random.Random(1151)
    buffer = io.StringIO()
    for i in range(COURSE_ROWS):
        name = rng.choice(PREFIXES) + rng.choice(SUBJECTS) + rng.choice(SUFFIXES)
        buffer.write(f"C{i:06d}\t{name}\n")
    with conn.cursor() as cur:
        with cur.copy(f"COPY {SCHEMA}.course (course_code, course_name) FROM STDIN") as copy:
            copy.write(buffer.getvalue())

    result: dict = {
        "locale": {"collate": locale[0], "ctype": locale[1], "encoding": locale[2]},
        "rows": COURSE_ROWS,
        # show_trgm 回傳空陣列表示這個 locale 下 pg_trgm 不把中文當成可索引的字元。
        "show_trgm": {
            term: conn.execute("SELECT show_trgm(%(t)s)", {"t": term}).fetchone()[0]
            for term in ("微積", "微積分")
        },
        "like": {},
        "similarity": {},
    }
    like_sql = f"SELECT course_code FROM {SCHEMA}.course WHERE course_name LIKE %(pattern)s"
    sim_sql = (
        f"SELECT course_code FROM {SCHEMA}.course WHERE course_name %% %(term)s "
        "ORDER BY similarity(course_name, %(term)s) DESC LIMIT 20"
    )
    for term in SEARCH_TERMS:
        result["like"][term] = {"seq_scan": explain(conn, like_sql, {"pattern": f"%{term}%"})}
    conn.execute(
        f"CREATE INDEX course_name_trgm ON {SCHEMA}.course USING gin (course_name gin_trgm_ops)"
    )
    conn.execute(f"ANALYZE {SCHEMA}.course")
    for term in SEARCH_TERMS:
        result["like"][term]["gin_trgm"] = explain(conn, like_sql, {"pattern": f"%{term}%"})
        result["similarity"][term] = explain(conn, sim_sql, {"term": term})
    result["index_mb"] = round(
        conn.execute(f"SELECT pg_relation_size('{SCHEMA}.course_name_trgm')").fetchone()[0] / 2**20,
        2,
    )
    return result


# ------------------------------------------------------------------ 報告


def render(results: dict) -> str:
    cap, trgm = results["capacity"], results["trgm"]
    lines = [
        "# P1 實測結果",
        "",
        f"> 由 `scripts/spike/p1_spike.py` 於 {results['measured_at']} 產生；"
        f"PostgreSQL {results['server_version']}。重跑指令見該檔開頭。",
        "> 量測對象是 Neon 的 test branch，所有物件建立在 schema `p1_spike`，量測後已刪除。",
        "",
        "## 1 容量（藍圖 3.4、D-07）",
        "",
        "與 `REMARK_LIKE` 相同結構：(`user_id`, `remark_id`) 主鍵，另加 `remark_id` 索引。",
        "",
        "| 項目 | 數值 |",
        "|---|---|",
        f"| 筆數 | {cap['rows']:,} |",
        f"| `COPY` 時間 | {cap['copy_seconds']} 秒 |",
        f"| 建立 `remark_id` 索引時間 | {cap['index_seconds']} 秒 |",
        f"| 資料（heap） | {cap['heap_mb']} MB |",
        f"| 索引（主鍵＋`remark_id`） | {cap['indexes_mb']} MB |",
        f"| 合計 | {cap['total_mb']} MB |",
        f"| 每筆含索引 | {cap['bytes_per_row']} bytes（藍圖估 120 bytes） |",
        f"| 推估 {TARGET_ROWS:,} 筆 | {cap['projected_mb_at_target']} MB（免費版上限 1 GB） |",
        f"| 量測當下整個資料庫 | {cap['database_mb_during_spike']} MB |",
        "",
        "## 2 延遲",
        "",
        "同一條連線連續執行不讀表的語句，暖機一次後取樣；連線時間另外量 5 次。",
        "",
        "| 端點 | 第一次連線 | 連線中位數 | 來回中位數 | 來回 p95 | 取樣數 |",
        "|---|---|---|---|---|---|",
    ]
    for item in results["latency"]:
        lines.append(
            f"| {item['endpoint']} | {item['first_connect_ms']} ms "
            f"| {item['connect_median_ms']} ms | {item['roundtrip_median_ms']} ms "
            f"| {item['roundtrip_p95_ms']} ms | {item['rounds']} |"
        )
    lines += [
        "",
        "「第一次連線」包含 Neon 閒置後的冷啟動（若當時已喚醒則不含）。",
        "",
        "## 3 `pg_trgm` 對中文的效果（G-18）",
        "",
        f"資料庫 locale：collate `{trgm['locale']['collate']}`、ctype `{trgm['locale']['ctype']}`、"
        f"編碼 `{trgm['locale']['encoding']}`。合成課名 {trgm['rows']:,} 筆，"
        f"GIN（`gin_trgm_ops`）索引 {trgm['index_mb']} MB。",
        "",
        "`show_trgm` 的結果（空陣列表示 `pg_trgm` 在這個 locale 下不處理中文字）：",
        "",
    ]
    for term, grams in trgm["show_trgm"].items():
        lines.append(f"- `{term}`：{len(grams)} 個 trigram")
    lines += [
        "",
        "部分比對（`LIKE '%關鍵字%'`）：",
        "",
        "| 關鍵字 | 字數 | 命中筆數 | 無索引 | 有 GIN trgm 索引 | 計畫是否用到索引 |",
        "|---|---|---|---|---|---|",
    ]
    for term, item in trgm["like"].items():
        seq, gin = item["seq_scan"], item["gin_trgm"]
        lines.append(
            f"| {term} | {len(term)} | {gin['rows']:,} | {seq['execution_ms']} ms "
            f"| {gin['execution_ms']} ms | {'是' if gin['uses_trgm_index'] else '否'} |"
        )
    lines += [
        "",
        "相似度比對（`%` 運算子，預設門檻，依相似度取前 20）：",
        "",
        "| 關鍵字 | 回傳筆數 | 執行時間 | 計畫是否用到索引 |",
        "|---|---|---|---|",
    ]
    for term, item in trgm["similarity"].items():
        lines.append(
            f"| {term} | {item['rows']} | {item['execution_ms']} ms "
            f"| {'是' if item['uses_trgm_index'] else '否'} |"
        )
    lines += [
        "",
        "## 4 原始數據",
        "",
        "```json",
        json.dumps(results, ensure_ascii=False, indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="P1 實測：容量、延遲、pg_trgm")
    parser.add_argument("--write", help="把結果寫成 Markdown（例如 docs/reviews/P1-spike.md）")
    args = parser.parse_args()

    settings = Settings()
    direct, pooled = settings.test_database_url_direct, settings.test_database_url
    if not direct or not pooled:
        print(
            "缺少 TEST_DATABASE_URL_DIRECT 或 TEST_DATABASE_URL（見 .env.example）", file=sys.stderr
        )
        return 2

    results: dict = {"measured_at": datetime.now(UTC).astimezone().isoformat(timespec="seconds")}
    results["latency"] = [spike_latency(pooled), spike_latency(direct)]
    with psycopg.connect(direct, autocommit=True, connect_timeout=30) as conn:
        results["server_version"] = conn.execute("SHOW server_version").fetchone()[0]
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {SCHEMA}")
        try:
            results["capacity"] = spike_capacity(conn)
            results["trgm"] = spike_trgm(conn)
        finally:
            conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")

    report = render(results)
    if args.write:
        Path(args.write).write_text(report, encoding="utf-8", newline="\n")
        print(f"已寫入 {args.write}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
