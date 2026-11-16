"""PTT 評價文 → EXTERNAL_ARTICLE、EXTERNAL_REVIEW（state_machines.md E1）。

每篇文章的處理：

1. 網址已收錄就整篇略過（藍圖 3.0.3 P4-2：已存在的文章與站外評價一律不動，只新增）。
2. 抓文章（內文只在記憶體）→ 解析學期、教師、課名 → 對應到課程網的班次（matching.py）。
3. 單課且對得上唯一班次（情況 1）：呼叫 Gemini 抽取分數與標籤；Gemini 判斷文章評了多門課
   時改為多課文章。對不上（情況 2、3）或多課文章：只存文章，等 Admin 處理（BR-28、BR-56）。
4. 同一個交易中：必要時回填歷史班次（含課程、課程學期與教師）→ 以 `FOR SHARE` 鎖住班次並
   確認仍為 Active（BR-59，Admin 可能已停開）→ 新增文章 → 以 `FOR UPDATE` 鎖住文章列
   （藍圖 3.0.3 P2-r2 建議 4）→ 新增 Published 的站外評價（`score_source = AI`，不寫管理紀錄，
   Q-01）。遇到死結（40P01）整筆重試，最多 3 次。交易維持 READ COMMITTED。

統計與每篇的對應結果（只有網址、標題與對應到的班次，沒有內文）寫在 `data/etl/`。
"""

from __future__ import annotations

import csv
import logging
import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import errors

from etl.courses import EXCLUDE_CONFLICT, load_plan, plan_offerings
from etl.gemini import Extraction, GeminiClient
from etl.matching import (
    CASE_MATCHED,
    CASE_NO_SEMESTER,
    CASE_NOT_FOUND,
    ArticleMeta,
    MatchResult,
    match_article,
    parse_meta,
)
from etl.nol import NolClient, NolOffering
from etl.ptt import ListItem, PttArticle, PttClient

logger = logging.getLogger(__name__)

REVIEW_TITLE_TAG = "[評價]"
MAX_RETRIES = 3

ARTICLE_EXISTS = "SELECT 1 FROM external_article WHERE original_url = %(url)s"

LOCK_OFFERING = """
    SELECT status FROM course_offering
    WHERE academic_year = %(year)s AND term = %(term)s AND serial_no = %(serial)s
    FOR SHARE"""

OFFERING_ID = """
    SELECT offering_id FROM course_offering
    WHERE academic_year = %(year)s AND term = %(term)s AND serial_no = %(serial)s"""

INSERT_ARTICLE = """
    INSERT INTO external_article
        (platform, original_url, title, posted_at, crawled_at, is_multi_course, status)
    VALUES ('PTT', %(url)s, %(title)s, %(posted_at)s, now(), %(multi)s, 'Active')
    ON CONFLICT (original_url) DO NOTHING
    RETURNING article_id"""

LOCK_ARTICLE = "SELECT article_id FROM external_article WHERE article_id = %(id)s FOR UPDATE"

INSERT_REMARK = """
    INSERT INTO remark
        (offering_id, quality_score, coolness_score, sweetness_score, substance_score,
         score_source, status, like_count, created_at, updated_at, published_at)
    VALUES (%(offering_id)s, %(q)s, %(c)s, %(s)s, %(u)s, 'AI', 'Published', 0,
            now(), now(), now())
    RETURNING remark_id"""

INSERT_EXTERNAL_REVIEW = """
    INSERT INTO external_review (remark_id, article_id)
    VALUES (%(remark_id)s, %(article_id)s)"""

INSERT_TAG = "INSERT INTO remark_tag (remark_id, tag) VALUES (%(remark_id)s, %(tag)s)"

OUTCOME_REVIEW = "建立站外評價"
OUTCOME_MULTI = "多課文章，只存文章"
OUTCOME_PENDING = "只存文章，進待處理清單"
OUTCOME_CANCELLED = "班次已停開，只存文章"
OUTCOME_EXISTING = "已收錄，略過"
OUTCOME_FAILED = "處理失敗，下次重跑"

# 情況 1 卻沒有建立評價時，`detail` 以這個字首記下無法回填的原因（P4-r1 建議 3）。
BACKFILL_FAILED = "無法回填："
BACKFILL_DUPLICATE_CLASS = "同課同學期同分班代碼的班次已存在"
TERM_NAME_KEPT = "課名與既有的課程學期不同，保留既有課名"


@dataclass
class ArticleOutcome:
    url: str
    title: str
    posted_at: datetime
    case: int | None
    outcome: str
    detail: str = ""
    semester: str | None = None
    serial_no: str | None = None
    course_code: str | None = None


@dataclass
class ArticleStats:
    listed: int = 0
    non_review: int = 0
    outcomes: Counter = field(default_factory=Counter)
    cases: Counter = field(default_factory=Counter)
    rows: list[ArticleOutcome] = field(default_factory=list)

    def record(self, outcome: ArticleOutcome) -> None:
        self.rows.append(outcome)
        self.outcomes[outcome.outcome] += 1
        if outcome.case is not None:
            self.cases[outcome.case] += 1


def _previous(year: int, term: int) -> tuple[int, int]:
    return (year, 1) if term == 2 else (year - 1, 2)


def _following(year: int, term: int) -> tuple[int, int]:
    return (year, 2) if term == 1 else (year + 1, 1)


def semester_of_date(when: datetime) -> str:
    """發文日期所在的學期（8 月到隔年 1 月為上學期，2 月到 7 月為下學期，台北時間）。"""
    local = when + timedelta(hours=8)
    if local.month >= 8:
        return f"{local.year - 1911}-1"
    if local.month == 1:
        return f"{local.year - 1912}-1"
    return f"{local.year - 1912}-2"


def fallback_for(meta: ArticleMeta, posted_at: datetime, latest: str) -> list[str]:
    """確認「課程與教師存在」時要查的學期，限制範圍以減少對課程網的請求。

    文中有學期：前後各兩個學期（不超過最新學期；暑期以下學期為中心）。
    沒寫學期：發文當學期與之前三個學期。
    """
    ly, lt = (int(x) for x in latest.split("-"))
    if meta.semester:
        year, term = (int(x) for x in meta.semester.split("-"))
        result = [] if term != 3 else [(year, 2)]
        term = min(term, 2)
        y, t = year, term
        for _ in range(2):
            y, t = _previous(y, t)
            result.append((y, t))
        y, t = year, term
        for _ in range(2):
            y, t = _following(y, t)
            if (y, t) <= (ly, lt):
                result.append((y, t))
    else:
        y, t = (int(x) for x in semester_of_date(posted_at).split("-"))
        if (y, t) > (ly, lt):
            y, t = ly, lt
        result = [(y, t)]
        for _ in range(3):
            y, t = _previous(y, t)
            result.append((y, t))
    return [f"{y}-{t}" for y, t in result]


def recent_semesters(first: str, last: str) -> list[str]:
    """`109-1`～`115-1` 之間的上下學期，新的在前（暑期不列入）。"""
    fy, ft = (int(x) for x in first.split("-"))
    ly, lt = (int(x) for x in last.split("-"))
    result = []
    year, term = ly, lt
    while (year, term) >= (fy, ft):
        result.append(f"{year}-{term}")
        year, term = (year, 1) if term == 2 else (year - 1, 2)
    return result


class ArticlePipeline:
    def __init__(
        self,
        conn: psycopg.Connection,
        nol: NolClient,
        ptt: PttClient,
        gemini: GeminiClient,
        departments: dict[str, str],
        *,
        programs: dict[str, str] | None = None,
        latest_semester: str,
        known_urls: set[str] | None = None,
        fallback_semesters: list[str] | None = None,
    ) -> None:
        self.conn = conn
        self.nol = nol
        self.ptt = ptt
        self.gemini = gemini
        self.departments = departments
        self.programs = programs or {}
        self.latest_semester = latest_semester
        # 已經記錄過對應結果的網址；已收錄但沒有紀錄的文章會重新對應一次（不寫入）。
        self.known_urls = known_urls if known_urls is not None else set()
        self.fallback_semesters = fallback_semesters  # 測試用：固定的學期範圍

    # ---- 對應 ------------------------------------------------------------

    def _by_teacher(self, semester: str, teacher: str) -> list[NolOffering]:
        return self.nol.teacher_offerings(semester, teacher)

    def _by_course(self, semester: str, course_name: str) -> list[NolOffering]:
        return self.nol.course_offerings(semester, course_name)

    def match(self, meta: ArticleMeta, posted_at: datetime) -> MatchResult:
        fallback = self.fallback_semesters or fallback_for(meta, posted_at, self.latest_semester)
        return match_article(
            meta,
            by_teacher=self._by_teacher,
            by_course=self._by_course,
            fallback_semesters=fallback,
        )

    # ---- 寫入 ------------------------------------------------------------

    def exists(self, url: str) -> bool:
        row = self.conn.execute(ARTICLE_EXISTS, {"url": url}).fetchone()
        self.conn.rollback()
        return row is not None

    def _write(
        self,
        article: PttArticle,
        multi: bool,
        offering: NolOffering | None,
        extraction: Extraction | None,
    ) -> tuple[str, str]:
        """一個交易；回傳（結果分類, 補充說明）。呼叫端處理死結重試。"""
        conn = self.conn
        note = ""
        with conn.transaction():
            offering_id = None
            pending_outcome = OUTCOME_PENDING
            if offering is not None and extraction is not None:
                plan = plan_offerings([offering], self.departments, programs=self.programs)
                loaded = load_plan(conn, plan) if plan.offerings else None
                if loaded is not None and loaded.term_name_conflicts:
                    note = TERM_NAME_KEPT
                key = {
                    "year": offering.academic_year,
                    "term": offering.term,
                    "serial": offering.serial_no,
                }
                status = conn.execute(LOCK_OFFERING, key).fetchone()
                if status is None:
                    # 依匯入規則無法回填（P4-5～P4-11），記下原因
                    if plan.excluded:
                        reason = next(iter(plan.excluded))
                    elif loaded is not None and loaded.skipped_conflicts:
                        reason = EXCLUDE_CONFLICT
                    else:
                        reason = BACKFILL_DUPLICATE_CLASS
                    note = BACKFILL_FAILED + reason
                    offering = None
                elif status[0] != "Active":
                    pending_outcome = OUTCOME_CANCELLED
                else:
                    offering_id = conn.execute(OFFERING_ID, key).fetchone()[0]
            row = conn.execute(
                INSERT_ARTICLE,
                {
                    "url": article.url,
                    "title": article.title[:200],
                    "posted_at": article.posted_at,
                    "multi": multi,
                },
            ).fetchone()
            if row is None:
                # 另一個程序剛收錄了同一篇：整筆回滾，連同可能已回填的班次。
                raise psycopg.Rollback()
            article_id = row[0]
            if offering_id is None or extraction is None:
                if multi:
                    return OUTCOME_MULTI, note
                return pending_outcome, note
            conn.execute(LOCK_ARTICLE, {"id": article_id})
            q, c, s, u = extraction.scores
            remark_id = conn.execute(
                INSERT_REMARK, {"offering_id": offering_id, "q": q, "c": c, "s": s, "u": u}
            ).fetchone()[0]
            conn.execute(INSERT_EXTERNAL_REVIEW, {"remark_id": remark_id, "article_id": article_id})
            for tag in extraction.tags:
                conn.execute(INSERT_TAG, {"remark_id": remark_id, "tag": tag})
            return OUTCOME_REVIEW, note
        return OUTCOME_EXISTING, ""

    def write(self, article, multi, offering, extraction) -> tuple[str, str]:
        for attempt in range(MAX_RETRIES):
            try:
                return self._write(article, multi, offering, extraction)
            except (errors.DeadlockDetected, errors.SerializationFailure):
                logger.warning("死結，重試第 %d 次：%s", attempt + 1, article.url)
        raise RuntimeError(f"重試 {MAX_RETRIES} 次仍死結：{article.url}")

    # ---- 單篇 ------------------------------------------------------------

    def process(self, item: ListItem) -> ArticleOutcome:
        existing = self.exists(item.url)
        if existing and item.url in self.known_urls:
            return ArticleOutcome(item.url, item.title, item.posted_at, None, OUTCOME_EXISTING)
        article = self.ptt.fetch_article(item)
        try:
            meta = parse_meta(article.title, article.body)
            result = self.match(meta, article.posted_at)
            if existing:
                # 已收錄但沒有對應紀錄（例如上次中途停止）：只補記情況，不寫入資料庫。
                return ArticleOutcome(
                    article.url, article.title, article.posted_at, result.case,
                    OUTCOME_EXISTING, "補記對應情況", meta.semester,
                )  # fmt: skip
            outcome = ArticleOutcome(
                article.url,
                article.title,
                article.posted_at,
                result.case,
                "",
                result.detail,
                meta.semester,
            )
            multi = meta.multi_course
            offering = result.offering if result.case == CASE_MATCHED else None
            extraction = None
            if offering is not None and not multi:
                extraction = self.gemini.extract(article.url, article.title, article.body)
                if extraction.course_count > 1:
                    multi = True
                    outcome.detail = "Gemini 判斷為多課文章"
            if offering is not None:
                outcome.serial_no = offering.serial_no
                outcome.course_code = offering.course_code
                outcome.semester = offering.semester
            outcome.outcome, note = self.write(
                article, multi, offering if not multi else None, extraction
            )
            if note:
                outcome.detail = "；".join(x for x in (outcome.detail, note) if x)
            return outcome
        finally:
            article.body = ""  # 內文用完即丟（H-14）


OUTCOME_COLUMNS = [
    "url",
    "title",
    "posted_at",
    "case",
    "outcome",
    "detail",
    "semester",
    "serial_no",
    "course_code",
]


def _has_result(row: dict[str, str]) -> bool:
    """處理失敗的不算；「已收錄，略過」只有補記了對應情況才算。"""
    if row["outcome"] == OUTCOME_FAILED:
        return False
    return bool(row["case"]) or row["outcome"] != OUTCOME_EXISTING


def known_outcome_urls(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["url"] for row in csv.DictReader(f) if _has_result(row)}


def append_outcomes(path: Path, rows: Iterable[ArticleOutcome]) -> None:
    """每篇處理完就附加一列，程式中途停止也不會遺失已處理的紀錄。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.is_file()
    with path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(OUTCOME_COLUMNS)
        for r in rows:
            writer.writerow(
                [
                    r.url,
                    r.title,
                    r.posted_at.isoformat(),
                    r.case or "",
                    r.outcome,
                    r.detail,
                    r.semester or "",
                    r.serial_no or "",
                    r.course_code or "",
                ]
            )


def run(
    pipeline: ArticlePipeline,
    since: datetime,
    *,
    limit: int | None = None,
    on_progress: Callable[[int, ArticleOutcome], None] | None = None,
) -> ArticleStats:
    stats = ArticleStats()
    for item in pipeline.ptt.iter_index(since):
        stats.listed += 1
        if REVIEW_TITLE_TAG not in item.title or item.title.lower().startswith(("re:", "fw:")):
            stats.non_review += 1
            continue
        try:
            outcome = pipeline.process(item)
        except Exception as exc:  # 單篇失敗不影響其他篇；Gemini 配額用盡時往外丟
            from etl.gemini import QuotaExhausted

            if isinstance(exc, QuotaExhausted):
                raise
            logger.exception("處理失敗：%s", item.url)
            outcome = ArticleOutcome(
                item.url, item.title, item.posted_at, None, OUTCOME_FAILED, str(exc)[:200]
            )
        stats.record(outcome)
        if on_progress:
            on_progress(len(stats.rows), outcome)
        if limit is not None and len(stats.rows) >= limit:
            break
    return stats


def _detail_kind(detail: str) -> str:
    """把對應說明中的學期與數字換成代號以便歸類：「114-1 有 7 個班次」→「S 有 N 個班次」。"""
    return re.sub(r"\d+ 個", "N 個", re.sub(r"\d{2,3}-\d", "S", detail))


def _case_1_kind(row: dict[str, str]) -> str:
    """情況 1 的文章沒有建立評價時，區分原因（P4-r1 建議 3）。"""
    if row["outcome"] == OUTCOME_EXISTING:
        return "已收錄，補記對應情況（本次未寫入）"
    for part in row["detail"].split("；"):
        if part.startswith(BACKFILL_FAILED):
            return f"{row['outcome']}（{part}）"
    return row["outcome"]


def summarize_outcomes(path: Path) -> dict:
    """依網址彙整紀錄：每篇取最後一筆有結果的紀錄。"""
    latest: dict[str, dict[str, str]] = {}
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if _has_result(row):
                    latest[row["url"]] = row
    rows = list(latest.values())
    return {
        "articles": len(rows),
        "cases": dict(sorted(Counter(r["case"] or "未對應" for r in rows).items())),
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "multi_by_case": dict(Counter(r["case"] for r in rows if r["outcome"] == OUTCOME_MULTI)),
        # 情況 1（對得上唯一班次）各自的結果：建立評價、多課、無法回填（附原因）、補記
        "case_1_outcomes": dict(
            Counter(_case_1_kind(r) for r in rows if r["case"] == "1").most_common()
        ),
        "details_case_2_3": dict(
            Counter(
                f"{r['case']}：{_detail_kind(r['detail'])}" for r in rows if r["case"] in ("2", "3")
            ).most_common(15)
        ),
    }


__all__ = [
    "CASE_MATCHED",
    "CASE_NO_SEMESTER",
    "CASE_NOT_FOUND",
    "ArticlePipeline",
    "ArticleStats",
    "recent_semesters",
    "run",
    "append_outcomes",
    "known_outcome_urls",
    "summarize_outcomes",
]
