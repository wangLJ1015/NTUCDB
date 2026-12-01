"""帳號：W-01、W-02、W-03、W-25、W-26、W-31。"""

from __future__ import annotations

from typing import Any

from app.api.common import not_found, state_conflict, validation_error
from app.db import Tx
from app.errors import ApiError
from app.security import verify_password

SYSTEM_USERNAME = "system"

INSERT_USER = """
INSERT INTO app_user (username, email, password_hash, account_status, created_at)
VALUES (%(username)s, %(email)s, %(password_hash)s, 'Active', now())
RETURNING user_id, username
"""

LOCK_SELF = """
SELECT password_hash, account_status
FROM app_user
WHERE user_id = %(user_id)s
FOR UPDATE -- AL-01
"""

UPDATE_PASSWORD = """
UPDATE app_user SET password_hash = %(password_hash)s WHERE user_id = %(user_id)s
"""

DELETE_SELF = """
UPDATE app_user SET account_status = 'Deleted'
WHERE user_id = %(user_id)s AND account_status = 'Active'
RETURNING user_id
"""

# W-31：不鎖列、不先讀取；password_hash 仍是驗證時讀到的值才寫回。
REHASH = """
UPDATE app_user SET password_hash = %(new_hash)s
WHERE user_id = %(user_id)s AND password_hash = %(old_hash)s
"""

LOCK_TARGET = """
SELECT u.user_id, u.username, u.account_status, a.admin_id
FROM app_user AS u
LEFT JOIN admin AS a ON a.user_id = u.user_id
WHERE u.username = %(username)s
FOR UPDATE OF u -- AL-16
"""

UPDATE_STATUS = """
UPDATE app_user SET account_status = %(status)s
WHERE user_id = %(user_id)s
RETURNING user_id, username, account_status
"""

INSERT_ADMIN = """
INSERT INTO admin (user_id) VALUES (%(user_id)s)
RETURNING user_id, admin_id
"""


def register(tx: Tx, username: str, email: str, password_hash: str) -> dict[str, Any]:
    """W-01：不先查再寫，由 Unique 約束擋下重複（409 duplicate）。"""
    row = tx.one(
        INSERT_USER, {"username": username, "email": email, "password_hash": password_hash}
    )
    assert row is not None
    return row


def _lock_self_and_verify(tx: Tx, user_id: int, password: str, field: str) -> None:
    row = tx.one(LOCK_SELF, {"user_id": user_id})
    if row is None or row["account_status"] != "Active":
        raise ApiError(401, "unauthenticated", "請先登入")
    if not verify_password(password, row["password_hash"]):
        raise validation_error(field, "密碼不正確")


def change_password(tx: Tx, user_id: int, current: str, new_hash: str) -> None:
    """W-02。"""
    _lock_self_and_verify(tx, user_id, current, "current_password")
    tx.execute(UPDATE_PASSWORD, {"user_id": user_id, "password_hash": new_hash})


def delete_self(tx: Tx, user_id: int, password: str) -> None:
    """W-03（U4）。"""
    _lock_self_and_verify(tx, user_id, password, "password")
    if tx.one(DELETE_SELF, {"user_id": user_id}) is None:
        raise state_conflict("帳號不是使用中")


def rehash(tx: Tx, user_id: int, old_hash: str, new_hash: str) -> bool:
    """W-31：0 列被更新（同時有人修改密碼）時不重試、不回錯誤。"""
    cur = tx.execute(REHASH, {"user_id": user_id, "old_hash": old_hash, "new_hash": new_hash})
    return cur.rowcount == 1


def _lock_target(tx: Tx, username: str, actor_user_id: int) -> dict[str, Any]:
    row = tx.one(LOCK_TARGET, {"username": username})
    if row is None:
        raise not_found("找不到這個使用者")
    if row["username"] == SYSTEM_USERNAME:
        raise validation_error("username", "不能對 system 使用者執行這個操作")
    return row


def set_status(tx: Tx, username: str, status: str, actor_user_id: int) -> dict[str, Any]:
    """W-25（U2、U3）。"""
    row = _lock_target(tx, username, actor_user_id)
    if row["user_id"] == actor_user_id:
        raise validation_error("username", "不能變更自己的帳號狀態")
    current = row["account_status"]
    allowed = {("Active", "Suspended"), ("Suspended", "Active")}
    if (current, status) not in allowed:
        raise state_conflict("帳號目前的狀態不允許這個變更")
    result = tx.one(UPDATE_STATUS, {"user_id": row["user_id"], "status": status})
    assert result is not None
    return result


def grant_admin(tx: Tx, username: str, actor_user_id: int) -> dict[str, Any]:
    """W-26：已是 Admin 由 Unique 判斷（409 duplicate）。"""
    row = _lock_target(tx, username, actor_user_id)
    if row["account_status"] != "Active":
        raise state_conflict("只能把使用中的帳號設為 Admin")
    if row["admin_id"] is not None:
        raise ApiError(409, "duplicate", "這個使用者已經是 Admin")
    result = tx.one(INSERT_ADMIN, {"user_id": row["user_id"]})
    assert result is not None
    return result
