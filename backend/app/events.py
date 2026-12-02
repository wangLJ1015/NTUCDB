"""後端行程內的事件廣播（D-08，api_spec.md 第 8 節）。

寫入交易提交後才廣播（`Tx.after_commit`），事件只帶代號，不帶內容。Neon pooled 連線不能
`LISTEN/NOTIFY`，所以廣播在後端行程內完成；展示時只有一個後端行程。

寫入在 FastAPI 的執行緒池中執行，SSE 連線在事件迴圈中等待，所以發布時以
`call_soon_threadsafe` 把事件交給事件迴圈。
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

EVENT_NAMES = frozenset(
    {
        "remark.changed",
        "remark.liked",
        "comment.changed",
        "grade.changed",
        "article.changed",
        "course.changed",
        "department.changed",
        "instructor.changed",
        "queue.changed",
    }
)


@dataclass(frozen=True)
class Event:
    name: str
    data: dict[str, Any]

    def encode(self) -> str:
        return f"event: {self.name}\ndata: {json.dumps(self.data, ensure_ascii=False)}\n\n"


Listener = Callable[[Event], None]


class EventBroker:
    def __init__(self) -> None:
        self._listeners: set[Listener] = set()
        self._lock = threading.Lock()

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners.add(listener)

        def unsubscribe() -> None:
            with self._lock:
                self._listeners.discard(listener)

        return unsubscribe

    def publish(self, name: str, **data: Any) -> None:
        if name not in EVENT_NAMES:
            raise ValueError(f"未定義的事件：{name}")
        event = Event(name, data)
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                logger.exception("事件傳遞失敗")

    def async_queue(
        self, loop: asyncio.AbstractEventLoop
    ) -> tuple[asyncio.Queue[Event], Callable[[], None]]:
        """給一條 SSE 連線用的佇列；回傳佇列與取消訂閱的函式。"""
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=1000)

        def deliver(event: Event) -> None:
            def put() -> None:
                if queue.full():
                    queue.get_nowait()  # 太慢的連線丟掉最舊的事件；前端會重新讀取
                queue.put_nowait(event)

            try:
                loop.call_soon_threadsafe(put)
            except RuntimeError:
                pass  # 事件迴圈已關閉

        return queue, self.subscribe(deliver)
