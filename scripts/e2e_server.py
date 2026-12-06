"""端對端測試用的後端（藍圖 P9：Playwright 改跑真實後端與資料庫）。

由 frontend/playwright.config.ts 啟動，不需要手動執行：

    uv run --project backend python scripts/e2e_server.py --seed .e2e/seed.json --port 8199

* PostgreSQL：Neon 的 test branch（TEST_DATABASE_URL_DIRECT；CI 是 service container）中
  名稱隨機的專用 schema，套用 migration 後寫入種子資料。
* MongoDB：測試資料庫名稱加上隨機後綴的專用資料庫（MONGODB_TEST_DB_e2e_…），建立三個集合的
  validator 與索引，寫入少量行為事件，讓 N01、N02 有結果。
* 種子資料來自 frontend/src/mock/seed.ts（由 frontend/e2e/support/export-seed.ts 轉成 JSON），
  所以端對端測試與開發時的模擬後端看到同一份資料；查詢、交易與權限都由真的後端與資料庫執行。
* 每個測試開始前，Playwright 呼叫 `POST /__e2e__/reset` 清空並重新寫入資料，測試之間互不影響
  （測試依序執行）。這個端點只存在於本腳本建立的應用程式，不在 backend/app/ 中。

不會碰開發或正式資料。結束時刪除專用的 schema 與 MongoDB 資料庫；被強制結束而沒有清掉的，
下次啟動時刪除超過 6 小時的舊 schema 與資料庫。
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import mongotools  # 也把 backend/ 加進 sys.path
import psycopg  # noqa: E402
import uvicorn  # noqa: E402
from bson import ObjectId  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from psycopg import sql  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from pymongo.database import Database as MongoDatabase  # noqa: E402

import migrate
from app.behavior import COURSE_VIEW_EVENTS, SCHEMA_VERSION, SEARCH_EVENTS  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security import LoginLimiter, hash_password  # noqa: E402

SCHEMA_PREFIX = "e2e_"
STALE_SECONDS = 6 * 3600
BCRYPT_COST = 4  # 測試用，加快登入

TRUNCATE_ALL_SQL = """
TRUNCATE TABLE
    app_user, admin, department, instructor, course, course_term, course_offering,
    offering_instructor, remark, remark_tag, internal_review, external_article,
    external_review, comment, bookmark, remark_like, moderation_log,
    comment_moderation_log, grade_report
RESTART IDENTITY CASCADE
"""

# 寫入時指定了代理鍵，之後的自動編號要從目前最大值之後開始。
IDENTITY_COLUMNS = (
    ("app_user", "user_id"),
    ("admin", "admin_id"),
    ("instructor", "instructor_id"),
    ("course_offering", "offering_id"),
    ("remark", "remark_id"),
    ("external_article", "article_id"),
    ("comment", "comment_id"),
    ("moderation_log", "log_id"),
    ("comment_moderation_log", "log_id"),
    ("grade_report", "report_id"),
)

GRADE_KEYS = ("a_plus", "a", "a_minus", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "f")


def run_tag() -> str:
    return f"{int(time.time())}_{secrets.token_hex(3)}"


def is_stale(name: str, prefix: str) -> bool:
    try:
        started = int(name.removeprefix(prefix).split("_")[0])
    except ValueError:
        return False
    return time.time() - started > STALE_SECONDS


# --------------------------------------------------------------------------
# PostgreSQL
# --------------------------------------------------------------------------


def drop_stale_schemas(conn: psycopg.Connection) -> None:
    rows = conn.execute(
        "SELECT nspname FROM pg_namespace WHERE nspname LIKE %(p)s",
        {"p": SCHEMA_PREFIX + "%"},
    ).fetchall()
    for (name,) in rows:
        if is_stale(name, SCHEMA_PREFIX):
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))


def insert(conn: psycopg.Connection, table: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    columns = list(rows[0])
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder(c) for c in columns),
    )
    with conn.cursor() as cur:
        cur.executemany(statement, rows)


def seed_postgres(conn: psycopg.Connection, seed: dict[str, Any], password_hash: str) -> None:
    """把 seed.ts 的資料寫進專用 schema。整份在一個交易內，提交時才檢查評價的特化完整。"""
    remarks = seed["remarks"]
    with conn.transaction():
        conn.execute(TRUNCATE_ALL_SQL)
        users = [
            {
                "user_id": u["user_id"],
                "username": u["username"],
                "email": u["email"],
                "password_hash": password_hash if u["password"] else "!",
                # system 只作為匯入的投稿者，永遠不能登入（BR-47、migration 0003）
                "account_status": "Suspended" if u["username"] == "system" else u["status"],
                "created_at": u["created_at"],
            }
            for u in seed["users"]
        ]
        # 模擬資料的讚來自不存在的使用者（1000 起）；真的資料庫要有這些帳號。
        known = {u["user_id"] for u in users}
        likers = sorted({uid for r in remarks for uid in r["likes"]} - known)
        users += [
            {
                "user_id": uid,
                "username": f"liker_{uid}",
                "email": f"liker_{uid}@example.com",
                "password_hash": "!",
                "account_status": "Active",
                "created_at": "2024-06-01T12:00:00+08:00",
            }
            for uid in likers
        ]
        insert(conn, "app_user", users)
        insert(
            conn,
            "admin",
            [
                {"admin_id": u["admin_id"], "user_id": u["user_id"]}
                for u in seed["users"]
                if u["admin_id"] is not None
            ],
        )
        insert(conn, "department", seed["departments"])
        insert(conn, "instructor", seed["instructors"])
        courses = seed["courses"]
        insert(conn, "course", [{**c, "merged_into": None} for c in courses])
        for c in courses:
            if c["merged_into"]:
                conn.execute(
                    "UPDATE course SET merged_into = %(m)s WHERE course_code = %(c)s",
                    {"m": c["merged_into"], "c": c["course_code"]},
                )
        offerings = seed["offerings"]
        terms: dict[tuple[str, int, int], str] = {}
        for o in offerings:
            terms.setdefault(
                (o["course_code"], o["academic_year"], o["term"]), o["offering_course_name"]
            )
        insert(
            conn,
            "course_term",
            [
                {"course_code": c, "academic_year": y, "term": t, "course_name": name}
                for (c, y, t), name in terms.items()
            ],
        )
        insert(
            conn,
            "course_offering",
            [
                {
                    key: o[key]
                    for key in (
                        "offering_id",
                        "course_code",
                        "academic_year",
                        "term",
                        "serial_no",
                        "class_code",
                        "schedule_text",
                        "location_text",
                        "status",
                    )
                }
                for o in offerings
            ],
        )
        insert(
            conn,
            "offering_instructor",
            [
                {"offering_id": o["offering_id"], "instructor_id": i}
                for o in offerings
                for i in o["instructor_ids"]
            ],
        )
        insert(
            conn,
            "external_article",
            [
                {
                    "article_id": a["article_id"],
                    "platform": a["platform"],
                    "original_url": a["url"],
                    "title": a["title"],
                    "posted_at": a["posted_at"],
                    "crawled_at": a["crawled_at"],
                    "is_multi_course": a["is_multi_course"],
                    "status": a["status"],
                }
                for a in seed["articles"]
            ],
        )
        insert(
            conn,
            "remark",
            [
                {
                    "remark_id": r["remark_id"],
                    "offering_id": r["offering_id"],
                    "quality_score": r["quality"],
                    "coolness_score": r["coolness"],
                    "sweetness_score": r["sweetness"],
                    "substance_score": r["substance"],
                    "score_source": r["score_source"],
                    "status": r["status"],
                    "like_count": len(r["likes"]),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "published_at": r["published_at"],
                }
                for r in remarks
            ],
        )
        insert(
            conn,
            "internal_review",
            [
                {
                    "remark_id": r["remark_id"],
                    "author_id": r["author_id"],
                    "content": r["content"] or "",
                    "is_anonymous": r["is_anonymous"],
                }
                for r in remarks
                if r["kind"] == "internal"
            ],
        )
        insert(
            conn,
            "external_review",
            [
                {"remark_id": r["remark_id"], "article_id": r["article_id"]}
                for r in remarks
                if r["kind"] == "external"
            ],
        )
        insert(
            conn,
            "remark_tag",
            [{"remark_id": r["remark_id"], "tag": t} for r in remarks for t in r["tags"]],
        )
        insert(
            conn,
            "remark_like",
            [
                {
                    "user_id": uid,
                    "remark_id": r["remark_id"],
                    "created_at": r["published_at"] or r["created_at"],
                }
                for r in remarks
                for uid in r["likes"]
            ],
        )
        insert(
            conn,
            "bookmark",
            [
                {
                    "user_id": b["user_id"],
                    "remark_id": r["remark_id"],
                    "created_at": b["created_at"],
                }
                for r in remarks
                for b in r["bookmarks"]
            ],
        )
        insert(
            conn,
            "comment",
            [
                {key: c[key] for key in ("comment_id", "remark_id", "user_id", "content", "status")}
                | {"created_at": c["created_at"], "updated_at": c["updated_at"]}
                for c in seed["comments"]
            ],
        )
        insert(
            conn,
            "grade_report",
            [
                {
                    "report_id": g["report_id"],
                    "class_size": g["class_size"],
                    **{f"pct_{k}": g["pct"][k] for k in GRADE_KEYS},
                    "offering_id": g["offering_id"],
                    "submitter_id": g["submitter_id"],
                    "reviewer_id": g["reviewer_admin_id"],
                    "status": g["status"],
                    "submitted_at": g["submitted_at"],
                    "reviewed_at": g["reviewed_at"],
                }
                for g in seed["grades"]
            ],
        )
        logs = seed["logs"]
        insert(
            conn,
            "moderation_log",
            [
                {key: log[key] for key in ("log_id", "remark_id", "admin_id", "action", "reason")}
                | {"action_at": log["action_at"]}
                for log in logs
                if log["target_type"] == "remark"
            ],
        )
        insert(
            conn,
            "comment_moderation_log",
            [
                {key: log[key] for key in ("log_id", "comment_id", "admin_id", "action", "reason")}
                | {"action_at": log["action_at"]}
                for log in logs
                if log["target_type"] == "comment"
            ],
        )
        for table, column in IDENTITY_COLUMNS:
            conn.execute(
                sql.SQL(
                    "SELECT setval(pg_get_serial_sequence({t}, {c}), "
                    "(SELECT COALESCE(max({col}), 0) + 1 FROM {tbl}), false)"
                ).format(
                    t=sql.Literal(table),
                    c=sql.Literal(column),
                    col=sql.Identifier(column),
                    tbl=sql.Identifier(table),
                )
            )


# --------------------------------------------------------------------------
# MongoDB
# --------------------------------------------------------------------------


def drop_stale_databases(client: MongoClient, prefix: str) -> None:
    try:
        names = client.list_database_names()
    except Exception:  # 帳號沒有列出資料庫的權限時略過
        return
    for name in names:
        if name.startswith(prefix) and is_stale(name, prefix):
            client.drop_database(name)


def visitor(n: int) -> str:
    return str(uuid.UUID(int=n, version=4))


def behavior_events(now: datetime) -> dict[str, list[dict[str, Any]]]:
    """N01、N02 用的行為事件：都在最近幾天，分析頁的預設期間（近 30 天）找得到。"""

    def search(q: str, result_count: int, who: int, hours_ago: float) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "schema_version": SCHEMA_VERSION,
            "ts": now - timedelta(hours=hours_ago),
            "visitor_id": visitor(who),
            "is_registered": False,
            "q_raw": q,
            "q_norm": q,
            "filters": {},
            "sort": {"field": "avg_score", "order": "desc"},
            "result_count": result_count,
            "has_more": False,
            "latency_ms": 40,
        }

    def view(code: str, who: int, hours_ago: float) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "schema_version": SCHEMA_VERSION,
            "ts": now - timedelta(hours=hours_ago),
            "visitor_id": visitor(who),
            "is_registered": False,
            "course_code": code,
            "referrer": "search",
        }

    searches = [search("機器學習導論", 0, who, 10 + who) for who in (1, 2, 3, 4, 1)]
    searches += [search("通識 a8", 0, who, 30 + who) for who in (5, 6, 7)]
    searches += [search("體育 羽球", 3, 8, 90)] + [
        search("體育 羽球", 0, who, 40 + who) for who in (8, 9, 10)
    ]
    searches += [search("資料庫", 5, who, 5 + who) for who in (1, 2, 3)]
    views = [view("FIN3001", who, 20 + who) for who in (1, 2, 3, 4, 5, 1)]
    views += [view("MATH1201", who, 50 + who) for who in (2, 3, 6, 2)]
    views += [view("ME3003", who, 60 + who) for who in (7, 8, 7)]
    views += [view("IM3009", who, 70 + who) for who in (1, 9)]
    return {SEARCH_EVENTS: searches, COURSE_VIEW_EVENTS: views}


def seed_mongo(db: MongoDatabase) -> None:
    for name in db.list_collection_names():
        db.drop_collection(name)
    mongotools.setup_collections(db)
    for collection, documents in behavior_events(datetime.now(UTC)).items():
        db[collection].insert_many(documents)


# --------------------------------------------------------------------------
# 應用程式
# --------------------------------------------------------------------------


def build_app(
    settings: Settings,
    url: str,
    schema: str,
    seed: dict[str, Any],
    mongo_db: MongoDatabase,
    shutdown: Callable[[], None],
) -> FastAPI:
    def configure(conn: psycopg.Connection) -> None:
        migrate.use_schema(conn, schema)
        conn.commit()

    app = create_app(settings, db=Database(url, max_size=8, configure=configure), start_jobs=False)
    password_hash = hash_password(seed["password"], BCRYPT_COST)

    def reset() -> None:
        with psycopg.connect(url, autocommit=True, connect_timeout=15) as conn:
            migrate.use_schema(conn, schema)
            seed_postgres(conn, seed, password_hash)
        seed_mongo(mongo_db)
        app.state.login_limiter = LoginLimiter(
            settings.login_max_failures, settings.login_window_seconds
        )

    @app.post("/__e2e__/reset", include_in_schema=False)
    def reset_endpoint() -> dict[str, bool]:
        reset()
        return {"ok": True}

    # Windows 上 Playwright 結束時會強制終止這個行程，來不及清理；所以測試結束時
    # （globalTeardown）先呼叫這個端點刪除專用的 schema 與 MongoDB 資料庫，再停止伺服器。
    @app.post("/__e2e__/shutdown", include_in_schema=False)
    def shutdown_endpoint() -> dict[str, bool]:
        shutdown()
        return {"ok": True}

    reset()
    return app


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="端對端測試用的後端")
    parser.add_argument("--seed", required=True, help="export-seed.ts 產生的 JSON")
    parser.add_argument("--port", type=int, default=8199)
    parser.add_argument("--frontend-origin", default="http://localhost:5199")
    args = parser.parse_args(argv)

    base = Settings()
    url = base.test_database_url_direct
    if not url or not base.mongodb_uri:
        print("缺少 TEST_DATABASE_URL_DIRECT 或 MONGODB_URI（見 .env.example）", file=sys.stderr)
        return 2
    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    tag = run_tag()
    schema = f"{SCHEMA_PREFIX}{tag}"
    mongo_prefix = f"{base.mongodb_test_db}_e2e_"
    mongo_name = f"{mongo_prefix}{tag}"
    settings = base.model_copy(
        update={
            "app_env": "development",
            "database_url": url,
            "mongodb_db": mongo_name,
            "gemini_api_key": None,  # 不呼叫 Gemini
            "ai_jobs_enabled": False,
            "jwt_secret": secrets.token_urlsafe(48),
            "bcrypt_cost": BCRYPT_COST,
            "frontend_origins": args.frontend_origin,
            "current_academic_year": seed["current"]["academic_year"],
            "current_term": seed["current"]["term"],
        }
    )

    mongo = MongoClient(base.mongodb_uri, serverSelectionTimeoutMS=15000, tz_aware=True)
    drop_stale_databases(mongo, mongo_prefix)
    server: uvicorn.Server | None = None
    cleaned = threading.Lock()
    done = False

    def cleanup() -> None:
        nonlocal done
        with cleaned:
            if done:
                return
            done = True
            with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin_conn:
                admin_conn.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )
            mongo.drop_database(mongo_name)

    def shutdown() -> None:
        cleanup()
        if server is not None:
            server.should_exit = True

    try:
        with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin_conn:
            drop_stale_schemas(admin_conn)
            admin_conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            migrate.use_schema(admin_conn, schema)
            migrate.apply_migrations(admin_conn)
        app = build_app(settings, url, schema, seed, mongo[mongo_name], shutdown)
        print(f"端對端測試後端：schema {schema}、MongoDB {mongo_name}", flush=True)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning")
        )
        server.run()
    finally:
        cleanup()
        mongo.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
