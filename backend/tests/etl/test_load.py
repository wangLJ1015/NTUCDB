"""ETL 寫入資料庫（Neon test branch，名稱隨機的專用 schema，結束時刪除）。

藍圖 P4 關卡：ETL 可重跑且不產生重複；每個回填的歷史班次都至少被一份評價或成績引用；
約束全部成立。另外確認 3.0.3 的裁決：已存在的站外評價不動、只新增；只在 Active 的班次上
建立站外評價。外部服務（課程網、PTT、Gemini）以假物件取代，不連網。
"""

from __future__ import annotations

import secrets
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from etl import courses, report, synthetic
from etl.articles import (
    OUTCOME_CANCELLED,
    OUTCOME_EXISTING,
    OUTCOME_MULTI,
    OUTCOME_PENDING,
    OUTCOME_REVIEW,
    ArticlePipeline,
    run,
)
from etl.gemini import Extraction
from etl.nol import NolOffering, Teacher
from etl.ptt import ListItem, PttArticle

from app.config import Settings

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

DEPTS = {"2000": "理學院", "2010": "數學系", "9000": "電機資訊學院", "9020": "資訊工程學系"}


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    url = Settings().test_database_url_direct
    if not url:
        pytest.fail("缺少環境變數 TEST_DATABASE_URL_DIRECT。", pytrace=False)
    schema = f"schema_test_etl_{secrets.token_hex(4)}"
    with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    connection = psycopg.connect(url, connect_timeout=15)
    try:
        migrate.use_schema(connection, schema)
        connection.commit()
        connection.autocommit = True
        migrate.apply_migrations(connection)
        connection.autocommit = False
        yield connection
    finally:
        connection.close()
        with psycopg.connect(url, autocommit=True, connect_timeout=15) as admin:
            admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


def count(conn: psycopg.Connection, table: str) -> int:
    value = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    conn.rollback()
    return value


def nol(serial, semester="115-1", code="MATH1211", name="微積分一", ident="201 49570",
        teacher=("201249", "郭孝豪"), class_code="") -> NolOffering:  # fmt: skip
    return NolOffering(
        semester=semester,
        serial_no=serial,
        course_code=code,
        class_code=class_code,
        course_name=name,
        credits_text="3.0",
        course_identifier=ident,
        teachers=[Teacher(*teacher)],
        schedule_text="二6,7",
        location_text="新204",
    )


CURRENT = [
    nol("10001", class_code="01"),
    nol("10002", class_code="02", teacher=("201250", "李四")),
    nol("20001", code="CSIE1212", name="資料結構", ident="902 10760", teacher=("902001", "王五")),
    nol("30001", code="TA10310169", ident="TA0EUG004"),  # 校際課程，不匯入
]


def test_course_import_is_idempotent(conn: psycopg.Connection) -> None:
    plan = courses.plan_offerings(CURRENT, DEPTS)
    first = courses.load_plan(conn, plan)
    conn.commit()
    assert (first.new_courses, first.new_terms, first.new_offerings, first.new_instructors) == (
        2,
        2,
        3,
        3,
    )
    snapshot = {t: count(conn, t) for t in report.TABLES}

    again = courses.load_plan(conn, courses.plan_offerings(CURRENT, DEPTS))
    conn.commit()
    assert (again.new_courses, again.new_terms, again.new_offerings, again.new_instructors) == (
        0,
        0,
        0,
        0,
    )
    assert {t: count(conn, t) for t in report.TABLES} == snapshot


def test_existing_offering_instructors_are_not_changed(conn: psycopg.Connection) -> None:
    """Admin 改過授課教師的班次，重跑時不會被改回來。"""
    oid = conn.execute(
        "SELECT offering_id FROM course_offering WHERE serial_no = '10001'"
    ).fetchone()[0]
    other = conn.execute(
        "SELECT instructor_id FROM instructor WHERE instructor_name = '王五'"
    ).fetchone()[0]
    conn.execute("DELETE FROM offering_instructor WHERE offering_id = %(o)s", {"o": oid})
    conn.execute(
        "INSERT INTO offering_instructor (offering_id, instructor_id) VALUES (%(o)s, %(i)s)",
        {"o": oid, "i": other},
    )
    conn.commit()
    courses.load_plan(conn, courses.plan_offerings(CURRENT, DEPTS))
    conn.commit()
    teachers = conn.execute(
        "SELECT instructor_id FROM offering_instructor WHERE offering_id = %(o)s", {"o": oid}
    ).fetchall()
    conn.rollback()
    assert teachers == [(other,)]


# ---- 文章 -------------------------------------------------------------------

HISTORY = {
    "112-1": [
        nol("50001", semester="112-1", code="CSIE1212", name="資料結構", ident="902 10760",
            teacher=("902001", "王五")),
        nol("50002", semester="112-1", code="CSIE2000", name="演算法", ident="902 20000",
            teacher=("902001", "王五")),
        nol("50003", semester="112-1", code="CSIE3000", name="作業系統", ident="902 30000",
            teacher=("902009", "停開老師")),
        nol("50004", semester="112-1", code="CSIE4000", name="計算機網路", ident="902 40000",
            teacher=("902010", "趙六")),
    ],
}  # fmt: skip


class FakeNol:
    def teacher_offerings(self, semester: str, teacher: str) -> list[NolOffering]:
        return [o for o in HISTORY.get(semester, []) if o.teachers[0].name == teacher]

    def course_offerings(self, semester: str, name: str) -> list[NolOffering]:
        return [o for o in HISTORY.get(semester, []) if name in o.course_name]


class FakePtt:
    def __init__(self, articles: dict[str, tuple[str, str]]) -> None:
        self.articles = articles  # url → (title, body)
        self.fetched: list[str] = []

    def iter_index(self, since: datetime):
        for index, (url, (title, _)) in enumerate(self.articles.items()):
            yield ListItem(url, title, datetime(2024, 1, 1, tzinfo=UTC) + timedelta(days=index))

    def fetch_article(self, item: ListItem) -> PttArticle:
        self.fetched.append(item.url)
        title, body = self.articles[item.url]
        return PttArticle(item.url, title, item.posted_at, body)


class FakeGemini:
    model = "fake"

    def __init__(self, course_count: dict[str, int] | None = None) -> None:
        self.calls: list[str] = []
        self.course_count = course_count or {}

    def extract(self, url: str, title: str, body: str) -> Extraction:
        self.calls.append(url)
        return Extraction(4, 3, 5, 2, ("涼課", "甜課"), self.course_count.get(url, 1), self.model)


def url(n: int) -> str:
    return f"https://www.ptt.cc/bbs/NTUcourse/M.17000000{n:02d}.A.AAA.html"


ARTICLES = {
    url(1): ("[評價] 112-1 王五 資料結構", "內文一"),  # 情況 1：回填 112-1 的班次
    url(2): ("[評價] 112-1 王五 演算法、資料結構", "內文二"),  # 多課文章
    url(3): ("[評價] 王五 演算法", "內文三"),  # 情況 2：沒寫學期
    url(4): ("[評價] 112-1 查無此人 不存在的課", "內文四"),  # 情況 3
    url(5): ("[評價] 112-1 趙六 計算機網路", "內文五"),  # Gemini 判斷為多課
    url(6): ("[問題] 這門課好過嗎", "內文六"),  # 不是評價文
}


def pipeline(conn, ptt, gemini, known: set[str] | None = None) -> ArticlePipeline:
    return ArticlePipeline(
        conn,
        FakeNol(),
        ptt,
        gemini,
        DEPTS,
        latest_semester="115-1",
        known_urls=known,
        fallback_semesters=["115-1", "112-1"],
    )


def test_articles_are_mapped_into_the_three_cases(conn: psycopg.Connection) -> None:
    ptt, gemini = FakePtt(ARTICLES), FakeGemini({url(5): 2})
    stats = run(pipeline(conn, ptt, gemini), datetime(2020, 1, 1, tzinfo=UTC))
    by_url = {r.url: r for r in stats.rows}
    assert by_url[url(1)].outcome == OUTCOME_REVIEW
    assert by_url[url(2)].outcome == OUTCOME_MULTI
    assert by_url[url(3)].outcome == OUTCOME_PENDING and by_url[url(3)].case == 2
    assert by_url[url(4)].outcome == OUTCOME_PENDING and by_url[url(4)].case == 3
    assert by_url[url(5)].outcome == OUTCOME_MULTI
    assert stats.non_review == 1
    assert gemini.calls == [url(1), url(5)]  # 只有對得上唯一班次的單課文章才呼叫 Gemini

    review = conn.execute(
        """
        SELECT o.academic_year, o.term, o.serial_no, r.score_source, r.status,
               r.quality_score, r.published_at = r.created_at, a.is_multi_course
        FROM external_review AS e
        JOIN remark AS r ON r.remark_id = e.remark_id
        JOIN external_article AS a ON a.article_id = e.article_id
        JOIN course_offering AS o ON o.offering_id = r.offering_id
        """
    ).fetchall()
    assert review == [(112, 1, "50001", "AI", "Published", 4, True, False)]
    tags = conn.execute("SELECT tag FROM remark_tag ORDER BY tag").fetchall()
    multi = conn.execute(
        "SELECT original_url FROM external_article WHERE is_multi_course ORDER BY original_url"
    ).fetchall()
    logs = conn.execute("SELECT count(*) FROM moderation_log").fetchone()[0]
    conn.rollback()
    assert tags == [("涼課",), ("甜課",)]
    assert multi == [(url(2),), (url(5),)]
    assert logs == 0  # Q-01：爬蟲建立的站外評價不寫管理紀錄
    # 只回填被評價引用到的歷史班次：演算法、作業系統、計算機網路都沒有回填。
    assert count(conn, "course_offering") == 4


def test_rerun_leaves_existing_articles_and_reviews_untouched(conn: psycopg.Connection) -> None:
    """3.0.3 P4-2：Admin 改過分數或標籤的站外評價，重跑時不會被 AI 的結果覆寫。"""
    conn.execute("UPDATE remark SET quality_score = 1, score_source = 'Admin'")
    conn.execute("DELETE FROM remark_tag")
    conn.commit()
    before = {t: count(conn, t) for t in report.TABLES}

    ptt, gemini = FakePtt(ARTICLES), FakeGemini()
    stats = run(pipeline(conn, ptt, gemini, set(ARTICLES)), datetime(2020, 1, 1, tzinfo=UTC))
    assert {r.outcome for r in stats.rows} == {OUTCOME_EXISTING}
    assert ptt.fetched == [] and gemini.calls == []  # 已有對應紀錄的文章不再抓取
    assert {t: count(conn, t) for t in report.TABLES} == before

    # 沒有對應紀錄時（例如上次中途停止）只重新對應、補記情況，仍然不寫入也不呼叫 Gemini。
    ptt, gemini = FakePtt(ARTICLES), FakeGemini()
    stats = run(pipeline(conn, ptt, gemini), datetime(2020, 1, 1, tzinfo=UTC))
    assert {r.outcome for r in stats.rows} == {OUTCOME_EXISTING}
    assert {r.url: r.case for r in stats.rows}[url(3)] == 2
    assert gemini.calls == []
    assert {t: count(conn, t) for t in report.TABLES} == before
    row = conn.execute("SELECT quality_score, score_source FROM remark").fetchone()
    conn.rollback()
    assert row == (1, "Admin")


def test_cancelled_offering_gets_no_new_review(conn: psycopg.Connection) -> None:
    """BR-59：Admin 已停開的班次，重跑時新收錄的文章只存文章、不建立站外評價。"""
    first = FakePtt({url(7): ("[評價] 112-1 停開老師 作業系統", "內文七")})
    stats = run(pipeline(conn, first, FakeGemini()), datetime(2020, 1, 1, tzinfo=UTC))
    assert [r.outcome for r in stats.rows] == [OUTCOME_REVIEW]
    conn.execute("UPDATE course_offering SET status = 'Cancelled' WHERE serial_no = '50003'")
    conn.commit()
    remarks = count(conn, "remark")

    later = FakePtt({url(8): ("[評價] 112-1 停開老師 作業系統", "內文八")})
    stats = run(pipeline(conn, later, FakeGemini()), datetime(2020, 1, 1, tzinfo=UTC))
    assert [r.outcome for r in stats.rows] == [OUTCOME_CANCELLED]
    assert count(conn, "remark") == remarks
    assert count(conn, "external_article") == 7


PROGRAMS = {"P010": "中等學校教育學程"}


def test_program_courses_get_a_department_row(conn: psycopg.Connection) -> None:
    """3.0.5 P4-10：識別碼對不到系所的學程課，以課程網的學程名稱建立系所列後匯入。"""
    plan = courses.plan_offerings(
        [nol("60001", code="EduTch5102", name="教育哲學", ident="P01 U0010")],
        DEPTS,
        programs=PROGRAMS,
    )
    courses.load_plan(conn, plan)
    conn.commit()
    row = conn.execute(
        "SELECT d.dept_name, d.college_name FROM course AS c "
        "JOIN department AS d ON d.dept_code = c.dept_code WHERE c.course_code = 'EduTch5102'"
    ).fetchone()
    conn.rollback()
    assert row == ("中等學校教育學程", courses.NO_COLLEGE)


def test_backfill_that_breaks_an_import_rule_is_recorded(conn: psycopg.Connection) -> None:
    """情況 1 卻無法回填時，對應紀錄寫明原因（P4-r1 建議 3）；文章照常只存文章。"""
    HISTORY["112-1"].append(
        nol("50005", semester="112-1", code="MD&PH5007", name="醫學與生活", ident="405 50900",
            teacher=("401001", "錢七"))
    )  # fmt: skip
    try:
        ptt = FakePtt({url(9): ("[評價] 112-1 錢七 醫學與生活", "內文九")})
        stats = run(pipeline(conn, ptt, FakeGemini()), datetime(2020, 1, 1, tzinfo=UTC))
    finally:
        HISTORY["112-1"].pop()
    [outcome] = stats.rows
    assert (outcome.case, outcome.outcome) == (1, OUTCOME_PENDING)
    assert outcome.detail.endswith("無法回填：" + courses.EXCLUDE_NO_DEPT)
    assert count(conn, "external_article") == 8


def test_term_name_conflicts_keep_the_stored_name(conn: psycopg.Connection) -> None:
    """P4-r1 建議 11：同課同學期的另一班課名不同時，保留資料庫中的課名並記錄差異。"""
    plan = courses.plan_offerings(
        [nol("50009", semester="112-1", code="CSIE1212", name="資料結構（英語授課）",
             ident="902 10760", teacher=("902001", "王五"), class_code="02")],
        DEPTS,
    )  # fmt: skip
    result = courses.load_plan(conn, plan)
    conn.rollback()  # 不留下沒有被引用的歷史班次（第 7 節的檢查）
    assert result.term_name_conflicts == [
        courses.TermNameConflict("CSIE1212", 112, 1, "資料結構", "資料結構（英語授課）")
    ]
    name = conn.execute(
        "SELECT course_name FROM course_term WHERE course_code = 'CSIE1212' "
        "AND academic_year = 112 AND term = 1"
    ).fetchone()[0]
    conn.rollback()
    assert name == "資料結構"


# ---- 合成資料與檢查 ---------------------------------------------------------


def test_synthetic_data_is_consistent_and_runs_once(conn: psycopg.Connection) -> None:
    as_of = conn.execute("SELECT now()").fetchone()[0]
    volumes = synthetic.Volumes(
        users=60, internal_reviews=150, comments=200, likes=400, bookmarks=100
    )
    result = synthetic.generate(conn, as_of=as_of, volumes=volumes)
    conn.commit()
    assert not result.skipped
    assert result.counts["app_user"] == 60
    assert result.counts["remark_like"] > 0 and result.counts["comment"] > 0

    collected = report.collect(conn)
    assert collected["checks"] == {name: 0 for name in report.CHECKS}

    again = synthetic.generate(conn, as_of=as_of, volumes=volumes)
    conn.rollback()
    assert again.skipped


def test_perf_data_tops_up_likes_and_keeps_the_checks(conn: psycopg.Connection) -> None:
    """P11 的大量資料（etl/perfdata.py）：在既有的合成資料上再加一批 perf_ 使用者，
    按讚補到指定的總數；只有 perf_ 使用者按讚；report 的檢查仍全部為 0；可以重跑。"""
    from etl import perfdata

    as_of = conn.execute("SELECT now()").fetchone()[0]
    likes_before = count(conn, "remark_like")
    volumes = perfdata.PerfVolumes(
        users=50, internal_reviews=120, comments=60, bookmarks=60, target_likes=likes_before + 300
    )
    result = perfdata.generate(conn, as_of=as_of, volumes=volumes)
    conn.commit()
    assert not result.skipped
    assert result.counts["app_user"] == 50
    assert result.counts["remark_like"] == 300
    assert count(conn, "remark_like") == likes_before + 300
    perf_likes = conn.execute(
        "SELECT count(*) FROM remark_like AS l JOIN app_user AS u ON u.user_id = l.user_id "
        "WHERE u.username LIKE 'perf\\_%%'"
    ).fetchone()[0]
    conn.rollback()
    assert perf_likes == 300

    collected = report.collect(conn)
    conn.rollback()
    assert collected["checks"] == {name: 0 for name in report.CHECKS}

    again = perfdata.generate(conn, as_of=as_of, volumes=volumes)
    conn.rollback()
    assert again.skipped


PCT_HEADER = ["A+比例", "A比例", "A-比例", "B+比例", "B比例", "B-比例", "C+比例", "C比例",
              "C-比例", "F比例"]  # fmt: skip


def test_grade_forms_are_imported_once(conn: psycopg.Connection, tmp_path: Path) -> None:
    """3.0.7 P4-17：表單統計依班次匯入；開放前為 system、開放後為合成使用者；重跑不重複。"""
    import csv

    from etl import grades

    def write(name: str, header: list[str], rows: list[list[str]]) -> None:
        with (tmp_path / name).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)

    pcts = ["20%", "30%", "50%", "", "", "", "", "", "", ""]
    other = ["10%", "40%", "50%", "", "", "", "", "", "", ""]
    write(
        "a.csv",
        ["時間戳記", "課程名稱", "授課教師", "班次", "學期", *PCT_HEADER, "備註"],
        [
            ["2024/3/1 下午 1:00:00", "演算法", "王五", "", "1121", *pcts, ""],  # system
            ["2025/12/1 上午 9:00:00", "演算法", "王五", "", "1121", *other, ""],  # 合成使用者
            ["2025/12/2 上午 9:00:00", "演算法", "王五", "", "1121", *pcts, ""],  # 重複
            ["2024/3/1 下午 1:00:00", "作業系統", "停開老師", "", "1121", *pcts, ""],  # 已停開
            ["2024/3/1 下午 1:00:00", "不存在的課", "查無此人", "", "1121", *pcts, ""],
            ["2026/11/1 下午 1:00:00", "資料結構", "王五", "", "1151", *pcts, ""],  # 未結束
        ],
    )
    write(
        "b.csv",
        ["課程名稱", "老師(班次)", "學期", *[h[:-2] for h in PCT_HEADER], ""],
        [["資料結構", "王五", "112-1", *pcts, ""]],  # 沒有時間：system、開放前的固定時間
    )
    as_of = conn.execute("SELECT now()").fetchone()[0]
    fake = FakeNol()
    offerings_before = count(conn, "course_offering")

    def run_once() -> grades.GradeResult:
        result = grades.import_grades(
            conn,
            grades.read_forms(tmp_path),
            by_teacher=fake.teacher_offerings,
            by_course=fake.course_offerings,
            departments=DEPTS,
            as_of=as_of,
        )
        conn.commit()
        return result

    first = run_once()
    assert first.inserted == 3
    assert first.skipped == {
        grades.SKIP_DUPLICATE: 1,
        grades.SKIP_CANCELLED: 1,
        grades.SKIP_NOT_FOUND: 1,
        grades.SKIP_SEMESTER: 1,
    }
    assert first.new_offerings == 1  # 回填 112-1 的演算法（50002）
    assert count(conn, "course_offering") == offerings_before + 1
    rows = conn.execute(
        """
        SELECT o.serial_no, u.username, g.status, g.submitted_at, g.class_size, g.pct_a,
               g.reviewer_id IS NULL
        FROM grade_report AS g
        JOIN course_offering AS o ON o.offering_id = g.offering_id
        JOIN app_user AS u ON u.user_id = g.submitter_id
        ORDER BY o.serial_no, g.submitted_at
        """
    ).fetchall()
    conn.rollback()
    assert [(r[0], r[1]) for r in rows[:2]] == [("50001", "system"), ("50002", "system")]
    assert rows[0][3] == grades.UNDATED_AT and rows[0][2] == "Published" and rows[0][6]
    assert rows[1][2] == "Published" and rows[1][6]  # 第一份直接公開（G1a）
    later = rows[2]
    assert later[0] == "50002" and later[1].startswith("syn_")
    assert not (later[2] == "Published" and later[6])  # 已有 Published：待審或由 Admin 審核
    assert {r[4] for r in rows} == {None} and rows[0][5] == 30

    again = run_once()
    assert again.inserted == 0 and again.new_offerings == 0
    assert again.skipped[grades.SKIP_EXISTING] == 3
    collected = report.collect(conn)
    assert collected["checks"] == {name: 0 for name in report.CHECKS}


def test_full_semesters_are_not_counted_as_unreferenced_history(conn: psycopg.Connection) -> None:
    """3.0.7 P4-19：完整匯入的 114-2 班次不必被引用；其他學期的班次仍要被引用（D-06）。"""
    name = "沒有被任何評價或成績引用的歷史班次"
    plan = courses.plan_offerings(
        [
            nol("70001", semester="114-2", code="MATH2000", name="線性代數", ident="201 20000"),
            nol("70002", semester="113-1", code="MATH3000", name="實變", ident="201 30000"),
        ],
        DEPTS,
    )
    courses.load_plan(conn, plan)
    assert report.collect(conn)["checks"][name] == 1  # 只有 113-1 那個；collect 結束時回滾
    assert report.collect(conn)["checks"][name] == 0
    assert courses.FULL_SEMESTERS == ("115-1", "114-2")


def test_all_constraints_hold_after_loading(conn: psycopg.Connection) -> None:
    """G-01（互斥且完全特化）是提交時檢查的 constraint trigger：再提交一次確認全部成立。"""
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    conn.commit()
    orphans = conn.execute(
        """
        SELECT count(*) FROM remark AS r
        WHERE (SELECT count(*) FROM internal_review AS i WHERE i.remark_id = r.remark_id)
            + (SELECT count(*) FROM external_review AS e WHERE e.remark_id = r.remark_id) <> 1
        """
    ).fetchone()[0]
    conn.rollback()
    assert orphans == 0


def test_course_name_follows_the_latest_term(conn: psycopg.Connection) -> None:
    """藍圖 3.0.11 P4-33：COURSE.course_name 等於最新學期的 COURSE_TERM.course_name。"""
    name = "課程的課名與最新學期的課名不同"
    assert report.collect(conn)["checks"][name] == 0
    conn.execute("UPDATE course SET course_name = '舊課名' WHERE course_code = 'MATH1211'")
    assert report.collect(conn)["checks"][name] == 1  # collect 結束時回滾
    assert report.collect(conn)["checks"][name] == 0


def test_article_name_ranks_cover_every_external_review(conn: psycopg.Connection) -> None:
    """藍圖 3.0.10 P4-31：每篇 PTT 站外評價都歸入一個課名相符的層級。"""
    ranks = report.article_name_ranks(conn)
    reviews = conn.execute(
        "SELECT count(*) FROM external_review AS e "
        "JOIN external_article AS a ON a.article_id = e.article_id WHERE a.platform = 'PTT'"
    ).fetchone()[0]
    conn.rollback()
    assert reviews > 0
    assert sum(ranks["counts"].values()) == reviews
    assert ranks["counts"]["exact"] >= 1  # url(1)：「資料結構」對到「資料結構」
    assert len(ranks["shares_bigram_or_none"]) == (
        ranks["counts"]["shares_bigram"] + ranks["counts"]["none"]
    )


def test_each_etl_step_analyzes_the_tables_it_writes(conn: psycopg.Connection) -> None:
    """藍圖 3.0.11 P4-32：各匯入階段結束後對寫入的表執行 ANALYZE。"""
    from etl import cli

    written = {t for tables in cli.ANALYZE_TABLES.values() for t in tables}
    assert written <= set(report.TABLES)
    assert set(cli.ANALYZE_TABLES) == {"courses", "articles", "synthetic", "grades"}
    for step in cli.ANALYZE_TABLES:
        cli.analyze(conn, step)
    never_analyzed = conn.execute(
        "SELECT relname FROM pg_class "
        "WHERE relnamespace = current_schema()::regnamespace AND relkind = 'r' "
        "AND relname = ANY(%(tables)s) AND reltuples < 0",
        {"tables": sorted(written)},
    ).fetchall()
    conn.rollback()
    assert never_analyzed == []  # PostgreSQL 14 起，從未 ANALYZE 的表 reltuples 為 -1


# ---- 人工標註的抽樣與比對 -----------------------------------------------------


def test_annotation_sheet_and_scoring(conn: psycopg.Connection, tmp_path: Path) -> None:
    import csv

    from etl import annotation

    sheet = annotation.write_sheet(conn, tmp_path)
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert {r["url"] for r in rows} >= {url(7)}
    assert all(r["quality"] == "" and r["tags"] == "" for r in rows)  # 不列 AI 的答案

    def filled(name: str, values: dict[str, dict[str, str]]) -> Path:
        path = tmp_path / f"sheet_{name}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=annotation.SHEET_COLUMNS)
            writer.writeheader()
            for row in rows:
                if row["url"] in values:
                    row = {**row, "annotator": name, **values[row["url"]]}
                writer.writerow(row)
        return path

    # 3.0.10 P4-26：流水號不參與比對；課名正規化後一方包含另一方即可。
    offering = {"semester": "112-1", "teacher": "停開老師", "course_name": "作業系統（一）"}
    exact = filled("A", {
        url(7): {**offering, "serial_no": "50003", "quality": "4", "coolness": "3",
                 "sweetness": "5", "substance": "2", "tags": "涼課、甜課"},
        # 系統沒有建立評價，標註者也寫了多個學期：算一致
        url(3): {"semester": "111-2, 112-1", "teacher": "王五", "course_name": "演算法"},
    })  # fmt: skip
    off_by_one = filled("B", {
        url(7): {**offering, "serial_no": "99999", "quality": "5", "coolness": "3",
                 "sweetness": "4", "substance": "2", "tags": "涼課"},
    })  # fmt: skip
    result = annotation.score(conn, sheet, [exact, off_by_one])
    assert result["annotated_articles"] == 2
    assert result["with_ai_review"] == 1
    assert result["without_ai_review"] == 1
    assert result["mapping_accuracy"] == 1.0
    assert result["no_review_agreement"] == 1.0
    assert result["scores"]["quality"] == {"exact": 1.0, "within_1": 1.0, "mae": 0}
    assert result["tags_jaccard"] == 1.0
    assert result["inter_annotator"]["mapping"] == 1.0
    assert result["inter_annotator"]["quality_within1"] == 1.0
    assert result["inter_annotator"]["tags_jaccard"] == 0.5

    wrong = filled("D", {url(7): {**offering, "course_name": "計算機網路"}})
    assert annotation.score(conn, sheet, [wrong])["mapping_accuracy"] == 0.0

    # P4-27：標為多課的列，對應算錯，分數與標籤不計入
    multi = filled(
        "E", {url(7): {**offering, "multi_course": "是", "quality": "1", "tags": "硬課"}}
    )
    result = annotation.score(conn, sheet, [multi])
    assert result["mapping_accuracy"] == 0.0
    assert result["scores"]["quality"]["exact"] is None
    assert result["tags_jaccard"] is None

    with pytest.raises(ValueError):
        annotation.score(
            conn, sheet, [filled("C", {url(7): {**offering, "tags": "不在清單的標籤"}})]
        )


# ---- H-14：模型回送正文（放在最後，新增的文章不影響前面測試的筆數） ----------


ECHOED = "合成的文章內文：模型把這段正文抄進了回應"


def test_model_echoing_the_body_never_lands(
    conn: psycopg.Connection, tmp_path: Path, monkeypatch, caplog
) -> None:
    """藍圖 3.0.24 J17-2（H-14）：模型或服務商把正文放進回應時，日誌、對應紀錄 CSV 的 detail、
    Gemini 快取與資料庫寫入參數都不會出現該字串。Gemini 只換掉網路呼叫，其餘照常執行。"""
    import io
    import json
    import logging
    import urllib.error

    from etl import gemini
    from etl.articles import OUTCOME_FAILED, append_outcomes

    written: list[object] = []
    for name in ("execute", "executemany"):
        original = getattr(psycopg.Cursor, name)

        def recording(self, query, params=None, *args, _original=original, **kwargs):
            written.append(params)
            return _original(self, query, params, *args, **kwargs)

        monkeypatch.setattr(psycopg.Cursor, name, recording)

    replies = {
        "#21": {"quality": ECHOED, "coolness": 2, "sweetness": 5, "substance": 3, "tags": [],
               "course_count": 1},  # 欄位型態不對
        "#23": {"quality": 4, "coolness": 2, "sweetness": 5, "substance": 3,
                "tags": ["涼課", ECHOED], "course_count": 1, "note": ECHOED},  # 成功但夾帶正文
    }  # fmt: skip

    def fake_urlopen(request, timeout):
        prompt = json.loads(request.data)["contents"][0]["parts"][0]["text"]
        if "#22" in prompt:  # 服務商的錯誤回應帶著正文
            raise urllib.error.HTTPError(
                request.full_url, 400, "Bad Request", {}, io.BytesIO(ECHOED.encode())
            )
        reply = next(v for k, v in replies.items() if k in prompt)
        text = json.dumps(reply, ensure_ascii=False)
        body = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    client = gemini.GeminiClient("key", tmp_path / "cache", min_interval=0)
    ptt = FakePtt({url(n): ("[評價] 112-1 王五 資料結構", f"{ECHOED} #{n}") for n in (21, 22, 23)})
    log = tmp_path / "outcomes.csv"
    caplog.set_level(logging.DEBUG)
    stats = run(
        pipeline(conn, ptt, client),
        datetime(2020, 1, 1, tzinfo=UTC),
        on_progress=lambda n, outcome: append_outcomes(log, [outcome]),
    )
    by_url = {r.url: r for r in stats.rows}
    assert by_url[url(21)].outcome == OUTCOME_FAILED
    assert by_url[url(21)].detail == "欄位 quality 的型態不對：str"
    assert by_url[url(22)].outcome == OUTCOME_FAILED
    assert by_url[url(22)].detail == "Gemini 回應 HTTP 400"
    assert by_url[url(23)].outcome == OUTCOME_REVIEW

    assert ECHOED not in caplog.text
    assert ECHOED not in log.read_text(encoding="utf-8-sig")
    cached = list((tmp_path / "cache").iterdir())
    assert len(cached) == 1  # 只有成功的那篇寫入快取
    assert ECHOED not in cached[0].read_text(encoding="utf-8")
    assert written and all(ECHOED not in repr(params) for params in written)
    tags = conn.execute(
        """
        SELECT t.tag FROM remark_tag AS t
        JOIN external_review AS e ON e.remark_id = t.remark_id
        JOIN external_article AS a ON a.article_id = e.article_id
        WHERE a.original_url = %(url)s
        """,
        {"url": url(23)},
    ).fetchall()
    conn.rollback()
    assert tags == [("涼課",)]
