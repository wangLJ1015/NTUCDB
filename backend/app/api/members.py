"""註冊使用者：API-16～API-28（api_spec.md 第 5、6 節）。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import Depends, Request, Response
from pydantic import BaseModel, Field, model_validator

from app.api.common import Limit, Offset, db_of, make_router, non_blank, page, remark_item
from app.auth import Viewer, require_user
from app.writes import grades, remarks

router = make_router()

ScoreValue = Annotated[int, Field(ge=1, le=5)]


class RemarkBody(BaseModel):
    offering_id: int
    quality: ScoreValue
    coolness: ScoreValue
    sweetness: ScoreValue
    substance: ScoreValue
    content: Annotated[str, Field(min_length=1, max_length=5000)]
    is_anonymous: bool


class RemarkPatch(BaseModel):
    expected_updated_at: datetime
    quality: ScoreValue | None = None
    coolness: ScoreValue | None = None
    sweetness: ScoreValue | None = None
    substance: ScoreValue | None = None
    content: Annotated[str | None, Field(min_length=1, max_length=5000)] = None
    is_anonymous: bool | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> RemarkPatch:
        fields = ("quality", "coolness", "sweetness", "substance", "content", "is_anonymous")
        if all(getattr(self, name) is None for name in fields):
            raise ValueError("至少要修改一個欄位")
        return self


class CommentBody(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=1000)]


PctValue = Annotated[Decimal | None, Field(ge=0, le=100)]


class PctBody(BaseModel):
    a_plus: PctValue = None
    a: PctValue = None
    a_minus: PctValue = None
    b_plus: PctValue = None
    b: PctValue = None
    b_minus: PctValue = None
    c_plus: PctValue = None
    c: PctValue = None
    c_minus: PctValue = None
    f: PctValue = None


class GradeBody(BaseModel):
    offering_id: int
    class_size: Annotated[int | None, Field(gt=0, le=100_000)] = None
    pct: PctBody


def _scores(body: Any) -> dict[str, Any]:
    return {name: getattr(body, name) for name in ("quality", "coolness", "sweetness", "substance")}


def _user_id(viewer: Viewer) -> int:
    assert viewer.user_id is not None
    return viewer.user_id


@router.post("/remarks", status_code=201)
def create_remark(
    body: RemarkBody, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-16（W-04，R1）。"""
    content = non_blank(body.content, "content", max_length=5000)
    return db_of(request).write(
        lambda tx: remarks.create_internal(
            tx, _user_id(viewer), body.offering_id, _scores(body), content, body.is_anonymous
        )
    )


@router.patch("/remarks/{remark_id}")
def update_remark(
    remark_id: int, body: RemarkPatch, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-17（W-05，R2～R4，T-04）。"""
    content = None if body.content is None else non_blank(body.content, "content", max_length=5000)
    return db_of(request).write(
        lambda tx: remarks.author_update(
            tx,
            _user_id(viewer),
            remark_id,
            body.expected_updated_at,
            _scores(body),
            content,
            body.is_anonymous,
        )
    )


@router.delete("/remarks/{remark_id}", status_code=204)
def withdraw_remark(
    remark_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> Response:
    """API-18（W-06，R9）。"""
    db_of(request).write(lambda tx: remarks.author_withdraw(tx, _user_id(viewer), remark_id))
    return Response(status_code=204)


def _record_interaction(request: Request, event: dict[str, Any] | None) -> None:
    """交易提交後、真的新增或刪除了一列時才交給行為紀錄（R-03，nosql_spec.md 2.3）。"""
    if event is not None:
        try:
            request.app.state.behavior.interaction(request, event)
        except Exception:
            pass  # 行為紀錄失敗不影響回應（nosql_spec.md 第 4 節）


def _like(request: Request, viewer: Viewer, remark_id: int, liked: bool) -> dict[str, Any]:
    event = db_of(request).write(
        lambda tx: remarks.set_like(tx, _user_id(viewer), remark_id, liked)
    )
    _record_interaction(request, event)
    return {"remark_id": remark_id, "liked": liked}


@router.put("/remarks/{remark_id}/like")
def like(
    remark_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-19（W-07，T-01）。"""
    return _like(request, viewer, remark_id, True)


@router.delete("/remarks/{remark_id}/like")
def unlike(
    remark_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-20（W-07，T-01）。"""
    return _like(request, viewer, remark_id, False)


def _bookmark(request: Request, viewer: Viewer, remark_id: int, on: bool) -> dict[str, Any]:
    event = db_of(request).write(
        lambda tx: remarks.set_bookmark(tx, _user_id(viewer), remark_id, on)
    )
    _record_interaction(request, event)
    return {"remark_id": remark_id, "bookmarked": on}


@router.put("/remarks/{remark_id}/bookmark")
def bookmark(
    remark_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-21（W-08，T-01）。"""
    return _bookmark(request, viewer, remark_id, True)


@router.delete("/remarks/{remark_id}/bookmark")
def unbookmark(
    remark_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-22（W-08，T-01）。"""
    return _bookmark(request, viewer, remark_id, False)


@router.post("/remarks/{remark_id}/comments", status_code=201)
def add_comment(
    remark_id: int, body: CommentBody, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-23（W-09，C1）。"""
    content = non_blank(body.content, "content", max_length=1000)
    return db_of(request).write(
        lambda tx: remarks.add_comment(tx, _user_id(viewer), remark_id, content)
    )


@router.patch("/comments/{comment_id}")
def edit_comment(
    comment_id: int, body: CommentBody, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-24（W-10，C2）。"""
    content = non_blank(body.content, "content", max_length=1000)
    return db_of(request).write(
        lambda tx: remarks.edit_comment(tx, _user_id(viewer), comment_id, content)
    )


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(
    comment_id: int, request: Request, viewer: Viewer = Depends(require_user)
) -> Response:
    """API-25（W-11，C3）。"""
    db_of(request).write(lambda tx: remarks.delete_comment(tx, _user_id(viewer), comment_id))
    return Response(status_code=204)


@router.post("/grade-reports", status_code=201)
def submit_grade(
    body: GradeBody, request: Request, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-26（W-12，T-03）：Admin 的身分以 A02 的 admin_id 判斷（Q-04）。"""
    pct = body.pct.model_dump()
    grades.validate_pct(pct)
    return db_of(request).write(
        lambda tx: grades.submit(
            tx, _user_id(viewer), viewer.admin_id, body.offering_id, body.class_size, pct
        )
    )


@router.get("/me/activity")
def my_activity(
    request: Request,
    type: Literal["remark", "comment", "grade"] | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
    viewer: Viewer = Depends(require_user),
) -> dict[str, Any]:
    """API-27（U07）。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "item_type": r["item_type"],
            "item_id": r["item_id"],
            "remark_id": r["remark_id"],
            "course_code": r["course_code"],
            "course_name": r["course_name"],
            "offering": {
                "academic_year": r["academic_year"],
                "term": r["term"],
                "serial_no": r["serial_no"],
            },
            "status": r["status"],
            "is_anonymous": r["is_anonymous"],
            "excerpt": r["excerpt"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    params = {"user_id": _user_id(viewer), "item_type": type, "offset": offset}
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("U07", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )


@router.get("/me/bookmarks")
def my_bookmarks(
    request: Request, limit: Limit = 20, offset: Offset = 0, viewer: Viewer = Depends(require_user)
) -> dict[str, Any]:
    """API-28（U08）：評價不再公開時只回傳 remark_id。"""

    def convert(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "bookmarked_at": r["bookmarked_at"],
            "is_available": r["is_available"],
            "remark": remark_item(r) if r["is_available"] else {"remark_id": r["remark_id"]},
        }

    params = {"user_id": _user_id(viewer), "offset": offset}
    return page(
        lambda n: db_of(request).read(lambda repo: repo.run("U08", {**params, "limit": n})),
        limit,
        offset,
        convert,
    )
