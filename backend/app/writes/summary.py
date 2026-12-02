"""AI 摘要的失效與寫回（transactions.md 第 5 節、W-27、W-28，T-07）。"""

from __future__ import annotations

from datetime import datetime

from app.db import Tx

# 失效：摘要設為空值，時間取語句執行當下（clock_timestamp），一定和任何摘要工作先前
# 讀到的 summary_version 不同（P0-r3 問題 1）。
INVALIDATE = """
UPDATE course
SET ai_summary = NULL, ai_summary_updated_at = clock_timestamp()
WHERE course_code = %(course_code)s
"""

# W-27：樂觀鎖，ai_summary_updated_at 仍等於讀取當下的 summary_version 才寫回
# （兩者皆為空也算相同）；時間存 S01 的 data_as_of，不取寫回交易的 now()。
WRITE_SUMMARY = """
UPDATE course
SET ai_summary = %(summary)s, ai_summary_updated_at = %(data_as_of)s
WHERE course_code = %(course_code)s
  AND ai_summary_updated_at IS NOT DISTINCT FROM %(summary_version)s
"""

LOCK_REMARK_FOR_TAGS = """
SELECT r.status, r.updated_at, o.course_code
FROM remark AS r
JOIN course_offering AS o ON o.offering_id = r.offering_id
WHERE r.remark_id = %(remark_id)s
FOR UPDATE OF r -- AL-02
"""

DELETE_TAGS = "DELETE FROM remark_tag WHERE remark_id = %(remark_id)s"
INSERT_TAG = "INSERT INTO remark_tag (remark_id, tag) VALUES (%(remark_id)s, %(tag)s)"
TOUCH = "UPDATE remark SET updated_at = now() WHERE remark_id = %(remark_id)s"


def invalidate_summary(tx: Tx, course_code: str) -> None:
    tx.execute(INVALIDATE, {"course_code": course_code})


def write_summary(
    tx: Tx,
    course_code: str,
    summary: str | None,
    data_as_of: datetime,
    summary_version: datetime | None,
) -> bool:
    """W-27：回傳是否寫入；0 列時丟棄結果（不是錯誤）。"""
    cur = tx.execute(
        WRITE_SUMMARY,
        {
            "course_code": course_code,
            "summary": summary,
            "data_as_of": data_as_of,
            "summary_version": summary_version,
        },
    )
    if cur.rowcount == 1:
        tx.emit("course.changed", course_code=course_code)
        return True
    return False


def write_ai_tags(tx: Tx, remark_id: int, read_version: datetime, tags: list[str]) -> bool:
    """W-28：評價仍為 Published 且 updated_at 與 U05 讀到的相同才覆寫標籤；不寫管理紀錄。"""
    row = tx.one(LOCK_REMARK_FOR_TAGS, {"remark_id": remark_id})
    if row is None or row["status"] != "Published" or row["updated_at"] != read_version:
        return False
    tx.execute(DELETE_TAGS, {"remark_id": remark_id})
    tx.many(INSERT_TAG, [{"remark_id": remark_id, "tag": tag} for tag in tags])
    tx.execute(TOUCH, {"remark_id": remark_id})
    tx.emit("remark.changed", remark_id=remark_id, course_code=row["course_code"])
    tx.emit("queue.changed", queue="remarks")
    return True
