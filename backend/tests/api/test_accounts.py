"""API-01～API-06：註冊、登入、登出、目前使用者、修改密碼、刪除帳號（api_spec.md 第 2 節）。"""

from __future__ import annotations

from app.security import hash_password, verify_password
from tests.api.conftest import ORIGIN, PASSWORD, TEST_COST


def test_register_sets_cookie_and_stores_lowercase_email(world) -> None:
    client = world.client()
    res = client.post(
        "/api/auth/register",
        json={"username": "new_user", "email": "New.User@Example.com", "password": "abcdefgh1"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["username"] == "new_user"
    assert "ntucdb_session" in res.cookies
    stored = world.row(
        "SELECT email, account_status, password_hash FROM app_user WHERE user_id = %(u)s",
        u=body["user_id"],
    )
    assert stored["email"] == "new.user@example.com"
    assert stored["account_status"] == "Active"
    assert verify_password("abcdefgh1", stored["password_hash"])
    me = client.get("/api/auth/me").json()["user"]
    assert me["user_id"] == body["user_id"] and me["is_admin"] is False


def test_register_duplicate_username_or_email_including_deleted(world) -> None:
    world.user(username="taken", email="taken@example.com", status="Deleted")
    client = world.client()
    res = client.post(
        "/api/auth/register",
        json={"username": "taken", "email": "x@example.com", "password": "abcdefgh1"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "duplicate"
    res = client.post(
        "/api/auth/register",
        json={"username": "other", "email": "TAKEN@example.com", "password": "abcdefgh1"},
    )
    assert res.status_code == 409


def test_register_validation(world) -> None:
    client = world.client()
    for body in (
        {"username": "ab", "email": "a@example.com", "password": "abcdefgh1"},
        {"username": "bad name", "email": "a@example.com", "password": "abcdefgh1"},
        {"username": "okname", "email": "not-an-email", "password": "abcdefgh1"},
        {"username": "okname", "email": "a@example.com", "password": "short"},
        {"username": "okname", "email": "a@example.com", "password": "密" * 25},  # 75 bytes
    ):
        res = client.post("/api/auth/register", json=body)
        assert res.status_code == 422, body
        assert res.json()["error"]["code"] == "validation_error"


def test_login_with_username_or_email(world) -> None:
    user = world.user(username="alice", email="alice@example.com")
    client = world.client()
    res = client.post("/api/auth/login", json={"login": "alice", "password": PASSWORD})
    assert res.status_code == 200
    assert res.json() == {"user_id": user["user_id"], "username": "alice", "is_admin": False}
    cookie = res.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Path=/api" in cookie and "SameSite=lax" in cookie
    assert "Max-Age=86400" in cookie
    res = world.client().post(
        "/api/auth/login", json={"login": "ALICE@example.com", "password": PASSWORD}
    )
    assert res.status_code == 200


def test_login_failures_share_one_message(world) -> None:
    world.user(username="bob")
    world.user(username="gone", status="Deleted")
    client = world.client()
    for login, password in (
        ("bob", "wrong-pass"),
        ("nobody", PASSWORD),
        ("gone", PASSWORD),
        ("system", PASSWORD),
    ):
        res = client.post("/api/auth/login", json={"login": login, "password": password})
        assert res.status_code == 401, login
        assert res.json()["error"]["code"] == "invalid_credentials"
        assert res.json()["error"]["message"] == "帳號或密碼錯誤"


def test_login_suspended_account(world) -> None:
    world.user(username="sus", status="Suspended")
    res = world.client().post("/api/auth/login", json={"login": "sus", "password": PASSWORD})
    assert res.status_code == 403 and res.json()["error"]["code"] == "account_suspended"


def test_login_admin_flag(world) -> None:
    world.user(username="boss", admin=True)
    res = world.client().post("/api/auth/login", json={"login": "boss", "password": PASSWORD})
    assert res.json()["is_admin"] is True


def test_login_rate_limit_per_login_and_ip(world) -> None:
    world.user(username="carol")
    client = world.client()
    for _ in range(5):
        res = client.post("/api/auth/login", json={"login": " Carol ", "password": "wrong-pass"})
        assert res.status_code == 401
    res = client.post("/api/auth/login", json={"login": "carol", "password": PASSWORD})
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "too_many_attempts"
    assert 1 <= int(res.headers["Retry-After"]) <= 900
    # 其他帳號不受影響
    world.user(username="dave")
    assert (
        client.post("/api/auth/login", json={"login": "dave", "password": PASSWORD}).status_code
        == 200
    )


def test_login_success_clears_failure_count(world) -> None:
    world.user(username="erin")
    client = world.client()
    for _ in range(4):
        client.post("/api/auth/login", json={"login": "erin", "password": "wrong-pass"})
    assert (
        client.post("/api/auth/login", json={"login": "erin", "password": PASSWORD}).status_code
        == 200
    )
    for _ in range(4):
        client.post("/api/auth/login", json={"login": "erin", "password": "wrong-pass"})
    assert (
        client.post("/api/auth/login", json={"login": "erin", "password": PASSWORD}).status_code
        == 200
    )


def test_login_rehashes_low_cost_hash(world, app) -> None:
    """W-31：雜湊的 cost 低於設定時以目前 cost 重新雜湊（P5-3）。"""
    old_hash = hash_password(PASSWORD, TEST_COST)
    user = world.f.insert("app_user", username="frank", password_hash=old_hash)
    settings = app.state.settings
    original = settings.bcrypt_cost
    settings.bcrypt_cost = TEST_COST + 1
    try:
        res = world.client().post("/api/auth/login", json={"login": "frank", "password": PASSWORD})
    finally:
        settings.bcrypt_cost = original
    assert res.status_code == 200
    stored = world.row(
        "SELECT password_hash FROM app_user WHERE user_id = %(u)s", u=user["user_id"]
    )["password_hash"]
    assert stored != old_hash and stored.startswith(f"$2b$0{TEST_COST + 1}$")
    assert verify_password(PASSWORD, stored)


def test_rehash_does_not_overwrite_concurrent_password_change(world, app) -> None:
    """W-31 的條件式 UPDATE：password_hash 已被改過時 0 列更新，登入照常成功。"""
    from app.writes import accounts

    user = world.f.insert(
        "app_user", username="gina", password_hash=hash_password(PASSWORD, TEST_COST)
    )
    changed = hash_password("another-pass-1", TEST_COST)
    world.conn.execute(
        "UPDATE app_user SET password_hash = %(h)s WHERE user_id = %(u)s",
        {"h": changed, "u": user["user_id"]},
    )
    written = app.state.db.write(
        lambda tx: accounts.rehash(tx, user["user_id"], user["password_hash"], "$2b$12$x")
    )
    assert written is False
    assert (
        world.row("SELECT password_hash FROM app_user WHERE user_id = %(u)s", u=user["user_id"])[
            "password_hash"
        ]
        == changed
    )


def test_logout_clears_cookie_even_for_visitor(world) -> None:
    res = world.client().post("/api/auth/logout")
    assert res.status_code == 204
    assert 'ntucdb_session=""' in res.headers["set-cookie"]


def test_me_for_visitor_and_invalid_cookie(world) -> None:
    assert world.client().get("/api/auth/me").json() == {"user": None}
    client = world.client()
    client.cookies.set("ntucdb_session", "not-a-token")
    res = client.get("/api/auth/me")
    assert res.json() == {"user": None}
    assert 'ntucdb_session=""' in res.headers["set-cookie"]


def test_me_deleted_and_suspended_accounts_are_visitors(world) -> None:
    deleted = world.user(status="Deleted")
    res = world.client(deleted).get("/api/auth/me")
    assert res.json() == {"user": None} and "set-cookie" in res.headers
    suspended = world.user(status="Suspended")
    assert world.client(suspended).get("/api/auth/me").json() == {"user": None}


def test_me_returns_profile_without_password(world) -> None:
    user = world.user(admin=True)
    body = world.client(user).get("/api/auth/me").json()["user"]
    assert set(body) == {
        "user_id",
        "username",
        "email",
        "account_status",
        "is_admin",
        "admin_id",
        "created_at",
    }
    assert body["is_admin"] is True and body["admin_id"] == user["admin_id"]


def test_protected_endpoint_status_codes(world) -> None:
    assert (
        world.client()
        .put("/api/me/password", json={"current_password": "a", "new_password": "abcdefgh1"})
        .status_code
        == 401
    )
    suspended = world.user(status="Suspended")
    res = world.client(suspended).put(
        "/api/me/password", json={"current_password": "a", "new_password": "abcdefgh1"}
    )
    assert res.status_code == 403 and res.json()["error"]["code"] == "account_suspended"
    deleted = world.user(status="Deleted")
    res = world.client(deleted).put(
        "/api/me/password", json={"current_password": "a", "new_password": "abcdefgh1"}
    )
    assert res.status_code == 401 and 'ntucdb_session=""' in res.headers["set-cookie"]


def test_write_requires_known_origin(world) -> None:
    user = world.user()
    for origin in (None, "http://evil.example"):
        res = world.client(user, origin=origin).put(
            "/api/me/password", json={"current_password": PASSWORD, "new_password": "abcdefgh1"}
        )
        assert res.status_code == 403 and res.json()["error"]["code"] == "forbidden"


def test_change_password(world) -> None:
    user = world.user()
    client = world.client(user)
    res = client.put(
        "/api/me/password", json={"current_password": "wrong-one", "new_password": "brand-new-1"}
    )
    assert res.status_code == 422
    assert res.json()["error"]["details"][0]["field"] == "current_password"
    res = client.put(
        "/api/me/password", json={"current_password": PASSWORD, "new_password": "brand-new-1"}
    )
    assert res.status_code == 204
    assert (
        world.client()
        .post("/api/auth/login", json={"login": user["username"], "password": "brand-new-1"})
        .status_code
        == 200
    )


def test_delete_account(world) -> None:
    user = world.user()
    client = world.client(user)
    res = client.request("DELETE", "/api/me", json={"password": "wrong-one"})
    assert res.status_code == 422
    res = client.request("DELETE", "/api/me", json={"password": PASSWORD})
    assert res.status_code == 204
    assert 'ntucdb_session=""' in res.headers["set-cookie"]
    assert (
        world.row("SELECT account_status FROM app_user WHERE user_id = %(u)s", u=user["user_id"])[
            "account_status"
        ]
        == "Deleted"
    )
    res = world.client().post(
        "/api/auth/login", json={"login": user["username"], "password": PASSWORD}
    )
    assert res.status_code == 401
    # 已刪除的帳號仍佔用 username（BR-48）
    res = world.client().post(
        "/api/auth/register",
        json={"username": user["username"], "email": "fresh@example.com", "password": "abcdefgh1"},
    )
    assert res.status_code == 409


def test_unknown_origin_constant_matches_settings(app) -> None:
    assert ORIGIN in app.state.settings.frontend_origin_list
