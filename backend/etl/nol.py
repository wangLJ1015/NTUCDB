"""台大課程網（nol.ntu.edu.tw）的查詢與解析。

只用公開的「快速查詢」結果頁（該站沒有 robots.txt；course.ntu.edu.tw 的 robots.txt 禁止
/api/，所以不用它）。結果頁是公開的課程資料，快取在 `data/cache/nol/`（不進版控），
重跑時不必再抓。

同一個班次對每個授課對象各列一次，所以解析出來的列要依流水號合併（`group_offerings`）。
"""

from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, quote

from etl.fetch import Fetcher

BASE_URL = "https://nol.ntu.edu.tw/nol/coursesearch/search_result.php"
DEPT_PAGE_URL = "https://nol.ntu.edu.tw/nol/coursesearch/search_for_02_dpt.php"
PROGRAM_PAGE_URL = "https://nol.ntu.edu.tw/nol/coursesearch/search_for_05_ec.php"  # 各學程
PAGE_SIZE = 150  # 結果頁每頁最多 150 列

CSTYPE_COURSE_NAME = "1"
CSTYPE_TEACHER = "2"

_ROW_RE = re.compile(r'<tr align="center">(.*?)</tr>', re.S | re.I)
_CELL_RE = re.compile(r"<td[^>]*>(.*?)(?=<td[^>]*>|$)", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_TOTAL_RE = re.compile(r"共查詢到\s*(?:<[^>]+>\s*)*(\d+)")
_TEACHER_LINK_RE = re.compile(r'teacher\.php\?[^"\']*td=([0-9A-Za-z]+)[^>]*>([^<]*)<', re.I)
_PRINT_LINK_RE = re.compile(r'print_table\.php\?([^"\']+)"', re.I)
# 節次是 0～10 與 A～D；10 是兩個字元，要放在單一字元之前比對。
_SLOT_RE = re.compile(r"([一二三四五六日])\s*((?:10|[0-9A-D])(?:\s*,\s*(?:10|[0-9A-D]))*)")
_ROOM_RE = re.compile(r"\(([^()]+)\)")
_WEEKS_RE = re.compile(r"第\s*([0-9,\s\-]+?)\s*週")
# 選項文字是「代碼 名稱」；學程頁的代碼與名稱之間沒有空白（「P010中等學校教育學程」）。
_OPTION_RE = re.compile(r"<option[^>]*value=\"?([0-9A-Z]{4})\"?[^>]*>\s*\1\s*([^<]+?)\s*(?=<|$)")


@dataclass(frozen=True)
class Teacher:
    source_id: str | None  # 課程網的教師代號（teacher.php 的 td），沒有連結時為空
    name: str


@dataclass
class NolRow:
    """結果頁的一列（一個班次 × 一個授課對象）。"""

    semester: str
    serial_no: str
    audience: str
    audience_dept_code: str | None
    course_code: str
    class_code: str
    course_name: str
    credits_text: str
    course_identifier: str
    teachers: list[Teacher]
    schedule_text: str
    location_text: str


@dataclass
class NolOffering:
    """依 (學期, 流水號) 合併後的班次。"""

    semester: str
    serial_no: str
    course_code: str
    class_code: str
    course_name: str
    credits_text: str
    course_identifier: str
    teachers: list[Teacher]
    schedule_text: str
    location_text: str
    audience_dept_codes: list[str] = field(default_factory=list)

    @property
    def academic_year(self) -> int:
        return int(self.semester.split("-")[0])

    @property
    def term(self) -> int:
        return int(self.semester.split("-")[1])


def _text(fragment: str) -> str:
    text = _TAG_RE.sub(" ", fragment)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def total_count(page: str) -> int | None:
    match = _TOTAL_RE.search(page)
    return int(match.group(1)) if match else None


def parse_teachers(cell_html: str) -> list[Teacher]:
    teachers: list[Teacher] = []
    for source_id, name in _TEACHER_LINK_RE.findall(cell_html):
        name = _text(name)
        if name:
            teachers.append(Teacher(source_id, name))
    if teachers:
        return teachers
    text = _text(cell_html)
    return [Teacher(None, part) for part in re.split(r"[、,，/]", text) if part.strip()]


def parse_schedule(cell_html: str) -> tuple[str, str]:
    """時間教室欄 → (上課時間, 上課地點)。例：「二6,7(新204)四6,7,10(新204)」。"""
    cleaned = re.sub(r"<img[^>]*>", "", cell_html, flags=re.I)
    cleaned = re.sub(r"<br\s*/?>", " ", cleaned, flags=re.I)
    text = _text(cleaned)
    weeks = _WEEKS_RE.search(text)
    rooms: list[str] = []
    for room in _ROOM_RE.findall(text):
        room = room.strip()
        if room and room not in rooms:
            rooms.append(room)
    body = _ROOM_RE.sub(" ", _WEEKS_RE.sub(" ", text))
    slots = [f"{day}{re.sub(r'\s+', '', periods)}" for day, periods in _SLOT_RE.findall(body)]
    schedule = " ".join(slots)
    if weeks and schedule:
        schedule = f"第{re.sub(r'\s+', '', weeks.group(1))}週 {schedule}"
    return schedule, "、".join(rooms)


def parse_rows(page: str, semester: str) -> list[NolRow]:
    rows: list[NolRow] = []
    for row_html in _ROW_RE.findall(page):
        cells = _CELL_RE.findall(row_html)
        if len(cells) < 13:
            continue
        link = _PRINT_LINK_RE.search(cells[4])
        query = parse_qs(html.unescape(link.group(1))) if link else {}
        schedule, location = parse_schedule(cells[12])
        rows.append(
            NolRow(
                semester=semester,
                serial_no=_text(cells[0]),
                audience=_text(cells[1]),
                audience_dept_code=(query.get("dpt_code") or [None])[0],
                course_code=_text(cells[2]),
                class_code=_text(cells[3]),
                course_name=_text(cells[4]),
                credits_text=_text(cells[6]),
                course_identifier=_text(cells[7]),
                teachers=parse_teachers(cells[10]),
                schedule_text=schedule,
                location_text=location,
            )
        )
    return rows


def group_offerings(rows: Iterable[NolRow]) -> list[NolOffering]:
    """依 (學期, 流水號) 合併；沒有流水號的列（例如共同課程的說明列）不是班次，略過。"""
    merged: dict[tuple[str, str], NolOffering] = {}
    for row in rows:
        if not row.serial_no:
            continue
        key = (row.semester, row.serial_no)
        offering = merged.get(key)
        if offering is None:
            offering = NolOffering(
                semester=row.semester,
                serial_no=row.serial_no,
                course_code=row.course_code,
                class_code=row.class_code,
                course_name=row.course_name,
                credits_text=row.credits_text,
                course_identifier=row.course_identifier,
                teachers=list(row.teachers),
                schedule_text=row.schedule_text,
                location_text=row.location_text,
            )
            merged[key] = offering
        else:
            for teacher in row.teachers:
                if teacher not in offering.teachers:
                    offering.teachers.append(teacher)
        if row.audience_dept_code and row.audience_dept_code not in offering.audience_dept_codes:
            offering.audience_dept_codes.append(row.audience_dept_code)
    return list(merged.values())


def search_url(semester: str, *, cstype: str, keyword: str, startrec: int) -> str:
    return (
        f"{BASE_URL}?alltime=yes&allproced=yes&cstype={cstype}&csname={quote(keyword)}"
        f"&current_sem={semester}&op=S&startrec={startrec}&page_cnt={PAGE_SIZE}"
    )


class NolClient:
    def __init__(self, fetcher: Fetcher, cache_dir: Path) -> None:
        self.fetcher = fetcher
        self.cache_dir = cache_dir

    def _cache(self, semester: str, cstype: str, keyword: str, startrec: int) -> Path:
        digest = hashlib.sha1(f"{cstype}|{keyword}".encode()).hexdigest()[:12]
        return self.cache_dir / semester / f"{cstype}_{digest}_{startrec}.html"

    def search(self, semester: str, *, cstype: str, keyword: str) -> Iterator[NolRow]:
        """依查詢條件逐頁抓取（空關鍵字＝整個學期）。"""
        startrec = 0
        total: int | None = None
        while True:
            page = self.fetcher.get(
                search_url(semester, cstype=cstype, keyword=keyword, startrec=startrec),
                cache_path=self._cache(semester, cstype, keyword, startrec),
            )
            if total is None:
                total = total_count(page) or 0
            rows = parse_rows(page, semester)
            yield from rows
            startrec += PAGE_SIZE
            if not rows or startrec >= total:
                break

    def semester_offerings(self, semester: str) -> list[NolOffering]:
        return group_offerings(self.search(semester, cstype=CSTYPE_COURSE_NAME, keyword=""))

    def teacher_offerings(self, semester: str, teacher_name: str) -> list[NolOffering]:
        return group_offerings(self.search(semester, cstype=CSTYPE_TEACHER, keyword=teacher_name))

    def course_offerings(self, semester: str, course_name: str) -> list[NolOffering]:
        return group_offerings(
            self.search(semester, cstype=CSTYPE_COURSE_NAME, keyword=course_name)
        )

    def departments(self) -> dict[str, str]:
        """系所代碼 → 名稱（系所查詢頁的選單；學院代碼為 X000）。"""
        page = self.fetcher.get(DEPT_PAGE_URL, cache_path=self.cache_dir / "departments.html")
        return parse_departments(page)

    def programs(self) -> dict[str, str]:
        """學程代碼 → 名稱（「各學程」查詢頁的選單，例：P010 中等學校教育學程）。

        藍圖 3.0.5 P4-10：識別碼前 3 碼加 `0` 對不到系所的課，以這裡的單位名稱建立系所列。
        """
        page = self.fetcher.get(PROGRAM_PAGE_URL, cache_path=self.cache_dir / "programs.html")
        return parse_departments(page)


def parse_departments(page: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for code, name in _OPTION_RE.findall(page):
        result.setdefault(code, re.sub(r"\s+", "", html.unescape(name)))
    return result
