"""公開網站用的 Neon `public` branch：刪除合成資料、重新匯入成績（藍圖 3.0.40，Issue #146）。

`public` branch 從 production（Neon `main`）另開，公開網站的資料庫不得含有任何合成資料。
production、繳交的 `backups/` 與報告數字都不動，只在 `public` branch 上做以下整理，
全部在**同一個交易**中執行，任何一步失敗或驗收不通過就整個回滾（驗收 ④）：

1. 記下刪除前全部成績的（班次, 十個比例）多重集合。
2. 刪除合成資料（H-06 的例外只限 `public` branch，擴大 3.0.7 P4-18）：`syn_` 使用者，以及
   他們的站內評價（`remark`、`internal_review`、`remark_tag`）、按讚、收藏、留言、
   `moderation_log`、`comment_moderation_log`。站外評價（PTT 文章＋ AI 判讀，
   `data_provenance.md` 第 1 節）是真實資料，保留。
3. 依 `REMARK_LIKE` 重算 `like_count`。
4. AI 摘要依合成的站內評價生成，依 `transactions.md` 第 5 節的失效方式清空：
   `ai_summary` 設為空值、`ai_summary_updated_at` 設為 `clock_timestamp()`。
5. 刪除全部成績，以 `data/grades/` 的表單統計、`grades.import_grades(synthetic=False)` 重新
   匯入：投稿者一律是 `system`，每個班次的第一份直接公開，其餘留在 Pending。
6. 驗收（提交前在同一個交易內檢查）：
   ① 重新匯入的（班次, 十個比例）多重集合和刪除前完全相同；
   ② `etl.py report` 的檢查全部為 0；
   ③ 合成資料相關的表與 `syn_` 使用者都是 0 筆，帳號只剩 system、admin1、admin2；
   另外確認真實資料的表（主檔、站外文章與站外評價）筆數不變，每個有成績的班次恰好一份
   Published。

只刪除可以確定是合成資料的列（作者或使用者是 `syn_` 的）；不是合成資料卻留在這些表的列
（例如有人在 production 上手動發表的評價）不會被刪除，驗收 ③ 會因此失敗並回滾，由
wangLJ1015 決定怎麼處理。

連線、目標檢查與確認參數在 `scripts/public_branch.py`；這裡只有在給定連線上的處理。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg

from etl import grades, report
from etl.grades import PCT_COLUMNS, FormRow
from etl.nol import NolOffering
from etl.synthetic import USER_PREFIX

KEEP_USERS = ("admin1", "admin2", "system")

# 驗收 ③：只放合成資料的表，整理後都應該是 0 筆
SYNTHETIC_TABLES = (
    "internal_review",
    "remark_like",
    "bookmark",
    "comment",
    "moderation_log",
    "comment_moderation_log",
)

# 真實資料：整理前後筆數不變（成績另外以多重集合比較）
REAL_TABLES = (
    "department",
    "instructor",
    "course",
    "course_term",
    "course_offering",
    "offering_instructor",
    "external_article",
    "external_review",
)

# 整理後要更新統計資訊的表（scripts/public_branch.py 在提交後執行 ANALYZE）
ANALYZE_TABLES = (
    "app_user",
    "remark",
    "internal_review",
    "remark_tag",
    "remark_like",
    "bookmark",
    "comment",
    "moderation_log",
    "comment_moderation_log",
    "course",
    "grade_report",
)

_SYN_USERS = "SELECT user_id FROM app_user WHERE username LIKE %(prefix)s"
_SYN_REMARKS = f"SELECT remark_id FROM internal_review WHERE author_id IN ({_SYN_USERS})"
_SYN_COMMENTS = (
    f"SELECT comment_id FROM comment "
    f"WHERE remark_id IN ({_SYN_REMARKS}) OR user_id IN ({_SYN_USERS})"
)

# 依外鍵的 Restrict 順序刪除；remark 的刪除會連帶刪除 internal_review、remark_tag 與這些評價上
# 的按讚、收藏（資料字典核准的 Cascade）。成績的投稿者是 app_user（Restrict），所以成績在使用者
# 之前刪除。
DELETES = (
    ("comment_moderation_log", f"DELETE FROM comment_moderation_log "
                               f"WHERE comment_id IN ({_SYN_COMMENTS})"),
    ("comment", f"DELETE FROM comment WHERE comment_id IN ({_SYN_COMMENTS})"),
    ("moderation_log", f"DELETE FROM moderation_log WHERE remark_id IN ({_SYN_REMARKS})"),
    ("remark_like", f"DELETE FROM remark_like WHERE user_id IN ({_SYN_USERS}) "
                    f"OR remark_id IN ({_SYN_REMARKS})"),
    ("bookmark", f"DELETE FROM bookmark WHERE user_id IN ({_SYN_USERS}) "
                 f"OR remark_id IN ({_SYN_REMARKS})"),
    ("remark_tag", f"DELETE FROM remark_tag WHERE remark_id IN ({_SYN_REMARKS})"),
    ("remark", f"DELETE FROM remark WHERE remark_id IN ({_SYN_REMARKS})"),
    ("grade_report", "DELETE FROM grade_report"),
    ("app_user", f"DELETE FROM app_user WHERE user_id IN ({_SYN_USERS})"),
)  # fmt: skip

# 資料字典「跨表的衍生資料冗餘」：like_count 等於 REMARK_LIKE 的列數
RECOUNT_LIKES = """
    UPDATE remark AS r SET like_count = c.n
    FROM (
        SELECT t.remark_id, count(l.user_id) AS n
        FROM remark AS t LEFT JOIN remark_like AS l ON l.remark_id = t.remark_id
        GROUP BY t.remark_id
    ) AS c
    WHERE r.remark_id = c.remark_id AND r.like_count <> c.n"""

# transactions.md 第 5 節的失效方式；只動有摘要的課程
CLEAR_SUMMARIES = """
    UPDATE course SET ai_summary = NULL, ai_summary_updated_at = clock_timestamp()
    WHERE ai_summary IS NOT NULL"""

GRADE_ROWS = f"SELECT offering_id, {', '.join(PCT_COLUMNS)} FROM grade_report"

SYN_USER_COUNT = "SELECT count(*) FROM app_user WHERE username LIKE %(prefix)s"

USERNAMES = "SELECT username FROM app_user ORDER BY username"

PUBLISHED_PER_OFFERING = """
    SELECT count(*) FROM (
        SELECT offering_id FROM grade_report
        GROUP BY offering_id
        HAVING count(*) FILTER (WHERE status = 'Published') <> 1
    ) AS t"""


@dataclass
class CleanResult:
    as_of: datetime | None = None
    before: dict[str, int] = field(default_factory=dict)
    deleted: dict[str, int] = field(default_factory=dict)
    like_counts_fixed: int = 0
    summaries_cleared: int = 0
    grades: dict[str, Any] = field(default_factory=dict)
    after: dict[str, int] = field(default_factory=dict)
    acceptance: dict[str, Any] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    committed: bool = False

    @property
    def passed(self) -> bool:
        return not self.failures

    def as_dict(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "committed": self.committed,
            "passed": self.passed,
            "failures": self.failures,
            "acceptance": self.acceptance,
            "before": self.before,
            "deleted": self.deleted,
            "like_counts_fixed": self.like_counts_fixed,
            "summaries_cleared": self.summaries_cleared,
            "grades": self.grades,
            "after": self.after,
        }


def _counts(conn: psycopg.Connection) -> dict[str, int]:
    counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in report.TABLES}
    counts["syn_users"] = conn.execute(SYN_USER_COUNT, _params()).fetchone()[0]
    return counts


def _params() -> dict[str, str]:
    return {"prefix": USER_PREFIX.replace("_", "\\_") + "%"}


def grade_multiset(conn: psycopg.Connection) -> Counter:
    return Counter(tuple(row) for row in conn.execute(GRADE_ROWS))


def _diff(before: Counter, after: Counter, limit: int = 5) -> dict[str, Any]:
    missing = before - after
    extra = after - before
    return {
        "missing": sum(missing.values()),
        "extra": sum(extra.values()),
        "missing_examples": [list(map(str, k)) for k in list(missing)[:limit]],
        "extra_examples": [list(map(str, k)) for k in list(extra)[:limit]],
    }


def clean(
    conn: psycopg.Connection,
    rows: Iterable[FormRow],
    *,
    by_teacher: Callable[[str, str], list[NolOffering]],
    by_course: Callable[[str, str], list[NolOffering]],
    departments: dict[str, str],
    programs: dict[str, str] | None = None,
    as_of: datetime | None = None,
) -> CleanResult:
    """在目前的交易中整理並驗收，不提交也不回滾；呼叫端依 `result.passed` 決定（見 `run`）。"""
    result = CleanResult()
    result.as_of = as_of or conn.execute("SELECT now()").fetchone()[0]
    result.before = _counts(conn)
    grades_before = grade_multiset(conn)

    for table, sql in DELETES:
        result.deleted[table] = conn.execute(sql, _params()).rowcount
    result.like_counts_fixed = conn.execute(RECOUNT_LIKES).rowcount
    result.summaries_cleared = conn.execute(CLEAR_SUMMARIES).rowcount

    imported = grades.import_grades(
        conn,
        rows,
        by_teacher=by_teacher,
        by_course=by_course,
        departments=departments,
        programs=programs,
        as_of=result.as_of,
        synthetic=False,
    )
    result.grades = grades.summary(imported)

    # 提交時才檢查的 constraint trigger（G-01 等）在這裡先執行，違反時丟出例外
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    result.after = _counts(conn)
    accept(conn, result, grades_before)
    return result


def accept(conn: psycopg.Connection, result: CleanResult, grades_before: Counter) -> None:
    """驗收 ①～③ 與兩項補充檢查；不通過的寫進 `result.failures`。"""
    failures = result.failures
    acceptance = result.acceptance

    # ① 成績的（班次, 十個比例）多重集合
    grades_after = grade_multiset(conn)
    diff = _diff(grades_before, grades_after)
    acceptance["grades_same_multiset"] = {
        "before": sum(grades_before.values()),
        "after": sum(grades_after.values()),
        **diff,
    }
    if grades_before != grades_after:
        failures.append(
            f"① 成績的（班次, 十個比例）多重集合不同：刪除前 {sum(grades_before.values())} 份、"
            f"重新匯入 {sum(grades_after.values())} 份（少 {diff['missing']}、多 {diff['extra']}）"
        )

    # ② etl.py report 的檢查
    checks = report.run_checks(conn)
    acceptance["report_checks"] = checks
    nonzero = {name: n for name, n in checks.items() if n}
    if nonzero:
        failures.append(f"② etl.py report 的檢查不為 0：{nonzero}")

    # ③ 合成資料相關的表與 syn_ 使用者
    synthetic = {t: result.after[t] for t in SYNTHETIC_TABLES}
    synthetic["syn_users"] = result.after["syn_users"]
    acceptance["synthetic_rows"] = synthetic
    leftover = {t: n for t, n in synthetic.items() if n}
    if leftover:
        failures.append(f"③ 合成資料相關的表或 syn_ 使用者不為 0：{leftover}")
    usernames = [u for (u,) in conn.execute(USERNAMES)]
    acceptance["users"] = usernames if len(usernames) <= 10 else usernames[:10] + ["…"]
    if sorted(usernames) != sorted(KEEP_USERS):
        extra = sorted(set(usernames) - set(KEEP_USERS))
        missing = sorted(set(KEEP_USERS) - set(usernames))
        failures.append(f"③ 帳號應只剩 {', '.join(KEEP_USERS)}：多了 {extra[:10]}，少了 {missing}")

    # 補充：真實資料的表筆數不變；每個有成績的班次恰好一份 Published（BR-38）
    changed = {
        t: [result.before[t], result.after[t]]
        for t in REAL_TABLES
        if result.before[t] != result.after[t]
    }
    acceptance["real_tables_changed"] = changed
    if changed:
        failures.append(f"真實資料的表筆數改變了（刪除前, 整理後）：{changed}")
    remarks_left = result.after["remark"] - result.after["external_review"]
    if remarks_left:
        failures.append(f"還有 {remarks_left} 份不是站外評價的評價")
    not_one = conn.execute(PUBLISHED_PER_OFFERING).fetchone()[0]
    acceptance["offerings_without_exactly_one_published"] = not_one
    if not_one:
        failures.append(f"{not_one} 個有成績的班次不是恰好一份 Published")


def run(
    conn: psycopg.Connection,
    rows: Iterable[FormRow],
    *,
    commit: bool,
    **kwargs: Any,
) -> CleanResult:
    """整理、驗收，通過且 `commit=True` 時提交；否則（含試跑與任何例外）整個回滾。"""
    try:
        result = clean(conn, rows, **kwargs)
    except BaseException:
        conn.rollback()
        raise
    if commit and result.passed:
        conn.commit()
        result.committed = True
    else:
        conn.rollback()
    return result
