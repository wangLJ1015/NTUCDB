"""API-62 健康檢查的行為（不需要資料庫）。"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeBackend:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def ping(self) -> bool:
        return self.ok


def _empty_settings() -> Settings:
    return Settings(_env_file=None, database_url=None, mongodb_uri=None)


@pytest.fixture
def make_client() -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def _make(*, postgres: bool, mongodb: bool) -> TestClient:
        app = create_app(_empty_settings())
        app.state.db = FakeBackend(postgres)
        app.state.mongo = FakeBackend(mongodb)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def test_both_ok(make_client) -> None:
    res = make_client(postgres=True, mongodb=True).get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"postgres": "ok", "mongodb": "ok"}


def test_mongodb_down_is_not_an_error(make_client) -> None:
    res = make_client(postgres=True, mongodb=False).get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"postgres": "ok", "mongodb": "down"}


def test_postgres_down_returns_503(make_client) -> None:
    res = make_client(postgres=False, mongodb=True).get("/api/health")
    assert res.status_code == 503
    assert res.json() == {
        "error": {
            "code": "service_unavailable",
            "message": "資料庫暫時無法連線",
            "query_id": None,
            "details": [],
        }
    }


def test_app_starts_without_any_connection_settings() -> None:
    with TestClient(create_app(_empty_settings())) as client:
        res = client.get("/api/health")
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "service_unavailable"


def test_unknown_path_uses_error_format(make_client) -> None:
    res = make_client(postgres=True, mongodb=True).get("/api/no-such-endpoint")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "not_found"
