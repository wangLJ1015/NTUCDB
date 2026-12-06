"""FastAPI 應用程式。啟動：在 backend/ 執行 `uv run uvicorn app.main:app --reload`。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response

from app.api import accounts, admin, health, members, public, stream
from app.auth import COOKIE_PATH, SESSION_COOKIE
from app.behavior import (
    BehaviorSink,
    MongoBehaviorSink,
    MongoEventWriter,
    NullBehaviorSink,
    begin_request,
    set_visitor_cookie,
)
from app.config import Settings, get_settings
from app.db import Database
from app.errors import error_response, install_error_handlers
from app.events import EventBroker
from app.jobs import AiClient, GeminiAiClient, JobRunner
from app.mongo import Mongo
from app.queries import MongoQueryRunner
from app.security import LoginLimiter, TokenCodec, hash_password, verify_password

logger = logging.getLogger(__name__)

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _tokens(settings: Settings) -> TokenCodec:
    if settings.jwt_secret:
        return TokenCodec(settings.jwt_secret, settings.session_ttl_seconds)
    if settings.is_production:
        raise RuntimeError("正式環境必須設定 JWT_SECRET")
    logger.warning("沒有設定 JWT_SECRET，改用每次啟動隨機產生的金鑰（重新啟動後需重新登入）")
    return TokenCodec.ephemeral(settings.session_ttl_seconds)


def _behavior(settings: Settings) -> BehaviorSink:
    """有設定 MongoDB 時把行為事件寫入（nosql_spec.md）；沒有時不記錄。"""
    if not settings.mongodb_uri:
        return NullBehaviorSink()
    return MongoBehaviorSink(MongoEventWriter(settings.mongodb_uri, settings.mongodb_db))


def create_app(
    settings: Settings | None = None,
    *,
    db: Database | None = None,
    ai: AiClient | None = None,
    behavior: BehaviorSink | None = None,
    start_jobs: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    database = db or Database(settings.database_url)
    if ai is None and settings.gemini_api_key:
        ai = GeminiAiClient(settings.gemini_api_key, settings.gemini_model)
    jobs = JobRunner(
        database,
        ai,
        batch_size=settings.ai_summary_batch_size,
        max_remarks=settings.ai_summary_max_remarks,
        interval_seconds=settings.ai_summary_interval_seconds,
        periodic=start_jobs and settings.ai_jobs_enabled and ai is not None,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db.open()
        app.state.jobs.start()
        try:
            yield
        finally:
            app.state.jobs.close()
            app.state.behavior.close()
            app.state.db.close()
            app.state.mongo.close()

    app = FastAPI(title="NTUCDB 課程評價網站 API", lifespan=lifespan)
    broker = EventBroker()
    database.broker = broker
    dummy_hash = hash_password("dummy-password", settings.bcrypt_cost)

    app.state.settings = settings
    app.state.db = database
    app.state.mongo = Mongo(settings.mongodb_uri, settings.mongodb_db)
    # 執行 N01、N02 的 MongoDB 部分（AL-23）；沒有設定 MongoDB 時 API-60 回 501。
    app.state.mongo_runner = (
        MongoQueryRunner(app.state.mongo.db) if app.state.mongo.configured else None
    )
    app.state.events = broker
    app.state.jobs = jobs
    app.state.behavior = behavior or _behavior(settings)
    app.state.tokens = _tokens(settings)
    app.state.login_limiter = LoginLimiter(
        settings.login_max_failures, settings.login_window_seconds
    )
    app.state.dummy_verify = lambda password: verify_password(password, dummy_hash)

    install_error_handlers(app)

    @app.middleware("http")
    async def session_and_origin(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # 寫入請求的 Origin 必須在前端來源清單中（api_spec.md 1.2）。
        if request.method in WRITE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin not in settings.frontend_origin_list:
                return error_response(403, "forbidden", "不允許的來源")
        # 匿名訪客識別碼（nosql_spec.md 第 3 節）：沒有 cookie 時產生，回應時發給前端。
        new_visitor = request.url.path.startswith("/api/") and begin_request(request)
        response = await call_next(request)
        if new_visitor:
            set_visitor_cookie(request, response, secure=settings.is_production)
        if getattr(request.state, "clear_session", False):
            response.delete_cookie(
                SESSION_COOKIE,
                path=COOKIE_PATH,
                httponly=True,
                samesite="lax",
                secure=settings.is_production,
            )
        return response

    api = APIRouter(prefix="/api")
    for module in (health, accounts, public, members, admin, stream):
        api.include_router(module.router)
    app.include_router(api)
    return app


def __getattr__(name: str) -> Any:
    # `uvicorn app.main:app` 時才建立應用程式，讓測試匯入本模組時不需要設定檔。
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(name)
