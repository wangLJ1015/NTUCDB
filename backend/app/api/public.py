"""公開的讀取端點：API-07～API-15（api_spec.md 第 3、4 節）。"""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Annotated, Any, Literal

from bson import ObjectId
from fastapi import Depends, Query, Request

from app.api.common import (
    Limit,
    Offset,
    averages,
    db_of,
    is_recently_offered,
    last_offered,
    make_router,
    not_found,
    offering_brief,
    page,
    pct,
    remark_item,
    validation_error,
)
from app.auth import Viewer, optional_viewer
from app.queries import SqlQueryRepository

router = make_router()

Score = Annotated[Decimal | None, Query(ge=1, le=5)]
Year = Annotated[int, Query(ge=1, le=999)]
Term = Annotated[int, Query(ge=1, le=3)]
OptYear = Annotated[int | None, Query(ge=1, le=999)]
OptTerm = Annotated[int | None, Query(ge=1, le=3)]


@router.get("/departments")
def departments(
    request: Request,
    include_deleted: bool = False,
    viewer: Viewer = Depends(optional_viewer),
) -> dict[str, Any]:
    """API-07（M01）：include_deleted 只有 Admin 傳才有效。"""
    params = {"include_deleted": include_deleted and viewer.is_admin}
    rows = db_of(request).read(lambda repo: repo.run("M01", params))
    return {"items": rows}


@router.get("/instructors")
def instructors_search(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=50)],
    dept_code: Annotated[str | None, Query(max_length=10)] = None,
    include_deleted: bool = False,
    limit: Limit = 20,
    viewer: Viewer = Depends(optional_viewer),
) -> dict[str, Any]:
    """API-08（M02）。"""
    params = {
        "q": q,
        "dept_code": dept_code,
        "include_deleted": include_deleted and viewer.is_admin,
        "limit": limit,
    }
    return {"items": db_of(request).read(lambda repo: repo.run("M02", params))}


@router.get("/offerings")
def offerings(
    request: Request,
    academic_year: Year,
    term: Term,
    course_code: Annotated[str | None, Query(max_length=10)] = None,
    instructor_id: int | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Limit = 20,
) -> dict[str, Any]:
    """API-09（M03）：course_code、instructor_id、q 至少一個。"""
    if course_code is None and instructor_id is None and q is None:
        raise validation_error("course_code", "course_code、instructor_id、q 至少要給一個")
    params = {
        "academic_year": academic_year,
        "term": term,
        "course_code": course_code,
        "instructor_id": instructor_id,
        "q": q,
        "limit": limit,
    }
    rows = db_of(request).read(lambda repo: repo.run("M03", params))
    return {
        "items": [
            {"course_code": r["course_code"], "course_name": r["course_name"], **offering_brief(r)}
            for r in rows
        ]
    }


SORTS = Literal[
    "avg_score", "quality", "coolness", "sweetness", "substance", "remark_count", "course_code"
]


@router.get("/courses")
def courses(
    request: Request,
    q: Annotated[str | None, Query(max_length=100)] = None,
    dept_code: Annotated[str | None, Query(max_length=10)] = None,
    instructor_id: int | None = None,
    academic_year: OptYear = None,
    term: OptTerm = None,
    tags: Annotated[list[str] | None, Query(max_length=10)] = None,
    min_quality: Score = None,
    min_coolness: Score = None,
    min_sweetness: Score = None,
    min_substance: Score = None,
    min_avg: Score = None,
    sort: SORTS = "avg_score",
    order: Literal["desc", "asc"] = "desc",
    limit: Limit = 20,
    offset: Offset = 0,
) -> dict[str, Any]:
    """API-10（U01）：offset = 0 時產生搜尋事件代號並交給行為紀錄（nosql_spec.md 2.1）。"""
    q_value = q if q is not None and q.strip() else None
    if term is not None and academic_year is None:
        raise validation_error("academic_year", "指定學期時必須同時指定學年度")
    params = {
        "q": q_value,
        "dept_code": dept_code,
        "instructor_id": instructor_id,
        "academic_year": academic_year,
        "term": term,
        "tags": tags or None,
        "min_quality": min_quality,
        "min_coolness": min_coolness,
        "min_sweetness": min_sweetness,
        "min_substance": min_substance,
        "min_avg": min_avg,
        "sort": sort,
        "order_desc": order == "desc",
        "offset": offset,
    }
    started = time.perf_counter()

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "course_code": r["course_code"],
            "course_identifier": r["course_identifier"],
            "course_name": r["course_name"],
            "credits": r["credits"],
            "dept_code": r["dept_code"],
            "dept_name": r["dept_name"],
            "avg": averages(r),
            "internal_count": r["internal_count"],
            "external_count": r["external_count"],
            "top_tags": r["top_tags"] or [],
            "matched_old_name": r["matched_old_name"],
            "last_offered": last_offered(r),
            "is_recently_offered": is_recently_offered(request, r),
        }

    result = page(
        lambda n: db_of(request).read(lambda repo: repo.run("U01", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )
    event_id = None
    if offset == 0:
        event_id = str(ObjectId())
        filters = {
            key: value
            for key, value in params.items()
            if key not in {"q", "sort", "order_desc", "offset"} and value is not None
        }
        request.app.state.behavior.search(
            request,
            event_id,
            {
                "q_raw": (q or "")[:100],
                "filters": filters,
                "sort": {"field": sort, "order": order},
                "result_count": len(result["items"]),
                "has_more": result["has_more"],
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
        )
    result["search_event_id"] = event_id
    return result


def _course_visible(row: dict[str, Any] | None, viewer: Viewer) -> bool:
    """API-11～14：課程不存在，或已刪除而呼叫者不是 Admin 時回 404（BR-59）。"""
    return row is not None and (row["status"] != "Deleted" or viewer.is_admin)


def _course_or_404(repo: SqlQueryRepository, course_code: str, viewer: Viewer) -> dict[str, Any]:
    rows = repo.run("U02", {"course_code": course_code})
    row = rows[0] if rows else None
    if not _course_visible(row, viewer):
        raise not_found("找不到這門課程")
    assert row is not None
    return row


@router.get("/courses/{course_code}")
def course_detail(
    course_code: str,
    request: Request,
    referrer: Literal["search", "remark", "bookmark", "direct", "other"] = "direct",
    search_event_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{24}$")] = None,
    viewer: Viewer = Depends(optional_viewer),
) -> dict[str, Any]:
    """API-11（U02）：redirect_to 為空時記一筆課程瀏覽事件（nosql_spec.md 2.2）。"""
    row = db_of(request).read(lambda repo: _course_or_404(repo, course_code, viewer))
    redirect_to = (
        row["final_course_code"] if row["final_course_code"] != row["course_code"] else None
    )
    if redirect_to is None:
        request.app.state.behavior.course_view(
            request,
            {
                "course_code": row["course_code"],
                "referrer": referrer,
                "search_event_id": search_event_id,
            },
        )
    return {
        "course_code": row["course_code"],
        "course_identifier": row["course_identifier"],
        "course_name": row["course_name"],
        "credits": row["credits"],
        "status": row["status"],
        "dept": {
            "dept_code": row["dept_code"],
            "dept_name": row["dept_name"],
            "college_name": row["college_name"],
        },
        "redirect_to": redirect_to,
        "merged_from": [
            {"course_code": code, "course_name": name}
            for code, name in zip(
                row["merged_from_codes"] or [], row["merged_from_names"] or [], strict=True
            )
        ],
        "avg": averages(row),
        "internal_count": row["internal_count"],
        "external_count": row["external_count"],
        "ai_summary": row["ai_summary"],
        # 摘要為空時資料庫中的時間是失效時間，不是生成時間，所以不回傳。
        "ai_summary_updated_at": row["ai_summary_updated_at"]
        if row["ai_summary"] is not None
        else None,
        "last_offered": last_offered(row),
        "is_recently_offered": is_recently_offered(request, row),
    }


@router.get("/courses/{course_code}/offerings")
def course_offerings(
    course_code: str, request: Request, viewer: Viewer = Depends(optional_viewer)
) -> dict[str, Any]:
    """API-12：U02 → U03，同一個 REPEATABLE READ READ ONLY 快照（transactions.md 第 6 節）。"""

    def run(repo: SqlQueryRepository) -> list[dict[str, Any]]:
        _course_or_404(repo, course_code, viewer)
        return repo.run("U03", {"course_code": course_code})

    rows = db_of(request).read(run, snapshot=True)
    return {
        "items": [
            {
                **offering_brief(r),
                "status": r["status"],
                "schedule_text": r["schedule_text"],
                "location_text": r["location_text"],
                "remark_count": r["remark_count"],
                "avg_score": r["avg_score"],
                "has_grade_report": r["has_grade_report"],
            }
            for r in rows
        ]
    }


@router.get("/courses/{course_code}/remarks")
def course_remarks(
    course_code: str,
    request: Request,
    kind: Literal["internal", "external"] | None = None,
    offering_id: int | None = None,
    instructor_id: int | None = None,
    tag: Annotated[str | None, Query(min_length=1, max_length=30)] = None,
    sort: Literal["newest", "likes", "avg_score"] = "newest",
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(optional_viewer),
) -> dict[str, Any]:
    """API-13：U02 → U04，同一個快照。"""
    params = {
        "course_code": course_code,
        "kind": kind,
        "offering_id": offering_id,
        "instructor_id": instructor_id,
        "tag": tag,
        "sort": sort,
        "viewer_id": viewer.user_id,
        "offset": offset,
    }

    def run(n: int) -> list[dict[str, Any]]:
        def inner(repo: SqlQueryRepository) -> list[dict[str, Any]]:
            _course_or_404(repo, course_code, viewer)
            return repo.run("U04", {**params, "limit": n})

        return db_of(request).read(inner, snapshot=True)

    return page(run, limit, offset, remark_item)


@router.get("/courses/{course_code}/grades")
def course_grades(
    course_code: str,
    request: Request,
    offering_id: int | None = None,
    viewer: Viewer = Depends(optional_viewer),
) -> dict[str, Any]:
    """API-14：U02 → U06，同一個快照；每個班次的成績依查詢的順序（第一份為預設顯示）。"""

    def run(repo: SqlQueryRepository) -> list[dict[str, Any]]:
        _course_or_404(repo, course_code, viewer)
        return repo.run("U06", {"course_code": course_code, "offering_id": offering_id})

    rows = db_of(request).read(run, snapshot=True)
    items: list[dict[str, Any]] = []
    index: dict[int, dict[str, Any]] = {}
    for r in rows:
        group = index.get(r["offering_id"])
        if group is None:
            group = {"offering": offering_brief(r), "reports": []}
            index[r["offering_id"]] = group
            items.append(group)
        group["reports"].append(
            {
                "report_id": r["report_id"],
                "class_size": r["class_size"],
                "pct": pct(r),
                "submitted_at": r["submitted_at"],
                "is_latest": r["is_latest"],
            }
        )
    return {"items": items}


@router.get("/remarks/{remark_id}")
def remark_detail(
    remark_id: int, request: Request, viewer: Viewer = Depends(optional_viewer)
) -> dict[str, Any]:
    """API-15（U05）：可見範圍由查詢依 viewer_id、viewer_is_admin 判斷。"""
    params = {
        "remark_id": remark_id,
        "viewer_id": viewer.user_id,
        "viewer_is_admin": viewer.is_admin,
    }
    rows = db_of(request).read(lambda repo: repo.run("U05", params))
    if not rows:
        raise not_found("找不到這份評價")
    row = rows[0]
    return {**remark_item(row), "status": row["status"], "comments": row["comments"] or []}
