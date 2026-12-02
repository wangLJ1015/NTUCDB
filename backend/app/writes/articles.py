"""站外文章：W-20（A1）、W-21（A2～A5，E4）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.api.common import not_found, state_conflict
from app.db import Tx

INSERT_ARTICLE = """
INSERT INTO external_article (
    platform, original_url, title, posted_at, crawled_at, is_multi_course, status
)
VALUES (%(platform)s, %(url)s, %(title)s, %(posted_at)s, now(), %(is_multi_course)s, 'Active')
RETURNING article_id, original_url AS url
"""

LOCK_ARTICLE = """
SELECT status
FROM external_article
WHERE article_id = %(article_id)s
FOR UPDATE -- AL-09
"""

LOCK_PUBLISHED_REVIEWS = """
SELECT r.remark_id
FROM remark AS r
JOIN external_review AS er ON er.remark_id = r.remark_id
WHERE er.article_id = %(article_id)s AND r.status = 'Published'
ORDER BY r.remark_id
FOR UPDATE OF r -- AL-11
"""

UPDATE_ARTICLE = """
UPDATE external_article SET status = %(status)s WHERE article_id = %(article_id)s
"""

HIDE_REVIEWS = """
UPDATE remark AS r
SET status = 'Hidden'
FROM course_offering AS o
WHERE r.remark_id = ANY(%(remark_ids)s) AND r.status = 'Published'
  AND o.offering_id = r.offering_id
RETURNING r.remark_id, o.course_code -- AL-11（經由班次讀出 course_code 供 SSE，P5-10）
"""

INSERT_HIDE_LOG = """
INSERT INTO moderation_log (remark_id, admin_id, action, reason, action_at)
VALUES (%(remark_id)s, %(admin_id)s, 'Hide', %(reason)s, now())
"""

# state_machines.md 第 5 節：允許的轉移。
TRANSITIONS = {
    ("Active", "Broken"),  # A2
    ("Broken", "Active"),  # A3
    ("Active", "Removed"),  # A4
    ("Broken", "Removed"),  # A4
    ("Removed", "Active"),  # A5
}


def create(
    tx: Tx, platform: str, url: str, title: str, posted_at: datetime | None, is_multi_course: bool
) -> dict[str, Any]:
    """W-20：不先查再寫，標準化後的網址由 Unique 擋下重複（409 duplicate）。"""
    row = tx.one(
        INSERT_ARTICLE,
        {
            "platform": platform,
            "url": url,
            "title": title,
            "posted_at": posted_at,
            "is_multi_course": is_multi_course,
        },
    )
    assert row is not None
    tx.emit("article.changed", article_id=row["article_id"])
    return row


def removal_reason(article_id: int, reason: str) -> str:
    """E4 的管理紀錄 reason 註明文章代號（BR-57），長度限制 200。"""
    return f"文章 {article_id} 下架：{reason}"[:200]


def set_status(
    tx: Tx, admin_id: int, article_id: int, status: str, reason: str | None
) -> dict[str, Any]:
    """W-21：改為 Removed 時連帶隱藏該文章所有 Published 的站外評價，每份一筆 Hide 紀錄。"""
    row = tx.one(LOCK_ARTICLE, {"article_id": article_id})
    if row is None:
        raise not_found("找不到這篇文章")
    if (row["status"], status) not in TRANSITIONS:
        raise state_conflict("文章目前的狀態不允許這個變更")
    tx.execute(UPDATE_ARTICLE, {"article_id": article_id, "status": status})
    hidden: list[int] = []
    if status == "Removed":
        assert reason is not None
        locked = [
            r["remark_id"] for r in tx.all(LOCK_PUBLISHED_REVIEWS, {"article_id": article_id})
        ]
        if locked:
            changed = tx.all(HIDE_REVIEWS, {"remark_ids": locked})
            log_reason = removal_reason(article_id, reason)
            tx.many(
                INSERT_HIDE_LOG,
                [
                    {"remark_id": r["remark_id"], "admin_id": admin_id, "reason": log_reason}
                    for r in changed
                ],
            )
            for r in sorted(changed, key=lambda item: item["remark_id"]):
                hidden.append(r["remark_id"])
                tx.emit("remark.changed", remark_id=r["remark_id"], course_code=r["course_code"])
    tx.emit("article.changed", article_id=article_id)
    # 任何轉移都會改變後臺佇列中站外評價的 link_status（P5-r1 建議 4）
    tx.emit("queue.changed", queue="remarks")
    return {"article_id": article_id, "status": status, "hidden_remark_ids": hidden}
