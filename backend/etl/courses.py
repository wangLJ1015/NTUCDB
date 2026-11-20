"""台大課程網的班次 → DEPARTMENT、INSTRUCTOR、COURSE、COURSE_TERM、COURSE_OFFERING。

匯入規則（藍圖 3.0.4）：

* P4-5：課程識別碼第 4 個字元的 `E` 正規化為空白；校際課程（識別碼以 `TA`、`TB` 開頭）不匯入。
* P4-6：教師以（姓名, 所屬系所）去重；所屬系所取學校教師代號前 3 碼加 `0`，共用代號
  `000001` 與對不到系所的設為空。
* P4-7：0 學分的課只匯入全民國防教育軍事訓練（`MilTr*`）與進階英語（`AdvEng*`）。
* P4-9：沒有列出教師的班次不匯入（BR-10）。

匯入規則（藍圖 3.0.5）：

* P4-10：課程的開設系所取識別碼前 3 碼加 `0`。對不到系所的學程等單位，以課程網「各學程」
  頁的單位名稱建立系所列（學院記為「未隸屬學院」）；兩邊都查不到單位名稱時才不匯入。
* P4-11：學分不是整數的課（`credits` 為整數）、課號或識別碼與已匯入的課程衝突的課不匯入。

排除的筆數依原因記在 `SemesterPlan.excluded`，寫進 `docs/report/data_provenance.md`。
同課同學期的另一個班次在課程網的課名不同時，課程學期保留先寫入的課名，差異記在
`term_name_conflicts`（P4-r1 建議 11）。

寫入時可以重跑：已存在的列一律不動（`ON CONFLICT DO NOTHING`），只新增；既有班次的授課
教師也不改（Admin 可能已經修改過）。新增 COURSE_TERM 前先以 `FOR SHARE` 鎖住課程列
（`transactions.md` AL-20、AL-21 的前提：新增課程學期的交易都要先鎖課程）。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import psycopg

from etl.nol import NolOffering

# D-06：完整匯入的學期（目前學期與前一個學期，11/20 改，藍圖 3.0.7 P4-19）。先匯入目前學期，
# 兩個學期都有的課程以目前學期的課名為課程的目前課名。
FULL_SEMESTERS = ("115-1", "114-2")
SHARED_TEACHER_ID = "000001"
ZERO_CREDIT_PREFIXES = ("MilTr", "AdvEng")
CROSS_SCHOOL_PREFIXES = ("TA", "TB")
NO_COLLEGE = "未隸屬學院"

EXCLUDE_CROSS_SCHOOL = "校際課程（TA*、TB*）"
EXCLUDE_NO_TEACHER = "沒有列出教師"
EXCLUDE_ZERO_CREDIT = "0 學分（軍訓與進階英語以外）"
EXCLUDE_FRACTIONAL = "學分不是整數"
EXCLUDE_NO_DEPT = "識別碼對不到系所或學程（課程網查不到單位名稱）"
EXCLUDE_CONFLICT = "課號或識別碼與已匯入的課程衝突"


@dataclass(frozen=True)
class TermNameConflict:
    """同一個課程學期出現兩個課名：保留 `kept`，`ignored` 沒有寫入。"""

    course_code: str
    academic_year: int
    term: int
    kept: str
    ignored: str


def normalize_identifier(identifier: str) -> str:
    """P4-5：`002E50010` → `002 50010`。"""
    identifier = identifier.strip()
    if len(identifier) >= 4 and identifier[3] == "E":
        return identifier[:3] + " " + identifier[4:]
    return identifier


def owner_dept_code(
    identifier: str, departments: dict[str, str], programs: dict[str, str] | None = None
) -> str | None:
    """P4-10：識別碼前 3 碼加 0，先對系所、再對學程；都對不到為空。"""
    code = identifier[:3] + "0"
    return code if code in departments or code in (programs or {}) else None


def teacher_dept_code(source_id: str | None, departments: dict[str, str]) -> str | None:
    """P4-6：教師代號前 3 碼加 0；共用代號與對不到的為空。"""
    if not source_id or source_id == SHARED_TEACHER_ID or len(source_id) < 3:
        return None
    code = source_id[:3] + "0"
    return code if code in departments else None


def college_of(dept_code: str, departments: dict[str, str]) -> str:
    """系所代碼的第一碼加 000 是學院代碼（例：2010 → 2000 理學院）。"""
    college = departments.get(dept_code[0] + "000")
    return college if college else NO_COLLEGE


def parse_credits(text: str) -> int | None:
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if value != value.to_integral_value() or value < 0:
        return None
    return int(value)


@dataclass(frozen=True)
class InstructorKey:
    name: str
    dept_code: str | None


@dataclass
class PlannedOffering:
    course_code: str
    academic_year: int
    term: int
    serial_no: str
    class_code: str | None
    schedule_text: str | None
    location_text: str | None
    instructors: list[InstructorKey]


@dataclass
class SemesterPlan:
    departments: dict[str, tuple[str, str]] = field(default_factory=dict)  # code → (名稱, 學院)
    courses: dict[str, dict] = field(default_factory=dict)  # course_code → 欄位
    terms: dict[tuple[str, int, int], str] = field(default_factory=dict)  # → 當期課名
    offerings: list[PlannedOffering] = field(default_factory=list)
    instructors: set[InstructorKey] = field(default_factory=set)
    excluded: Counter = field(default_factory=Counter)
    source_offerings: int = 0
    term_name_conflicts: list[TermNameConflict] = field(default_factory=list)


def exclusion_reason(
    offering: NolOffering, departments: dict[str, str], programs: dict[str, str] | None = None
) -> str | None:
    if offering.course_identifier.startswith(CROSS_SCHOOL_PREFIXES):
        return EXCLUDE_CROSS_SCHOOL
    if not offering.teachers:
        return EXCLUDE_NO_TEACHER
    credits = parse_credits(offering.credits_text)
    if credits is None:
        return EXCLUDE_FRACTIONAL
    if credits == 0 and not offering.course_code.startswith(ZERO_CREDIT_PREFIXES):
        return EXCLUDE_ZERO_CREDIT
    identifier = normalize_identifier(offering.course_identifier)
    if owner_dept_code(identifier, departments, programs) is None:
        return EXCLUDE_NO_DEPT
    return None


def _clip(text: str, limit: int) -> str | None:
    text = text.strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1] + "…"


def plan_offerings(
    offerings: Iterable[NolOffering],
    departments: dict[str, str],
    plan: SemesterPlan | None = None,
    *,
    programs: dict[str, str] | None = None,
) -> SemesterPlan:
    """把課程網的班次依匯入規則轉成要寫入的列（不碰資料庫）。

    `departments` 是系所查詢頁的系所與學院，`programs` 是「各學程」頁的學程（P4-10）。
    教師的所屬系所只對系所（P4-6），課程的開設系所先對系所、再對學程。
    同一個課號只取第一次看到的課名、學分與系所；識別碼對到兩個課號時，後到的課號整門排除。
    """
    plan = plan or SemesterPlan()
    programs = programs or {}
    identifier_owner = {c["course_identifier"]: code for code, c in plan.courses.items()}

    def add_dept(code: str | None) -> None:
        if not code or code in plan.departments:
            return
        if code in departments:
            plan.departments[code] = (departments[code], college_of(code, departments))
        else:
            plan.departments[code] = (programs[code], NO_COLLEGE)

    for off in offerings:
        plan.source_offerings += 1
        reason = exclusion_reason(off, departments, programs)
        identifier = normalize_identifier(off.course_identifier)
        owner = identifier_owner.get(identifier)
        if reason is None and owner is not None and owner != off.course_code:
            reason = EXCLUDE_CONFLICT
        existing = plan.courses.get(off.course_code)
        if reason is None and existing and existing["course_identifier"] != identifier:
            reason = EXCLUDE_CONFLICT
        if reason is not None:
            plan.excluded[reason] += 1
            continue

        dept = owner_dept_code(identifier, departments, programs)
        assert dept is not None
        add_dept(dept)
        if existing is None:
            plan.courses[off.course_code] = {
                "course_code": off.course_code,
                "course_identifier": identifier,
                "course_name": off.course_name,
                "credits": parse_credits(off.credits_text),
                "dept_code": dept,
            }
            identifier_owner[identifier] = off.course_code
        term_key = (off.course_code, off.academic_year, off.term)
        kept = plan.terms.setdefault(term_key, off.course_name)
        if kept != off.course_name:
            conflict = TermNameConflict(*term_key, kept=kept, ignored=off.course_name)
            if conflict not in plan.term_name_conflicts:
                plan.term_name_conflicts.append(conflict)

        keys = []
        for teacher in off.teachers:
            teacher_dept = teacher_dept_code(teacher.source_id, departments)
            add_dept(teacher_dept)
            key = InstructorKey(teacher.name, teacher_dept)
            if key not in keys:
                keys.append(key)
        plan.instructors.update(keys)
        plan.offerings.append(
            PlannedOffering(
                course_code=off.course_code,
                academic_year=off.academic_year,
                term=off.term,
                serial_no=off.serial_no,
                class_code=off.class_code or None,
                schedule_text=_clip(off.schedule_text, 100),
                location_text=_clip(off.location_text, 50),
                instructors=keys,
            )
        )
    return plan


# ---------------------------------------------------------------------------
# 寫入
# ---------------------------------------------------------------------------

INSERT_DEPARTMENT = """
    INSERT INTO department (dept_code, dept_name, college_name, status)
    VALUES (%(code)s, %(name)s, %(college)s, 'Active')
    ON CONFLICT DO NOTHING"""

INSERT_COURSE = """
    INSERT INTO course
        (course_code, course_identifier, course_name, credits, dept_code,
         merged_into, ai_summary, ai_summary_updated_at, status)
    VALUES (%(course_code)s, %(course_identifier)s, %(course_name)s, %(credits)s,
            %(dept_code)s, NULL, NULL, NULL, 'Active')
    ON CONFLICT DO NOTHING"""

# 新增課程學期前先鎖住課程列（與 W-23 整併的 FOR UPDATE 互斥）。
LOCK_COURSES = """
    SELECT course_code FROM course
    WHERE course_code = ANY(%(codes)s)
    ORDER BY course_code
    FOR SHARE"""

INSERT_COURSE_TERM = """
    INSERT INTO course_term (course_code, academic_year, term, course_name)
    VALUES (%(course_code)s, %(academic_year)s, %(term)s, %(course_name)s)
    ON CONFLICT DO NOTHING"""

EXISTING_TERM_NAMES = """
    SELECT course_code, academic_year, term, course_name
    FROM course_term
    WHERE (course_code, academic_year, term) IN (
        SELECT * FROM unnest(%(codes)s::varchar[], %(years)s::smallint[], %(terms)s::smallint[])
    )"""

EXISTING_SERIALS = """
    SELECT academic_year, term, serial_no, offering_id
    FROM course_offering
    WHERE (academic_year, term) IN (
        SELECT * FROM unnest(%(years)s::smallint[], %(terms)s::smallint[])
    )"""

INSERT_OFFERING = """
    INSERT INTO course_offering
        (course_code, academic_year, term, serial_no, class_code,
         schedule_text, location_text, status)
    VALUES (%(course_code)s, %(academic_year)s, %(term)s, %(serial_no)s, %(class_code)s,
            %(schedule_text)s, %(location_text)s, 'Active')
    ON CONFLICT DO NOTHING"""

EXISTING_INSTRUCTORS = "SELECT instructor_id, instructor_name, dept_code FROM instructor"

INSERT_INSTRUCTOR = """
    INSERT INTO instructor (instructor_name, dept_code, status)
    VALUES (%(name)s, %(dept_code)s, 'Active')
    RETURNING instructor_id"""

INSERT_OFFERING_INSTRUCTOR = """
    INSERT INTO offering_instructor (offering_id, instructor_id)
    VALUES (%(offering_id)s, %(instructor_id)s)
    ON CONFLICT DO NOTHING"""

EXISTING_COURSES = "SELECT course_code, course_identifier FROM course"


@dataclass
class LoadResult:
    new_departments: int = 0
    new_courses: int = 0
    new_terms: int = 0
    new_offerings: int = 0
    new_instructors: int = 0
    offering_ids: dict[tuple[int, int, str], int] = field(default_factory=dict)
    skipped_conflicts: int = 0
    # 資料庫中已有這個課程學期、課名卻不同（保留資料庫中的課名）
    term_name_conflicts: list[TermNameConflict] = field(default_factory=list)


def instructor_index(conn: psycopg.Connection) -> dict[InstructorKey, int]:
    """（姓名, 系所）→ instructor_id；同鍵有多列時取最小的代號。"""
    index: dict[InstructorKey, int] = {}
    for instructor_id, name, dept in conn.execute(EXISTING_INSTRUCTORS).fetchall():
        key = InstructorKey(name, dept)
        if key not in index or instructor_id < index[key]:
            index[key] = instructor_id
    return index


def load_plan(conn: psycopg.Connection, plan: SemesterPlan) -> LoadResult:
    """在目前的交易中寫入；呼叫端負責提交。"""
    result = LoadResult()
    with conn.cursor() as cur:
        before = cur.execute("SELECT count(*) FROM department").fetchone()[0]
        cur.executemany(
            INSERT_DEPARTMENT,
            [
                {"code": code, "name": name, "college": college}
                for code, (name, college) in sorted(plan.departments.items())
            ],
        )
        result.new_departments = (
            cur.execute("SELECT count(*) FROM department").fetchone()[0] - before
        )

        # 課號或識別碼已被別門課使用時（例如 Admin 新增過），這門課與它的班次都略過。
        existing = dict(cur.execute(EXISTING_COURSES).fetchall())
        taken_identifiers = {ident: code for code, ident in existing.items()}
        usable: set[str] = set()
        new_courses = []
        for code, course in plan.courses.items():
            if code in existing:
                if existing[code] == course["course_identifier"]:
                    usable.add(code)
                continue
            if course["course_identifier"] in taken_identifiers:
                continue
            new_courses.append(course)
            usable.add(code)
        cur.executemany(INSERT_COURSE, new_courses)
        result.new_courses = len(new_courses)

        codes = sorted(usable)
        cur.execute(LOCK_COURSES, {"codes": codes})
        terms = [
            {"course_code": c, "academic_year": y, "term": t, "course_name": name}
            for (c, y, t), name in sorted(plan.terms.items())
            if c in usable
        ]
        stored = {
            (c, y, t): name
            for c, y, t, name in cur.execute(
                EXISTING_TERM_NAMES,
                {
                    "codes": [r["course_code"] for r in terms],
                    "years": [r["academic_year"] for r in terms],
                    "terms": [r["term"] for r in terms],
                },
            )
        }
        for r in terms:
            key = (r["course_code"], r["academic_year"], r["term"])
            if key in stored and stored[key] != r["course_name"]:
                result.term_name_conflicts.append(
                    TermNameConflict(*key, kept=stored[key], ignored=r["course_name"])
                )
        before = cur.execute("SELECT count(*) FROM course_term").fetchone()[0]
        cur.executemany(INSERT_COURSE_TERM, terms)
        result.new_terms = cur.execute("SELECT count(*) FROM course_term").fetchone()[0] - before

        semesters = sorted({(o.academic_year, o.term) for o in plan.offerings})
        params = {"years": [y for y, _ in semesters], "terms": [t for _, t in semesters]}
        known = {(y, t, s): oid for y, t, s, oid in cur.execute(EXISTING_SERIALS, params)}
        fresh = [
            o
            for o in plan.offerings
            if o.course_code in usable and (o.academic_year, o.term, o.serial_no) not in known
        ]
        result.skipped_conflicts = sum(1 for o in plan.offerings if o.course_code not in usable)
        cur.executemany(
            INSERT_OFFERING,
            [
                {
                    "course_code": o.course_code,
                    "academic_year": o.academic_year,
                    "term": o.term,
                    "serial_no": o.serial_no,
                    "class_code": o.class_code,
                    "schedule_text": o.schedule_text,
                    "location_text": o.location_text,
                }
                for o in fresh
            ],
        )
        after = {(y, t, s): oid for y, t, s, oid in cur.execute(EXISTING_SERIALS, params)}
        inserted = {key: oid for key, oid in after.items() if key not in known}
        result.new_offerings = len(inserted)
        result.offering_ids = after

        index = instructor_index(conn)
        links = []
        for o in fresh:
            offering_id = inserted.get((o.academic_year, o.term, o.serial_no))
            if offering_id is None:
                continue  # 同課同學期同分班代碼已存在（Unique），不建立
            for key in o.instructors:
                if key not in index:
                    row = cur.execute(
                        INSERT_INSTRUCTOR, {"name": key.name, "dept_code": key.dept_code}
                    ).fetchone()
                    index[key] = row[0]
                    result.new_instructors += 1
                links.append({"offering_id": offering_id, "instructor_id": index[key]})
        cur.executemany(INSERT_OFFERING_INSTRUCTOR, links)
    return result
