"""成績：W-12（G1a～G1c，T-03）、W-22（G2～G4，T-02，R-13）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.api.common import PCT_FIELDS, not_found, state_conflict, validation_error
from app.db import Tx
from app.errors import ApiError

# 投稿與審核都先鎖住班次列，同一班次的投稿與審核依序執行（T-03）。
LOCK_OFFERING = """
SELECT status, course_code
FROM course_offering
WHERE offering_id = %(offering_id)s
FOR NO KEY UPDATE -- AL-05
"""

LOCK_OFFERING_OF_REPORT = """
SELECT o.offering_id, o.course_code
FROM grade_report AS g
JOIN course_offering AS o ON o.offering_id = g.offering_id
WHERE g.report_id = %(report_id)s
FOR NO KEY UPDATE OF o -- AL-05
"""

HAS_PUBLISHED = """
SELECT EXISTS (
    SELECT 1 FROM grade_report
    WHERE offering_id = %(offering_id)s AND status = 'Published'
) AS has_published -- AL-06
"""

LOCK_REPORT = """
SELECT status, offering_id, submitter_id
FROM grade_report
WHERE report_id = %(report_id)s
FOR UPDATE -- AL-07
"""

INSERT_REPORT = """
INSERT INTO grade_report (
    class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b, pct_b_minus,
    pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id, submitter_id, reviewer_id,
    status, submitted_at, reviewed_at
)
VALUES (
    %(class_size)s, %(a_plus)s, %(a)s, %(a_minus)s, %(b_plus)s, %(b)s, %(b_minus)s,
    %(c_plus)s, %(c)s, %(c_minus)s, %(f)s, %(offering_id)s, %(submitter_id)s, %(reviewer_id)s,
    %(status)s, now(), CASE WHEN %(reviewer_id)s::bigint IS NULL THEN NULL ELSE now() END
)
RETURNING report_id, status
"""

REVIEW_REPORT = """
UPDATE grade_report
SET status = %(to_status)s, reviewer_id = %(admin_id)s, reviewed_at = now()
WHERE report_id = %(report_id)s AND status = %(from_status)s
RETURNING report_id, status, reviewed_at
"""


def validate_pct(pct: dict[str, Decimal | None]) -> None:
    """BR-37：不可全空；每個 0–100、小數兩位；有填的加總不超過 102（Q-05）。"""
    values = [pct.get(name) for name in PCT_FIELDS]
    if all(value is None for value in values):
        raise validation_error("pct", "十個等第不可全部空白")
    for name, value in zip(PCT_FIELDS, values, strict=True):
        if value is None:
            continue
        if value < 0 or value > 100:
            raise validation_error(f"pct.{name}", "必須介於 0 到 100")
        if value != value.quantize(Decimal("0.01")):
            raise validation_error(f"pct.{name}", "最多小數兩位")
    if sum(value for value in values if value is not None) > 102:
        raise validation_error("pct", "比例加總不得超過 102")


def submit(
    tx: Tx,
    submitter_id: int,
    admin_id: int | None,
    offering_id: int,
    class_size: int | None,
    pct: dict[str, Decimal | None],
) -> dict[str, Any]:
    """W-12。Admin 投稿一律直接公開（G1c，Q-04），否則依是否已有 Published（G1a、G1b）。"""
    offering = tx.one(LOCK_OFFERING, {"offering_id": offering_id})
    if offering is None:
        raise validation_error("offering_id", "班次不存在")
    if offering["status"] != "Active":
        raise validation_error("offering_id", "班次已停開")
    if admin_id is not None:
        status, reviewer_id = "Published", admin_id
    else:
        has_published = tx.one(HAS_PUBLISHED, {"offering_id": offering_id})
        assert has_published is not None
        status = "Pending" if has_published["has_published"] else "Published"
        reviewer_id = None
    row = tx.one(
        INSERT_REPORT,
        {
            **{name: pct.get(name) for name in PCT_FIELDS},
            "class_size": class_size,
            "offering_id": offering_id,
            "submitter_id": submitter_id,
            "reviewer_id": reviewer_id,
            "status": status,
        },
    )
    assert row is not None
    tx.emit("grade.changed", course_code=offering["course_code"], offering_id=offering_id)
    tx.emit("queue.changed", queue="grades")
    return row


def review(
    tx: Tx,
    admin_id: int,
    admin_user_id: int,
    report_id: int,
    expected_status: str,
    approve: bool,
) -> dict[str, Any]:
    """W-22：核准（G2）只對 Pending；退回對 Pending（G3），下架對 Published（G4）。

    expected_status 是 Admin 畫面上顯示的狀態（核准一律為 Pending）。鎖定後讀到的狀態與它不同，
    表示另一位 Admin 已先處理，回 409，不把退回待審的請求當成下架（T-02，藍圖 3.0.24 J17-1）。
    """
    offering = tx.one(LOCK_OFFERING_OF_REPORT, {"report_id": report_id})
    if offering is None:
        raise not_found("找不到這份成績資料")
    report = tx.one(LOCK_REPORT, {"report_id": report_id})
    assert report is not None
    current = report["status"]
    if current != expected_status:
        raise state_conflict("這份成績的狀態已改變，可能已由其他 Admin 處理")
    if current == "Pending" and report["submitter_id"] == admin_user_id:
        raise ApiError(403, "self_review", "不能審核自己投稿的成績")
    row = tx.one(
        REVIEW_REPORT,
        {
            "report_id": report_id,
            "admin_id": admin_id,
            "from_status": current,
            "to_status": "Published" if approve else "Rejected",
        },
    )
    if row is None:
        raise state_conflict("這份成績的狀態已改變")
    tx.emit(
        "grade.changed", course_code=offering["course_code"], offering_id=offering["offering_id"]
    )
    tx.emit("queue.changed", queue="grades")
    return row
