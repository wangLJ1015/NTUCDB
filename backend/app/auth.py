"""身分判斷（api_spec.md 1.2，D-10）。

每次帶登入 cookie 的請求都以 A02 檢查帳號（BR-04）。A02 在資料查詢之前單獨執行，
不在讀取端點的快照交易內（transactions.md 第 6 節）。

| 情況 | 需登入的端點 | 公開端點 |
|---|---|---|
| 沒有 cookie | 401 unauthenticated | 訪客 |
| token 無效、帳號不存在或已刪除 | 401 unauthenticated，清除 cookie | 訪客，清除 cookie |
| 停權 | 403 account_suspended | 訪客 |
| A02 尚未完成 | 501（A02） | 訪客 |
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Depends, Request, Response

from app.errors import ApiError
from app.queries import QueryNotImplemented
from app.security import TokenCodec, TokenError

SESSION_COOKIE = "ntucdb_session"
COOKIE_PATH = "/api"


@dataclass(frozen=True)
class Viewer:
    user_id: int | None = None
    username: str | None = None
    email: str | None = None
    account_status: str | None = None
    created_at: datetime | None = None
    admin_id: int | None = None

    @property
    def is_registered(self) -> bool:
        return self.user_id is not None

    @property
    def is_admin(self) -> bool:
        return self.admin_id is not None

    def as_user(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "email": self.email,
            "account_status": self.account_status,
            "is_admin": self.is_admin,
            "admin_id": self.admin_id,
            "created_at": self.created_at,
        }


VISITOR = Viewer()


def set_session_cookie(request: Request, response: Response, user_id: int) -> None:
    codec: TokenCodec = request.app.state.tokens
    response.set_cookie(
        SESSION_COOKIE,
        codec.encode(user_id),
        max_age=codec.ttl_seconds,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.is_production,
    )


def clear_session_cookie(request: Request) -> None:
    """標記這次回應要清除登入 cookie（由 main.py 的 middleware 處理，錯誤回應也適用）。"""
    request.state.clear_session = True


def _resolve(request: Request) -> tuple[Viewer | None, str]:
    """回傳（使用者, 狀況）。狀況：none、invalid、gone、suspended、pending_a02、ok。"""
    cached = getattr(request.state, "viewer_resolution", None)
    if cached is not None:
        return cached
    token = request.cookies.get(SESSION_COOKIE)
    result: tuple[Viewer | None, str]
    if not token:
        result = (None, "none")
    else:
        try:
            user_id = request.app.state.tokens.decode(token)
        except TokenError:
            result = (None, "invalid")
        else:
            try:
                rows = request.app.state.db.read(lambda repo: repo.run("A02", {"user_id": user_id}))
            except QueryNotImplemented:
                result = (None, "pending_a02")
            else:
                if not rows or rows[0]["account_status"] == "Deleted":
                    result = (None, "gone")
                else:
                    row = rows[0]
                    viewer = Viewer(
                        user_id=row["user_id"],
                        username=row["username"],
                        email=row["email"],
                        account_status=row["account_status"],
                        created_at=row["created_at"],
                        admin_id=row["admin_id"],
                    )
                    result = (viewer, "suspended" if row["account_status"] != "Active" else "ok")
    request.state.viewer_resolution = result
    return result


def optional_viewer(request: Request) -> Viewer:
    """公開端點：任何問題都以訪客身分處理。"""
    viewer, status = _resolve(request)
    if status in {"invalid", "gone"}:
        clear_session_cookie(request)
    if status != "ok" or viewer is None:
        return VISITOR
    return viewer


def require_user(request: Request) -> Viewer:
    viewer, status = _resolve(request)
    if status == "none":
        raise ApiError(401, "unauthenticated", "請先登入")
    if status in {"invalid", "gone"}:
        clear_session_cookie(request)
        raise ApiError(401, "unauthenticated", "請先登入")
    if status == "pending_a02":
        raise QueryNotImplemented("A02")
    if status == "suspended":
        raise ApiError(403, "account_suspended", "帳號已被停權")
    assert viewer is not None
    return viewer


def require_admin(viewer: Viewer = Depends(require_user)) -> Viewer:
    if not viewer.is_admin:
        raise ApiError(403, "forbidden", "沒有權限執行這個操作")
    return viewer
