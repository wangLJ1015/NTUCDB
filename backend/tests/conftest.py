"""測試共用設定。

自動測試只連 Neon 的 test branch（TEST_DATABASE_URL）與 MongoDB 的測試資料庫
（MONGODB_TEST_DB），不會碰開發或正式資料。缺少連線設定時測試直接失敗，不跳過
（關卡要求測試不得被跳過）。
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    missing = [
        name
        for name, value in (
            ("TEST_DATABASE_URL", settings.test_database_url),
            ("MONGODB_URI", settings.mongodb_uri),
        )
        if not value
    ]
    if missing:
        pytest.fail(
            "缺少環境變數：" + "、".join(missing) + "。請依 .env.example 建立專案根目錄的 .env。",
            pytrace=False,
        )
    return settings.for_testing()


@pytest.fixture(scope="session")
def live_client(live_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(live_settings)) as client:
        yield client
