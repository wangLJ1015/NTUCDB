"""Dcard 文章附的成績表單統計 → GRADE_REPORT（藍圖 3.0.7 P4-16、P4-17）。

來源是 Dcard 文章〈台大歷年課程評價&成績比例 表單/統計結果 統整〉附的三份表單統計
（106–110、111、112–113 學年），CSV 放在 `data/grades/`（不進版控）。十個等第的比例全部用
表單的數字，`class_size` 為 NULL。依 BR-35、BR-47 由這裡匯入，後臺不提供匯入介面。

每一列的處理：

1. 解析。單純的格式差異（`11.43%%`、全形的 `％`、沒有 `%`）照常解析；格式無法解析的
   （例如「和A總計8.23%」、學期寫成 `112`）、比例全空或加總超過 102、學期不存在或尚未結束、
   送出時間早於學期結束的（沒有表單時間的以 `UNDATED_AT` 比較），不匯入、只記筆數。
2. 對應班次：沿用 `matching.py` 對應文章的規則（課名、教師、學期），表單有填班次時再以分班
   代碼縮小範圍，最後要恰好一個班次才匯入（`grade_report` 必須參照班次）。需要時依 D-06 從
   課程網回填該歷史班次（含課程、課程學期與教師），匯入規則與文章的回填相同（P4-5～P4-11）。
3. 重複：同一班次、十個比例都相同的多筆視為同一份，只留最早的一筆；資料庫已有同班次、同比例的
   成績時也略過（所以可以重跑）。比例不同的分開成為多份（BR-39）。
4. 投稿者與時間：表單時間早於網站開放（`SITE_OPEN`）或沒有時間的，投稿者是 `system`
   （BR-47），`submitted_at` 用表單時間，沒有時間的用開放前的固定時間 `UNDATED_AT`。表單時間在
   網站開放之後的，投稿者是當時已註冊的合成使用者（Active），`submitted_at` 用表單時間。
5. 狀態（BR-38、state_machines.md G1a～G3）：依送出時間排序，送出時該班次還沒有 Published 的
   直接公開；其餘為待審，由 Admin 以固定比例審核（`PENDING_SHARE` 留在 Pending、
   `APPROVE_SHARE` 核准、其餘退回）。審核時間在網站開放之後且不早於送出時間，審核者不是投稿者
   （R-13）。

不產生合成資料的模式（`synthetic=False`，`etl.py grades --no-synthetic`；藍圖 3.0.40，給不含
合成資料的 `public` branch）只改第 4、5 點：投稿者一律是 `system`，`submitted_at` 照舊；每個
班次依送出時間的第一份照 BR-38 直接公開（沒有審核者），其餘留在 Pending，不產生審核者、審核
時間與退回，也不用到合成使用者與 Admin。其餘步驟（解析、對應、重複）兩種模式相同。

整個步驟在一個交易中寫入：回填班次 → 以 `FOR NO KEY UPDATE` 鎖住班次並確認為 Active（AL-05、
BR-59，T-03 的鎖）→ 讀取該班次已有的成績（重複與 Published 的判斷）→ 新增成績。
"""

from __future__ import annotations

import csv
import random
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

import psycopg

from etl.courses import exclusion_reason, load_plan, plan_offerings
from etl.matching import ArticleMeta, find_candidates
from etl.nol import NolOffering
from etl.synthetic import SITE_OPEN, USER_PREFIX, term_end

SEED = 20261120
UNDATED_AT = SITE_OPEN - timedelta(days=1)  # 沒有表單時間的列（106–110 那份）的送出時間
PENDING_SHARE = 0.4
APPROVE_SHARE = 0.4  # 其餘（約 20%）退回
TAIPEI = timedelta(hours=8)

PCT_COLUMNS = (
    "pct_a_plus", "pct_a", "pct_a_minus", "pct_b_plus", "pct_b",
    "pct_b_minus", "pct_c_plus", "pct_c", "pct_c_minus", "pct_f",
)  # fmt: skip

# 不匯入的原因（依序判斷，每列只算第一個符合的原因）
SKIP_FORMAT = "格式無法解析"
SKIP_PERCENT = "比例全空或加總超過 102"
SKIP_SEMESTER = "學期不存在或尚未結束"
SKIP_EARLY = "送出時間早於學期結束"
SKIP_NOT_FOUND = "對不上唯一班次：課程網查不到這位教師開的這門課"
SKIP_AMBIGUOUS = "對不上唯一班次：該學期有多個班次"
SKIP_CLASS = "對不上唯一班次：分班代碼對不上"
SKIP_NO_TEACHER = "對不上唯一班次：缺少教師或課名"
SKIP_CANCELLED = "班次已停開（BR-59）"
SKIP_BACKFILL = "無法回填："  # 後接 courses.py 的排除原因
SKIP_DUPLICATE = "重複：同班次、十個比例都相同（只留最早的一筆）"
SKIP_EXISTING = "資料庫已有同班次、同比例的成績，略過"

SKIP_ORDER = (
    SKIP_FORMAT, SKIP_PERCENT, SKIP_SEMESTER, SKIP_EARLY, SKIP_NO_TEACHER, SKIP_NOT_FOUND,
    SKIP_AMBIGUOUS, SKIP_CLASS, SKIP_CANCELLED, SKIP_DUPLICATE, SKIP_EXISTING,
)  # fmt: skip


class ParseError(ValueError):
    pass


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


@dataclass
class FormRow:
    source: str  # 檔名
    line: int  # 資料列的序號（從 1 開始，不含標題列）
    form_time: datetime | None  # 表單時間（UTC）；106–110 那份沒有
    course_name: str
    teachers: list[str]
    class_code: str | None
    semester: str | None  # 例：111-1
    pcts: tuple[Decimal | None, ...] = ()
    skip: str | None = None
    detail: str = ""

    @property
    def submitted_at(self) -> datetime:
        return self.form_time or UNDATED_AT


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


_TIME_RE = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})\s*(上午|下午)\s*(\d{1,2}):(\d{2}):(\d{2})$")


def parse_form_time(text: str) -> datetime:
    """Google 表單的時間戳記（台北時間）：`2024/1/15 下午 9:10:45` → UTC。"""
    match = _TIME_RE.match(_clean(text))
    if not match:
        raise ParseError(f"時間戳記：{text!r}")
    year, month, day, half, hour, minute, second = match.groups()
    h = int(hour) % 12 + (12 if half == "下午" else 0)
    local = datetime(int(year), int(month), int(day), h, int(minute), int(second))
    return (local - TAIPEI).replace(tzinfo=UTC)


_SEMESTER_RE = re.compile(r"^(\d{3})-?(\d)$")


def parse_semester(text: str) -> tuple[int, int]:
    """`1111`、`111-1` → (111, 1)。學期碼不是 1～3 的仍回傳，由呼叫端判為學期不存在。"""
    match = _SEMESTER_RE.match(_clean(text).replace(" ", ""))
    if not match:
        raise ParseError(f"學期：{text!r}")
    return int(match.group(1)), int(match.group(2))


_PCT_RE = re.compile(r"^(\d+(?:\.\d+)?)%*$")


def parse_pct(text: str) -> Decimal | None:
    """`18.37%`、`11.43%%`、`36.76％`、`65` → Decimal（小數兩位）；空白 → None。"""
    value = _clean(text).replace(" ", "")
    if not value:
        return None
    match = _PCT_RE.match(value)
    if not match:
        raise ParseError(f"比例：{text!r}")
    try:
        number = Decimal(match.group(1))
    except InvalidOperation as exc:  # pragma: no cover - 正規式已擋下
        raise ParseError(f"比例：{text!r}") from exc
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


_PAREN_RE = re.compile(r"[(（]([^()（）]*)[)）]")
_CLASS_RE = re.compile(r"^[0-9A-Z]{1,2}$")
_TEACHER_SPLIT_RE = re.compile(r"[、,，/／.．&＆+＋\s]+")
_CJK_RE = re.compile(r"^[一-鿿]+$")


def normalize_class(text: str) -> str | None:
    """分班代碼：`3` → `03`；空白 → None。"""
    value = _clean(text).replace(" ", "").upper()
    if not value:
        return None
    return value.zfill(2) if value.isdigit() and len(value) == 1 else value


def parse_teachers(text: str) -> tuple[list[str], str | None]:
    """教師欄 → (教師姓名, 括號中的分班代碼)。

    106–110 那份把分班代碼寫在教師後的括號裡（`羅聖堡(28)`）；括號裡的其他內容是助教或說明
    （`佘瑞琳（吳美伶助教）`），一律去掉。多位教師以頓號、斜線或空白分隔；姓名中間有空白、
    每段都只有一個字的（`許 輔`）視為同一個姓名。
    """
    value = _clean(text)
    class_code = None
    for inner in _PAREN_RE.findall(value):
        inner = inner.strip().upper()
        if _CLASS_RE.match(inner):
            class_code = normalize_class(inner)
    value = _PAREN_RE.sub(" ", value)
    value = re.sub(r"(?:等?\S*人)?合授$", "", value.strip())
    parts = [p for p in _TEACHER_SPLIT_RE.split(value) if p]
    if len(parts) > 1 and all(_CJK_RE.match(p) for p in parts) and min(map(len, parts)) == 1:
        parts = ["".join(parts)]
    return parts, class_code


@dataclass(frozen=True)
class Layout:
    course: int
    teacher: int
    semester: int
    pct_start: int
    time: int | None
    class_code: int | None


def detect_layout(header: list[str]) -> Layout:
    names = [_clean(h) for h in header]

    def find(*prefixes: str) -> int | None:
        for index, name in enumerate(names):
            if name.startswith(prefixes):
                return index
        return None

    course = find("課程名稱")
    teacher = find("授課教師", "老師")
    semester = find("學期")
    if course is None or teacher is None or semester is None:
        raise ParseError(f"無法辨識的標題列：{names}")
    return Layout(
        course=course,
        teacher=teacher,
        semester=semester,
        pct_start=semester + 1,
        time=find("時間戳記"),
        class_code=find("班次"),
    )


def parse_row(source: str, line: int, cells: list[str], layout: Layout) -> FormRow:
    teachers, paren_class = parse_teachers(cells[layout.teacher])
    class_code = paren_class
    if layout.class_code is not None:
        class_code = normalize_class(cells[layout.class_code]) or paren_class
    row = FormRow(
        source=source,
        line=line,
        form_time=None,
        course_name=_clean(cells[layout.course]),
        teachers=teachers,
        class_code=class_code,
        semester=None,
    )
    try:
        if layout.time is not None:
            row.form_time = parse_form_time(cells[layout.time])
        year, term = parse_semester(cells[layout.semester])
        row.pcts = tuple(parse_pct(cells[layout.pct_start + i]) for i in range(len(PCT_COLUMNS)))
    except ParseError as exc:
        row.skip, row.detail = SKIP_FORMAT, str(exc)
        return row
    row.semester = f"{year}-{term}"
    values = [p for p in row.pcts if p is not None]
    if not values or sum(values) > 102:
        row.skip = SKIP_PERCENT
        return row
    return row


def read_forms(directory: Path) -> list[FormRow]:
    rows: list[FormRow] = []
    for path in sorted(directory.glob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            layout = detect_layout(next(reader))
            for line, cells in enumerate(reader, start=1):
                if not any(c.strip() for c in cells):
                    continue
                cells = cells + [""] * (layout.pct_start + len(PCT_COLUMNS) - len(cells))
                rows.append(parse_row(path.name, line, cells, layout))
    return rows


def check_semester(row: FormRow, as_of: datetime) -> None:
    """學期不存在（學期碼不是 1～3）或尚未結束；送出時間早於學期結束。

    送出時間是表單時間，沒有表單時間的列用 `UNDATED_AT`（P4-r3 建議 1），所以沒有時間的列
    若是 `UNDATED_AT` 之後才結束的學期，也不匯入。
    """
    if row.skip or row.semester is None:
        return
    year, term = (int(x) for x in row.semester.split("-"))
    if term not in (1, 2, 3) or term_end(year, term) >= as_of:
        row.skip = SKIP_SEMESTER
        return
    if row.submitted_at < term_end(year, term):
        row.skip = SKIP_EARLY


# ---------------------------------------------------------------------------
# 對應班次
# ---------------------------------------------------------------------------


def match_row(
    row: FormRow,
    *,
    by_teacher: Callable[[str, str], list[NolOffering]],
    by_course: Callable[[str, str], list[NolOffering]],
) -> NolOffering | None:
    """恰好一個班次時回傳該班次；否則設定 `row.skip` 並回傳 None。"""
    if not row.course_name or not row.teachers or row.semester is None:
        row.skip = SKIP_NO_TEACHER
        return None
    meta = ArticleMeta(row.semester, "/".join(row.teachers), row.course_name)
    found = find_candidates(meta, row.semester, by_teacher=by_teacher, by_course=by_course)
    if not found:
        row.skip = SKIP_NOT_FOUND
        return None
    if row.class_code is not None:
        narrowed = [off for off in found if off.class_code == row.class_code]
        if not narrowed:
            row.skip = SKIP_CLASS
            row.detail = f"表單 {row.class_code}；課程網 {', '.join(o.class_code for o in found)}"
            return None
        found = narrowed
    if len(found) > 1:
        row.skip = SKIP_AMBIGUOUS
        row.detail = f"{len(found)} 個班次"
        return None
    return found[0]


# ---------------------------------------------------------------------------
# 狀態（BR-38、P4-16）
# ---------------------------------------------------------------------------


@dataclass
class Report:
    row: FormRow
    offering_key: tuple[int, int, str]  # (學年, 學期, 流水號)
    submitter_id: int = 0
    status: str = ""
    reviewer_id: int | None = None
    reviewed_at: datetime | None = None


def assign_statuses(
    reports: list[Report],
    *,
    published_at: dict[tuple[int, int, str], list[datetime]],
    admins: list[tuple[int, int]],
    as_of: datetime,
    rng: random.Random,
    review: bool = True,
) -> None:
    """依送出時間決定狀態：送出時該班次還沒有 Published 的直接公開（G1a），其餘待審（G1b），
    再由 Admin 以固定比例核准（G2）或退回（G3）。

    `published_at` 是資料庫中各班次已公開成績的公開時間（重跑或已有站內投稿時），
    `admins` 是 (admin_id, user_id)。`review=False`（不產生合成資料的模式，藍圖 3.0.40）時
    待審的一律留在 Pending，不審核。
    """
    by_offering: dict[tuple[int, int, str], list[Report]] = defaultdict(list)
    for report in reports:
        by_offering[report.offering_key].append(report)
    for key in sorted(by_offering):
        published = list(published_at.get(key, []))
        for report in sorted(by_offering[key], key=lambda r: (r.row.submitted_at, r.row.line)):
            submitted = report.row.submitted_at
            if not any(t <= submitted for t in published):
                report.status = "Published"
                published.append(submitted)
                continue
            if not review:
                report.status = "Pending"
                continue
            roll = rng.random()
            if roll < PENDING_SHARE:
                report.status = "Pending"
                continue
            report.status = "Published" if roll < PENDING_SHARE + APPROVE_SHARE else "Rejected"
            report.reviewer_id = rng.choice([a for a, u in admins if u != report.submitter_id])
            start = max(submitted, SITE_OPEN)
            report.reviewed_at = max(start, min(start + timedelta(hours=rng.uniform(2, 96)), as_of))
            if report.status == "Published":
                published.append(report.reviewed_at)


# ---------------------------------------------------------------------------
# 寫入
# ---------------------------------------------------------------------------

SYSTEM_USER = "SELECT user_id FROM app_user WHERE username = 'system'"

SYNTHETIC_USERS = """
    SELECT user_id, created_at FROM app_user
    WHERE username LIKE %(prefix)s AND account_status = 'Active'
    ORDER BY created_at, user_id"""

ADMINS = "SELECT admin_id, user_id FROM admin ORDER BY admin_id"

OFFERING_KEYS = """
    SELECT academic_year, term, serial_no, offering_id FROM course_offering
    WHERE (academic_year, term, serial_no) IN (
        SELECT * FROM unnest(%(years)s::smallint[], %(terms)s::smallint[], %(serials)s::varchar[])
    )"""

# AL-05：鎖住班次列，同一班次的投稿依序執行（T-03），並確認班次為 Active（BR-59）。
LOCK_OFFERINGS = """
    SELECT offering_id, status FROM course_offering
    WHERE offering_id = ANY(%(ids)s)
    ORDER BY offering_id
    FOR NO KEY UPDATE"""

EXISTING_REPORTS = f"""
    SELECT offering_id, status, submitted_at, reviewed_at, {", ".join(PCT_COLUMNS)}
    FROM grade_report WHERE offering_id = ANY(%(ids)s)"""

INSERT_REPORT = f"""
    INSERT INTO grade_report
        (class_size, {", ".join(PCT_COLUMNS)}, offering_id, submitter_id, reviewer_id,
         status, submitted_at, reviewed_at)
    VALUES (NULL, {", ".join(f"%({c})s" for c in PCT_COLUMNS)}, %(offering_id)s,
            %(submitter_id)s, %(reviewer_id)s, %(status)s, %(submitted_at)s, %(reviewed_at)s)"""


@dataclass
class GradeResult:
    source_rows: Counter = field(default_factory=Counter)  # 檔名 → 列數
    skipped: Counter = field(default_factory=Counter)  # 原因 → 列數
    inserted: int = 0
    status: Counter = field(default_factory=Counter)
    submitter: Counter = field(default_factory=Counter)  # system / 合成使用者
    status_by_submitter: Counter = field(default_factory=Counter)
    new_offerings: int = 0
    new_courses: int = 0
    new_terms: int = 0
    new_instructors: int = 0
    term_name_conflicts: int = 0
    offerings: int = 0  # 有匯入成績的班次數
    by_semester: Counter = field(default_factory=Counter)
    rows: list[FormRow] = field(default_factory=list)


def _offering_key(off: NolOffering) -> tuple[int, int, str]:
    return off.academic_year, off.term, off.serial_no


def import_grades(
    conn: psycopg.Connection,
    rows: Iterable[FormRow],
    *,
    by_teacher: Callable[[str, str], list[NolOffering]],
    by_course: Callable[[str, str], list[NolOffering]],
    departments: dict[str, str],
    programs: dict[str, str] | None = None,
    as_of: datetime,
    seed: int = SEED,
    synthetic: bool = True,
) -> GradeResult:
    """在目前的交易中寫入；呼叫端負責提交。

    `synthetic=False` 是不產生合成資料的模式（藍圖 3.0.40）：投稿者一律是 `system`，
    第一份直接公開、其餘留在 Pending。
    """
    rng = random.Random(seed)
    result = GradeResult(rows=list(rows))
    for row in result.rows:
        result.source_rows[row.source] += 1
        check_semester(row, as_of)

    # ---- 對應班次 ----------------------------------------------------------
    matched: dict[int, NolOffering] = {}
    for index, row in enumerate(result.rows):
        if row.skip is None:
            off = match_row(row, by_teacher=by_teacher, by_course=by_course)
            if off is not None:
                matched[index] = off

    # 依匯入規則無法回填的班次（P4-5～P4-11，與文章的回填相同）
    for index, off in list(matched.items()):
        reason = exclusion_reason(off, departments, programs)
        if reason is not None:
            row = result.rows[index]
            row.skip = SKIP_BACKFILL + reason
            del matched[index]

    # 同班次、同比例只留最早的一筆
    seen: dict[tuple, int] = {}
    for index in sorted(matched, key=lambda i: (result.rows[i].submitted_at, i)):
        key = (_offering_key(matched[index]), result.rows[index].pcts)
        if key in seen:
            result.rows[index].skip = SKIP_DUPLICATE
            del matched[index]
        else:
            seen[key] = index

    # ---- 回填班次（新的學期在前，新課程取較新的課名）-------------------------
    unique = {_offering_key(off): off for off in matched.values()}
    ordered = sorted(unique.values(), key=lambda o: (-o.academic_year, -o.term, o.serial_no))
    plan = plan_offerings(ordered, departments, programs=programs)
    loaded = load_plan(conn, plan)
    result.new_offerings = loaded.new_offerings
    result.new_courses = loaded.new_courses
    result.new_terms = loaded.new_terms
    result.new_instructors = loaded.new_instructors
    result.term_name_conflicts = len(plan.term_name_conflicts) + len(loaded.term_name_conflicts)

    keys = sorted(unique)
    ids = {
        (y, t, s): oid
        for y, t, s, oid in conn.execute(
            OFFERING_KEYS,
            {
                "years": [k[0] for k in keys],
                "terms": [k[1] for k in keys],
                "serials": [k[2] for k in keys],
            },
        )
    }
    status = dict(conn.execute(LOCK_OFFERINGS, {"ids": sorted(ids.values())}).fetchall())
    existing_pcts: set[tuple] = set()
    published_at: dict[tuple[int, int, str], list[datetime]] = defaultdict(list)
    key_of = {oid: key for key, oid in ids.items()}
    for offering_id, st, submitted, reviewed, *pcts in conn.execute(
        EXISTING_REPORTS, {"ids": sorted(ids.values())}
    ):
        key = key_of[offering_id]
        existing_pcts.add((key, tuple(pcts)))
        if st == "Published":
            published_at[key].append(reviewed or submitted)

    reports: list[Report] = []
    for index, off in sorted(matched.items()):
        row = result.rows[index]
        key = _offering_key(off)
        if key not in ids:
            # 課號或識別碼與既有課程衝突、或同課同學期同分班代碼的班次已存在
            row.skip = SKIP_BACKFILL + "課號或識別碼衝突，或同分班代碼的班次已存在"
            continue
        if status[ids[key]] != "Active":
            row.skip = SKIP_CANCELLED
            continue
        if (key, row.pcts) in existing_pcts:
            row.skip = SKIP_EXISTING
            continue
        reports.append(Report(row, key))

    # ---- 投稿者 ------------------------------------------------------------
    system_id = conn.execute(SYSTEM_USER).fetchone()[0]
    if not synthetic:
        for report in reports:
            report.submitter_id = system_id
        assign_statuses(
            reports, published_at=published_at, admins=[], as_of=as_of, rng=rng, review=False
        )
        return _insert(conn, result, reports, ids, system_id)
    users = conn.execute(SYNTHETIC_USERS, {"prefix": USER_PREFIX + "%"}).fetchall()
    joined = [created for _, created in users]
    for report in sorted(reports, key=lambda r: (r.row.submitted_at, r.row.line)):
        when = report.row.form_time
        if when is None or when < SITE_OPEN:
            report.submitter_id = system_id
            continue
        registered = sum(1 for t in joined if t <= when)
        if registered == 0:
            raise RuntimeError(
                f"{report.row.source} 第 {report.row.line} 列（{when}）之前沒有已註冊的合成使用者，"
                "請先執行 synthetic"
            )
        report.submitter_id = users[rng.randrange(registered)][0]

    admins = conn.execute(ADMINS).fetchall()
    if len(admins) < 2:
        raise RuntimeError("至少要有兩位 Admin（種子資料 admin1、admin2）")
    assign_statuses(reports, published_at=published_at, admins=admins, as_of=as_of, rng=rng)
    return _insert(conn, result, reports, ids, system_id)


def _insert(
    conn: psycopg.Connection,
    result: GradeResult,
    reports: list[Report],
    ids: dict[tuple[int, int, str], int],
    system_id: int,
) -> GradeResult:
    params = []
    for report in sorted(reports, key=lambda r: (r.row.submitted_at, r.row.source, r.row.line)):
        row = report.row
        params.append(
            {
                **dict(zip(PCT_COLUMNS, row.pcts, strict=True)),
                "offering_id": ids[report.offering_key],
                "submitter_id": report.submitter_id,
                "reviewer_id": report.reviewer_id,
                "status": report.status,
                "submitted_at": row.submitted_at,
                "reviewed_at": report.reviewed_at,
            }
        )
        kind = "system" if report.submitter_id == system_id else "合成使用者"
        result.status[report.status] += 1
        result.submitter[kind] += 1
        result.status_by_submitter[f"{kind}：{report.status}"] += 1
        result.by_semester[f"{report.offering_key[0]}-{report.offering_key[1]}"] += 1
    with conn.cursor() as cur:
        cur.executemany(INSERT_REPORT, params)
    result.inserted = len(params)
    result.offerings = len({r.offering_key for r in reports})
    for row in result.rows:
        if row.skip:
            result.skipped[row.skip] += 1
    return result


def summary(result: GradeResult) -> dict:
    return {
        "source_rows": dict(result.source_rows),
        "total_rows": sum(result.source_rows.values()),
        "inserted": result.inserted,
        "offerings": result.offerings,
        "skipped": dict(sorted(result.skipped.items(), key=lambda kv: -kv[1])),
        "status": dict(result.status),
        "submitter": dict(result.submitter),
        "status_by_submitter": dict(sorted(result.status_by_submitter.items())),
        "by_semester": dict(sorted(result.by_semester.items())),
        "new_offerings": result.new_offerings,
        "new_courses": result.new_courses,
        "new_course_terms": result.new_terms,
        "new_instructors": result.new_instructors,
        "term_name_conflicts": result.term_name_conflicts,
    }


OUTCOME_COLUMNS = [
    "source", "line", "form_time", "semester", "course_name", "teachers", "class_code",
    "result", "detail",
]  # fmt: skip


def write_outcomes(path: Path, result: GradeResult) -> None:
    """每列的結果（不含比例），寫在 `data/etl/`，不進版控。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(OUTCOME_COLUMNS)
        for row in result.rows:
            writer.writerow(
                [
                    row.source,
                    row.line,
                    row.form_time.isoformat() if row.form_time else "",
                    row.semester or "",
                    row.course_name,
                    "/".join(row.teachers),
                    row.class_code or "",
                    row.skip or "匯入",
                    row.detail,
                ]
            )
