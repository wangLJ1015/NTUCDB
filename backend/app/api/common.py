"""各路由共用的小工具：分頁、回應物件的組裝、欄位檢查（api_spec.md 1.1、1.4）。

API 只把查詢的回傳欄位改名與組裝，不另外計算（query_catalog.md 開頭）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.routing import APIRoute

from app.db import Database
from app.errors import ApiError
from app.events import EventBroker

Row = dict[str, Any]


class JsonRoute(APIRoute):
    """不從回傳型別推斷 response_model，改用 jsonable_encoder 輸出：numeric 欄位
    （Decimal）輸出成 JSON 數字，而不是字串（api_spec.md 1.1「分數」）。"""

    def __init__(self, path: str, endpoint: Any, **kwargs: Any) -> None:
        kwargs["response_model"] = None
        super().__init__(path, endpoint, **kwargs)


def make_router(**kwargs: Any) -> APIRouter:
    return APIRouter(route_class=JsonRoute, **kwargs)


PCT_FIELDS = ("a_plus", "a", "a_minus", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "f")

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def db_of(request: Request) -> Database:
    return request.app.state.db


def broker_of(request: Request) -> EventBroker:
    return request.app.state.events


def validation_error(field: str, message: str) -> ApiError:
    return ApiError(
        422, "validation_error", "欄位檢查失敗", details=[{"field": field, "message": message}]
    )


def not_found(message: str = "找不到資源") -> ApiError:
    return ApiError(404, "not_found", message)


def state_conflict(message: str = "目前的狀態不允許這個操作") -> ApiError:
    return ApiError(409, "state_conflict", message)


def forbidden(message: str = "沒有權限執行這個操作") -> ApiError:
    return ApiError(403, "forbidden", message)


def page(
    run: Callable[[int], list[Row]], limit: int, offset: int, convert: Callable[[Row], Any]
) -> dict[str, Any]:
    """以 limit + 1 呼叫查詢判斷 has_more（api_spec.md 1.1「分頁」）。"""
    rows = run(limit + 1)
    return {
        "items": [convert(row) for row in rows[:limit]],
        "limit": limit,
        "offset": offset,
        "has_more": len(rows) > limit,
    }


# ----------------------------------------------------------------------
# 回應物件
# ----------------------------------------------------------------------


def instructors(row: Row) -> list[dict[str, Any]]:
    return [
        {"instructor_id": iid, "instructor_name": name}
        for iid, name in zip(
            row["instructor_ids"] or [], row["instructor_names"] or [], strict=True
        )
    ]


def offering_brief(row: Row) -> dict[str, Any]:
    return {
        "offering_id": row["offering_id"],
        "academic_year": row["academic_year"],
        "term": row["term"],
        "serial_no": row["serial_no"],
        "class_code": row["class_code"],
        "offering_course_name": row["offering_course_name"],
        "instructors": instructors(row),
    }


def scores(row: Row) -> dict[str, Any]:
    return {
        "quality": row["quality_score"],
        "coolness": row["coolness_score"],
        "sweetness": row["sweetness_score"],
        "substance": row["substance_score"],
        "avg_score": row["avg_score"],
    }


def averages(row: Row) -> dict[str, Any]:
    return {
        "quality": row["avg_quality"],
        "coolness": row["avg_coolness"],
        "sweetness": row["avg_sweetness"],
        "substance": row["avg_substance"],
        "avg_score": row["avg_score"],
    }


def pct(row: Row, prefix: str = "pct_") -> dict[str, Any]:
    return {name: row[f"{prefix}{name}"] for name in PCT_FIELDS}


def remark_item(row: Row) -> dict[str, Any]:
    """RemarkItem（api_spec.md 1.4），由 U04、U05、U08、B01 共用的欄位組成。"""
    external = row["kind"] == "external"
    return {
        "remark_id": row["remark_id"],
        "kind": row["kind"],
        "course_code": row["course_code"],
        "course_name": row["course_name"],
        "offering": offering_brief(row),
        "scores": scores(row),
        "score_source": row["score_source"],
        "is_ai_generated": row["score_source"] == "AI",
        "tags": row["tags"] or [],
        "like_count": row["like_count"],
        "comment_count": row["comment_count"],
        "liked_by_me": row["liked_by_me"],
        "bookmarked_by_me": row["bookmarked_by_me"],
        "published_at": row["published_at"],
        "updated_at": row["updated_at"],
        "author_display": row["author_display"],
        "is_mine": row["is_mine"],
        "content": row["content"],
        "article": (
            {
                "article_id": row["article_id"],
                "platform": row["platform"],
                "title": row["article_title"],
                "url": row["article_url"],
                "posted_at": row["article_posted_at"],
                "link_status": row["article_status"],
            }
            if external
            else None
        ),
    }


def term_tuple(year: int | None, term: int | None) -> tuple[int, int] | None:
    return None if year is None or term is None else (year, term)


def previous_term(year: int, term: int) -> tuple[int, int]:
    """目前學期的前一個學期：上學期的前一個是前一學年的下學期；暑期不算（api_spec.md 1.1）。"""
    if term == 1:
        return (year - 1, 2)
    return (year, 1)


def last_offered(row: Row) -> dict[str, int] | None:
    pair = term_tuple(row["last_offered_year"], row["last_offered_term"])
    return None if pair is None else {"academic_year": pair[0], "term": pair[1]}


def is_recently_offered(request: Request, row: Row) -> bool:
    """BR-51：目前學期或前一個學期有 Active 的班次。

    依藍圖 3.0.7 P4-19，以 U02／U01 回傳的 last_offered_*（最晚的 Active 班次）判斷：
    最晚的 Active 班次不早於前一個學期，就表示這兩個學期（或之後）有開課。已知限制
    （README「後端 API」）：最晚的班次是前一學期之後的暑期或比目前學期更晚時，即使
    這兩個學期都沒有開課也會判為真。
    """
    settings = request.app.state.settings
    last = term_tuple(row["last_offered_year"], row["last_offered_term"])
    if last is None:
        return False
    return last >= previous_term(settings.current_academic_year, settings.current_term)


def non_blank(value: str, field: str, *, max_length: int) -> str:
    if not value.strip():
        raise validation_error(field, "不可全為空白")
    if len(value) > max_length:
        raise validation_error(field, f"最多 {max_length} 個字元")
    return value


def clean_reason(reason: str | None, *, required: bool) -> str | None:
    """管理動作的 reason：必填時 1–200 字元；選填時空白視為沒有填。"""
    if reason is None or not reason.strip():
        if required:
            raise validation_error("reason", "必填")
        return None
    reason = reason.strip()
    if len(reason) > 200:
        raise validation_error("reason", "最多 200 個字元")
    return reason


def clean_tags(tags: list[str]) -> list[str]:
    """API-37、API-42：0–10 個，每個 1–30 字元，去除前後空白與重複。"""
    cleaned: list[str] = []
    for tag in tags:
        text = tag.strip()
        if not text:
            raise validation_error("tags", "標籤不可為空白")
        if len(text) > 30:
            raise validation_error("tags", "每個標籤最多 30 個字元")
        if text not in cleaned:
            cleaned.append(text)
    if len(cleaned) > 10:
        raise validation_error("tags", "最多 10 個標籤")
    return sorted(cleaned)
