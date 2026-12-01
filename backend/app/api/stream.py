"""API-61 `GET /api/events`：Server-Sent Events（D-08，api_spec.md 第 8 節）。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import Request
from fastapi.responses import StreamingResponse

from app.api.common import make_router

router = make_router()

KEEPALIVE_SECONDS = 25


async def event_stream(
    request: Request, keepalive: float = KEEPALIVE_SECONDS
) -> AsyncIterator[str]:
    broker = request.app.state.events
    queue, unsubscribe = broker.async_queue(asyncio.get_running_loop())
    try:
        yield "retry: 3000\n\n"
        while True:
            if await request.is_disconnected():
                break
            try:
                event = await asyncio.wait_for(queue.get(), timeout=keepalive)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            yield event.encode()
    finally:
        unsubscribe()


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    return StreamingResponse(
        event_stream(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
