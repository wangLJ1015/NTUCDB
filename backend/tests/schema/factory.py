"""測試資料：替每張表寫入一列合法的資料，沒指定的欄位自動補上（含需要的上層列）。

每張表的 INSERT 都是寫死的完整語句，所有欄位都明確給值（migration 不設 DEFAULT）。
代理鍵由這裡以遞增的數字指定，從 1,000,000 起跳，不會和種子資料或自動產生的值衝突。
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg

_sequence = itertools.count(1_000_000)

INSERTS: dict[str, str] = {
    "app_user": """
        INSERT INTO app_user
            (user_id, username, email, password_hash, account_status, created_at)
        VALUES (%(user_id)s, %(username)s, %(email)s, %(password_hash)s,
                %(account_status)s, %(created_at)s)
        RETURNING *""",
    "admin": """
        INSERT INTO admin (admin_id, user_id)
        VALUES (%(admin_id)s, %(user_id)s)
        RETURNING *""",
    "department": """
        INSERT INTO department (dept_code, dept_name, college_name, status)
        VALUES (%(dept_code)s, %(dept_name)s, %(college_name)s, %(status)s)
        RETURNING *""",
    "instructor": """
        INSERT INTO instructor (instructor_id, instructor_name, dept_code, status)
        VALUES (%(instructor_id)s, %(instructor_name)s, %(dept_code)s, %(status)s)
        RETURNING *""",
    "course": """
        INSERT INTO course
            (course_code, course_identifier, course_name, credits, dept_code,
             merged_into, ai_summary, ai_summary_updated_at, status)
        VALUES (%(course_code)s, %(course_identifier)s, %(course_name)s, %(credits)s,
                %(dept_code)s, %(merged_into)s, %(ai_summary)s,
                %(ai_summary_updated_at)s, %(status)s)
        RETURNING *""",
    "course_term": """
        INSERT INTO course_term (course_code, academic_year, term, course_name)
        VALUES (%(course_code)s, %(academic_year)s, %(term)s, %(course_name)s)
        RETURNING *""",
    "course_offering": """
        INSERT INTO course_offering
            (offering_id, course_code, academic_year, term, serial_no, class_code,
             schedule_text, location_text, status)
        VALUES (%(offering_id)s, %(course_code)s, %(academic_year)s, %(term)s,
                %(serial_no)s, %(class_code)s, %(schedule_text)s, %(location_text)s,
                %(status)s)
        RETURNING *""",
    "offering_instructor": """
        INSERT INTO offering_instructor (offering_id, instructor_id)
        VALUES (%(offering_id)s, %(instructor_id)s)
        RETURNING *""",
    "remark": """
        INSERT INTO remark
            (remark_id, offering_id, quality_score, coolness_score, sweetness_score,
             substance_score, score_source, status, like_count,
             created_at, updated_at, published_at)
        VALUES (%(remark_id)s, %(offering_id)s, %(quality_score)s, %(coolness_score)s,
                %(sweetness_score)s, %(substance_score)s, %(score_source)s, %(status)s,
                %(like_count)s, %(created_at)s, %(updated_at)s, %(published_at)s)
        RETURNING *""",
    "remark_tag": """
        INSERT INTO remark_tag (remark_id, tag)
        VALUES (%(remark_id)s, %(tag)s)
        RETURNING *""",
    "internal_review": """
        INSERT INTO internal_review (remark_id, author_id, content, is_anonymous)
        VALUES (%(remark_id)s, %(author_id)s, %(content)s, %(is_anonymous)s)
        RETURNING *""",
    "external_article": """
        INSERT INTO external_article
            (article_id, platform, original_url, title, posted_at, crawled_at,
             is_multi_course, status)
        VALUES (%(article_id)s, %(platform)s, %(original_url)s, %(title)s,
                %(posted_at)s, %(crawled_at)s, %(is_multi_course)s, %(status)s)
        RETURNING *""",
    "external_review": """
        INSERT INTO external_review (remark_id, article_id)
        VALUES (%(remark_id)s, %(article_id)s)
        RETURNING *""",
    "comment": """
        INSERT INTO comment
            (comment_id, remark_id, user_id, content, status, created_at, updated_at)
        VALUES (%(comment_id)s, %(remark_id)s, %(user_id)s, %(content)s, %(status)s,
                %(created_at)s, %(updated_at)s)
        RETURNING *""",
    "bookmark": """
        INSERT INTO bookmark (user_id, remark_id, created_at)
        VALUES (%(user_id)s, %(remark_id)s, %(created_at)s)
        RETURNING *""",
    "remark_like": """
        INSERT INTO remark_like (user_id, remark_id, created_at)
        VALUES (%(user_id)s, %(remark_id)s, %(created_at)s)
        RETURNING *""",
    "moderation_log": """
        INSERT INTO moderation_log (log_id, remark_id, admin_id, action, reason, action_at)
        VALUES (%(log_id)s, %(remark_id)s, %(admin_id)s, %(action)s, %(reason)s,
                %(action_at)s)
        RETURNING *""",
    "comment_moderation_log": """
        INSERT INTO comment_moderation_log
            (log_id, comment_id, admin_id, action, reason, action_at)
        VALUES (%(log_id)s, %(comment_id)s, %(admin_id)s, %(action)s, %(reason)s,
                %(action_at)s)
        RETURNING *""",
    "grade_report": """
        INSERT INTO grade_report
            (report_id, class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b,
             pct_b_minus, pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id,
             submitter_id, reviewer_id, status, submitted_at, reviewed_at)
        VALUES (%(report_id)s, %(class_size)s, %(pct_a_plus)s, %(pct_a)s,
                %(pct_a_minus)s, %(pct_b_plus)s, %(pct_b)s, %(pct_b_minus)s,
                %(pct_c_plus)s, %(pct_c)s, %(pct_c_minus)s, %(pct_f)s, %(offering_id)s,
                %(submitter_id)s, %(reviewer_id)s, %(status)s, %(submitted_at)s,
                %(reviewed_at)s)
        RETURNING *""",
}

PCT_COLUMNS = (
    "pct_a_plus",
    "pct_a",
    "pct_a_minus",
    "pct_b_plus",
    "pct_b",
    "pct_b_minus",
    "pct_c_plus",
    "pct_c",
    "pct_c_minus",
    "pct_f",
)

Builder = Callable[["Factory"], Any]

# 班次參照 COURSE_TERM（3.0.4 P4-3）。寫入班次前先補上它的課程學期；課程不存在、
# 學年或學期為空、學期不在值域內時不補，讓班次自己的約束（外鍵、NOT NULL、CHECK）報錯。
ENSURE_COURSE_TERM = """
    INSERT INTO course_term (course_code, academic_year, term, course_name)
    SELECT %(course_code)s::varchar, %(academic_year)s::smallint, %(term)s::smallint, '測試課程'
    WHERE EXISTS (SELECT 1 FROM course WHERE course_code = %(course_code)s::varchar)
    ON CONFLICT (course_code, academic_year, term) DO NOTHING"""


def _const(value: Any) -> Builder:
    return lambda _factory: value


def _now(_factory: Factory) -> datetime:
    return datetime.now(UTC)


def _parent(table: str, key: str) -> Builder:
    return lambda factory: factory.insert(table)[key]


def _internal_remark_id(factory: Factory) -> int:
    return factory.internal_remark()["remark_id"]


# 每張表每個欄位的預設值；順序與資料字典相同。被測試覆寫的欄位不會呼叫這裡的函式，
# 所以覆寫外鍵時不會多建立一列上層資料。
BUILDERS: dict[str, dict[str, Builder]] = {
    "app_user": {
        "user_id": lambda f: f.next_id(),
        "username": lambda f: f"user{f.next_id()}",
        "email": lambda f: f"user{f.next_id()}@example.test",
        "password_hash": _const("!"),
        "account_status": _const("Active"),
        "created_at": _now,
    },
    "admin": {
        "admin_id": lambda f: f.next_id(),
        "user_id": _parent("app_user", "user_id"),
    },
    "department": {
        "dept_code": lambda f: f"D{f.next_id()}",
        "dept_name": lambda f: f"測試系所{f.next_id()}",
        "college_name": _const("測試學院"),
        "status": _const("Active"),
    },
    "instructor": {
        "instructor_id": lambda f: f.next_id(),
        "instructor_name": _const("測試教師"),
        "dept_code": _parent("department", "dept_code"),
        "status": _const("Active"),
    },
    "course": {
        "course_code": lambda f: f"C{f.next_id()}",
        "course_identifier": lambda f: f"I{f.next_id()}",
        "course_name": _const("測試課程"),
        "credits": _const(3),
        "dept_code": _parent("department", "dept_code"),
        "merged_into": _const(None),
        "ai_summary": _const(None),
        "ai_summary_updated_at": _const(None),
        "status": _const("Active"),
    },
    "course_term": {
        "course_code": _parent("course", "course_code"),
        "academic_year": _const(115),
        "term": _const(1),
        "course_name": _const("測試課程"),
    },
    "course_offering": {
        "offering_id": lambda f: f.next_id(),
        "course_code": _parent("course", "course_code"),
        "academic_year": _const(115),
        "term": _const(1),
        "serial_no": lambda f: f"S{f.next_id()}",
        "class_code": _const(None),
        "schedule_text": _const(None),
        "location_text": _const(None),
        "status": _const("Active"),
    },
    "offering_instructor": {
        "offering_id": _parent("course_offering", "offering_id"),
        "instructor_id": _parent("instructor", "instructor_id"),
    },
    "remark": {
        "remark_id": lambda f: f.next_id(),
        "offering_id": _parent("course_offering", "offering_id"),
        "quality_score": _const(3),
        "coolness_score": _const(3),
        "sweetness_score": _const(3),
        "substance_score": _const(3),
        "score_source": _const("User"),
        "status": _const("Published"),
        "like_count": _const(0),
        "created_at": _now,
        "updated_at": _now,
        "published_at": _now,
    },
    "remark_tag": {
        "remark_id": _internal_remark_id,
        "tag": _const("涼"),
    },
    "internal_review": {
        "remark_id": _parent("remark", "remark_id"),
        "author_id": _parent("app_user", "user_id"),
        "content": _const("測試評價內文"),
        "is_anonymous": _const(False),
    },
    "external_article": {
        "article_id": lambda f: f.next_id(),
        "platform": _const("PTT"),
        "original_url": lambda f: f"https://www.ptt.cc/bbs/NTUcourse/M.{f.next_id()}.A.html",
        "title": _const("[評價] 測試文章"),
        "posted_at": _const(None),
        "crawled_at": _now,
        "is_multi_course": _const(False),
        "status": _const("Active"),
    },
    "external_review": {
        "remark_id": _parent("remark", "remark_id"),
        "article_id": _parent("external_article", "article_id"),
    },
    "comment": {
        "comment_id": lambda f: f.next_id(),
        "remark_id": _internal_remark_id,
        "user_id": _parent("app_user", "user_id"),
        "content": _const("測試留言"),
        "status": _const("Visible"),
        "created_at": _now,
        "updated_at": _now,
    },
    "bookmark": {
        "user_id": _parent("app_user", "user_id"),
        "remark_id": _internal_remark_id,
        "created_at": _now,
    },
    "remark_like": {
        "user_id": _parent("app_user", "user_id"),
        "remark_id": _internal_remark_id,
        "created_at": _now,
    },
    "moderation_log": {
        "log_id": lambda f: f.next_id(),
        "remark_id": _internal_remark_id,
        "admin_id": _parent("admin", "admin_id"),
        "action": _const("Approve"),
        "reason": _const(None),
        "action_at": _now,
    },
    "comment_moderation_log": {
        "log_id": lambda f: f.next_id(),
        "comment_id": _parent("comment", "comment_id"),
        "admin_id": _parent("admin", "admin_id"),
        "action": _const("Hide"),
        "reason": _const("測試原因"),
        "action_at": _now,
    },
    "grade_report": {
        "report_id": lambda f: f.next_id(),
        "class_size": _const(50),
        "pct_a_plus": _const(Decimal("20.00")),
        **{column: _const(None) for column in PCT_COLUMNS[1:]},
        "offering_id": _parent("course_offering", "offering_id"),
        "submitter_id": _parent("app_user", "user_id"),
        "reviewer_id": _const(None),
        "status": _const("Published"),
        "submitted_at": _now,
        "reviewed_at": _const(None),
    },
}


class Factory:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    @staticmethod
    def next_id() -> int:
        return next(_sequence)

    def insert(self, table: str, **overrides: Any) -> dict[str, Any]:
        """寫入一列並回傳整列；overrides 中的欄位照給定的值（包含 None）。"""
        builders = BUILDERS[table]
        unknown = set(overrides) - set(builders)
        if unknown:
            raise KeyError(f"{table} 沒有欄位 {sorted(unknown)}")
        values = {
            column: overrides[column] if column in overrides else build(self)
            for column, build in builders.items()
        }
        if (
            table == "course_offering"
            and None not in (values["course_code"], values["academic_year"], values["term"])
            and values["term"] in (1, 2, 3)
        ):
            self.conn.execute(ENSURE_COURSE_TERM, values)
        row = self.conn.execute(INSERTS[table], values).fetchone()
        assert row is not None
        return row

    def internal_remark(self, **remark_overrides: Any) -> dict[str, Any]:
        """一份完整的站內評價（REMARK 加 INTERNAL_REVIEW）；回傳 REMARK 列。"""
        remark = self.insert("remark", **remark_overrides)
        self.insert("internal_review", remark_id=remark["remark_id"])
        return remark

    def external_remark(self, article_id: int, **remark_overrides: Any) -> dict[str, Any]:
        """一份完整的站外評價（REMARK 加 EXTERNAL_REVIEW）；回傳 REMARK 列。"""
        remark = self.insert("remark", **remark_overrides)
        self.insert("external_review", remark_id=remark["remark_id"], article_id=article_id)
        return remark
