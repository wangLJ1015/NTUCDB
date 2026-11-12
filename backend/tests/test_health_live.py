"""P1 關卡：健康檢查能連到兩個資料庫（Neon 的 test branch 與 MongoDB Atlas）。"""

from fastapi.testclient import TestClient


def test_health_reaches_both_databases(live_client: TestClient) -> None:
    res = live_client.get("/api/health")
    assert res.status_code == 200, res.text
    assert res.json() == {"postgres": "ok", "mongodb": "ok"}
