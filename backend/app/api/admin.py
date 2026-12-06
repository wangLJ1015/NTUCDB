"""管理端點：API-29～API-60、API-63～API-67（api_spec.md 第 7 節）。身分皆為「管」。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import Depends, Query, Request
from pydantic import BaseModel, Field

from app.api.common import (
    Limit,
    Offset,
    clean_reason,
    clean_tags,
    db_of,
    make_router,
    not_found,
    offering_brief,
    page,
    pct,
    remark_item,
    state_conflict,
    validation_error,
)
from app.auth import Viewer, require_admin
from app.external_url import InvalidArticleUrl, normalize_article_url
from app.queries import QueryNotImplemented, SqlQueryRepository
from app.writes import accounts, articles, grades, master, remarks

router = make_router(prefix="/admin")

ScoreValue = Annotated[int, Field(ge=1, le=5)]
Reason = Annotated[str | None, Field(max_length=200)]
REMARK_STATUSES = Literal["Pending", "Published", "Rejected", "Hidden", "Deleted"]


def _admin(viewer: Viewer) -> tuple[int, int]:
    assert viewer.admin_id is not None and viewer.user_id is not None
    return viewer.admin_id, viewer.user_id


# ----------------------------------------------------------------------
# 7.1 評價審核與管理
# ----------------------------------------------------------------------


@router.get("/remarks")
def remark_queue(
    request: Request,
    status: REMARK_STATUSES = "Pending",
    kind: Literal["internal", "external"] | None = None,
    course_code: Annotated[str | None, Query(max_length=10)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-29（B01）：匿名作者仍顯示「匿名」。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        last = (
            {
                "action": r["last_log_action"],
                "action_at": r["last_log_at"],
                "reason": r["last_log_reason"],
            }
            if r["last_log_action"] is not None
            else None
        )
        return {
            **remark_item(r),
            "status": r["status"],
            "created_at": r["created_at"],
            "is_own": r["is_own"],
            "last_log": last,
        }

    params = {
        "status": status,
        "kind": kind,
        "course_code": course_code,
        "viewer_user_id": viewer.user_id,
        "offset": offset,
    }
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("B01", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )


class ReviewBody(BaseModel):
    expected_updated_at: datetime
    reason: Reason = None


@router.post("/remarks/{remark_id}/approve")
def approve_remark(
    remark_id: int, body: ReviewBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-30（W-14，R5）：提交後排入標籤抽取工作。"""
    admin_id, user_id = _admin(viewer)
    reason = clean_reason(body.reason, required=False)
    row = db_of(request).write(
        lambda tx: remarks.review(
            tx, admin_id, user_id, remark_id, True, body.expected_updated_at, reason
        )
    )
    request.app.state.jobs.queue_tag_extraction(remark_id)
    return {"remark_id": remark_id, "status": row["status"], "published_at": row["published_at"]}


@router.post("/remarks/{remark_id}/reject")
def reject_remark(
    remark_id: int, body: ReviewBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-31（W-14，R6）：reason 必填。"""
    admin_id, user_id = _admin(viewer)
    reason = clean_reason(body.reason, required=True)
    row = db_of(request).write(
        lambda tx: remarks.review(
            tx, admin_id, user_id, remark_id, False, body.expected_updated_at, reason
        )
    )
    return {"remark_id": remark_id, "status": row["status"]}


class ReasonBody(BaseModel):
    reason: Reason = None


@router.post("/remarks/{remark_id}/hide")
def hide_remark(
    remark_id: int, body: ReasonBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-32（W-15，R7、E3）。"""
    reason = clean_reason(body.reason, required=True)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(lambda tx: remarks.hide(tx, admin_id, remark_id, reason))


@router.post("/remarks/{remark_id}/restore")
def restore_remark(
    remark_id: int, body: ReasonBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-33（W-15，R8、E5）。"""
    reason = clean_reason(body.reason, required=False)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(lambda tx: remarks.restore(tx, admin_id, remark_id, reason))


@router.post("/remarks/{remark_id}/delete")
def delete_remark(
    remark_id: int, body: ReasonBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-34（W-15，R10、E6）。"""
    reason = clean_reason(body.reason, required=True)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(lambda tx: remarks.admin_delete(tx, admin_id, remark_id, reason))


class MoveBody(BaseModel):
    target_offering_id: int
    reason: Reason = None


@router.post("/remarks/{remark_id}/move")
def move_remark(
    remark_id: int, body: MoveBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-35（W-16，R11、E9）。"""
    reason = clean_reason(body.reason, required=True)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(
        lambda tx: remarks.move(tx, admin_id, remark_id, body.target_offering_id, reason)
    )


class ScoresBody(BaseModel):
    quality: ScoreValue
    coolness: ScoreValue
    sweetness: ScoreValue
    substance: ScoreValue
    reason: Reason = None


@router.put("/remarks/{remark_id}/scores")
def edit_scores(
    remark_id: int, body: ScoresBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-36（W-17，E7）。"""
    reason = clean_reason(body.reason, required=False)
    admin_id, _ = _admin(viewer)
    scores = {k: getattr(body, k) for k in ("quality", "coolness", "sweetness", "substance")}
    return db_of(request).write(
        lambda tx: remarks.edit_scores(tx, admin_id, remark_id, scores, reason)
    )


class TagsBody(BaseModel):
    tags: Annotated[list[str], Field(max_length=50)]
    reason: Reason = None


@router.put("/remarks/{remark_id}/tags")
def edit_tags(
    remark_id: int, body: TagsBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-37（W-17，E8）。"""
    tags = clean_tags(body.tags)
    reason = clean_reason(body.reason, required=False)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(lambda tx: remarks.edit_tags(tx, admin_id, remark_id, tags, reason))


@router.post("/comments/{comment_id}/hide")
def hide_comment(
    comment_id: int, body: ReasonBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-38（W-19，C4）。"""
    reason = clean_reason(body.reason, required=True)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(
        lambda tx: remarks.moderate_comment(tx, admin_id, comment_id, True, reason)
    )


@router.post("/comments/{comment_id}/restore")
def restore_comment(
    comment_id: int, body: ReasonBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-63（W-29，C5）。"""
    reason = clean_reason(body.reason, required=False)
    admin_id, _ = _admin(viewer)
    return db_of(request).write(
        lambda tx: remarks.moderate_comment(tx, admin_id, comment_id, False, reason)
    )


# ----------------------------------------------------------------------
# 7.2 站外文章
# ----------------------------------------------------------------------


@router.get("/articles")
def article_list(
    request: Request,
    pending_only: bool = False,
    status: Literal["Active", "Broken", "Removed"] | None = None,
    platform: Literal["PTT", "Dcard"] | None = None,
    is_multi_course: bool | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-39（B02）。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "article_id": r["article_id"],
            "platform": r["platform"],
            "url": r["original_url"],
            "title": r["title"],
            "posted_at": r["posted_at"],
            "crawled_at": r["crawled_at"],
            "is_multi_course": r["is_multi_course"],
            "status": r["status"],
            "review_count": r["review_count"],
            "reviewed_offerings": r["reviewed_offerings"] or [],
            "is_pending": r["is_pending"],
        }

    params = {
        "pending_only": pending_only,
        "status": status,
        "platform": platform,
        "is_multi_course": is_multi_course,
        "q": q,
        "offset": offset,
    }
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("B02", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )


class ArticleBody(BaseModel):
    platform: Literal["PTT", "Dcard"]
    url: Annotated[str, Field(min_length=1, max_length=500)]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    posted_at: datetime | None = None
    is_multi_course: bool


@router.post("/articles", status_code=201)
def create_article(
    body: ArticleBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-40（W-20，A1）：網址套用標準化規則（G-10）。"""
    try:
        normalized = normalize_article_url(body.url)
    except InvalidArticleUrl as exc:
        raise validation_error("url", str(exc)) from None
    if normalized.platform != body.platform:
        raise validation_error("url", "網址與 platform 不一致")
    if not body.title.strip():
        raise validation_error("title", "不可全為空白")
    return db_of(request).write(
        lambda tx: articles.create(
            tx, body.platform, normalized.url, body.title, body.posted_at, body.is_multi_course
        )
    )


class ArticleStatusBody(BaseModel):
    status: Literal["Active", "Broken", "Removed"]
    reason: Reason = None


@router.put("/articles/{article_id}/status")
def article_status(
    article_id: int,
    body: ArticleStatusBody,
    request: Request,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-41（W-21，A2～A5）：改為 Removed 時 reason 必填。"""
    reason = clean_reason(body.reason, required=body.status == "Removed")
    admin_id, _ = _admin(viewer)
    return db_of(request).write(
        lambda tx: articles.set_status(tx, admin_id, article_id, body.status, reason)
    )


class ExternalReviewBody(BaseModel):
    offering_id: int
    quality: ScoreValue
    coolness: ScoreValue
    sweetness: ScoreValue
    substance: ScoreValue
    tags: Annotated[list[str], Field(max_length=50)] = []
    reason: Reason = None


@router.post("/articles/{article_id}/reviews", status_code=201)
def create_external_review(
    article_id: int,
    body: ExternalReviewBody,
    request: Request,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-42（W-18，E2）。"""
    tags = clean_tags(body.tags)
    reason = clean_reason(body.reason, required=False)
    admin_id, _ = _admin(viewer)
    scores = {k: getattr(body, k) for k in ("quality", "coolness", "sweetness", "substance")}
    return db_of(request).write(
        lambda tx: remarks.create_external(
            tx, admin_id, article_id, body.offering_id, scores, tags, reason
        )
    )


# ----------------------------------------------------------------------
# 7.3 成績審核
# ----------------------------------------------------------------------


@router.get("/grade-reports")
def grade_queue(
    request: Request,
    status: Literal["Pending", "Published"] = "Pending",
    course_code: Annotated[str | None, Query(max_length=10)] = None,
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-43（B03）。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        current = (
            {
                "report_id": r["current_report_id"],
                "class_size": r["current_class_size"],
                "pct": pct(r, "current_pct_"),
            }
            if r["current_report_id"] is not None
            else None
        )
        return {
            "report_id": r["report_id"],
            "status": r["status"],
            "offering": {
                **offering_brief(r),
                "course_code": r["course_code"],
                "course_name": r["course_name"],
            },
            "class_size": r["class_size"],
            "pct": pct(r),
            "submitter_display": "匯入資料"
            if r["is_system_submitter"]
            else r["submitter_username"],
            "submitted_at": r["submitted_at"],
            "is_own": r["is_own"],
            "current": current,
            "max_abs_diff": r["max_abs_diff"],
            "published_count": r["published_count"],
        }

    params = {
        "status": status,
        "course_code": course_code,
        "viewer_user_id": viewer.user_id,
        "offset": offset,
    }
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("B03", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )


class GradeRejectBody(BaseModel):
    # 畫面上顯示的狀態：Pending 為退回（G3）、Published 為下架（G4）（藍圖 3.0.24 J17-1）
    expected_status: Literal["Pending", "Published"]
    reason: Reason = None  # 只用於前端提示，不寫入資料庫


def _review_grade(
    request: Request, viewer: Viewer, report_id: int, expected_status: str, approve: bool
) -> dict[str, Any]:
    admin_id, user_id = _admin(viewer)
    return db_of(request).write(
        lambda tx: grades.review(tx, admin_id, user_id, report_id, expected_status, approve)
    )


@router.post("/grade-reports/{report_id}/approve")
def approve_grade(
    report_id: int, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-44（W-22，G2）。"""
    return _review_grade(request, viewer, report_id, "Pending", True)


@router.post("/grade-reports/{report_id}/reject")
def reject_grade(
    report_id: int,
    body: GradeRejectBody,
    request: Request,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-45（W-22，G3、G4）：目前狀態與 expected_status 不同時回 409（T-02）。"""
    return _review_grade(request, viewer, report_id, body.expected_status, False)


# ----------------------------------------------------------------------
# 7.4 管理紀錄
# ----------------------------------------------------------------------


@router.get("/logs")
def logs(
    request: Request,
    target_type: Literal["remark", "comment"] | None = None,
    admin_id: int | None = None,
    action: Annotated[str | None, Query(max_length=15)] = None,
    remark_id: int | None = None,
    comment_id: int | None = None,
    course_code: Annotated[str | None, Query(max_length=10)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-46（B04）：同時涵蓋評價與留言的管理紀錄（R-10）。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "target_type": r["target_type"],
            "log_id": r["log_id"],
            "action": r["action"],
            "reason": r["reason"],
            "action_at": r["action_at"],
            "admin": {"admin_id": r["admin_id"], "username": r["admin_username"]},
            "remark": {
                "remark_id": r["remark_id"],
                "kind": r["kind"],
                "course_code": r["course_code"],
                "course_name": r["course_name"],
            },
            "comment_id": r["comment_id"],
        }

    params = {
        "target_type": target_type,
        "admin_id": admin_id,
        "action": action,
        "remark_id": remark_id,
        "comment_id": comment_id,
        "course_code": course_code,
        "from_time": from_,
        "to_time": to,
        "offset": offset,
    }
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("B04", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )


# ----------------------------------------------------------------------
# 7.5 課程整併
# ----------------------------------------------------------------------

COUNT_FIELDS = (
    "internal_count",
    "external_count",
    "published_remark_count",
    "grade_report_count",
    "comment_count",
    "like_count",
)


@router.get("/courses/{course_code}/merge-preview")
def merge_preview(
    course_code: str,
    request: Request,
    into: Annotated[str, Query(min_length=1, max_length=10)],
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-47：U02（來源）→ U02（目標）→ B05，同一個快照（transactions.md 第 6 節）。"""
    if into == course_code:
        raise validation_error("into", "來源與目標相同")

    def run(repo: SqlQueryRepository) -> list[dict[str, Any]]:
        for code in (course_code, into):
            if not repo.run("U02", {"course_code": code}):
                raise not_found(f"找不到課程 {code}")
        return repo.run("B05", {"from_course_code": course_code, "into_course_code": into})

    rows = db_of(request).read(run, snapshot=True)
    offerings = [{**offering_brief(r), **{f: r[f] for f in COUNT_FIELDS}} for r in rows]
    totals = {f: sum(r[f] for r in rows) for f in COUNT_FIELDS}
    return {"from": course_code, "into": into, "offerings": offerings, "totals": totals}


class MergeBody(BaseModel):
    into: Annotated[str, Field(min_length=1, max_length=10)]
    reason: Reason = None


@router.post("/courses/{course_code}/merge")
def merge(
    course_code: str, body: MergeBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-48（W-23，T-05、T-06）。"""
    if body.into == course_code:
        raise validation_error("into", "來源與目標相同")
    reason = clean_reason(body.reason, required=True)
    assert reason is not None
    admin_id, _ = _admin(viewer)
    return db_of(request).write(
        lambda tx: master.merge(tx, admin_id, course_code, body.into, reason)
    )


# ----------------------------------------------------------------------
# 7.6 主檔維護
# ----------------------------------------------------------------------

Code = Annotated[str, Field(min_length=1, max_length=10, pattern=r"^\S+$")]
Name50 = Annotated[str, Field(min_length=1, max_length=50)]
Name100 = Annotated[str, Field(min_length=1, max_length=100)]


def _text(value: str | None, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not value.strip():
        raise validation_error(field, "不可全為空白")
    if len(value) > max_length:
        raise validation_error(field, f"最多 {max_length} 個字元")
    return value


class DepartmentBody(BaseModel):
    dept_code: Code
    dept_name: Name50
    college_name: Name50


class DepartmentPatch(BaseModel):
    dept_name: Name50 | None = None
    college_name: Name50 | None = None


@router.post("/departments", status_code=201)
def create_department(
    body: DepartmentBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-49（W-24）。"""
    _text(body.dept_name, "dept_name", 50)
    _text(body.college_name, "college_name", 50)
    return db_of(request).write(
        lambda tx: master.create_department(tx, body.dept_code, body.dept_name, body.college_name)
    )


@router.patch("/departments/{dept_code}")
def update_department(
    dept_code: str, body: DepartmentPatch, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-50（W-24）。"""
    _text(body.dept_name, "dept_name", 50)
    _text(body.college_name, "college_name", 50)
    return db_of(request).write(
        lambda tx: master.update_department(tx, dept_code, body.dept_name, body.college_name)
    )


class InstructorBody(BaseModel):
    instructor_name: Name50
    dept_code: Code | None = None


class InstructorPatch(BaseModel):
    instructor_name: Name50 | None = None
    dept_code: Code | None = None


@router.post("/instructors", status_code=201)
def create_instructor(
    body: InstructorBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-51（W-24）。"""
    _text(body.instructor_name, "instructor_name", 50)
    return db_of(request).write(
        lambda tx: master.create_instructor(tx, body.instructor_name, body.dept_code)
    )


@router.patch("/instructors/{instructor_id}")
def update_instructor(
    instructor_id: int,
    body: InstructorPatch,
    request: Request,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-52（W-24）：dept_code 明確給 null 時改為沒有所屬系所。"""
    _text(body.instructor_name, "instructor_name", 50)
    set_dept = "dept_code" in body.model_fields_set
    return db_of(request).write(
        lambda tx: master.update_instructor(
            tx, instructor_id, body.instructor_name, set_dept, body.dept_code
        )
    )


class CourseBody(BaseModel):
    course_code: Code
    course_identifier: Annotated[str, Field(min_length=1, max_length=12)]
    course_name: Name100
    credits: Annotated[int, Field(ge=0, le=99)]
    dept_code: Code


class CoursePatch(BaseModel):
    course_name: Name100 | None = None
    credits: Annotated[int | None, Field(ge=0, le=99)] = None
    dept_code: Code | None = None


@router.post("/courses", status_code=201)
def create_course(
    body: CourseBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-53（W-24）。"""
    _text(body.course_name, "course_name", 100)
    _text(body.course_identifier, "course_identifier", 12)
    return db_of(request).write(lambda tx: master.create_course(tx, body.model_dump()))


@router.patch("/courses/{course_code}")
def update_course(
    course_code: str, body: CoursePatch, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-54（W-24）：不含 merged_into，整併走 API-48。"""
    _text(body.course_name, "course_name", 100)
    return db_of(request).write(
        lambda tx: master.update_course(
            tx, course_code, body.course_name, body.credits, body.dept_code
        )
    )


Year = Annotated[int, Field(ge=1, le=999)]
Term = Annotated[int, Field(ge=1, le=3)]


class OfferingBody(BaseModel):
    course_code: Code
    academic_year: Year
    term: Term
    serial_no: Code
    class_code: Code | None = None
    offering_course_name: Name100 | None = None
    schedule_text: Annotated[str | None, Field(max_length=100)] = None
    location_text: Annotated[str | None, Field(max_length=50)] = None
    instructor_ids: Annotated[list[int], Field(min_length=1, max_length=20)]


class OfferingPatch(BaseModel):
    academic_year: Year | None = None
    term: Term | None = None
    serial_no: Code | None = None
    class_code: Code | None = None
    offering_course_name: Name100 | None = None
    schedule_text: Annotated[str | None, Field(max_length=100)] = None
    location_text: Annotated[str | None, Field(max_length=50)] = None
    instructor_ids: Annotated[list[int] | None, Field(min_length=1, max_length=20)] = None


@router.post("/offerings", status_code=201)
def create_offering(
    body: OfferingBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-55（W-24）。"""
    _text(body.offering_course_name, "offering_course_name", 100)
    values = body.model_dump(exclude={"instructor_ids"})
    return db_of(request).write(lambda tx: master.create_offering(tx, values, body.instructor_ids))


@router.patch("/offerings/{offering_id}")
def update_offering(
    offering_id: int, body: OfferingPatch, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-56（W-24）：instructor_ids 有給時整批取代；課名改的是課程學期（BR-09）。"""
    _text(body.offering_course_name, "offering_course_name", 100)
    if "serial_no" in body.model_fields_set and body.serial_no is None:
        raise validation_error("serial_no", "不可為空")
    for field in ("academic_year", "term"):
        if field in body.model_fields_set and getattr(body, field) is None:
            raise validation_error(field, "不可為空")
    values = body.model_dump()
    return db_of(request).write(
        lambda tx: master.update_offering(tx, offering_id, values, set(body.model_fields_set))
    )


class StatusBody(BaseModel):
    status: Literal["Active", "Deleted"]


class OfferingStatusBody(BaseModel):
    status: Literal["Active", "Cancelled"]


@router.put("/departments/{dept_code}/status")
def department_status(
    dept_code: str, body: StatusBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-64（W-30，M2、M3）。"""
    return db_of(request).write(lambda tx: master.set_department_status(tx, dept_code, body.status))


@router.put("/instructors/{instructor_id}/status")
def instructor_status(
    instructor_id: int, body: StatusBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-65（W-30，M4、M5）。"""
    return db_of(request).write(
        lambda tx: master.set_instructor_status(tx, instructor_id, body.status)
    )


@router.put("/courses/{course_code}/status")
def course_status(
    course_code: str, body: StatusBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-66（W-30，M6、M7）。"""
    return db_of(request).write(lambda tx: master.set_course_status(tx, course_code, body.status))


@router.put("/offerings/{offering_id}/status")
def offering_status(
    offering_id: int,
    body: OfferingStatusBody,
    request: Request,
    viewer: Viewer = Depends(require_admin),
) -> dict[str, Any]:
    """API-67（W-30，M8、M9）。"""
    return db_of(request).write(lambda tx: master.set_offering_status(tx, offering_id, body.status))


# ----------------------------------------------------------------------
# 7.7 帳號管理
# ----------------------------------------------------------------------


class UserStatusBody(BaseModel):
    status: Literal["Active", "Suspended"]


@router.put("/users/{username}/status")
def user_status(
    username: str, body: UserStatusBody, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-57（W-25，U2、U3）。"""
    _, user_id = _admin(viewer)
    return db_of(request).write(lambda tx: accounts.set_status(tx, username, body.status, user_id))


@router.post("/users/{username}/admin", status_code=201)
def grant_admin(
    username: str, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-58（W-26）。"""
    _, user_id = _admin(viewer)
    return db_of(request).write(lambda tx: accounts.grant_admin(tx, username, user_id))


# ----------------------------------------------------------------------
# 7.8 AI 摘要
# ----------------------------------------------------------------------


@router.post("/courses/{course_code}/ai-summary", status_code=202)
def regenerate_summary(
    course_code: str, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-59：以 U02 判斷 404 與已併入他課（409），實際生成在背景執行。"""
    rows = db_of(request).read(lambda repo: repo.run("U02", {"course_code": course_code}))
    if not rows:
        raise not_found("找不到這門課程")
    if rows[0]["final_course_code"] != course_code:
        raise state_conflict("課程已併入他課，不生成摘要")
    request.app.state.jobs.queue_course_summary(course_code)
    return {"course_code": course_code, "queued": True}


# ----------------------------------------------------------------------
# 7.9 分析
# ----------------------------------------------------------------------

ANALYTICS_SQL = ("X01", "X02", "X03", "X04", "X05")
ANALYTICS_IDS = (*ANALYTICS_SQL, "N01", "N02")


def _convert_param(field: str, type_name: str, raw: list[str]) -> Any:
    """把查詢字串轉成查詢檔檔頭宣告的型態（query_catalog.md 各查詢的參數）。"""
    try:
        if type_name.endswith("[]"):
            base = type_name[:-2]
            values: list[str] = []
            for item in raw:
                values.extend(part for part in item.split(",") if part != "")
            return [_convert_param(field, base, [v]) for v in values]
        value = raw[-1]
        if type_name in {"int", "smallint", "bigint"}:
            return int(value)
        if type_name in {"numeric", "double"}:
            return Decimal(value)
        if type_name == "boolean":
            if value.lower() not in {"true", "false"}:
                raise ValueError(value)
            return value.lower() == "true"
        if type_name in {"timestamptz", "date"}:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError("時間要包含時區")
            return parsed
        return value
    except (ValueError, InvalidOperation):
        raise validation_error(field, f"必須是 {type_name}") from None


def _params_for(
    request: Request, query_id: str, kind: str, skip: set[str] = frozenset()
) -> dict[str, Any]:
    query = request.app.state.db.catalog_or_default().get(query_id, kind)
    params: dict[str, Any] = {}
    for field in query.params:
        if field.name in skip:
            continue
        raw = request.query_params.getlist(field.name)
        if not raw:
            if not field.nullable:
                raise validation_error(field.name, "必填")
            params[field.name] = None
            continue
        params[field.name] = _convert_param(field.name, field.type, raw)
    return params


@router.get("/analytics/{query_id}")
def analytics(
    query_id: str, request: Request, viewer: Viewer = Depends(require_admin)
) -> dict[str, Any]:
    """API-60：X01～X05、N01、N02。N02 先跑 MongoDB 部分，再把結果交給 SQL 部分。"""
    if query_id not in ANALYTICS_IDS:
        raise not_found("沒有這個分析報表")
    if query_id in ANALYTICS_SQL:
        params = _params_for(request, query_id, "sql")
        items = db_of(request).read(lambda repo: repo.run(query_id, params))
        return {"query_id": query_id, "params": params, "items": items}
    mongo_params = _params_for(request, query_id, "mongo")
    # N02 的 SQL 部分也先檢查完參數（由 MongoDB 結果產生的三個陣列除外），
    # 參數有誤時直接回 422，不執行任何查詢（藍圖 3.0.23 P9-4）
    sql_params = (
        _params_for(request, "N02", "sql", skip={"course_codes", "view_counts", "visitor_counts"})
        if query_id == "N02"
        else {}
    )
    query = request.app.state.db.catalog_or_default().mongo(query_id)
    runner = request.app.state.mongo_runner
    # 查詢檔仍是空白，或沒有設定 MongoDB（MONGODB_URI）而無法執行時回 501。
    if query.is_blank or runner is None:
        raise QueryNotImplemented(query_id)
    mongo_rows = runner(query, mongo_params)  # AL-23
    if query_id == "N01":
        return {"query_id": query_id, "params": mongo_params, "items": mongo_rows}
    sql_params.update(
        course_codes=[r["course_code"] for r in mongo_rows],
        view_counts=[r["view_count"] for r in mongo_rows],
        visitor_counts=[r["distinct_visitors"] for r in mongo_rows],
    )
    items = db_of(request).read(lambda repo: repo.run("N02", sql_params))
    return {"query_id": query_id, "params": {**mongo_params, **sql_params}, "items": items}
