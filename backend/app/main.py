"""FastAPI 應用程式。啟動：在 backend/ 執行 `uv run uvicorn app.main:app --reload`。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api import health
from app.config import Settings, get_settings
from app.db import Database
from app.errors import install_error_handlers
from app.mongo import Mongo


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db.open()
        try:
            yield
        finally:
            app.state.db.close()
            app.state.mongo.close()

    app = FastAPI(title="NTUCDB 課程評價網站 API", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.mongo = Mongo(settings.mongodb_uri, settings.mongodb_db)

    install_error_handlers(app)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    app.include_router(api)
    return app


app = create_app()
