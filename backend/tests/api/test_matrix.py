"""每個端點的權限不足與驗證失敗（藍圖 P5 關卡）。成功的情況在各功能的測試檔。

ENDPOINTS 列出 api_spec.md 的每個端點：身分（訪、註、管）與一個會驗證失敗的請求。
`test_matrix_covers_every_route` 確認應用程式的每個路由都在表中，新增端點時不會漏測。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class Endpoint:
    api: str
    method: str
    path: str  # 權限測試用的路徑
    role: str  # visitor、user、admin
    bad_path: str | None = None  # 驗證失敗用的路徑（預設同 path）
    bad_json: Any = None
    bad_params: dict[str, Any] | None = None
    validates: bool = True  # 沒有任何參數可以驗證失敗的端點為 False


E = Endpoint
ENDPOINTS = [
    E("API-01", "POST", "/api/auth/register", "visitor", bad_json={}),
    E("API-02", "POST", "/api/auth/login", "visitor", bad_json={}),
    E("API-03", "POST", "/api/auth/logout", "visitor", validates=False),
    E("API-04", "GET", "/api/auth/me", "visitor", validates=False),
    E("API-05", "PUT", "/api/me/password", "user", bad_json={}),
    E("API-06", "DELETE", "/api/me", "user", bad_json={}),
    E("API-07", "GET", "/api/departments", "visitor", bad_params={"include_deleted": "abc"}),
    E("API-08", "GET", "/api/instructors", "visitor", bad_params={}),
    E("API-09", "GET", "/api/offerings", "visitor", bad_params={}),
    E("API-10", "GET", "/api/courses", "visitor", bad_params={"sort": "bogus"}),
    E("API-11", "GET", "/api/courses/X1", "visitor", bad_params={"referrer": "bogus"}),
    E("API-12", "GET", "/api/courses/X1/offerings", "visitor", validates=False),
    E("API-13", "GET", "/api/courses/X1/remarks", "visitor", bad_params={"sort": "bogus"}),
    E("API-14", "GET", "/api/courses/X1/grades", "visitor", bad_params={"offering_id": "abc"}),
    E("API-15", "GET", "/api/remarks/1", "visitor", bad_path="/api/remarks/abc"),
    E("API-16", "POST", "/api/remarks", "user", bad_json={}),
    E("API-17", "PATCH", "/api/remarks/1", "user", bad_json={}),
    E("API-18", "DELETE", "/api/remarks/1", "user", bad_path="/api/remarks/abc"),
    E("API-19", "PUT", "/api/remarks/1/like", "user", bad_path="/api/remarks/abc/like"),
    E("API-20", "DELETE", "/api/remarks/1/like", "user", bad_path="/api/remarks/abc/like"),
    E("API-21", "PUT", "/api/remarks/1/bookmark", "user", bad_path="/api/remarks/abc/bookmark"),
    E("API-22", "DELETE", "/api/remarks/1/bookmark", "user", bad_path="/api/remarks/x/bookmark"),
    E("API-23", "POST", "/api/remarks/1/comments", "user", bad_json={}),
    E("API-24", "PATCH", "/api/comments/1", "user", bad_json={}),
    E("API-25", "DELETE", "/api/comments/1", "user", bad_path="/api/comments/abc"),
    E("API-26", "POST", "/api/grade-reports", "user", bad_json={}),
    E("API-27", "GET", "/api/me/activity", "user", bad_params={"type": "bogus"}),
    E("API-28", "GET", "/api/me/bookmarks", "user", bad_params={"limit": 0}),
    E("API-29", "GET", "/api/admin/remarks", "admin", bad_params={"status": "bogus"}),
    E("API-30", "POST", "/api/admin/remarks/1/approve", "admin", bad_json={}),
    E("API-31", "POST", "/api/admin/remarks/1/reject", "admin", bad_json={}),
    E("API-32", "POST", "/api/admin/remarks/1/hide", "admin", bad_json={}),
    E(
        "API-33",
        "POST",
        "/api/admin/remarks/1/restore",
        "admin",
        bad_path="/api/admin/remarks/x/restore",
        bad_json={},
    ),
    E("API-34", "POST", "/api/admin/remarks/1/delete", "admin", bad_json={}),
    E("API-35", "POST", "/api/admin/remarks/1/move", "admin", bad_json={}),
    E("API-36", "PUT", "/api/admin/remarks/1/scores", "admin", bad_json={}),
    E("API-37", "PUT", "/api/admin/remarks/1/tags", "admin", bad_json={}),
    E("API-38", "POST", "/api/admin/comments/1/hide", "admin", bad_json={}),
    E(
        "API-63",
        "POST",
        "/api/admin/comments/1/restore",
        "admin",
        bad_path="/api/admin/comments/x/restore",
        bad_json={},
    ),
    E("API-39", "GET", "/api/admin/articles", "admin", bad_params={"status": "bogus"}),
    E("API-40", "POST", "/api/admin/articles", "admin", bad_json={}),
    E("API-41", "PUT", "/api/admin/articles/1/status", "admin", bad_json={}),
    E("API-42", "POST", "/api/admin/articles/1/reviews", "admin", bad_json={}),
    E("API-43", "GET", "/api/admin/grade-reports", "admin", bad_params={"status": "bogus"}),
    E(
        "API-44",
        "POST",
        "/api/admin/grade-reports/1/approve",
        "admin",
        bad_path="/api/admin/grade-reports/x/approve",
    ),
    E(
        "API-45",
        "POST",
        "/api/admin/grade-reports/1/reject",
        "admin",
        bad_path="/api/admin/grade-reports/x/reject",
    ),
    E("API-46", "GET", "/api/admin/logs", "admin", bad_params={"from": "not-a-time"}),
    E("API-47", "GET", "/api/admin/courses/X1/merge-preview", "admin", bad_params={}),
    E("API-48", "POST", "/api/admin/courses/X1/merge", "admin", bad_json={}),
    E("API-49", "POST", "/api/admin/departments", "admin", bad_json={}),
    E("API-50", "PATCH", "/api/admin/departments/D1", "admin", bad_json={"dept_name": ""}),
    E("API-51", "POST", "/api/admin/instructors", "admin", bad_json={}),
    E(
        "API-52",
        "PATCH",
        "/api/admin/instructors/1",
        "admin",
        bad_path="/api/admin/instructors/x",
        bad_json={},
    ),
    E("API-53", "POST", "/api/admin/courses", "admin", bad_json={}),
    E("API-54", "PATCH", "/api/admin/courses/X1", "admin", bad_json={"credits": -1}),
    E("API-55", "POST", "/api/admin/offerings", "admin", bad_json={}),
    E(
        "API-56",
        "PATCH",
        "/api/admin/offerings/1",
        "admin",
        bad_path="/api/admin/offerings/x",
        bad_json={},
    ),
    E("API-64", "PUT", "/api/admin/departments/D1/status", "admin", bad_json={}),
    E("API-65", "PUT", "/api/admin/instructors/1/status", "admin", bad_json={}),
    E("API-66", "PUT", "/api/admin/courses/X1/status", "admin", bad_json={}),
    E("API-67", "PUT", "/api/admin/offerings/1/status", "admin", bad_json={"status": "Deleted"}),
    E("API-57", "PUT", "/api/admin/users/someone/status", "admin", bad_json={}),
    E(
        "API-58",
        "POST",
        "/api/admin/users/someone/admin",
        "admin",
        bad_path="/api/admin/users/system/admin",
    ),
    E("API-59", "POST", "/api/admin/courses/X1/ai-summary", "admin", validates=False),
    E("API-60", "GET", "/api/admin/analytics/X02", "admin", bad_params={}),
    E("API-61", "GET", "/api/events", "visitor", validates=False),
    E("API-62", "GET", "/api/health", "visitor", validates=False),
]


def test_matrix_covers_every_route(app) -> None:
    # 以 OpenAPI 文件列出路由：不依賴 FastAPI 內部的路由物件結構。
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert len(routes) == len(ENDPOINTS)
    listed = set()
    for endpoint in ENDPOINTS:
        matches = {
            (endpoint.method, path)
            for method, path in routes
            if method == endpoint.method and _matches(path, endpoint.path)
        }
        assert matches, f"{endpoint.api} {endpoint.method} {endpoint.path} 沒有對應的路由"
        listed |= matches
    assert routes - listed == set()


def _matches(template: str, path: str) -> bool:
    t_parts, p_parts = template.strip("/").split("/"), path.strip("/").split("/")
    return len(t_parts) == len(p_parts) and all(
        t == p or (t.startswith("{") and t.endswith("}"))
        for t, p in zip(t_parts, p_parts, strict=True)
    )


def _send(client, method: str, path: str, *, json: Any = None, params: dict | None = None):
    if method == "GET":
        return client.get(path, params=params)
    return client.request(method, path, json=json, params=params)


@pytest.mark.parametrize(
    "endpoint", [e for e in ENDPOINTS if e.role != "visitor"], ids=lambda e: e.api
)
def test_insufficient_role(world, endpoint: Endpoint) -> None:
    """需登入的端點：訪客回 401；管理端點：一般使用者回 403。"""
    if endpoint.role == "user":
        res = _send(world.client(), endpoint.method, endpoint.path, json={})
        assert res.status_code == 401 and res.json()["error"]["code"] == "unauthenticated"
    else:
        res = _send(world.client(world.user()), endpoint.method, endpoint.path, json={})
        assert res.status_code == 403 and res.json()["error"]["code"] == "forbidden"


@pytest.mark.parametrize("endpoint", [e for e in ENDPOINTS if e.validates], ids=lambda e: e.api)
def test_validation_failure(world, endpoint: Endpoint) -> None:
    """身分足夠時，格式不對的請求回 422 validation_error。"""
    viewer = None if endpoint.role == "visitor" else world.user(admin=endpoint.role == "admin")
    res = _send(
        world.client(viewer),
        endpoint.method,
        endpoint.bad_path or endpoint.path,
        json=endpoint.bad_json if endpoint.bad_json is not None else {},
        params=endpoint.bad_params,
    )
    assert res.status_code == 422, (endpoint.api, res.text)
    assert res.json()["error"]["code"] == "validation_error"
