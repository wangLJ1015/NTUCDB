"""行為紀錄的介面（nosql_spec.md）。

搜尋、課程瀏覽、按讚與收藏事件寫入 MongoDB 是 P6 的工作（藍圖 P6、J18）。P5 的 API 在
規格指定的時機呼叫這個介面：搜尋與瀏覽在產生回應時，按讚與收藏在交易提交後、而且真的
新增或刪除了一列時（R-03、T-01）。P5 的預設實作不寫入任何東西；記錄失敗一律不影響回應。
"""

from __future__ import annotations

from typing import Any, Protocol

from fastapi import Request


class BehaviorSink(Protocol):
    def search(self, request: Request, event_id: str, payload: dict[str, Any]) -> None: ...

    def course_view(self, request: Request, payload: dict[str, Any]) -> None: ...

    def interaction(self, request: Request, payload: dict[str, Any]) -> None: ...


class NullBehaviorSink:
    """P6 之前的預設：不記錄。"""

    def search(self, request: Request, event_id: str, payload: dict[str, Any]) -> None:
        return None

    def course_view(self, request: Request, payload: dict[str, Any]) -> None:
        return None

    def interaction(self, request: Request, payload: dict[str, Any]) -> None:
        return None
