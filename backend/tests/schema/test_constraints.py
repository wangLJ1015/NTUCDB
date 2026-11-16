"""P2 關卡：每個約束都有一個該失敗的負面測試。

涵蓋 NOT NULL、主鍵、Unique、外鍵（不存在的參照與 ON DELETE 動作）、CHECK。
每一類最後都有一個「完整性」測試：把系統目錄中的約束和這裡的案例逐一對照，
schema 多了一個約束而這裡沒有對應的負面測試時會失敗。
G 系列的 trigger 在 test_triggers.py。
"""

from decimal import Decimal
from typing import Any

import psycopg
import pytest
from psycopg import errors

from tests.schema.dictionary import load_dictionary
from tests.schema.factory import PCT_COLUMNS, Factory

DICTIONARY = load_dictionary()

# ---------------------------------------------------------------------------
# NOT NULL：資料字典標 Not Null 的每個欄位
# ---------------------------------------------------------------------------

NOT_NULL_COLUMNS = [
    (table.name, column.name)
    for table in DICTIONARY.values()
    for column in table.columns
    if column.not_null
]


@pytest.mark.parametrize(("table", "column"), NOT_NULL_COLUMNS)
def test_not_null_rejects_null(factory: Factory, table: str, column: str) -> None:
    with pytest.raises(errors.NotNullViolation) as excinfo:
        factory.insert(table, **{column: None})
    assert excinfo.value.diag.table_name == table
    assert excinfo.value.diag.column_name == column


NULLABLE_COLUMNS = [
    (table.name, column.name)
    for table in DICTIONARY.values()
    for column in table.columns
    if not column.not_null
]


@pytest.mark.parametrize(("table", "column"), NULLABLE_COLUMNS)
def test_nullable_column_accepts_null(factory: Factory, table: str, column: str) -> None:
    """資料字典沒有標 Not Null 的欄位可以為空（十個比例不可全空，另有測試）。"""
    overrides: dict[str, Any] = {column: None}
    if table == "grade_report" and column == "pct_a_plus":
        overrides["pct_a"] = Decimal("20.00")
    row = factory.insert(table, **overrides)
    assert row[column] is None


# ---------------------------------------------------------------------------
# 主鍵與 Unique：重複的鍵值
# ---------------------------------------------------------------------------

KEY_CASES: list[tuple[str, str, tuple[str, ...]]] = [
    ("pk_app_user", "app_user", ("user_id",)),
    ("uq_app_user_username", "app_user", ("username",)),
    ("uq_app_user_email", "app_user", ("email",)),
    ("pk_admin", "admin", ("admin_id",)),
    ("uq_admin_user_id", "admin", ("user_id",)),
    ("pk_department", "department", ("dept_code",)),
    ("uq_department_dept_name", "department", ("dept_name",)),
    ("pk_instructor", "instructor", ("instructor_id",)),
    ("pk_course", "course", ("course_code",)),
    ("uq_course_course_identifier", "course", ("course_identifier",)),
    ("pk_course_term", "course_term", ("course_code", "academic_year", "term")),
    ("pk_course_offering", "course_offering", ("offering_id",)),
    (
        "uq_course_offering_year_term_serial",
        "course_offering",
        ("academic_year", "term", "serial_no"),
    ),
    # 單班課程（class_code 為空）也算重複：NULLS NOT DISTINCT（3.0.4 P4-4）。
    (
        "uq_course_offering_course_year_term_class",
        "course_offering",
        ("course_code", "academic_year", "term", "class_code"),
    ),
    ("pk_offering_instructor", "offering_instructor", ("offering_id", "instructor_id")),
    ("pk_remark", "remark", ("remark_id",)),
    ("pk_remark_tag", "remark_tag", ("remark_id", "tag")),
    ("pk_internal_review", "internal_review", ("remark_id",)),
    ("pk_external_article", "external_article", ("article_id",)),
    ("uq_external_article_original_url", "external_article", ("original_url",)),
    ("pk_external_review", "external_review", ("remark_id",)),
    ("pk_comment", "comment", ("comment_id",)),
    ("pk_bookmark", "bookmark", ("user_id", "remark_id")),
    ("pk_remark_like", "remark_like", ("user_id", "remark_id")),
    ("pk_moderation_log", "moderation_log", ("log_id",)),
    ("pk_comment_moderation_log", "comment_moderation_log", ("log_id",)),
    ("pk_grade_report", "grade_report", ("report_id",)),
]


@pytest.mark.parametrize(("constraint", "table", "columns"), KEY_CASES)
def test_key_rejects_duplicate(
    factory: Factory, constraint: str, table: str, columns: tuple[str, ...]
) -> None:
    first = factory.insert(table)
    with pytest.raises(errors.UniqueViolation) as excinfo:
        factory.insert(table, **{column: first[column] for column in columns})
    assert excinfo.value.diag.constraint_name == constraint


def test_every_key_has_a_negative_test(schema_catalog: dict[str, list[dict[str, Any]]]) -> None:
    actual = {
        (c["name"], c["table_name"], tuple(c["columns"]))
        for c in schema_catalog["constraints"]
        if c["type"] in ("p", "u")
    }
    assert actual == set(KEY_CASES)


def test_offering_unique_allows_same_serial_in_another_term(factory: Factory) -> None:
    """(academic_year, term, serial_no) 是組合唯一，只有一部分相同不算重複。"""
    first = factory.insert("course_offering", term=1)
    factory.insert("course_offering", term=2, serial_no=first["serial_no"])
    factory.insert("course_offering", academic_year=114, serial_no=first["serial_no"])


def test_offering_class_code_unique_within_course_and_term(factory: Factory) -> None:
    """同課同學期的分班代碼不能重複；不同分班代碼、或另一個學期都可以（3.0.4 P4-4）。"""
    first = factory.insert("course_offering", class_code="01")
    code = first["course_code"]
    factory.insert("course_offering", course_code=code, class_code="02")
    factory.insert("course_offering", course_code=code, class_code=None)
    factory.insert("course_offering", course_code=code, term=2, class_code="01")
    with pytest.raises(errors.UniqueViolation) as excinfo:
        factory.insert("course_offering", course_code=code, class_code="01")
    assert excinfo.value.diag.constraint_name == "uq_course_offering_course_year_term_class"


def test_deleted_account_still_occupies_username_and_email(factory: Factory, db) -> None:
    """BR-48：帳號刪除後 username、email 仍佔用唯一值。"""
    user = factory.insert("app_user", account_status="Deleted")
    with pytest.raises(errors.UniqueViolation):
        with db.transaction():
            factory.insert("app_user", username=user["username"])
    with pytest.raises(errors.UniqueViolation):
        factory.insert("app_user", email=user["email"])


# ---------------------------------------------------------------------------
# 外鍵
# ---------------------------------------------------------------------------

# （約束, 子表, 欄位, 父表, ON DELETE 動作）
FK_CASES: list[tuple[str, str, str, str, str]] = [
    ("fk_admin_user_id", "admin", "user_id", "app_user", "cascade"),
    ("fk_instructor_dept_code", "instructor", "dept_code", "department", "set null"),
    ("fk_course_dept_code", "course", "dept_code", "department", "restrict"),
    ("fk_course_merged_into", "course", "merged_into", "course", "restrict"),
    ("fk_course_term_course_code", "course_term", "course_code", "course", "restrict"),
    # 複合外鍵 (course_code, academic_year, term)；這裡以第一個欄位代表（3.0.4 P4-3）。
    (
        "fk_course_offering_course_term",
        "course_offering",
        "course_code",
        "course_term",
        "restrict",
    ),
    (
        "fk_offering_instructor_offering_id",
        "offering_instructor",
        "offering_id",
        "course_offering",
        "cascade",
    ),
    (
        "fk_offering_instructor_instructor_id",
        "offering_instructor",
        "instructor_id",
        "instructor",
        "restrict",
    ),
    ("fk_remark_offering_id", "remark", "offering_id", "course_offering", "restrict"),
    ("fk_remark_tag_remark_id", "remark_tag", "remark_id", "remark", "cascade"),
    ("fk_internal_review_remark_id", "internal_review", "remark_id", "remark", "cascade"),
    ("fk_internal_review_author_id", "internal_review", "author_id", "app_user", "restrict"),
    ("fk_external_review_remark_id", "external_review", "remark_id", "remark", "cascade"),
    (
        "fk_external_review_article_id",
        "external_review",
        "article_id",
        "external_article",
        "restrict",
    ),
    ("fk_comment_remark_id", "comment", "remark_id", "remark", "restrict"),
    ("fk_comment_user_id", "comment", "user_id", "app_user", "restrict"),
    ("fk_bookmark_user_id", "bookmark", "user_id", "app_user", "cascade"),
    ("fk_bookmark_remark_id", "bookmark", "remark_id", "remark", "cascade"),
    ("fk_remark_like_user_id", "remark_like", "user_id", "app_user", "cascade"),
    ("fk_remark_like_remark_id", "remark_like", "remark_id", "remark", "cascade"),
    ("fk_moderation_log_remark_id", "moderation_log", "remark_id", "remark", "restrict"),
    ("fk_moderation_log_admin_id", "moderation_log", "admin_id", "admin", "restrict"),
    (
        "fk_comment_moderation_log_comment_id",
        "comment_moderation_log",
        "comment_id",
        "comment",
        "restrict",
    ),
    (
        "fk_comment_moderation_log_admin_id",
        "comment_moderation_log",
        "admin_id",
        "admin",
        "restrict",
    ),
    ("fk_grade_report_offering_id", "grade_report", "offering_id", "course_offering", "restrict"),
    ("fk_grade_report_submitter_id", "grade_report", "submitter_id", "app_user", "restrict"),
    ("fk_grade_report_reviewer_id", "grade_report", "reviewer_id", "admin", "restrict"),
]

PARENT_KEY = {
    "app_user": "user_id",
    "admin": "admin_id",
    "department": "dept_code",
    "instructor": "instructor_id",
    "course": "course_code",
    # 複合主鍵：測試只改 course_code，學年與學期沿用 factory 的預設值（115-1）。
    "course_term": "course_code",
    "course_offering": "offering_id",
    "remark": "remark_id",
    "external_article": "article_id",
    "comment": "comment_id",
}

DELETE_PARENT = {
    "app_user": "DELETE FROM app_user WHERE user_id = %(key)s",
    "admin": "DELETE FROM admin WHERE admin_id = %(key)s",
    "department": "DELETE FROM department WHERE dept_code = %(key)s",
    "instructor": "DELETE FROM instructor WHERE instructor_id = %(key)s",
    "course": "DELETE FROM course WHERE course_code = %(key)s",
    "course_term": "DELETE FROM course_term WHERE course_code = %(key)s",
    "course_offering": "DELETE FROM course_offering WHERE offering_id = %(key)s",
    "remark": "DELETE FROM remark WHERE remark_id = %(key)s",
    "external_article": "DELETE FROM external_article WHERE article_id = %(key)s",
    "comment": "DELETE FROM comment WHERE comment_id = %(key)s",
}

# ON DELETE CASCADE 的外鍵：刪除父列後，參照它的子列數量。
COUNT_CHILDREN = {
    "fk_admin_user_id": "SELECT count(*) AS n FROM admin WHERE user_id = %(key)s",
    "fk_offering_instructor_offering_id": (
        "SELECT count(*) AS n FROM offering_instructor WHERE offering_id = %(key)s"
    ),
    "fk_remark_tag_remark_id": "SELECT count(*) AS n FROM remark_tag WHERE remark_id = %(key)s",
    "fk_internal_review_remark_id": (
        "SELECT count(*) AS n FROM internal_review WHERE remark_id = %(key)s"
    ),
    "fk_external_review_remark_id": (
        "SELECT count(*) AS n FROM external_review WHERE remark_id = %(key)s"
    ),
    "fk_bookmark_user_id": "SELECT count(*) AS n FROM bookmark WHERE user_id = %(key)s",
    "fk_bookmark_remark_id": "SELECT count(*) AS n FROM bookmark WHERE remark_id = %(key)s",
    "fk_remark_like_user_id": "SELECT count(*) AS n FROM remark_like WHERE user_id = %(key)s",
    "fk_remark_like_remark_id": "SELECT count(*) AS n FROM remark_like WHERE remark_id = %(key)s",
}

SUBCLASS_TABLES = ("internal_review", "external_review")

# ON DELETE RESTRICT 被違反時，PostgreSQL 17 以前回報 23503（foreign_key_violation），
# 18 起回報 23001（restrict_violation）。CI 是 17、Neon 是 18，兩者都接受。
RESTRICT_ERRORS = (errors.ForeignKeyViolation, errors.RestrictViolation)


def make_parent_and_child(
    factory: Factory, child: str, column: str, parent: str
) -> tuple[Any, dict[str, Any]]:
    """建立一列父資料與一列參照它的子資料；回傳（父列的鍵, 子列）。"""
    if parent == "remark" and child not in SUBCLASS_TABLES:
        # 其他表參照的是一份完整的評價（已經有子類別列）。
        parent_row = factory.internal_remark()
    else:
        parent_row = factory.insert(parent)
    key = parent_row[PARENT_KEY[parent]]
    return key, factory.insert(child, **{column: key})


@pytest.mark.parametrize(
    ("constraint", "table", "column", "parent"), [case[:4] for case in FK_CASES]
)
def test_foreign_key_rejects_missing_parent(
    factory: Factory, constraint: str, table: str, column: str, parent: str
) -> None:
    missing = "NOPE" if DICTIONARY[table].column(column).type.startswith("varchar") else -1
    with pytest.raises(errors.ForeignKeyViolation) as excinfo:
        factory.insert(table, **{column: missing})
    assert excinfo.value.diag.constraint_name == constraint


@pytest.mark.parametrize(
    ("constraint", "table", "column", "parent"),
    [case[:4] for case in FK_CASES if case[4] == "restrict"],
)
def test_restrict_blocks_deleting_referenced_parent(
    factory: Factory, db, constraint: str, table: str, column: str, parent: str
) -> None:
    """H-06：被歷史資料參照的列不能硬刪除。"""
    key, _child = make_parent_and_child(factory, table, column, parent)
    with pytest.raises(RESTRICT_ERRORS) as excinfo:
        db.execute(DELETE_PARENT[parent], {"key": key})
    assert excinfo.value.diag.constraint_name == constraint


@pytest.mark.parametrize(
    ("constraint", "table", "column", "parent"),
    [case[:4] for case in FK_CASES if case[4] == "cascade"],
)
def test_cascade_deletes_dependent_rows(
    factory: Factory, db, constraint: str, table: str, column: str, parent: str
) -> None:
    key, _child = make_parent_and_child(factory, table, column, parent)
    assert db.execute(COUNT_CHILDREN[constraint], {"key": key}).fetchone()["n"] == 1
    deleted = db.execute(DELETE_PARENT[parent], {"key": key})
    assert deleted.rowcount == 1
    assert db.execute(COUNT_CHILDREN[constraint], {"key": key}).fetchone()["n"] == 0


def test_set_null_clears_instructor_department(factory: Factory, db) -> None:
    department = factory.insert("department")
    instructor = factory.insert("instructor", dept_code=department["dept_code"])
    db.execute(DELETE_PARENT["department"], {"key": department["dept_code"]})
    row = db.execute(
        "SELECT dept_code FROM instructor WHERE instructor_id = %(id)s",
        {"id": instructor["instructor_id"]},
    ).fetchone()
    assert row == {"dept_code": None}


def test_every_foreign_key_has_a_negative_test(
    schema_catalog: dict[str, list[dict[str, Any]]],
) -> None:
    codes = {"c": "cascade", "r": "restrict", "n": "set null"}
    actual = {
        (c["name"], c["table_name"], c["columns"][0], c["ref_table"], codes[c["on_delete"]])
        for c in schema_catalog["constraints"]
        if c["type"] == "f"
    }
    assert actual == set(FK_CASES)
    assert set(COUNT_CHILDREN) == {case[0] for case in FK_CASES if case[4] == "cascade"}


def test_on_update_cascade_follows_natural_key(factory: Factory, db) -> None:
    """ON UPDATE CASCADE：主檔的自然鍵改變時，參照它的列跟著改。"""
    department = factory.insert("department")
    course = factory.insert("course", dept_code=department["dept_code"])
    instructor = factory.insert("instructor", dept_code=department["dept_code"])
    db.execute(
        "UPDATE department SET dept_code = %(new)s WHERE dept_code = %(old)s",
        {"new": "RENAMED", "old": department["dept_code"]},
    )
    assert db.execute(
        "SELECT dept_code FROM course WHERE course_code = %(code)s",
        {"code": course["course_code"]},
    ).fetchone() == {"dept_code": "RENAMED"}
    assert db.execute(
        "SELECT dept_code FROM instructor WHERE instructor_id = %(id)s",
        {"id": instructor["instructor_id"]},
    ).fetchone() == {"dept_code": "RENAMED"}


def test_on_update_cascade_follows_course_code(factory: Factory, db) -> None:
    """課號改變時，併入關係、課程學期與班次都跟著改（班次經由 COURSE_TERM 連鎖）。"""
    target = factory.insert("course")
    source = factory.insert("course", merged_into=target["course_code"])
    offering = factory.insert("course_offering", course_code=target["course_code"])
    db.execute(
        "UPDATE course SET course_code = %(new)s WHERE course_code = %(old)s",
        {"new": "NEWCODE", "old": target["course_code"]},
    )
    assert db.execute(
        "SELECT merged_into FROM course WHERE course_code = %(code)s",
        {"code": source["course_code"]},
    ).fetchone() == {"merged_into": "NEWCODE"}
    assert db.execute(
        "SELECT count(*) AS n FROM course_term WHERE course_code = 'NEWCODE'"
    ).fetchone() == {"n": 1}
    assert db.execute(
        "SELECT course_code FROM course_offering WHERE offering_id = %(id)s",
        {"id": offering["offering_id"]},
    ).fetchone() == {"course_code": "NEWCODE"}


def test_on_update_cascade_moves_offerings_with_their_course_term(factory: Factory, db) -> None:
    """W-23：把課程學期改到目標課號，班次經由外鍵的 On Update Cascade 一起改掛。"""
    source = factory.insert("course")
    target = factory.insert("course")
    offering = factory.insert("course_offering", course_code=source["course_code"])
    db.execute(
        "UPDATE course_term SET course_code = %(target)s WHERE course_code = %(source)s",
        {"target": target["course_code"], "source": source["course_code"]},
    )
    assert db.execute(
        "SELECT course_code FROM course_offering WHERE offering_id = %(id)s",
        {"id": offering["offering_id"]},
    ).fetchone() == {"course_code": target["course_code"]}


def test_offering_term_must_exist_for_the_same_course(factory: Factory, db) -> None:
    """班次的學期必須是該課已有的課程學期，課程本身存在也不行（3.0.4 P4-3）。"""
    term = factory.insert("course_term", academic_year=115, term=1)
    with pytest.raises(errors.ForeignKeyViolation) as excinfo:
        db.execute(
            """
            INSERT INTO course_offering
                (course_code, academic_year, term, serial_no, class_code,
                 schedule_text, location_text, status)
            VALUES (%(code)s, 115, 2, 'NOTERM', NULL, NULL, NULL, 'Active')
            """,
            {"code": term["course_code"]},
        )
    assert excinfo.value.diag.constraint_name == "fk_course_offering_course_term"


# ---------------------------------------------------------------------------
# CHECK
# ---------------------------------------------------------------------------

ALL_PCT_NULL = {column: None for column in PCT_COLUMNS}

# （約束, 表, 不合法的欄位值）。同一個約束可以有多個案例（例如上下界各一個）。
CHECK_CASES: list[tuple[str, str, dict[str, Any]]] = [
    ("ck_app_user_account_status", "app_user", {"account_status": "Banned"}),
    ("ck_app_user_account_status", "app_user", {"account_status": "active"}),
    ("ck_department_status", "department", {"status": "Cancelled"}),
    ("ck_instructor_status", "instructor", {"status": "Suspended"}),
    # 3.0.4 P4-7：值域改為 ≥ 0，0 學分是合法的值（下界另有接受測試）。
    ("ck_course_credits", "course", {"credits": -1}),
    ("ck_course_merged_into", "course", {"course_code": "SELF01", "merged_into": "SELF01"}),
    ("ck_course_status", "course", {"status": "Cancelled"}),
    ("ck_course_term_term", "course_term", {"term": 0}),
    ("ck_course_term_term", "course_term", {"term": 4}),
    ("ck_course_offering_term", "course_offering", {"term": 0}),
    ("ck_course_offering_term", "course_offering", {"term": 4}),
    ("ck_course_offering_status", "course_offering", {"status": "Deleted"}),
    ("ck_remark_quality_score", "remark", {"quality_score": 0}),
    ("ck_remark_quality_score", "remark", {"quality_score": 6}),
    ("ck_remark_coolness_score", "remark", {"coolness_score": 0}),
    ("ck_remark_coolness_score", "remark", {"coolness_score": 6}),
    ("ck_remark_sweetness_score", "remark", {"sweetness_score": 0}),
    ("ck_remark_sweetness_score", "remark", {"sweetness_score": 6}),
    ("ck_remark_substance_score", "remark", {"substance_score": 0}),
    ("ck_remark_substance_score", "remark", {"substance_score": 6}),
    ("ck_remark_score_source", "remark", {"score_source": "System"}),
    ("ck_remark_status", "remark", {"status": "Visible"}),
    ("ck_remark_like_count", "remark", {"like_count": -1}),
    ("ck_external_article_platform", "external_article", {"platform": "Facebook"}),
    ("ck_external_article_status", "external_article", {"status": "Deleted"}),
    ("ck_comment_status", "comment", {"status": "Published"}),
    # R-10：留言的動作不屬於 MODERATION_LOG，評價的動作也不屬於 COMMENT_MODERATION_LOG。
    ("ck_moderation_log_action", "moderation_log", {"action": "HideComment"}),
    ("ck_moderation_log_action", "moderation_log", {"action": "RestoreComment"}),
    ("ck_comment_moderation_log_action", "comment_moderation_log", {"action": "Approve"}),
    ("ck_comment_moderation_log_action", "comment_moderation_log", {"action": "Delete"}),
    ("ck_grade_report_class_size", "grade_report", {"class_size": 0}),
    ("ck_grade_report_class_size", "grade_report", {"class_size": -5}),
    *[
        (f"ck_grade_report_{column}", "grade_report", {column: Decimal(value)})
        for column in PCT_COLUMNS
        for value in ("-0.01", "100.01")
    ],
    ("ck_grade_report_pct_not_all_null", "grade_report", ALL_PCT_NULL),
    (
        "ck_grade_report_pct_sum",
        "grade_report",
        {"pct_a_plus": Decimal("60.00"), "pct_a": Decimal("42.01")},
    ),
    (
        "ck_grade_report_pct_sum",
        "grade_report",
        {column: Decimal("10.21") for column in PCT_COLUMNS},
    ),
    ("ck_grade_report_status", "grade_report", {"status": "Hidden"}),
]


def _case_id(value: Any) -> str | None:
    if isinstance(value, dict):
        return ",".join(f"{k}={v}" for k, v in value.items())[:60]
    return None


@pytest.mark.parametrize(("constraint", "table", "overrides"), CHECK_CASES, ids=_case_id)
def test_check_rejects_out_of_domain_value(
    factory: Factory, constraint: str, table: str, overrides: dict[str, Any]
) -> None:
    with pytest.raises(errors.CheckViolation) as excinfo:
        factory.insert(table, **overrides)
    assert excinfo.value.diag.constraint_name == constraint


def test_every_check_has_a_negative_test(schema_catalog: dict[str, list[dict[str, Any]]]) -> None:
    actual = {
        (c["name"], c["table_name"]) for c in schema_catalog["constraints"] if c["type"] == "c"
    }
    assert actual == {(name, table) for name, table, _overrides in CHECK_CASES}


ENUM_VALUES = [
    (table.name, column.name, value)
    for table in DICTIONARY.values()
    for column in table.columns
    for value in column.enum_values or []
]


@pytest.mark.parametrize(("table", "column", "value"), ENUM_VALUES)
def test_enum_domain_accepts_every_listed_value(
    factory: Factory, table: str, column: str, value: str
) -> None:
    assert factory.insert(table, **{column: value})[column] == value


RANGE_BOUNDS = [
    (table.name, column.name, bound)
    for table in DICTIONARY.values()
    for column in table.columns
    if column.numeric_range is not None
    for bound in column.numeric_range
    if bound is not None
] + [
    (table.name, column.name, value)
    for table in DICTIONARY.values()
    for column in table.columns
    for value in column.numeric_set or []
]


@pytest.mark.parametrize(("table", "column", "value"), RANGE_BOUNDS)
def test_numeric_domain_accepts_boundary_values(
    factory: Factory, table: str, column: str, value: int
) -> None:
    overrides: dict[str, Any] = {column: value}
    if column in PCT_COLUMNS:
        # 只填這一個比例，其他留空，加總才不會超過 102。
        overrides = {**ALL_PCT_NULL, column: value}
    assert factory.insert(table, **overrides)[column] == value


def test_grade_percentages_may_sum_to_exactly_102(factory: Factory) -> None:
    """BR-37：加總上限 102（含），空白比例當作 0。"""
    row = factory.insert("grade_report", pct_a_plus=Decimal("60.00"), pct_a=Decimal("42.00"))
    assert row["pct_a_plus"] + row["pct_a"] == Decimal("102.00")


def test_grade_report_accepts_single_percentage(factory: Factory) -> None:
    """只要有一個比例不是空值就可以（不可「全部」為空）。"""
    row = factory.insert("grade_report", **{**ALL_PCT_NULL, "pct_f": Decimal("0.00")})
    assert row["pct_f"] == Decimal("0.00")


def test_course_may_merge_into_another_course(factory: Factory) -> None:
    target = factory.insert("course")
    source = factory.insert("course", merged_into=target["course_code"])
    assert source["merged_into"] == target["course_code"]


# ---------------------------------------------------------------------------
# 型態的長度與代理鍵
# ---------------------------------------------------------------------------


def test_varchar_length_is_enforced(factory: Factory) -> None:
    with pytest.raises(errors.StringDataRightTruncation):
        factory.insert("app_user", username="x" * 31)


def test_schedule_text_allows_100_characters(factory: Factory) -> None:
    """3.0.4 P4-8：上課時間放寬為 varchar(100)。"""
    row = factory.insert("course_offering", schedule_text="一" * 100)
    assert len(row["schedule_text"]) == 100
    with pytest.raises(errors.StringDataRightTruncation):
        factory.insert("course_offering", schedule_text="一" * 101)


def test_decimal_precision_is_enforced(factory: Factory) -> None:
    with pytest.raises(errors.NumericValueOutOfRange):
        factory.insert("grade_report", pct_a_plus=Decimal("1000.00"))


def test_identity_generates_surrogate_key(db: psycopg.Connection) -> None:
    """不給代理鍵時由資料庫產生。"""
    row = db.execute(
        """
        INSERT INTO app_user (username, email, password_hash, account_status, created_at)
        VALUES ('identity_probe', 'identity_probe@example.test', '!', 'Active', now())
        RETURNING user_id
        """
    ).fetchone()
    assert isinstance(row["user_id"], int)
    assert row["user_id"] > 0
