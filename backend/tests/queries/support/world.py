"""測試資料的索引與共用的計算規則（query_catalog.md 第 1 節的通用要求）。

`oracles.py` 用這裡的工具，以 Python 算出每個查詢的預期結果。這裡只做記憶體中的計算，
不連資料庫、不含任何 SQL。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from math import floor
from typing import Any

from tests.queries.support.dataset import GRADES, Dataset

ANONYMOUS = "匿名"
DELETED_USER = "已刪除的使用者"
SCORE_KEYS = ("quality_score", "coolness_score", "sweetness_score", "substance_score")

Row = dict[str, Any]


def rnd(value: Fraction | int | Decimal | None, places: int = 2) -> Decimal | None:
    """四捨五入（.5 一律進位到離零較遠的一方，與 PostgreSQL 的 numeric 相同）。"""
    if value is None:
        return None
    scaled = Fraction(value) * 10**places
    magnitude = floor(abs(scaled) + Fraction(1, 2))
    return Decimal(magnitude if scaled >= 0 else -magnitude).scaleb(-places)


def mean(values: Iterable[Any]) -> Fraction | None:
    items = [Fraction(v) for v in values]
    return sum(items, Fraction(0)) / len(items) if items else None


def order_by(rows: list[Any], *keys: tuple[Callable[[Any], Any], str]) -> list[Any]:
    """依多個排序鍵排序。每個鍵是（取值函式, 方向），方向為：

    asc、desc，或加上空值位置的 asc_nulls_first、desc_nulls_last 等。
    沒寫空值位置時，遞增的空值在最後、遞減的空值在最前（PostgreSQL 的預設）。
    """
    result = list(rows)
    for func, spec in reversed(keys):
        desc = spec.startswith("desc")
        nulls_first = spec.endswith("nulls_first") or (desc and not spec.endswith("nulls_last"))
        present = [row for row in result if func(row) is not None]
        missing = [row for row in result if func(row) is None]
        present.sort(key=func, reverse=desc)
        result = missing + present if nulls_first else present + missing
    return result


def page(rows: list[Any], limit: int | None, offset: int = 0) -> list[Any]:
    return rows[offset:] if limit is None else rows[offset : offset + limit]


class World:
    def __init__(self, dataset: Dataset, now: datetime | None = None) -> None:
        tables = dataset.tables
        self.now = now
        self.events = dataset.events
        self.users = {r["user_id"]: r for r in tables["app_user"]}
        self.admin_of_user = {r["user_id"]: r["admin_id"] for r in tables["admin"]}
        self.user_of_admin = {r["admin_id"]: r["user_id"] for r in tables["admin"]}
        self.depts = {r["dept_code"]: r for r in tables["department"]}
        self.instructors = {r["instructor_id"]: r for r in tables["instructor"]}
        self.courses = {r["course_code"]: r for r in tables["course"]}
        # 當期課名存在 COURSE_TERM（3.0.4 P4-3，通用要求 15）；這裡把它併進班次，
        # 讓預期結果照舊以 offering["offering_course_name"] 取得。
        term_names = {
            (r["course_code"], r["academic_year"], r["term"]): r["course_name"]
            for r in tables["course_term"]
        }
        self.offerings = {
            r["offering_id"]: {
                **r,
                "offering_course_name": term_names[
                    (r["course_code"], r["academic_year"], r["term"])
                ],
            }
            for r in tables["course_offering"]
        }
        self.teachers: dict[int, list[int]] = {oid: [] for oid in self.offerings}
        for r in tables["offering_instructor"]:
            self.teachers[r["offering_id"]].append(r["instructor_id"])
        for ids in self.teachers.values():
            ids.sort()
        self.remarks = {r["remark_id"]: r for r in tables["remark"]}
        self.internal = {r["remark_id"]: r for r in tables["internal_review"]}
        self.external = {r["remark_id"]: r for r in tables["external_review"]}
        self.articles = {r["article_id"]: r for r in tables["external_article"]}
        self.tags: dict[int, list[str]] = {rid: [] for rid in self.remarks}
        for r in tables["remark_tag"]:
            self.tags[r["remark_id"]].append(r["tag"])
        for tags in self.tags.values():
            tags.sort()
        self.comments = {r["comment_id"]: r for r in tables["comment"]}
        self.likes = {(r["user_id"], r["remark_id"]) for r in tables["remark_like"]}
        self.bookmarks = {(r["user_id"], r["remark_id"]): r for r in tables["bookmark"]}
        self.logs = list(tables["moderation_log"])
        self.comment_logs = list(tables["comment_moderation_log"])
        self.grades = {r["report_id"]: r for r in tables["grade_report"]}

    # ---- 課程與班次 ------------------------------------------------------

    def final_code(self, code: str) -> str:
        """通用要求 5：沿 merged_into 跟到最末端。"""
        while self.courses[code]["merged_into"] is not None:
            code = self.courses[code]["merged_into"]
        return code

    def merged_from(self, code: str) -> list[str]:
        """最終會併入這門課的所有課程（含多層），依課號排序。"""
        return sorted(
            other
            for other in self.courses
            if other != code
            and self.courses[other]["merged_into"] is not None
            and code in self._chain(other)
        )

    def _chain(self, code: str) -> list[str]:
        chain = []
        while self.courses[code]["merged_into"] is not None:
            code = self.courses[code]["merged_into"]
            chain.append(code)
        return chain

    def is_final_active(self, code: str) -> bool:
        course = self.courses[code]
        return course["merged_into"] is None and course["status"] == "Active"

    def course_offerings(self, code: str, *, active_only: bool = False) -> list[Row]:
        return [
            o
            for o in self.offerings.values()
            if o["course_code"] == code and (not active_only or o["status"] == "Active")
        ]

    def teacher_arrays(self, offering_id: int) -> tuple[list[int], list[str]]:
        """通用要求 11：全部教師，依 instructor_id 排序，兩個陣列位置對應。"""
        ids = self.teachers[offering_id]
        return list(ids), [self.instructors[i]["instructor_name"] for i in ids]

    def last_offered(self, code: str) -> tuple[int | None, int | None]:
        terms = [
            (o["academic_year"], o["term"]) for o in self.course_offerings(code, active_only=True)
        ]
        return max(terms) if terms else (None, None)

    # ---- 評價 ------------------------------------------------------------

    def kind(self, remark_id: int) -> str:
        return "internal" if remark_id in self.internal else "external"

    def offering_of(self, remark: Row) -> Row:
        return self.offerings[remark["offering_id"]]

    def course_of(self, remark: Row) -> Row:
        return self.courses[self.offering_of(remark)["course_code"]]

    def offering_remarks(self, offering_id: int, *, published: bool = True) -> list[Row]:
        return [
            r
            for r in self.remarks.values()
            if r["offering_id"] == offering_id and (not published or r["status"] == "Published")
        ]

    def course_remarks(self, code: str, *, published: bool = True) -> list[Row]:
        """通用要求 4：評論該課程目前所有班次的評價。"""
        return [
            r
            for r in self.remarks.values()
            if self.offering_of(r)["course_code"] == code
            and (not published or r["status"] == "Published")
        ]

    @staticmethod
    def avg_score(remark: Row) -> Fraction:
        return Fraction(sum(remark[key] for key in SCORE_KEYS), 4)

    def stats(self, remarks: list[Row]) -> Row:
        """通用要求 6：各項平均、平均分數與站內外筆數（BR-52）。"""
        return {
            "avg_quality": rnd(mean(r["quality_score"] for r in remarks)),
            "avg_coolness": rnd(mean(r["coolness_score"] for r in remarks)),
            "avg_sweetness": rnd(mean(r["sweetness_score"] for r in remarks)),
            "avg_substance": rnd(mean(r["substance_score"] for r in remarks)),
            "avg_score": rnd(mean(self.avg_score(r) for r in remarks)),
            "internal_count": sum(1 for r in remarks if self.kind(r["remark_id"]) == "internal"),
            "external_count": sum(1 for r in remarks if self.kind(r["remark_id"]) == "external"),
        }

    def top_tags(self, remarks: list[Row], limit: int) -> list[str]:
        counts = Counter(tag for r in remarks for tag in self.tags[r["remark_id"]])
        return [tag for tag, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]

    def user_display(self, user_id: int) -> str:
        user = self.users[user_id]
        return DELETED_USER if user["account_status"] == "Deleted" else user["username"]

    def author_display(self, remark_id: int) -> str | None:
        """通用要求 10：匿名一律為「匿名」，站外為空值。"""
        review = self.internal.get(remark_id)
        if review is None:
            return None
        if review["is_anonymous"]:
            return ANONYMOUS
        return self.user_display(review["author_id"])

    def visible_comment_count(self, remark_id: int) -> int:
        return sum(
            1
            for c in self.comments.values()
            if c["remark_id"] == remark_id and c["status"] == "Visible"
        )

    def is_author(self, remark_id: int, user_id: int | None) -> bool:
        review = self.internal.get(remark_id)
        return review is not None and user_id is not None and review["author_id"] == user_id

    def remark_row(self, remark: Row, viewer_id: int | None) -> Row:
        """U04 的全部欄位（U05、U08、B01 共用）。"""
        remark_id = remark["remark_id"]
        offering = self.offering_of(remark)
        course = self.courses[offering["course_code"]]
        ids, names = self.teacher_arrays(offering["offering_id"])
        review = self.internal.get(remark_id)
        link = self.external.get(remark_id)
        article = self.articles[link["article_id"]] if link else None
        return {
            "remark_id": remark_id,
            "kind": self.kind(remark_id),
            "course_code": course["course_code"],
            "course_name": course["course_name"],
            "offering_id": offering["offering_id"],
            "academic_year": offering["academic_year"],
            "term": offering["term"],
            "serial_no": offering["serial_no"],
            "class_code": offering["class_code"],
            "offering_course_name": offering["offering_course_name"],
            "instructor_ids": ids,
            "instructor_names": names,
            "quality_score": remark["quality_score"],
            "coolness_score": remark["coolness_score"],
            "sweetness_score": remark["sweetness_score"],
            "substance_score": remark["substance_score"],
            "avg_score": rnd(self.avg_score(remark)),
            "score_source": remark["score_source"],
            "tags": list(self.tags[remark_id]),
            "like_count": remark["like_count"],
            "comment_count": self.visible_comment_count(remark_id),
            "liked_by_me": viewer_id is not None and (viewer_id, remark_id) in self.likes,
            "bookmarked_by_me": viewer_id is not None and (viewer_id, remark_id) in self.bookmarks,
            "is_mine": self.is_author(remark_id, viewer_id),
            "published_at": remark["published_at"],
            "updated_at": remark["updated_at"],
            "author_display": self.author_display(remark_id),
            "content": review["content"] if review else None,
            "article_id": article["article_id"] if article else None,
            "platform": article["platform"] if article else None,
            "article_title": article["title"] if article else None,
            "article_url": article["original_url"] if article else None,
            "article_posted_at": article["posted_at"] if article else None,
            "article_status": article["status"] if article else None,
        }

    # ---- 成績 ------------------------------------------------------------

    def published_grades(self, offering_id: int, *, exclude: int | None = None) -> list[Row]:
        return [
            g
            for g in self.grades.values()
            if g["offering_id"] == offering_id
            and g["status"] == "Published"
            and g["report_id"] != exclude
        ]

    def latest_grade(self, offering_id: int, *, exclude: int | None = None) -> Row | None:
        """BR-39：submitted_at 最晚者，相同時取 report_id 較大者。"""
        grades = self.published_grades(offering_id, exclude=exclude)
        return max(grades, key=lambda g: (g["submitted_at"], g["report_id"])) if grades else None

    @staticmethod
    def pct_columns(grade: Row | None, prefix: str = "") -> Row:
        return {f"{prefix}pct_{name}": grade[f"pct_{name}"] if grade else None for name in GRADES}

    def is_direct_published(self, grade: Row) -> bool:
        """X04 要求 3：沒有審核者的第一份，或審核者就是投稿者的 Admin 投稿。"""
        if grade["reviewer_id"] is None:
            return grade["status"] == "Published"
        return self.user_of_admin[grade["reviewer_id"]] == grade["submitter_id"]
