"""評價、互動與留言：W-04～W-11、W-14～W-19、W-29（state_machines.md 第 1～3 節）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.api.common import forbidden, not_found, state_conflict, validation_error
from app.db import Tx
from app.errors import ApiError
from app.writes.summary import invalidate_summary

# ----------------------------------------------------------------------
# 鎖定與狀態檢查（transactions.md 第 4 節）
# ----------------------------------------------------------------------

LOCK_OFFERING_SHARE = """
SELECT status, course_code
FROM course_offering
WHERE offering_id = %(offering_id)s
FOR SHARE -- AL-18
"""

LOCK_REMARK = """
SELECT r.remark_id, r.status, r.updated_at, r.offering_id, o.course_code,
       CASE WHEN ir.remark_id IS NOT NULL THEN 'internal' ELSE 'external' END AS kind,
       ir.author_id, er.article_id
FROM remark AS r
JOIN course_offering AS o ON o.offering_id = r.offering_id
LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
LEFT JOIN external_review AS er ON er.remark_id = r.remark_id
WHERE r.remark_id = %(remark_id)s
FOR UPDATE OF r -- AL-02
"""

REMARK_STATUS = """
SELECT r.status, o.course_code,
       CASE WHEN ir.remark_id IS NOT NULL THEN 'internal' ELSE 'external' END AS kind
FROM remark AS r
JOIN course_offering AS o ON o.offering_id = r.offering_id
LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
WHERE r.remark_id = %(remark_id)s -- AL-03
"""

LOCK_COMMENT = """
SELECT user_id, status, remark_id
FROM comment
WHERE comment_id = %(comment_id)s
FOR UPDATE -- AL-04
"""

LAST_STATUS_LOG = """
SELECT action
FROM moderation_log
WHERE remark_id = %(remark_id)s
  AND action IN ('Create', 'Approve', 'Reject', 'Hide', 'Restore', 'Delete')
ORDER BY action_at DESC, log_id DESC
LIMIT 1 -- AL-08
"""

LOCK_ARTICLE_OF_REMARK_SHARE = """
SELECT a.article_id, a.status
FROM external_review AS er
JOIN external_article AS a ON a.article_id = er.article_id
WHERE er.remark_id = %(remark_id)s
FOR SHARE OF a -- AL-09
"""

LOCK_ARTICLE_OF_REMARK_UPDATE = """
SELECT a.article_id, a.status
FROM external_review AS er
JOIN external_article AS a ON a.article_id = er.article_id
WHERE er.remark_id = %(remark_id)s
FOR UPDATE OF a -- AL-09
"""

LOCK_ARTICLE_UPDATE = """
SELECT status
FROM external_article
WHERE article_id = %(article_id)s
FOR UPDATE -- AL-09
"""

LOCK_TARGET_OFFERING = """
SELECT status, course_code
FROM course_offering
WHERE offering_id = %(offering_id)s
FOR SHARE -- AL-10
"""

# ----------------------------------------------------------------------
# 寫入語句
# ----------------------------------------------------------------------

INSERT_REMARK = """
INSERT INTO remark (
    offering_id, quality_score, coolness_score, sweetness_score, substance_score,
    score_source, status, like_count, created_at, updated_at, published_at
)
VALUES (
    %(offering_id)s, %(quality)s, %(coolness)s, %(sweetness)s, %(substance)s,
    %(score_source)s, %(status)s, 0, now(), now(),
    CASE WHEN %(publish_now)s THEN now() END
)
RETURNING remark_id, status, updated_at, published_at
"""

INSERT_INTERNAL = """
INSERT INTO internal_review (remark_id, author_id, content, is_anonymous)
VALUES (%(remark_id)s, %(author_id)s, %(content)s, %(is_anonymous)s)
"""

INSERT_EXTERNAL = """
INSERT INTO external_review (remark_id, article_id)
VALUES (%(remark_id)s, %(article_id)s)
"""

AUTHOR_UPDATE_REMARK = """
UPDATE remark
SET quality_score = COALESCE(%(quality)s, quality_score),
    coolness_score = COALESCE(%(coolness)s, coolness_score),
    sweetness_score = COALESCE(%(sweetness)s, sweetness_score),
    substance_score = COALESCE(%(substance)s, substance_score),
    status = 'Pending',
    updated_at = now()
WHERE remark_id = %(remark_id)s AND updated_at = %(expected_updated_at)s
  AND status IN ('Pending', 'Published', 'Rejected')
RETURNING remark_id, status, updated_at
"""

AUTHOR_UPDATE_INTERNAL = """
UPDATE internal_review
SET content = COALESCE(%(content)s, content),
    is_anonymous = COALESCE(%(is_anonymous)s, is_anonymous)
WHERE remark_id = %(remark_id)s
"""

AUTHOR_WITHDRAW = """
UPDATE remark SET status = 'Deleted', updated_at = now()
WHERE remark_id = %(remark_id)s AND status <> 'Deleted'
RETURNING remark_id
"""

INSERT_LIKE = """
INSERT INTO remark_like (user_id, remark_id, created_at)
VALUES (%(user_id)s, %(remark_id)s, now())
ON CONFLICT DO NOTHING
RETURNING remark_id
"""

DELETE_LIKE = """
DELETE FROM remark_like
WHERE user_id = %(user_id)s AND remark_id = %(remark_id)s
RETURNING remark_id
"""

# T-01：以「目前值加減 1」的單一 UPDATE 完成；不更新 updated_at。經由班次讀出
# course_code 供 SSE 事件使用（AL-03，P5-10）。
ADJUST_LIKE_COUNT = """
UPDATE remark AS r
SET like_count = r.like_count + %(delta)s
FROM course_offering AS o
WHERE r.remark_id = %(remark_id)s AND o.offering_id = r.offering_id
RETURNING o.course_code -- AL-03
"""

INSERT_BOOKMARK = """
INSERT INTO bookmark (user_id, remark_id, created_at)
VALUES (%(user_id)s, %(remark_id)s, now())
ON CONFLICT DO NOTHING
RETURNING remark_id
"""

DELETE_BOOKMARK = """
DELETE FROM bookmark AS b
USING remark AS r, course_offering AS o
WHERE b.user_id = %(user_id)s AND b.remark_id = %(remark_id)s
  AND r.remark_id = b.remark_id AND o.offering_id = r.offering_id
RETURNING b.remark_id, o.course_code -- AL-03
"""

INSERT_COMMENT = """
INSERT INTO comment (remark_id, user_id, content, status, created_at, updated_at)
VALUES (%(remark_id)s, %(user_id)s, %(content)s, 'Visible', now(), now())
RETURNING comment_id, created_at
"""

UPDATE_COMMENT_CONTENT = """
UPDATE comment SET content = %(content)s, updated_at = now()
WHERE comment_id = %(comment_id)s AND status = 'Visible'
RETURNING comment_id, updated_at
"""

SET_COMMENT_STATUS = """
UPDATE comment SET status = %(to_status)s
WHERE comment_id = %(comment_id)s AND status = %(from_status)s
RETURNING comment_id, status
"""

INSERT_COMMENT_LOG = """
INSERT INTO comment_moderation_log (comment_id, admin_id, action, reason, action_at)
VALUES (%(comment_id)s, %(admin_id)s, %(action)s, %(reason)s, now())
"""

INSERT_LOG = """
INSERT INTO moderation_log (remark_id, admin_id, action, reason, action_at)
VALUES (%(remark_id)s, %(admin_id)s, %(action)s, %(reason)s, now())
"""

# W-14：T-02 的條件式 UPDATE，另以 updated_at 做樂觀鎖（T-04）。
REVIEW_REMARK = """
UPDATE remark
SET status = %(to_status)s,
    published_at = CASE WHEN %(publish)s THEN now() ELSE published_at END
WHERE remark_id = %(remark_id)s AND status = 'Pending'
  AND updated_at = %(expected_updated_at)s
RETURNING remark_id, status, published_at
"""

SET_REMARK_STATUS = """
UPDATE remark SET status = %(to_status)s
WHERE remark_id = %(remark_id)s AND status = %(from_status)s
RETURNING remark_id, status
"""

MOVE_REMARK = """
UPDATE remark SET offering_id = %(offering_id)s, updated_at = now()
WHERE remark_id = %(remark_id)s
RETURNING remark_id, offering_id, updated_at
"""

EDIT_SCORES = """
UPDATE remark
SET quality_score = %(quality)s, coolness_score = %(coolness)s,
    sweetness_score = %(sweetness)s, substance_score = %(substance)s,
    score_source = 'Admin', updated_at = now()
WHERE remark_id = %(remark_id)s
RETURNING remark_id, score_source, updated_at
"""

DELETE_TAGS = "DELETE FROM remark_tag WHERE remark_id = %(remark_id)s"

INSERT_TAG = "INSERT INTO remark_tag (remark_id, tag) VALUES (%(remark_id)s, %(tag)s)"

TOUCH_REMARK = """
UPDATE remark SET updated_at = now()
WHERE remark_id = %(remark_id)s
RETURNING remark_id, updated_at
"""


# ----------------------------------------------------------------------
# 共用
# ----------------------------------------------------------------------


def _lock_remark(tx: Tx, remark_id: int) -> dict[str, Any]:
    row = tx.one(LOCK_REMARK, {"remark_id": remark_id})
    if row is None:
        raise not_found("找不到這份評價")
    return row


def _lock_active_offering(tx: Tx, sql: str, offering_id: int, field: str) -> str:
    row = tx.one(sql, {"offering_id": offering_id})
    if row is None:
        raise validation_error(field, "班次不存在")
    if row["status"] != "Active":
        raise validation_error(field, "班次已停開")
    return row["course_code"]


def _remark_changed(tx: Tx, remark_id: int, course_code: str) -> None:
    tx.emit("remark.changed", remark_id=remark_id, course_code=course_code)
    tx.emit("queue.changed", queue="remarks")


def _log(tx: Tx, remark_id: int, admin_id: int, action: str, reason: str | None) -> None:
    tx.execute(
        INSERT_LOG,
        {"remark_id": remark_id, "admin_id": admin_id, "action": action, "reason": reason},
    )


def _replace_tags(tx: Tx, remark_id: int, tags: list[str]) -> None:
    tx.execute(DELETE_TAGS, {"remark_id": remark_id})
    tx.many(INSERT_TAG, [{"remark_id": remark_id, "tag": tag} for tag in tags])


# ----------------------------------------------------------------------
# 註冊使用者
# ----------------------------------------------------------------------


def create_internal(
    tx: Tx, author_id: int, offering_id: int, scores: dict[str, int], content: str, anonymous: bool
) -> dict[str, Any]:
    """W-04（R1）：G-01 在提交時檢查特化完整。"""
    course_code = _lock_active_offering(tx, LOCK_OFFERING_SHARE, offering_id, "offering_id")
    row = tx.one(
        INSERT_REMARK,
        {
            "offering_id": offering_id,
            **scores,
            "score_source": "User",
            "status": "Pending",
            "publish_now": False,
        },
    )
    assert row is not None
    tx.execute(
        INSERT_INTERNAL,
        {
            "remark_id": row["remark_id"],
            "author_id": author_id,
            "content": content,
            "is_anonymous": anonymous,
        },
    )
    _remark_changed(tx, row["remark_id"], course_code)
    return {"remark_id": row["remark_id"], "status": row["status"], "updated_at": row["updated_at"]}


def _require_author(row: dict[str, Any], user_id: int) -> None:
    if row["kind"] != "internal" or row["author_id"] != user_id:
        raise forbidden("只能修改自己的評價")


def author_update(
    tx: Tx,
    user_id: int,
    remark_id: int,
    expected_updated_at: datetime,
    scores: dict[str, int | None],
    content: str | None,
    anonymous: bool | None,
) -> dict[str, Any]:
    """W-05（R2～R4，T-04）。"""
    row = _lock_remark(tx, remark_id)
    if row["kind"] == "external":
        raise state_conflict("站外評價不能由作者修改")
    _require_author(row, user_id)
    if row["status"] not in {"Pending", "Published", "Rejected"}:
        raise state_conflict("隱藏或已刪除的評價不能修改")
    if row["updated_at"] != expected_updated_at:
        raise ApiError(409, "stale_version", "這份評價已被修改，請重新整理後再試")
    updated = tx.one(
        AUTHOR_UPDATE_REMARK,
        {"remark_id": remark_id, "expected_updated_at": expected_updated_at, **scores},
    )
    if updated is None:  # 已在鎖內檢查過；保險起見仍以條件式 UPDATE 再確認
        raise ApiError(409, "stale_version", "這份評價已被修改，請重新整理後再試")
    tx.execute(
        AUTHOR_UPDATE_INTERNAL,
        {"remark_id": remark_id, "content": content, "is_anonymous": anonymous},
    )
    _remark_changed(tx, remark_id, row["course_code"])
    return {
        "remark_id": remark_id,
        "status": updated["status"],
        "updated_at": updated["updated_at"],
    }


def author_withdraw(tx: Tx, user_id: int, remark_id: int) -> None:
    """W-06（R9）。"""
    row = _lock_remark(tx, remark_id)
    _require_author(row, user_id)
    if tx.one(AUTHOR_WITHDRAW, {"remark_id": remark_id}) is None:
        raise state_conflict("這份評價已經刪除")
    _remark_changed(tx, remark_id, row["course_code"])


def _published_remark(tx: Tx, remark_id: int) -> dict[str, Any]:
    row = tx.one(REMARK_STATUS, {"remark_id": remark_id})
    if row is None or row["status"] != "Published":
        raise not_found("找不到這份評價")
    return row


def set_like(tx: Tx, user_id: int, remark_id: int, liked: bool) -> dict[str, Any] | None:
    """W-07（T-01）。回傳真的新增或刪除時的事件資料，冪等的重複操作回傳 None。"""
    params = {"user_id": user_id, "remark_id": remark_id}
    if liked:
        info = _published_remark(tx, remark_id)
        if tx.one(INSERT_LIKE, params) is None:
            return None
        delta = 1
    else:
        info = None
        if tx.one(DELETE_LIKE, params) is None:
            return None
        delta = -1
    adjusted = tx.one(ADJUST_LIKE_COUNT, {"remark_id": remark_id, "delta": delta})
    assert adjusted is not None
    tx.emit("remark.liked", remark_id=remark_id, course_code=adjusted["course_code"])
    return {
        "event_type": "like" if liked else "unlike",
        "remark_id": remark_id,
        "remark_kind": info["kind"] if info else None,
        "course_code": adjusted["course_code"],
    }


def set_bookmark(tx: Tx, user_id: int, remark_id: int, bookmarked: bool) -> dict[str, Any] | None:
    """W-08（T-01）：沒有計數欄位。"""
    params = {"user_id": user_id, "remark_id": remark_id}
    if bookmarked:
        info = _published_remark(tx, remark_id)
        if tx.one(INSERT_BOOKMARK, params) is None:
            return None
        return {
            "event_type": "bookmark",
            "remark_id": remark_id,
            "remark_kind": info["kind"],
            "course_code": info["course_code"],
        }
    deleted = tx.one(DELETE_BOOKMARK, params)
    if deleted is None:
        return None
    return {
        "event_type": "unbookmark",
        "remark_id": remark_id,
        "remark_kind": None,
        "course_code": deleted["course_code"],
    }


def add_comment(tx: Tx, user_id: int, remark_id: int, content: str) -> dict[str, Any]:
    """W-09（C1）。"""
    _published_remark(tx, remark_id)
    row = tx.one(INSERT_COMMENT, {"remark_id": remark_id, "user_id": user_id, "content": content})
    assert row is not None
    tx.emit("comment.changed", remark_id=remark_id, comment_id=row["comment_id"])
    return row


def _lock_comment(tx: Tx, comment_id: int) -> dict[str, Any]:
    row = tx.one(LOCK_COMMENT, {"comment_id": comment_id})
    if row is None:
        raise not_found("找不到這則留言")
    return row


def edit_comment(tx: Tx, user_id: int, comment_id: int, content: str) -> dict[str, Any]:
    """W-10（C2）。"""
    row = _lock_comment(tx, comment_id)
    if row["user_id"] != user_id:
        raise forbidden("只能修改自己的留言")
    if row["status"] != "Visible":
        raise state_conflict("只有顯示中的留言可以修改")
    updated = tx.one(UPDATE_COMMENT_CONTENT, {"comment_id": comment_id, "content": content})
    assert updated is not None
    tx.emit("comment.changed", remark_id=row["remark_id"], comment_id=comment_id)
    return updated


def delete_comment(tx: Tx, user_id: int, comment_id: int) -> None:
    """W-11（C3）。"""
    row = _lock_comment(tx, comment_id)
    if row["user_id"] != user_id:
        raise forbidden("只能刪除自己的留言")
    if row["status"] == "Deleted":
        raise state_conflict("這則留言已經刪除")
    tx.execute(
        SET_COMMENT_STATUS,
        {"comment_id": comment_id, "from_status": row["status"], "to_status": "Deleted"},
    )
    tx.emit("comment.changed", remark_id=row["remark_id"], comment_id=comment_id)


# ----------------------------------------------------------------------
# Admin：評價（T-02、T-04、T-06）
# ----------------------------------------------------------------------


def review(
    tx: Tx,
    admin_id: int,
    admin_user_id: int,
    remark_id: int,
    approve: bool,
    expected_updated_at: datetime,
    reason: str | None,
) -> dict[str, Any]:
    """W-14（R5、R6）。"""
    row = _lock_remark(tx, remark_id)
    if row["kind"] == "internal" and row["author_id"] == admin_user_id:
        raise ApiError(403, "self_review", "不能審核自己的評價")
    if row["status"] != "Pending":
        raise state_conflict("這份評價不是待審狀態，可能已由其他 Admin 處理")
    if row["updated_at"] != expected_updated_at:
        raise ApiError(409, "stale_version", "這份評價已被作者修改，請重新整理後再審核")
    to_status = "Published" if approve else "Rejected"
    updated = tx.one(
        REVIEW_REMARK,
        {
            "remark_id": remark_id,
            "to_status": to_status,
            "publish": approve,
            "expected_updated_at": expected_updated_at,
        },
    )
    if updated is None:
        raise state_conflict("這份評價不是待審狀態，可能已由其他 Admin 處理")
    _log(tx, remark_id, admin_id, "Approve" if approve else "Reject", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return updated


def hide(tx: Tx, admin_id: int, remark_id: int, reason: str) -> dict[str, Any]:
    """W-15（R7、E3）：只有 Published 可以被隱藏（Q-02）。"""
    row = _lock_remark(tx, remark_id)
    if row["status"] != "Published":
        raise state_conflict("只有已公開的評價可以隱藏")
    tx.execute(
        SET_REMARK_STATUS,
        {"remark_id": remark_id, "from_status": "Published", "to_status": "Hidden"},
    )
    _log(tx, remark_id, admin_id, "Hide", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return {"remark_id": remark_id, "status": "Hidden"}


def restore(tx: Tx, admin_id: int, remark_id: int, reason: str | None) -> dict[str, Any]:
    """W-15（R8、E5）：恢復站外評價時先鎖文章（FOR SHARE），再鎖評價。"""
    article = tx.one(LOCK_ARTICLE_OF_REMARK_SHARE, {"remark_id": remark_id})
    row = _lock_remark(tx, remark_id)
    if row["status"] != "Hidden":
        raise state_conflict("只有隱藏中的評價可以恢復")
    last = tx.one(LAST_STATUS_LOG, {"remark_id": remark_id})
    if last is None or last["action"] != "Hide":
        raise state_conflict("無法確認隱藏前的狀態")
    if article is not None and article["status"] == "Removed":
        raise state_conflict("文章已下架，先恢復文章才能恢復評價")
    tx.execute(
        SET_REMARK_STATUS,
        {"remark_id": remark_id, "from_status": "Hidden", "to_status": "Published"},
    )
    _log(tx, remark_id, admin_id, "Restore", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return {"remark_id": remark_id, "status": "Published"}


def admin_delete(tx: Tx, admin_id: int, remark_id: int, reason: str) -> dict[str, Any]:
    """W-15（R10、E6）。"""
    row = _lock_remark(tx, remark_id)
    if row["status"] == "Deleted":
        raise state_conflict("這份評價已經刪除")
    if row["kind"] == "external" and row["status"] not in {"Published", "Hidden"}:
        raise state_conflict("目前的狀態不允許刪除")
    tx.execute(
        SET_REMARK_STATUS,
        {"remark_id": remark_id, "from_status": row["status"], "to_status": "Deleted"},
    )
    _log(tx, remark_id, admin_id, "Delete", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return {"remark_id": remark_id, "status": "Deleted"}


def move(
    tx: Tx, admin_id: int, remark_id: int, target_offering_id: int, reason: str
) -> dict[str, Any]:
    """W-16（R11、E9）：目標班次 → 文章（站外）→ 評價；跨課時讓原課程的摘要失效。"""
    target_course = _lock_active_offering(
        tx, LOCK_TARGET_OFFERING, target_offering_id, "target_offering_id"
    )
    tx.one(LOCK_ARTICLE_OF_REMARK_UPDATE, {"remark_id": remark_id})
    row = _lock_remark(tx, remark_id)
    if row["status"] == "Deleted":
        raise state_conflict("已刪除的評價不能移動")
    if row["offering_id"] == target_offering_id:
        raise validation_error("target_offering_id", "與原班次相同")
    moved = tx.one(MOVE_REMARK, {"remark_id": remark_id, "offering_id": target_offering_id})
    assert moved is not None
    _log(tx, remark_id, admin_id, "Move", reason)
    _remark_changed(tx, remark_id, target_course)
    if row["course_code"] != target_course:
        invalidate_summary(tx, row["course_code"])
        tx.emit("remark.changed", remark_id=remark_id, course_code=row["course_code"])
        tx.emit("course.changed", course_code=row["course_code"])
    return moved


def _lock_external_not_deleted(tx: Tx, remark_id: int) -> dict[str, Any]:
    row = _lock_remark(tx, remark_id)
    if row["kind"] != "external":
        raise validation_error("remark_id", "站內評價的分數與標籤不能由 Admin 修改")
    if row["status"] == "Deleted":
        raise state_conflict("已刪除的評價不能修改")
    return row


def edit_scores(
    tx: Tx, admin_id: int, remark_id: int, scores: dict[str, int], reason: str | None
) -> dict[str, Any]:
    """W-17（E7）。"""
    row = _lock_external_not_deleted(tx, remark_id)
    updated = tx.one(EDIT_SCORES, {"remark_id": remark_id, **scores})
    assert updated is not None
    _log(tx, remark_id, admin_id, "EditScore", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return updated


def edit_tags(
    tx: Tx, admin_id: int, remark_id: int, tags: list[str], reason: str | None
) -> dict[str, Any]:
    """W-17（E8）：刪除該評價全部標籤後新增。"""
    row = _lock_external_not_deleted(tx, remark_id)
    _replace_tags(tx, remark_id, tags)
    touched = tx.one(TOUCH_REMARK, {"remark_id": remark_id})
    assert touched is not None
    _log(tx, remark_id, admin_id, "EditTag", reason)
    _remark_changed(tx, remark_id, row["course_code"])
    return {"remark_id": remark_id, "tags": tags, "updated_at": touched["updated_at"]}


def create_external(
    tx: Tx,
    admin_id: int,
    article_id: int,
    offering_id: int,
    scores: dict[str, int],
    tags: list[str],
    reason: str | None,
) -> dict[str, Any]:
    """W-18（E2）：班次（AL-18）→ 文章（AL-09）；G-10 trigger 檢查 BR-54。"""
    course_code = _lock_active_offering(tx, LOCK_OFFERING_SHARE, offering_id, "offering_id")
    article = tx.one(LOCK_ARTICLE_UPDATE, {"article_id": article_id})
    if article is None:
        raise not_found("找不到這篇文章")
    if article["status"] == "Removed":
        raise state_conflict("文章已下架，不能建立評價")
    row = tx.one(
        INSERT_REMARK,
        {
            "offering_id": offering_id,
            **scores,
            "score_source": "Admin",
            "status": "Published",
            "publish_now": True,
        },
    )
    assert row is not None
    remark_id = row["remark_id"]
    tx.execute(INSERT_EXTERNAL, {"remark_id": remark_id, "article_id": article_id})
    _replace_tags(tx, remark_id, tags)
    _log(tx, remark_id, admin_id, "Create", reason)
    _remark_changed(tx, remark_id, course_code)
    return {"remark_id": remark_id, "status": row["status"]}


# ----------------------------------------------------------------------
# Admin：留言（R-10）
# ----------------------------------------------------------------------


def moderate_comment(
    tx: Tx, admin_id: int, comment_id: int, hide_it: bool, reason: str | None
) -> dict[str, Any]:
    """W-19（C4）、W-29（C5）。"""
    row = _lock_comment(tx, comment_id)
    from_status, to_status = ("Visible", "Hidden") if hide_it else ("Hidden", "Visible")
    if row["status"] != from_status:
        raise state_conflict("留言目前的狀態不允許這個操作")
    tx.execute(
        SET_COMMENT_STATUS,
        {"comment_id": comment_id, "from_status": from_status, "to_status": to_status},
    )
    tx.execute(
        INSERT_COMMENT_LOG,
        {
            "comment_id": comment_id,
            "admin_id": admin_id,
            "action": "Hide" if hide_it else "Restore",
            "reason": reason,
        },
    )
    tx.emit("comment.changed", remark_id=row["remark_id"], comment_id=comment_id)
    return {"comment_id": comment_id, "status": to_status}
