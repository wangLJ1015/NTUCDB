"""帳號：API-01～API-06（api_spec.md 第 2 節）。"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import Depends, Request, Response
from pydantic import BaseModel, Field, field_validator

from app.api.common import db_of, make_router, validation_error
from app.auth import (
    Viewer,
    clear_session_cookie,
    optional_viewer,
    require_user,
    set_session_cookie,
)
from app.errors import ApiError
from app.security import hash_password, needs_rehash, password_bytes_ok, verify_password
from app.writes import accounts

logger = logging.getLogger(__name__)

router = make_router()

USERNAME_PATTERN = r"^[A-Za-z0-9_]{3,30}$"


def _check_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("密碼至少 8 個字元")
    if not password_bytes_ok(value):
        raise ValueError("密碼以 UTF-8 編碼後不得超過 72 bytes")
    return value


class RegisterBody(BaseModel):
    username: Annotated[str, Field(pattern=USERNAME_PATTERN)]
    email: Annotated[str, Field(max_length=100)]
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        local, _, domain = value.partition("@")
        if not local or "." not in domain or " " in value:
            raise ValueError("電子郵件格式不正確")
        return value

    _password = field_validator("password")(_check_password)


class LoginBody(BaseModel):
    login: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=1000)]


class PasswordBody(BaseModel):
    current_password: Annotated[str, Field(min_length=1, max_length=1000)]
    new_password: str

    _password = field_validator("new_password")(_check_password)


class DeleteAccountBody(BaseModel):
    password: Annotated[str, Field(min_length=1, max_length=1000)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/auth/register", status_code=201)
def register(body: RegisterBody, request: Request, response: Response) -> dict[str, Any]:
    """API-01（W-01）。"""
    settings = request.app.state.settings
    password_hash = hash_password(body.password, settings.bcrypt_cost)
    row = db_of(request).write(
        lambda tx: accounts.register(tx, body.username, body.email, password_hash)
    )
    set_session_cookie(request, response, row["user_id"])
    return {"user_id": row["user_id"], "username": row["username"]}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response) -> dict[str, Any]:
    """API-02：A01 取回雜湊，在應用程式中比對；必要時 W-31 重新雜湊。"""
    limiter = request.app.state.login_limiter
    ip = client_ip(request)
    wait = limiter.retry_after(body.login, ip)
    if wait is not None:
        raise ApiError(
            429,
            "too_many_attempts",
            "登入失敗次數過多，請稍後再試",
            headers={"Retry-After": str(wait)},
        )
    rows = db_of(request).read(lambda repo: repo.run("A01", {"login": body.login}))
    row = rows[0] if rows else None
    usable = (
        row is not None
        and row["username"] != accounts.SYSTEM_USERNAME
        and row["account_status"] != "Deleted"
    )
    if not usable:
        request.app.state.dummy_verify(body.password)  # 讓查無帳號與密碼錯誤的耗時相近
        limiter.record_failure(body.login, ip)
        raise ApiError(401, "invalid_credentials", "帳號或密碼錯誤")
    assert row is not None
    if not verify_password(body.password, row["password_hash"]):
        limiter.record_failure(body.login, ip)
        raise ApiError(401, "invalid_credentials", "帳號或密碼錯誤")
    if row["account_status"] == "Suspended":
        raise ApiError(403, "account_suspended", "帳號已被停權")
    limiter.clear(body.login, ip)
    cost = request.app.state.settings.bcrypt_cost
    if needs_rehash(row["password_hash"], cost):
        new_hash = hash_password(body.password, cost)
        try:
            db_of(request).write(
                lambda tx: accounts.rehash(tx, row["user_id"], row["password_hash"], new_hash)
            )
        except Exception:
            logger.warning("登入時重新雜湊失敗（不影響登入）", exc_info=True)
    set_session_cookie(request, response, row["user_id"])
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "is_admin": row["admin_id"] is not None,
    }


@router.post("/auth/logout", status_code=204)
def logout(request: Request) -> Response:
    """API-03：未登入也回成功。"""
    clear_session_cookie(request)
    return Response(status_code=204)


@router.get("/auth/me")
def me(request: Request, viewer: Viewer = Depends(optional_viewer)) -> dict[str, Any]:
    """API-04：訪客回 {"user": null}；帶無效 cookie 時清除 cookie（公開端點，1.2 節）。"""
    return {"user": viewer.as_user() if viewer.is_registered else None}


@router.put("/me/password", status_code=204)
def change_password(
    body: PasswordBody, request: Request, viewer: Viewer = Depends(require_user)
) -> Response:
    """API-05（W-02）。"""
    if body.new_password == body.current_password:
        raise validation_error("new_password", "新密碼與目前密碼相同")
    new_hash = hash_password(body.new_password, request.app.state.settings.bcrypt_cost)
    assert viewer.user_id is not None
    db_of(request).write(
        lambda tx: accounts.change_password(tx, viewer.user_id, body.current_password, new_hash)
    )
    return Response(status_code=204)


@router.delete("/me", status_code=204)
def delete_me(
    body: DeleteAccountBody, request: Request, viewer: Viewer = Depends(require_user)
) -> Response:
    """API-06（W-03，U4）：清除登入 cookie。"""
    assert viewer.user_id is not None
    db_of(request).write(lambda tx: accounts.delete_self(tx, viewer.user_id, body.password))
    clear_session_cookie(request)
    return Response(status_code=204)
