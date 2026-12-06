"""主檔與課程整併：W-23（T-05）、W-24（API-49～56）、W-30（API-64～67）。

主檔沒有版本欄位，兩位 Admin 同時修改同一列時以後寫入者為準（transactions.md 第 3 節）。
`COURSE.course_name` 是最新學期 `COURSE_TERM.course_name` 的刻意冗餘（藍圖 3.0.11 P4-33），
由這裡的寫入交易同步。
"""

from __future__ import annotations

from typing import Any

from app.api.common import not_found, state_conflict, validation_error
from app.db import RetryTransaction, Tx
from app.errors import ApiError
from app.writes.summary import invalidate_summary

# ----------------------------------------------------------------------
# 鎖定與狀態檢查
# ----------------------------------------------------------------------

LOCK_DEPT_SHARE = """
SELECT status FROM department WHERE dept_code = %(dept_code)s FOR SHARE -- AL-18
"""

LOCK_COURSE_SHARE = """
SELECT status FROM course WHERE course_code = %(course_code)s FOR SHARE -- AL-18
"""

LOCK_INSTRUCTORS_SHARE = """
SELECT instructor_id, status
FROM instructor
WHERE instructor_id = ANY(%(instructor_ids)s)
ORDER BY instructor_id
FOR SHARE -- AL-18
"""

COURSE_TERM_NAME = """
SELECT course_name
FROM course_term
WHERE course_code = %(course_code)s AND academic_year = %(academic_year)s AND term = %(term)s
-- AL-21
"""

LOCK_COURSE_OF_OFFERING = """
SELECT c.course_code, c.status
FROM course_offering AS o
JOIN course AS c ON c.course_code = o.course_code
WHERE o.offering_id = %(offering_id)s
FOR NO KEY UPDATE OF c -- AL-15
"""

LOCK_OFFERING = """
SELECT course_code, status, academic_year, term
FROM course_offering
WHERE offering_id = %(offering_id)s
FOR UPDATE -- AL-15
"""

# 刪除前提只回答有或沒有（state_machines.md 第 7 節）。
LOCK_DEPT_TARGET = """
SELECT d.status,
       EXISTS (
           SELECT 1 FROM course AS c WHERE c.dept_code = d.dept_code AND c.status = 'Active'
       ) AS blocked
FROM department AS d
WHERE d.dept_code = %(dept_code)s
FOR UPDATE OF d -- AL-19
"""

LOCK_INSTRUCTOR_TARGET = """
SELECT i.status, i.dept_code,
       EXISTS (
           SELECT 1 FROM offering_instructor AS oi WHERE oi.instructor_id = i.instructor_id
       ) AS blocked
FROM instructor AS i
WHERE i.instructor_id = %(instructor_id)s
FOR UPDATE OF i -- AL-19
"""

LOCK_COURSE_TARGET = """
SELECT c.status, c.dept_code,
       (c.merged_into IS NOT NULL
        OR EXISTS (SELECT 1 FROM course_offering AS o WHERE o.course_code = c.course_code)
        OR EXISTS (SELECT 1 FROM course AS m WHERE m.merged_into = c.course_code)) AS blocked
FROM course AS c
WHERE c.course_code = %(course_code)s
FOR UPDATE OF c -- AL-19
"""

LOCK_OFFERING_TARGET = """
SELECT status, course_code
FROM course_offering
WHERE offering_id = %(offering_id)s
FOR UPDATE -- AL-19
"""

# W-30 恢復時，由目標列的外鍵找到上層列並先鎖住（AL-18，上層先於下層）。
LOCK_DEPT_OF_INSTRUCTOR = """
SELECT d.dept_code, d.status
FROM instructor AS i
JOIN department AS d ON d.dept_code = i.dept_code
WHERE i.instructor_id = %(instructor_id)s
FOR SHARE OF d -- AL-18
"""

LOCK_DEPT_OF_COURSE = """
SELECT d.dept_code, d.status
FROM course AS c
JOIN department AS d ON d.dept_code = c.dept_code
WHERE c.course_code = %(course_code)s
FOR SHARE OF d -- AL-18
"""

LOCK_COURSE_OF_OFFERING_SHARE = """
SELECT c.course_code, c.status
FROM course_offering AS o
JOIN course AS c ON c.course_code = o.course_code
WHERE o.offering_id = %(offering_id)s
FOR SHARE OF c -- AL-18
"""

MERGE_LOCK = """
SELECT pg_advisory_xact_lock(%(key)s) -- AL-12（W-23 第一步：所有整併共用的交易層級鎖，T-05）
"""

LOCK_MERGE_COURSES = """
SELECT course_code, status, merged_into
FROM course
WHERE course_code IN (%(from_code)s, %(into_code)s)
ORDER BY course_code
FOR UPDATE -- AL-12
"""

TERM_CONFLICTS = """
SELECT a.academic_year, a.term
FROM course_term AS a
JOIN course_term AS b ON b.academic_year = a.academic_year AND b.term = a.term
WHERE a.course_code = %(from_code)s AND b.course_code = %(into_code)s
ORDER BY a.academic_year, a.term -- AL-20
"""

LOCK_SOURCE_OFFERINGS = """
SELECT offering_id
FROM course_offering
WHERE course_code = %(from_code)s
ORDER BY offering_id
FOR UPDATE -- AL-13
"""

INSERT_MOVE_LOGS = """
INSERT INTO moderation_log (remark_id, admin_id, action, reason, action_at)
SELECT r.remark_id, %(admin_id)s, 'Move', %(reason)s, now()
FROM remark AS r
WHERE r.offering_id = ANY(%(offering_ids)s)
ORDER BY r.remark_id
RETURNING remark_id -- AL-14
"""

# 以下兩句同步 COURSE.course_name 與最新學期的 COURSE_TERM（P4-33）。
SYNC_COURSE_NAME = """
UPDATE course AS c
SET course_name = t.course_name
FROM course_term AS t
WHERE c.course_code = %(course_code)s
  AND t.course_code = c.course_code
  AND (t.academic_year, t.term) = (
      SELECT academic_year, term FROM course_term
      WHERE course_code = %(course_code)s
      ORDER BY academic_year DESC, term DESC
      LIMIT 1
  ) -- AL-22
  AND c.course_name IS DISTINCT FROM t.course_name
RETURNING c.course_code
"""

RENAME_LATEST_TERM = """
UPDATE course_term
SET course_name = %(course_name)s
WHERE course_code = %(course_code)s
  AND (academic_year, term) = (
      SELECT academic_year, term FROM course_term
      WHERE course_code = %(course_code)s
      ORDER BY academic_year DESC, term DESC
      LIMIT 1
  ) -- AL-22
  AND course_name IS DISTINCT FROM %(course_name)s
"""

# ----------------------------------------------------------------------
# 寫入語句
# ----------------------------------------------------------------------

INSERT_DEPT = """
INSERT INTO department (dept_code, dept_name, college_name, status)
VALUES (%(dept_code)s, %(dept_name)s, %(college_name)s, 'Active')
RETURNING dept_code
"""

UPDATE_DEPT = """
UPDATE department
SET dept_name = COALESCE(%(dept_name)s, dept_name),
    college_name = COALESCE(%(college_name)s, college_name)
WHERE dept_code = %(dept_code)s AND status = 'Active'
RETURNING dept_code
"""

INSERT_INSTRUCTOR = """
INSERT INTO instructor (instructor_name, dept_code, status)
VALUES (%(instructor_name)s, %(dept_code)s, 'Active')
RETURNING instructor_id
"""

UPDATE_INSTRUCTOR = """
UPDATE instructor
SET instructor_name = COALESCE(%(instructor_name)s, instructor_name),
    dept_code = CASE WHEN %(set_dept)s THEN %(dept_code)s ELSE dept_code END
WHERE instructor_id = %(instructor_id)s AND status = 'Active'
RETURNING instructor_id
"""

INSERT_COURSE = """
INSERT INTO course (
    course_code, course_identifier, course_name, credits, dept_code, merged_into,
    ai_summary, ai_summary_updated_at, status
)
VALUES (
    %(course_code)s, %(course_identifier)s, %(course_name)s, %(credits)s, %(dept_code)s,
    NULL, NULL, NULL, 'Active'
)
RETURNING course_code
"""

# 只有課名、學分或系所的值實際改變時才讓摘要失效（transactions.md 第 5 節）；
# 自我連接的 old 是更新前的列，用來判斷是否真的改變。
UPDATE_COURSE = """
UPDATE course AS c
SET course_name = COALESCE(%(course_name)s, c.course_name),
    credits = COALESCE(%(credits)s, c.credits),
    dept_code = COALESCE(%(dept_code)s, c.dept_code),
    ai_summary = CASE WHEN (
            COALESCE(%(course_name)s, c.course_name) IS DISTINCT FROM c.course_name
            OR COALESCE(%(credits)s, c.credits) IS DISTINCT FROM c.credits
            OR COALESCE(%(dept_code)s, c.dept_code) IS DISTINCT FROM c.dept_code)
        THEN NULL ELSE c.ai_summary END,
    ai_summary_updated_at = CASE WHEN (
            COALESCE(%(course_name)s, c.course_name) IS DISTINCT FROM c.course_name
            OR COALESCE(%(credits)s, c.credits) IS DISTINCT FROM c.credits
            OR COALESCE(%(dept_code)s, c.dept_code) IS DISTINCT FROM c.dept_code)
        THEN clock_timestamp() ELSE c.ai_summary_updated_at END
WHERE c.course_code = %(course_code)s AND c.status = 'Active'
RETURNING c.course_code
"""

INSERT_COURSE_TERM = """
INSERT INTO course_term (course_code, academic_year, term, course_name)
VALUES (%(course_code)s, %(academic_year)s, %(term)s, %(course_name)s)
ON CONFLICT DO NOTHING
RETURNING course_name
"""

# API-56 改學期而沒有給課名時，以班次目前的課名新增目標學期的課程學期。
COPY_COURSE_TERM = """
INSERT INTO course_term (course_code, academic_year, term, course_name)
SELECT course_code, %(new_year)s, %(new_term)s, course_name
FROM course_term
WHERE course_code = %(course_code)s AND academic_year = %(old_year)s AND term = %(old_term)s
ON CONFLICT DO NOTHING -- AL-21（API-56 改學期時讀原學期的課名，P5-9）
"""

RENAME_COURSE_TERM = """
UPDATE course_term SET course_name = %(course_name)s
WHERE course_code = %(course_code)s AND academic_year = %(academic_year)s AND term = %(term)s
"""

INSERT_OFFERING = """
INSERT INTO course_offering (
    course_code, academic_year, term, serial_no, class_code, schedule_text, location_text, status
)
VALUES (
    %(course_code)s, %(academic_year)s, %(term)s, %(serial_no)s, %(class_code)s,
    %(schedule_text)s, %(location_text)s, 'Active'
)
RETURNING offering_id
"""

UPDATE_OFFERING = """
UPDATE course_offering
SET academic_year = %(academic_year)s,
    term = %(term)s,
    serial_no = COALESCE(%(serial_no)s, serial_no),
    class_code = CASE WHEN %(set_class_code)s THEN %(class_code)s ELSE class_code END,
    schedule_text = CASE WHEN %(set_schedule_text)s THEN %(schedule_text)s ELSE schedule_text END,
    location_text = CASE WHEN %(set_location_text)s THEN %(location_text)s ELSE location_text END
WHERE offering_id = %(offering_id)s
RETURNING offering_id
"""

DELETE_OFFERING_INSTRUCTORS = "DELETE FROM offering_instructor WHERE offering_id = %(offering_id)s"

INSERT_OFFERING_INSTRUCTOR = """
INSERT INTO offering_instructor (offering_id, instructor_id)
VALUES (%(offering_id)s, %(instructor_id)s)
"""

MOVE_COURSE_TERMS = """
UPDATE course_term SET course_code = %(into_code)s WHERE course_code = %(from_code)s
"""

SET_MERGED_INTO = """
UPDATE course SET merged_into = %(into_code)s WHERE course_code = %(from_code)s
"""

SET_STATUS = {
    "department": "UPDATE department SET status = %(status)s WHERE dept_code = %(key)s",
    "instructor": "UPDATE instructor SET status = %(status)s WHERE instructor_id = %(key)s",
    "course": "UPDATE course SET status = %(status)s WHERE course_code = %(key)s",
    "offering": "UPDATE course_offering SET status = %(status)s WHERE offering_id = %(key)s",
}

# 所有整併共用的 advisory lock 鍵（任意固定值）。
MERGE_LOCK_KEY = 2023_0043


# ----------------------------------------------------------------------
# 共用
# ----------------------------------------------------------------------


def _require_active_dept(tx: Tx, dept_code: str, field: str = "dept_code") -> None:
    row = tx.one(LOCK_DEPT_SHARE, {"dept_code": dept_code})
    if row is None:
        raise validation_error(field, "系所不存在")
    if row["status"] != "Active":
        raise validation_error(field, "系所已刪除")


def _require_active_course(tx: Tx, course_code: str, field: str = "course_code") -> None:
    row = tx.one(LOCK_COURSE_SHARE, {"course_code": course_code})
    if row is None:
        raise validation_error(field, "課程不存在")
    if row["status"] != "Active":
        raise validation_error(field, "課程已刪除")


def _set_instructors(tx: Tx, offering_id: int, instructor_ids: list[int], *, replace: bool) -> None:
    """BR-10：至少一位教師；教師要存在且為 Active（AL-18）。"""
    ids = sorted(set(instructor_ids))
    if not ids:
        raise validation_error("instructor_ids", "至少要有一位授課教師")
    rows = tx.all(LOCK_INSTRUCTORS_SHARE, {"instructor_ids": ids})
    found = {r["instructor_id"]: r["status"] for r in rows}
    missing = [i for i in ids if i not in found]
    if missing:
        raise validation_error("instructor_ids", f"教師不存在：{missing}")
    inactive = [i for i in ids if found[i] != "Active"]
    if inactive:
        raise validation_error("instructor_ids", f"教師已刪除：{inactive}")
    if replace:
        tx.execute(DELETE_OFFERING_INSTRUCTORS, {"offering_id": offering_id})
    tx.many(
        INSERT_OFFERING_INSTRUCTOR,
        [{"offering_id": offering_id, "instructor_id": i} for i in ids],
    )


def sync_course_name(tx: Tx, course_code: str) -> bool:
    """P4-33：COURSE.course_name 等於最新學期的 COURSE_TERM.course_name；回傳是否實際改變。"""
    return tx.one(SYNC_COURSE_NAME, {"course_code": course_code}) is not None


def _target_missing_or_inactive(tx: Tx, lock_sql: str, key_name: str, key: Any) -> None:
    row = tx.one(lock_sql, {key_name: key})
    if row is None:
        raise not_found()
    raise state_conflict("非使用中的主檔要先恢復才能修改")


# ----------------------------------------------------------------------
# W-24 主檔新增與修改
# ----------------------------------------------------------------------


def create_department(tx: Tx, dept_code: str, dept_name: str, college_name: str) -> dict[str, Any]:
    row = tx.one(
        INSERT_DEPT, {"dept_code": dept_code, "dept_name": dept_name, "college_name": college_name}
    )
    assert row is not None
    tx.emit("department.changed", dept_code=dept_code)
    return row


def update_department(
    tx: Tx, dept_code: str, dept_name: str | None, college_name: str | None
) -> dict[str, Any]:
    """API-50：系所名稱改變不讓摘要失效（已知限制，P0-r3 問題 3）。"""
    row = tx.one(
        UPDATE_DEPT, {"dept_code": dept_code, "dept_name": dept_name, "college_name": college_name}
    )
    if row is None:
        _target_missing_or_inactive(tx, LOCK_DEPT_TARGET, "dept_code", dept_code)
    tx.emit("department.changed", dept_code=dept_code)
    return {"dept_code": dept_code}


def create_instructor(tx: Tx, instructor_name: str, dept_code: str | None) -> dict[str, Any]:
    if dept_code is not None:
        _require_active_dept(tx, dept_code)
    row = tx.one(INSERT_INSTRUCTOR, {"instructor_name": instructor_name, "dept_code": dept_code})
    assert row is not None
    tx.emit("instructor.changed", instructor_id=row["instructor_id"])
    return row


def update_instructor(
    tx: Tx,
    instructor_id: int,
    instructor_name: str | None,
    set_dept: bool,
    dept_code: str | None,
) -> dict[str, Any]:
    if set_dept and dept_code is not None:
        _require_active_dept(tx, dept_code)
    row = tx.one(
        UPDATE_INSTRUCTOR,
        {
            "instructor_id": instructor_id,
            "instructor_name": instructor_name,
            "set_dept": set_dept,
            "dept_code": dept_code,
        },
    )
    if row is None:
        _target_missing_or_inactive(tx, LOCK_INSTRUCTOR_TARGET, "instructor_id", instructor_id)
    tx.emit("instructor.changed", instructor_id=instructor_id)
    return {"instructor_id": instructor_id}


def create_course(tx: Tx, values: dict[str, Any]) -> dict[str, Any]:
    _require_active_dept(tx, values["dept_code"])
    row = tx.one(INSERT_COURSE, values)
    assert row is not None
    tx.emit("course.changed", course_code=row["course_code"])
    return row


def update_course(
    tx: Tx, course_code: str, course_name: str | None, credits: int | None, dept_code: str | None
) -> dict[str, Any]:
    """API-54：單一 UPDATE；請求有給課名時同步最新學期的 COURSE_TERM（P4-33）。

    不比對更新前的課名（藍圖 3.0.12 P5-12）：課程列的 UPDATE 把列鎖到交易結束，
    兩個 API-54 依序執行，後寫入者的課名同時寫進兩張表。
    """
    if dept_code is not None:
        _require_active_dept(tx, dept_code)
    row = tx.one(
        UPDATE_COURSE,
        {
            "course_code": course_code,
            "course_name": course_name,
            "credits": credits,
            "dept_code": dept_code,
        },
    )
    if row is None:
        _target_missing_or_inactive(tx, LOCK_COURSE_TARGET, "course_code", course_code)
    assert row is not None
    if course_name is not None:
        tx.execute(RENAME_LATEST_TERM, {"course_code": course_code, "course_name": course_name})
    tx.emit("course.changed", course_code=course_code)
    return {"course_code": course_code}


def create_offering(tx: Tx, values: dict[str, Any], instructor_ids: list[int]) -> dict[str, Any]:
    """API-55：課程（AL-18）→ 課程學期 → 班次 → 授課教師（AL-18）。"""
    course_code = values["course_code"]
    _require_active_course(tx, course_code)
    term_key = {
        "course_code": course_code,
        "academic_year": values["academic_year"],
        "term": values["term"],
    }
    name = values.get("offering_course_name")
    inserted_term = False
    if name is not None:
        inserted_term = tx.one(INSERT_COURSE_TERM, {**term_key, "course_name": name}) is not None
    if not inserted_term:
        existing = tx.one(COURSE_TERM_NAME, term_key)
        if existing is None:
            raise validation_error("offering_course_name", "這門課在這個學期還沒有課名，必須提供")
        if name is not None and existing["course_name"] != name:
            raise ApiError(
                409,
                "name_conflict",
                "這門課在這個學期已有不同的當期課名",
                details=[{"field": "offering_course_name", "message": existing["course_name"]}],
            )
    row = tx.one(
        INSERT_OFFERING,
        {
            **term_key,
            "serial_no": values["serial_no"],
            "class_code": values.get("class_code"),
            "schedule_text": values.get("schedule_text"),
            "location_text": values.get("location_text"),
        },
    )
    assert row is not None
    _set_instructors(tx, row["offering_id"], instructor_ids, replace=False)
    if inserted_term and sync_course_name(tx, course_code):
        invalidate_summary(tx, course_code)  # 課名是 S01 用到的欄位（BR-41，P5-11）
    tx.emit("course.changed", course_code=course_code)
    return row


def update_offering(
    tx: Tx, offering_id: int, values: dict[str, Any], fields_set: set[str]
) -> dict[str, Any]:
    """API-56：依全域順序先鎖課程、再鎖班次（AL-15）。"""
    course = tx.one(LOCK_COURSE_OF_OFFERING, {"offering_id": offering_id})
    if course is None:
        raise not_found("找不到這個班次")
    offering = tx.one(LOCK_OFFERING, {"offering_id": offering_id})
    if offering is None:
        raise not_found("找不到這個班次")
    if offering["course_code"] != course["course_code"]:
        raise RetryTransaction()  # 兩次讀到的課程不同（期間發生整併）
    if offering["status"] != "Active" or course["status"] != "Active":
        raise state_conflict("非使用中的班次或課程要先恢復才能修改")
    course_code = course["course_code"]
    old_year, old_term = offering["academic_year"], offering["term"]
    new_year = values["academic_year"] if values.get("academic_year") is not None else old_year
    new_term = values["term"] if values.get("term") is not None else old_term
    term_changed = (new_year, new_term) != (old_year, old_term)
    name = values.get("offering_course_name")
    if term_changed:
        if name is not None:
            tx.execute(
                INSERT_COURSE_TERM,
                {
                    "course_code": course_code,
                    "academic_year": new_year,
                    "term": new_term,
                    "course_name": name,
                },
            )
        else:
            tx.execute(
                COPY_COURSE_TERM,
                {
                    "course_code": course_code,
                    "new_year": new_year,
                    "new_term": new_term,
                    "old_year": old_year,
                    "old_term": old_term,
                },
            )
    tx.one(
        UPDATE_OFFERING,
        {
            "offering_id": offering_id,
            "academic_year": new_year,
            "term": new_term,
            "serial_no": values.get("serial_no"),
            **{
                f"set_{field}": field in fields_set
                for field in ("class_code", "schedule_text", "location_text")
            },
            "class_code": values.get("class_code"),
            "schedule_text": values.get("schedule_text"),
            "location_text": values.get("location_text"),
        },
    )
    if name is not None:
        tx.execute(
            RENAME_COURSE_TERM,
            {
                "course_code": course_code,
                "academic_year": new_year,
                "term": new_term,
                "course_name": name,
            },
        )
    renamed = (name is not None or term_changed) and sync_course_name(tx, course_code)
    if values.get("instructor_ids") is not None:
        _set_instructors(tx, offering_id, values["instructor_ids"], replace=True)
    if term_changed or renamed:
        invalidate_summary(tx, course_code)  # 學期改變，或課名同步改變了 COURSE（P5-11）
    tx.emit("course.changed", course_code=course_code)
    return {"offering_id": offering_id}


# ----------------------------------------------------------------------
# W-23 課程整併（T-05、T-06）
# ----------------------------------------------------------------------


def merge(tx: Tx, admin_id: int, from_code: str, into_code: str, reason: str) -> dict[str, Any]:
    tx.execute(MERGE_LOCK, {"key": MERGE_LOCK_KEY})
    rows = {
        r["course_code"]: r
        for r in tx.all(LOCK_MERGE_COURSES, {"from_code": from_code, "into_code": into_code})
    }
    if from_code not in rows or into_code not in rows:
        raise not_found("找不到課程")
    source, target = rows[from_code], rows[into_code]
    if source["status"] != "Active":
        raise state_conflict("來源課程已刪除")
    if source["merged_into"] is not None:
        raise state_conflict("來源課程已經併入其他課程")
    if target["status"] != "Active":
        raise validation_error("into", "目標課程已刪除")
    conflicts = tx.all(TERM_CONFLICTS, {"from_code": from_code, "into_code": into_code})
    if conflicts:
        raise ApiError(
            409,
            "term_conflict",
            "兩門課在同一學期都有課程學期",
            details=[{"academic_year": r["academic_year"], "term": r["term"]} for r in conflicts],
        )
    offering_ids = [
        r["offering_id"] for r in tx.all(LOCK_SOURCE_OFFERINGS, {"from_code": from_code})
    ]
    moved = tx.all(
        INSERT_MOVE_LOGS,
        {"admin_id": admin_id, "reason": reason, "offering_ids": offering_ids},
    )
    # 班次經由外鍵的 On Update Cascade 跟著課程學期改掛到目標課程。
    tx.execute(MOVE_COURSE_TERMS, {"from_code": from_code, "into_code": into_code})
    sync_course_name(tx, into_code)  # AL-22：移入較新的學期時同步目標課程的課名（P5-7）
    tx.execute(SET_MERGED_INTO, {"from_code": from_code, "into_code": into_code})  # G-12 檢查成環
    invalidate_summary(tx, into_code)
    for r in moved:
        tx.emit("remark.changed", remark_id=r["remark_id"], course_code=into_code)
    tx.emit("course.changed", course_code=from_code)
    tx.emit("course.changed", course_code=into_code)
    tx.emit("queue.changed", queue="remarks")
    return {
        "from": from_code,
        "into": into_code,
        "moved_offering_count": len(offering_ids),
        "logged_remark_count": len(moved),
    }


# ----------------------------------------------------------------------
# W-30 主檔狀態變更（M2～M9）
# ----------------------------------------------------------------------


# 不符合刪除前提時回傳的原因（state_machines.md 第 7 節 M2、M4、M6；pages.md P-17 顯示 409 的原因）
DELETE_BLOCKED = {
    "department": "系所底下仍有使用中的課程",
    "instructor": "教師仍參與開課班次",
    "course": "課程仍有開課班次、已併入其他課程，或有其他課程併入",
}


def _check_transition(
    current: str, target: str, blocked: bool, deleting_value: str, reason: str = ""
) -> None:
    if current == target:
        raise state_conflict("已經是這個狀態")
    if target == deleting_value and blocked:
        raise state_conflict(f"不符合刪除的前提：{reason}")


def set_department_status(tx: Tx, dept_code: str, status: str) -> dict[str, Any]:
    row = tx.one(LOCK_DEPT_TARGET, {"dept_code": dept_code})
    if row is None:
        raise not_found("找不到這個系所")
    _check_transition(
        row["status"], status, row["blocked"], "Deleted", DELETE_BLOCKED["department"]
    )
    tx.execute(SET_STATUS["department"], {"status": status, "key": dept_code})
    tx.emit("department.changed", dept_code=dept_code)
    return {"dept_code": dept_code, "status": status}


def set_instructor_status(tx: Tx, instructor_id: int, status: str) -> dict[str, Any]:
    parent = None
    if status == "Active":
        parent = tx.one(LOCK_DEPT_OF_INSTRUCTOR, {"instructor_id": instructor_id})
    row = tx.one(LOCK_INSTRUCTOR_TARGET, {"instructor_id": instructor_id})
    if row is None:
        raise not_found("找不到這位教師")
    _check_transition(
        row["status"], status, row["blocked"], "Deleted", DELETE_BLOCKED["instructor"]
    )
    if status == "Active" and row["dept_code"] is not None:
        if parent is None or parent["dept_code"] != row["dept_code"]:
            raise RetryTransaction()
        if parent["status"] != "Active":
            raise state_conflict("所屬系所已刪除，要先恢復系所")
    tx.execute(SET_STATUS["instructor"], {"status": status, "key": instructor_id})
    tx.emit("instructor.changed", instructor_id=instructor_id)
    return {"instructor_id": instructor_id, "status": status}


def set_course_status(tx: Tx, course_code: str, status: str) -> dict[str, Any]:
    parent = None
    if status == "Active":
        parent = tx.one(LOCK_DEPT_OF_COURSE, {"course_code": course_code})
    row = tx.one(LOCK_COURSE_TARGET, {"course_code": course_code})
    if row is None:
        raise not_found("找不到這門課程")
    _check_transition(row["status"], status, row["blocked"], "Deleted", DELETE_BLOCKED["course"])
    if status == "Active":
        if parent is None or parent["dept_code"] != row["dept_code"]:
            raise RetryTransaction()
        if parent["status"] != "Active":
            raise state_conflict("開設系所已刪除，要先恢復系所")
    tx.execute(SET_STATUS["course"], {"status": status, "key": course_code})
    tx.emit("course.changed", course_code=course_code)
    return {"course_code": course_code, "status": status}


def set_offering_status(tx: Tx, offering_id: int, status: str) -> dict[str, Any]:
    parent = None
    if status == "Active":
        parent = tx.one(LOCK_COURSE_OF_OFFERING_SHARE, {"offering_id": offering_id})
    row = tx.one(LOCK_OFFERING_TARGET, {"offering_id": offering_id})
    if row is None:
        raise not_found("找不到這個班次")
    _check_transition(row["status"], status, False, "Cancelled")
    if status == "Active":
        if parent is None or parent["course_code"] != row["course_code"]:
            raise RetryTransaction()
        if parent["status"] != "Active":
            raise state_conflict("所屬課程已刪除，要先恢復課程")
    tx.execute(SET_STATUS["offering"], {"status": status, "key": offering_id})
    tx.emit("course.changed", course_code=row["course_code"])
    return {"offering_id": offering_id, "status": status}
