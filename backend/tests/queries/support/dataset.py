"""已知答案的測試資料：以 Python 物件描述 19 張表的內容。

每個查詢的測試各自用 `Dataset` 建一份小型資料（誰發了哪份評價、哪份成績是最新的……），
同一份資料有兩個用途：

* 寫進資料庫，讓組員的查詢在上面執行；
* 交給 `oracles.py` 以 Python 算出預期結果（也是 fake repository 的資料來源）。

所有欄位都明確給值；代理鍵從 1 起依序編號，所以測試可以直接寫出預期的代號。
時間一律用 `ts("2026-03-01 10:00")` 表示台北時間。
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import psycopg

from tests.schema.factory import INSERTS

TAIPEI = timezone(timedelta(hours=8))

# 寫入資料庫的順序（先寫被參照的表）。
TABLE_ORDER = (
    "app_user",
    "admin",
    "department",
    "instructor",
    "course",
    "course_term",
    "course_offering",
    "offering_instructor",
    "remark",
    "internal_review",
    "external_article",
    "external_review",
    "remark_tag",
    "comment",
    "bookmark",
    "remark_like",
    "moderation_log",
    "comment_moderation_log",
    "grade_report",
)

GRADES = (
    "a_plus",
    "a",
    "a_minus",
    "b_plus",
    "b",
    "b_minus",
    "c_plus",
    "c",
    "c_minus",
    "f",
)

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=TAIPEI)


def ts(text: str) -> datetime:
    """`2026-03-01 10:00` 或 `2026-03-01 10:00:30`（台北時間）。"""
    fmt = "%Y-%m-%d %H:%M:%S" if text.count(":") == 2 else "%Y-%m-%d %H:%M"
    return datetime.strptime(text, fmt).replace(tzinfo=TAIPEI)


class Dataset:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {name: [] for name in TABLE_ORDER}
        self._counters: dict[str, Any] = defaultdict(lambda: itertools.count(1))
        # MongoDB 的行為資料（N01、N02）：集合名稱 → 文件。
        self.events: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def _next(self, name: str) -> int:
        return next(self._counters[name])

    def _row(self, table: str, key: str, value: Any) -> dict[str, Any]:
        return next(row for row in self.tables[table] if row[key] == value)

    # ---- 使用者 ----------------------------------------------------------

    def user(
        self,
        username: str,
        *,
        status: str = "Active",
        email: str | None = None,
        created_at: datetime = T0,
        admin: bool = False,
    ) -> int:
        user_id = self._next("user")
        self.tables["app_user"].append(
            {
                "user_id": user_id,
                "username": username,
                "email": email or f"{username}@example.invalid",
                "password_hash": f"hash-of-{username}",
                "account_status": status,
                "created_at": created_at,
            }
        )
        if admin:
            self.admin(user_id)
        return user_id

    def admin(self, user_id: int) -> int:
        admin_id = self._next("admin")
        self.tables["admin"].append({"admin_id": admin_id, "user_id": user_id})
        return admin_id

    def admin_id_of(self, user_id: int) -> int:
        return self._row("admin", "user_id", user_id)["admin_id"]

    # ---- 主檔 ------------------------------------------------------------

    def dept(self, code: str, name: str, college: str, *, status: str = "Active") -> str:
        self.tables["department"].append(
            {"dept_code": code, "dept_name": name, "college_name": college, "status": status}
        )
        return code

    def instructor(self, name: str, dept: str | None = None, *, status: str = "Active") -> int:
        instructor_id = self._next("instructor")
        self.tables["instructor"].append(
            {
                "instructor_id": instructor_id,
                "instructor_name": name,
                "dept_code": dept,
                "status": status,
            }
        )
        return instructor_id

    def course(
        self,
        code: str,
        name: str,
        dept: str,
        *,
        identifier: str | None = None,
        credits: int = 3,
        merged_into: str | None = None,
        ai_summary: str | None = None,
        ai_summary_updated_at: datetime | None = None,
        status: str = "Active",
    ) -> str:
        self.tables["course"].append(
            {
                "course_code": code,
                "course_identifier": identifier or f"ID {code}",
                "course_name": name,
                "credits": credits,
                "dept_code": dept,
                "merged_into": merged_into,
                "ai_summary": ai_summary,
                "ai_summary_updated_at": ai_summary_updated_at,
                "status": status,
            }
        )
        return code

    def offering(
        self,
        course: str,
        year: int,
        term: int,
        serial: str,
        instructors: list[int],
        *,
        class_code: str | None = None,
        name: str | None = None,
        schedule: str | None = None,
        location: str | None = None,
        status: str = "Active",
    ) -> int:
        offering_id = self._next("offering")
        self._course_term(course, year, term, name)
        self.tables["course_offering"].append(
            {
                "offering_id": offering_id,
                "course_code": course,
                "academic_year": year,
                "term": term,
                "serial_no": serial,
                "class_code": class_code,
                "schedule_text": schedule,
                "location_text": location,
                "status": status,
            }
        )
        for instructor_id in instructors:
            self.tables["offering_instructor"].append(
                {"offering_id": offering_id, "instructor_id": instructor_id}
            )
        return offering_id

    def _course_term(self, course: str, year: int, term: int, name: str | None) -> None:
        """班次的當期課名存在 COURSE_TERM（3.0.4 P4-3）；同課同學期的各班共用一個。

        `name` 為空時沿用已有的課程學期，沒有就取課程目前的課名。同課同學期給了不同的
        課名時直接報錯（BR-09），因為資料庫也存不下。
        """
        existing = next(
            (
                row
                for row in self.tables["course_term"]
                if (row["course_code"], row["academic_year"], row["term"]) == (course, year, term)
            ),
            None,
        )
        if existing is None:
            self.tables["course_term"].append(
                {
                    "course_code": course,
                    "academic_year": year,
                    "term": term,
                    "course_name": name
                    or self._row("course", "course_code", course)["course_name"],
                }
            )
        elif name is not None and name != existing["course_name"]:
            raise ValueError(f"{course} {year}-{term} 已有當期課名 {existing['course_name']}")

    # ---- 評價 ------------------------------------------------------------

    def _remark(
        self,
        offering: int,
        scores: tuple[int, int, int, int],
        status: str,
        source: str,
        created_at: datetime,
        updated_at: datetime | None,
        published_at: datetime | None | str,
        tags: tuple[str, ...],
    ) -> int:
        remark_id = self._next("remark")
        if published_at == "auto":
            published_at = (
                created_at + timedelta(hours=1) if status in ("Published", "Hidden") else None
            )
        self.tables["remark"].append(
            {
                "remark_id": remark_id,
                "offering_id": offering,
                "quality_score": scores[0],
                "coolness_score": scores[1],
                "sweetness_score": scores[2],
                "substance_score": scores[3],
                "score_source": source,
                "status": status,
                "like_count": 0,
                "created_at": created_at,
                "updated_at": updated_at or created_at,
                "published_at": published_at,
            }
        )
        for tag in tags:
            self.tables["remark_tag"].append({"remark_id": remark_id, "tag": tag})
        return remark_id

    def internal(
        self,
        offering: int,
        author: int,
        scores: tuple[int, int, int, int] = (3, 3, 3, 3),
        *,
        status: str = "Published",
        anonymous: bool = False,
        content: str | None = None,
        created_at: datetime = T0,
        updated_at: datetime | None = None,
        published_at: datetime | None | str = "auto",
        tags: tuple[str, ...] = (),
        source: str = "User",
    ) -> int:
        remark_id = self._remark(
            offering, scores, status, source, created_at, updated_at, published_at, tags
        )
        self.tables["internal_review"].append(
            {
                "remark_id": remark_id,
                "author_id": author,
                "content": content if content is not None else f"站內評價 {remark_id} 的內文",
                "is_anonymous": anonymous,
            }
        )
        return remark_id

    def article(
        self,
        title: str,
        *,
        platform: str = "PTT",
        url: str | None = None,
        posted_at: datetime | None = T0,
        crawled_at: datetime = T0,
        multi: bool = False,
        status: str = "Active",
    ) -> int:
        article_id = self._next("article")
        self.tables["external_article"].append(
            {
                "article_id": article_id,
                "platform": platform,
                "original_url": url or f"https://forum.example.invalid/post/{article_id}",
                "title": title,
                "posted_at": posted_at,
                "crawled_at": crawled_at,
                "is_multi_course": multi,
                "status": status,
            }
        )
        return article_id

    def external(
        self,
        offering: int,
        article: int,
        scores: tuple[int, int, int, int] = (3, 3, 3, 3),
        *,
        status: str = "Published",
        created_at: datetime = T0,
        updated_at: datetime | None = None,
        published_at: datetime | None | str = "auto",
        tags: tuple[str, ...] = (),
        source: str = "AI",
    ) -> int:
        remark_id = self._remark(
            offering, scores, status, source, created_at, updated_at, published_at, tags
        )
        self.tables["external_review"].append({"remark_id": remark_id, "article_id": article})
        return remark_id

    # ---- 互動 ------------------------------------------------------------

    def like(self, user: int, remark: int, at: datetime = T0) -> None:
        """新增一個讚，並同步 REMARK.like_count（BR-34）。"""
        self.tables["remark_like"].append({"user_id": user, "remark_id": remark, "created_at": at})
        self._row("remark", "remark_id", remark)["like_count"] += 1

    def bookmark(self, user: int, remark: int, at: datetime = T0) -> None:
        self.tables["bookmark"].append({"user_id": user, "remark_id": remark, "created_at": at})

    def comment(
        self,
        remark: int,
        user: int,
        content: str | None = None,
        *,
        status: str = "Visible",
        created_at: datetime = T0,
        updated_at: datetime | None = None,
    ) -> int:
        comment_id = self._next("comment")
        self.tables["comment"].append(
            {
                "comment_id": comment_id,
                "remark_id": remark,
                "user_id": user,
                "content": content if content is not None else f"留言 {comment_id}",
                "status": status,
                "created_at": created_at,
                "updated_at": updated_at or created_at,
            }
        )
        return comment_id

    # ---- 管理紀錄 --------------------------------------------------------

    def log(
        self, remark: int, admin_id: int, action: str, at: datetime, reason: str | None = None
    ) -> int:
        log_id = self._next("moderation_log")
        self.tables["moderation_log"].append(
            {
                "log_id": log_id,
                "remark_id": remark,
                "admin_id": admin_id,
                "action": action,
                "reason": reason,
                "action_at": at,
            }
        )
        return log_id

    def comment_log(
        self, comment: int, admin_id: int, action: str, at: datetime, reason: str | None = None
    ) -> int:
        log_id = self._next("comment_moderation_log")
        self.tables["comment_moderation_log"].append(
            {
                "log_id": log_id,
                "comment_id": comment,
                "admin_id": admin_id,
                "action": action,
                "reason": reason,
                "action_at": at,
            }
        )
        return log_id

    # ---- 成績 ------------------------------------------------------------

    def grade(
        self,
        offering: int,
        submitter: int,
        pct: dict[str, Any],
        *,
        class_size: int | None = None,
        status: str = "Published",
        reviewer: int | None = None,
        submitted_at: datetime = T0,
        reviewed_at: datetime | None = None,
    ) -> int:
        """`pct` 的鍵是 a_plus、a、a_minus……f；沒列出的等第為空值。`reviewer` 是 admin_id。"""
        unknown = set(pct) - set(GRADES)
        if unknown:
            raise ValueError(f"不認得的等第：{sorted(unknown)}")
        report_id = self._next("grade_report")
        row: dict[str, Any] = {"report_id": report_id, "class_size": class_size}
        for grade in GRADES:
            value = pct.get(grade)
            row[f"pct_{grade}"] = None if value is None else Decimal(str(value))
        row.update(
            {
                "offering_id": offering,
                "submitter_id": submitter,
                "reviewer_id": reviewer,
                "status": status,
                "submitted_at": submitted_at,
                "reviewed_at": reviewed_at,
            }
        )
        self.tables["grade_report"].append(row)
        return report_id

    # ---- MongoDB 行為資料 ------------------------------------------------

    def search_event(self, q_norm: str, at: datetime, visitor: str, result_count: int) -> None:
        self.events["search_events"].append(
            {
                "schema_version": 1,
                "ts": at,
                "visitor_id": visitor,
                "is_registered": False,
                "q_raw": q_norm,
                "q_norm": q_norm,
                "filters": {},
                "sort": {"field": "avg_score", "order": "desc"},
                "result_count": result_count,
                "has_more": False,
                "latency_ms": 12,
            }
        )

    def view_event(self, course_code: str, at: datetime, visitor: str) -> None:
        self.events["course_view_events"].append(
            {
                "schema_version": 1,
                "ts": at,
                "visitor_id": visitor,
                "is_registered": False,
                "course_code": course_code,
                "referrer": "search",
            }
        )

    # ---- 寫進資料庫 ------------------------------------------------------

    def _courses_in_insert_order(self) -> list[dict[str, Any]]:
        """被併入的課程要先寫入（merged_into 是指向自己這張表的外鍵）。"""
        pending = list(self.tables["course"])
        done: list[dict[str, Any]] = []
        written: set[str] = set()
        while pending:
            ready = [c for c in pending if c["merged_into"] is None or c["merged_into"] in written]
            if not ready:
                raise ValueError("測試資料中的併入關係成環或指向不存在的課程")
            for course in ready:
                done.append(course)
                written.add(course["course_code"])
                pending.remove(course)
        return done

    def load(self, conn: psycopg.Connection) -> None:
        """在目前的交易中寫入全部資料，並立刻檢查延後到提交時才檢查的約束（G-01）。"""
        with conn.cursor() as cur:
            for table in TABLE_ORDER:
                rows = self._courses_in_insert_order() if table == "course" else self.tables[table]
                if rows:
                    cur.executemany(INSERTS[table], rows)
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
