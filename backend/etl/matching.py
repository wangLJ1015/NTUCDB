"""PTT 評價文 → (學期, 教師, 課名)，再對應到台大課程網的班次（藍圖 P4 的三種情況）。

| 情況 | 處理 |
|---|---|
| 1 課名、教師、學期都對得上（唯一班次） | 回填該歷史班次（含課程與教師），建立站外評價 |
| 2 對到課程與教師，但文章沒寫學期（或該學期有多個班次，無法確定是哪一班） | 只存文章，由 Admin 指定班次 |
| 3 學校資料完全查不到 | 只存文章連結與標題，不建評價；不得自編流水號 |

多課文章（BR-28）不論對不對得上都只存文章，等 Admin 依文中提到的班次逐一建立。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from etl.nol import NolOffering

CASE_MATCHED = 1
CASE_NO_SEMESTER = 2
CASE_NOT_FOUND = 3

_SEMESTER_RE = re.compile(
    r"(?<!\d)(\d{2,3})\s*(?:學年度?)?\s*(?:[-－‐–—_./\s]\s*|第\s*)?([123一二三上下暑])\s*(?:學期)?(?!\d)"
)
_TITLE_RE = re.compile(r"^\s*(?:Re:\s*)?\[\s*評價\s*\]\s*(.*)$", re.I)
_BRACKETS_RE = re.compile(r"[\[\]()（）【】<>《》「」『』]")
_MULTI_SEP_RE = re.compile(r"\s*(?:[、&＆+＋/／]|\s和\s|\s與\s|\s及\s)\s*")
_MASK_CHARS = "○〇ＯOＸX＊*◯●□"
_TEMPLATE_SEMESTER = "哪一學年度修課"
_TEMPLATE_TEACHER = "授課教師"


@dataclass
class ArticleMeta:
    semester: str | None  # 例：114-2
    teacher: str | None
    course_name: str | None
    multi_course: bool = False
    notes: list[str] = field(default_factory=list)


def normalize_semester(year: str, term: str) -> str | None:
    term_no = {"上": "1", "下": "2", "暑": "3", "一": "1", "二": "2", "三": "3"}.get(term, term)
    y = int(year)
    if not 80 <= y <= 130 or term_no not in {"1", "2", "3"}:
        return None
    return f"{y}-{term_no}"


def find_semester(text: str) -> str | None:
    for year, term in _SEMESTER_RE.findall(text):
        semester = normalize_semester(year, term)
        if semester:
            return semester
    return None


def _template_value(body: str, header: str) -> str | None:
    """範本「標題行」之後第一個非空白行。"""
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if header in line:
            for following in lines[index + 1 : index + 6]:
                value = following.strip()
                if value:
                    return value
    return None


def normalize_name(text: str) -> str:
    """比對課名用：全形轉半形、去空白與標點、羅馬數字轉阿拉伯數字、小寫。"""
    text = unicodedata.normalize("NFKC", text)
    roman = {"Ⅰ": "1", "Ⅱ": "2", "Ⅲ": "3", "Ⅳ": "4", "I": "1", "II": "2", "III": "3"}
    for key in ("Ⅳ", "Ⅲ", "Ⅱ", "Ⅰ"):
        text = text.replace(key, roman[key])
    text = re.sub(r"[\s\-‐–—_.,，、:：;；!！?？'\"“”‘’()（）\[\]【】《》<>「」『』]", "", text)
    return text.lower()


def parse_meta(title: str, body: str) -> ArticleMeta:
    match = _TITLE_RE.match(title)
    rest = match.group(1) if match else title
    semester = find_semester(rest)
    notes: list[str] = []
    rest_wo_sem = _SEMESTER_RE.sub(" ", rest, count=1) if semester else rest
    rest_wo_sem = _BRACKETS_RE.sub(" ", rest_wo_sem).strip()
    tokens = [t for t in re.split(r"\s+", rest_wo_sem) if t]

    body_semester_text = _template_value(body, _TEMPLATE_SEMESTER)
    body_teacher = _template_value(body, _TEMPLATE_TEACHER)
    if semester is None and body_semester_text:
        semester = find_semester(body_semester_text)
        if semester:
            notes.append("學期取自內文")

    teacher: str | None = None
    course_name: str | None = None
    if len(tokens) >= 2:
        teacher, course_name = tokens[0], " ".join(tokens[1:])
    elif len(tokens) == 1:
        course_name = tokens[0]
    if body_teacher and (teacher is None or len(teacher) > 6):
        teacher = re.split(r"[\s(（]", body_teacher.strip())[0] or teacher
        notes.append("教師取自內文")

    multi = False
    if course_name and _MULTI_SEP_RE.search(course_name):
        multi = True
    if body.count(_TEMPLATE_SEMESTER) > 1:
        multi = True
    return ArticleMeta(semester, teacher, course_name, multi, notes)


def teacher_matches(pattern: str, name: str) -> bool:
    """PTT 上的教師姓名可能有遮字（王○明），遮住的字當成任意一個字。"""
    pattern = unicodedata.normalize("NFKC", pattern.strip())
    name = unicodedata.normalize("NFKC", name.strip())
    if pattern == name:
        return True
    if any(ch in pattern for ch in _MASK_CHARS) and len(pattern) == len(name):
        return all(p == n or p in _MASK_CHARS for p, n in zip(pattern, name, strict=True))
    return False


def course_matches(query: str, official: str) -> bool:
    q, o = normalize_name(query), normalize_name(official)
    if not q or not o:
        return False
    return q == o or (len(q) >= 2 and (q in o or o in q))


@dataclass
class MatchResult:
    case: int
    offering: NolOffering | None = None
    detail: str = ""


def _candidates(
    offerings: Iterable[NolOffering], meta: ArticleMeta, *, require_teacher: bool
) -> list[NolOffering]:
    result = []
    for off in offerings:
        if meta.course_name and not course_matches(meta.course_name, off.course_name):
            continue
        if require_teacher and not any(
            teacher_matches(meta.teacher or "", t.name) for t in off.teachers
        ):
            continue
        result.append(off)
    return result


def match_article(
    meta: ArticleMeta,
    *,
    by_teacher: Callable[[str, str], list[NolOffering]],
    by_course: Callable[[str, str], list[NolOffering]],
    fallback_semesters: list[str],
) -> MatchResult:
    """依文章的學期、教師、課名在課程網查班次。

    `by_teacher(semester, teacher)` 與 `by_course(semester, course_name)` 回傳該學期的班次；
    `fallback_semesters` 是沒寫學期時用來確認「課程與教師存在」的學期範圍。
    """
    if not meta.course_name or not meta.teacher:
        return MatchResult(CASE_NOT_FOUND, detail="標題缺少教師或課名")

    def lookup(semester: str) -> list[NolOffering]:
        masked = any(ch in meta.teacher for ch in _MASK_CHARS)
        pool = by_course(semester, meta.course_name) if masked else by_teacher(semester, meta.teacher)
        return _candidates(pool, meta, require_teacher=True)

    if meta.semester:
        found = lookup(meta.semester)
        if len(found) == 1:
            return MatchResult(CASE_MATCHED, found[0])
        if len(found) > 1:
            return MatchResult(CASE_NO_SEMESTER, detail=f"{meta.semester} 有 {len(found)} 個班次")
        # 該學期查不到時，看其他學期是否有這門課與教師（例如學期寫錯）。
        for semester in fallback_semesters:
            if semester != meta.semester and lookup(semester):
                return MatchResult(CASE_NO_SEMESTER, detail=f"{meta.semester} 查不到，{semester} 有")
        return MatchResult(CASE_NOT_FOUND, detail=f"{meta.semester} 查不到課程與教師")

    for semester in fallback_semesters:
        if lookup(semester):
            return MatchResult(CASE_NO_SEMESTER, detail=f"沒寫學期；{semester} 有這門課與教師")
    return MatchResult(CASE_NOT_FOUND, detail="沒寫學期，近年也查不到")
