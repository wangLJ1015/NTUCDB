"""資料庫錯誤與 HTTP 的對應（docs/spec/transactions.md 1.1）。

| SQLSTATE | HTTP |
|---|---|
| 23505 唯一性（含 G-10 trigger） | 409 duplicate |
| 23503 外鍵不存在（新增或更新參照的一方） | 422 validation_error |
| 23001 仍被 ON DELETE RESTRICT 參照 | 500 internal_error（程式錯誤，藍圖 3.0.12 P5-1） |
| 23514、23502 CHECK、Not Null | 422 validation_error |
| NT012 併入成環（G-12） | 409 merge_cycle |
| NT001 特化不完整（G-01） | 500 internal_error |
"""

from __future__ import annotations

import logging

import psycopg

from app.errors import ApiError

logger = logging.getLogger(__name__)

# 約束名稱 → 請求欄位，讓 422／409 的 details 指出是哪個欄位。
CONSTRAINT_FIELDS: dict[str, str] = {
    "uq_app_user_username": "username",
    "uq_app_user_email": "email",
    "uq_admin_user_id": "username",
    "pk_department": "dept_code",
    "uq_department_dept_name": "dept_name",
    "pk_course": "course_code",
    "uq_course_course_identifier": "course_identifier",
    "uq_course_offering_year_term_serial": "serial_no",
    "uq_course_offering_course_year_term_class": "class_code",
    "uq_external_article_original_url": "url",
    "external_review_article_offering_unique": "offering_id",
    "fk_instructor_dept_code": "dept_code",
    "fk_course_dept_code": "dept_code",
    "fk_course_offering_course_term": "course_code",
    "fk_offering_instructor_instructor_id": "instructor_ids",
    "fk_remark_offering_id": "offering_id",
    "fk_grade_report_offering_id": "offering_id",
}

MESSAGES = {
    "duplicate": "資料重複，已經存在相同的資料",
    "validation_error": "欄位檢查失敗",
}


def _details(exc: psycopg.Error, message: str) -> list[dict[str, str]]:
    name = exc.diag.constraint_name or ""
    field = CONSTRAINT_FIELDS.get(name)
    return [{"field": field, "message": message}] if field else []


def map_db_error(exc: psycopg.Error) -> ApiError:
    state = exc.sqlstate or ""
    if state == "23505":
        return ApiError(409, "duplicate", MESSAGES["duplicate"], details=_details(exc, "已被使用"))
    if state == "23503":
        return ApiError(
            422, "validation_error", MESSAGES["validation_error"], details=_details(exc, "不存在")
        )
    if state in {"23514", "23502"}:
        # API 應先驗證；走到這裡表示驗證有遺漏，記錄下來。
        logger.warning("約束擋下了 API 沒有驗證到的資料：%s", exc.diag.constraint_name)
        return ApiError(
            422, "validation_error", MESSAGES["validation_error"], details=_details(exc, "不合法")
        )
    if state == "NT012":
        return ApiError(409, "merge_cycle", "整併會讓併入關係成環")
    if state == "57014":
        logger.warning("查詢逾時：%s", exc)
        return ApiError(503, "service_unavailable", "資料庫暫時無法回應")
    # 23001（RESTRICT）、NT001（G-01）與其他錯誤都是程式錯誤。
    logger.error("未預期的資料庫錯誤 %s：%s", state, exc)
    return ApiError(500, "internal_error", "系統發生錯誤")
