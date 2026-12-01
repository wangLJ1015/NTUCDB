"""API-62 健康檢查：只做連線測試，不讀業務資料。"""

from fastapi import Request

from app.api.common import make_router
from app.errors import ApiError

router = make_router()


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    if not request.app.state.db.ping():
        raise ApiError(503, "service_unavailable", "資料庫暫時無法連線")
    mongo_ok = request.app.state.mongo.ping()
    return {"postgres": "ok", "mongodb": "ok" if mongo_ok else "down"}
