"""錯誤格式（docs/spec/api_spec.md 1.3）。"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.queries.loader import QueryNotImplemented

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        query_id: str | None = None,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.headers = headers
        self.status_code = status_code
        self.code = code
        self.message = message
        self.query_id = query_id
        self.details = details or []


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    query_id: str | None = None,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "query_id": query_id,
                "details": details or [],
            }
        },
    )


_HTTP_CODES = {
    401: ("unauthenticated", "請先登入"),
    403: ("forbidden", "沒有權限執行這個操作"),
    404: ("not_found", "找不到資源"),
    405: ("not_found", "找不到資源"),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(
            exc.status_code,
            exc.code,
            exc.message,
            query_id=exc.query_id,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(QueryNotImplemented)
    async def _query_not_implemented(_: Request, exc: QueryNotImplemented) -> JSONResponse:
        # 查詢檔仍是空白（藍圖第 4 節）：回 501 與查詢代號，前端顯示「等待 U04」。
        return error_response(
            501,
            "query_not_implemented",
            f"查詢 {exc.query_id} 尚未完成",
            query_id=exc.query_id,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return error_response(422, "validation_error", "欄位檢查失敗", details=details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = 404 if exc.status_code == 405 else exc.status_code
        code, message = _HTTP_CODES.get(exc.status_code, ("internal_error", "系統發生錯誤"))
        return error_response(status, code, message)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        # 不回傳堆疊或 SQL，只寫進後端日誌。
        logger.exception("未預期的錯誤", exc_info=exc)
        return error_response(500, "internal_error", "系統發生錯誤")
