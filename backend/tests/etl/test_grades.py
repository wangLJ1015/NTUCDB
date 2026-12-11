"""成績表單的解析、對應與狀態（藍圖 3.0.7 P4-16、P4-17），不連資料庫與網路。"""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from etl import grades
from etl.grades import FormRow, Report, assign_statuses
from etl.nol import NolOffering, Teacher
from etl.synthetic import SITE_OPEN

AS_OF = datetime(2026, 11, 20, tzinfo=UTC)
HEADER_111 = ["時間戳記", "課程名稱\n", "授課教師", "班次", "學期"] + [
    f"{g}比例" for g in ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "F")
] + ["備註"]  # fmt: skip
HEADER_106 = ["課程名稱", "老師(班次)", "學期", "A+", "A", "A-", "B+", "B", "B-", "C+", "C",
              "C-", "F", ""]  # fmt: skip


def row_111(time="2024/1/15 下午 9:10:45", course=" 工程數學一\t", teacher="許少瑜", klass="",
            semester="1121", pcts=("18.37%", "51.02%")) -> FormRow:  # fmt: skip
    cells = [time, course, teacher, klass, semester, *pcts] + [""] * (11 - len(pcts))
    return grades.parse_row("111.csv", 1, cells, grades.detect_layout(HEADER_111))


def test_form_time_is_taipei_time() -> None:
    assert grades.parse_form_time("2024/1/15 下午 9:10:45") == datetime(
        2024, 1, 15, 13, 10, 45, tzinfo=UTC
    )
    assert grades.parse_form_time("2023/3/1 上午 12:05:00") == datetime(
        2023, 2, 28, 16, 5, tzinfo=UTC
    )
    assert grades.parse_form_time("2023/3/1 下午 12:05:00").hour == 4


@pytest.mark.parametrize(
    ("text", "expected"), [("1111", (111, 1)), ("113-2", (113, 2)), ("107-1", (107, 1))]
)
def test_semester_formats(text: str, expected: tuple[int, int]) -> None:
    assert grades.parse_semester(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("18.37%", Decimal("18.37")),
        ("11.43%%", Decimal("11.43")),  # 單純的格式差異照常解析
        ("36.76％", Decimal("36.76")),
        ("65", Decimal("65.00")),
        ("0", Decimal("0.00")),
        ("", None),
    ],
)
def test_percent_formats(text: str, expected: Decimal | None) -> None:
    assert grades.parse_pct(text) == expected


def test_unparseable_rows_are_skipped() -> None:
    assert row_111(semester="112").skip == grades.SKIP_FORMAT
    assert row_111(pcts=("和A總計8.23%",)).skip == grades.SKIP_FORMAT
    assert row_111(pcts=("以上47.53",)).skip == grades.SKIP_FORMAT
    assert row_111(pcts=()).skip == grades.SKIP_PERCENT  # 比例全空
    assert row_111(pcts=("60%", "43%")).skip == grades.SKIP_PERCENT  # 加總超過 102
    ok = row_111()
    assert ok.skip is None and ok.semester == "112-1"
    assert ok.course_name == "工程數學一" and ok.teachers == ["許少瑜"]
    assert ok.pcts[:3] == (Decimal("18.37"), Decimal("51.02"), None)


def test_semester_must_exist_and_have_ended() -> None:
    for semester in ("1110", "1151"):  # 學期碼 0；115-1 尚未結束
        row = row_111(semester=semester, time="2026/11/1 上午 9:00:00")
        grades.check_semester(row, AS_OF)
        assert row.skip == grades.SKIP_SEMESTER
    early = row_111(semester="1121", time="2024/1/2 上午 9:00:00")  # 112-1 在 1/15 結束
    grades.check_semester(early, AS_OF)
    assert early.skip == grades.SKIP_EARLY


def test_undated_rows_are_compared_with_term_end() -> None:
    """P4-r3 建議 1：沒有表單時間的列以 UNDATED_AT 和學期結束比較。"""
    for semester, expected in (("1133", None), ("1141", grades.SKIP_EARLY)):
        row = row_111(semester=semester)
        row.form_time = None  # 106–110 那份沒有時間欄
        grades.check_semester(row, AS_OF)
        assert row.submitted_at == grades.UNDATED_AT
        assert row.skip == expected


@pytest.mark.parametrize(
    ("text", "teachers", "class_code"),
    [
        ("羅聖堡(28)", ["羅聖堡"], "28"),
        ("張哲政\xa0(01)", ["張哲政"], "01"),
        ("朱忠瀚（吳美伶）（08）", ["朱忠瀚"], "08"),
        ("佘瑞琳（吳美伶助教）", ["佘瑞琳"], None),
        ("施登堯(F6)", ["施登堯"], "F6"),
        ("許 輔\xa0(02)", ["許輔"], "02"),
        ("林軒田、蔡欣穆", ["林軒田", "蔡欣穆"], None),
        ("黃芳玫 張宏浩", ["黃芳玫", "張宏浩"], None),
        ("李茂生、許恒達合授", ["李茂生", "許恒達"], None),
        ("劉⼒瑜", ["劉力瑜"], None),  # 康熙部首經 NFKC 正規化
    ],
)
def test_teacher_field(text: str, teachers: list[str], class_code: str | None) -> None:
    assert grades.parse_teachers(text) == (teachers, class_code)


def test_class_column_is_normalized() -> None:
    assert row_111(klass="3").class_code == "03"
    assert row_111(klass="C3").class_code == "C3"
    assert row_111(klass="").class_code is None


def nol(serial: str, class_code: str, teacher: str = "許少瑜", name: str = "工程數學一"):
    return NolOffering("112-1", serial, "CIE1001", class_code, name, "3.0", "501 10010",
                       [Teacher("501001", teacher)], "", "")  # fmt: skip


def match(row: FormRow, offerings: list[NolOffering]):
    return grades.match_row(
        row,
        by_teacher=lambda s, t: [o for o in offerings if o.teachers[0].name == t],
        by_course=lambda s, n: [],
    )


def test_class_code_narrows_to_a_single_offering() -> None:
    two = [nol("50001", "01"), nol("50002", "02")]
    assert match(row_111(klass="02"), two).serial_no == "50002"
    ambiguous = row_111()
    assert match(ambiguous, two) is None and ambiguous.skip == grades.SKIP_AMBIGUOUS
    wrong = row_111(klass="05")
    assert match(wrong, two) is None and wrong.skip == grades.SKIP_CLASS
    assert match(row_111(), [nol("50001", "")]).serial_no == "50001"
    missing = row_111(teacher="查無此人")
    assert match(missing, two) is None and missing.skip == grades.SKIP_NOT_FOUND


def report(line: int, when: datetime | None, submitter: int = 99) -> Report:
    row = FormRow("x.csv", line, when, "課", ["師"], None, "112-1")
    return Report(row, (112, 1, "50001"), submitter_id=submitter)


ADMINS = [(1, 2), (2, 3)]


def test_first_report_is_published_and_the_rest_are_reviewed() -> None:
    """P4-16：狀態依「送出時該班次是否已經有 Published」決定，不依投稿順序或略過的列。"""
    base = SITE_OPEN + timedelta(days=30)
    reports = [report(i, base + timedelta(days=i)) for i in range(1, 60)] + [report(0, None)]
    assign_statuses(reports, published_at={}, admins=ADMINS, as_of=AS_OF, rng=random.Random(1))
    first = min(reports, key=lambda r: r.row.submitted_at)
    assert first.row.form_time is None  # 沒有時間的列用網站開放前的固定時間，最早
    assert (first.status, first.reviewer_id, first.reviewed_at) == ("Published", None, None)
    rest = [r for r in reports if r is not first]
    assert {r.status for r in rest} == {"Pending", "Published", "Rejected"}
    for r in rest:
        if r.status == "Pending":
            assert r.reviewer_id is None and r.reviewed_at is None
        else:
            assert r.reviewer_id in (1, 2) and r.reviewed_at >= max(r.row.submitted_at, SITE_OPEN)
            assert r.reviewed_at <= AS_OF


def test_existing_published_report_makes_new_ones_pending() -> None:
    key = (112, 1, "50001")
    later = report(1, SITE_OPEN + timedelta(days=10))
    earlier_published = {key: [SITE_OPEN + timedelta(days=5)]}
    assign_statuses([later], published_at=earlier_published, admins=ADMINS, as_of=AS_OF,
                    rng=random.Random(3))  # fmt: skip
    assert not (later.status == "Published" and later.reviewer_id is None)  # 不是 G1a
    # 已公開的時間晚於送出時間：送出時還沒有 Published，直接公開
    early = report(2, SITE_OPEN + timedelta(days=1))
    assign_statuses([early], published_at=earlier_published, admins=ADMINS, as_of=AS_OF,
                    rng=random.Random(3))  # fmt: skip
    assert (early.status, early.reviewer_id) == ("Published", None)


def test_reviewer_is_never_the_submitter() -> None:
    """R-13：投稿者本身是 Admin 的使用者時，審核者是另一位 Admin。"""
    reports = [report(i, SITE_OPEN + timedelta(days=i), submitter=2) for i in range(1, 40)]
    assign_statuses(reports, published_at={}, admins=ADMINS, as_of=AS_OF, rng=random.Random(5))
    assert {r.reviewer_id for r in reports if r.reviewer_id is not None} == {2}


def test_without_review_the_rest_stay_pending() -> None:
    """藍圖 3.0.40 不產生合成資料的模式：第一份直接公開，其餘留在 Pending，不審核也不用亂數。"""
    base = SITE_OPEN + timedelta(days=30)
    reports = [report(i, base + timedelta(days=i)) for i in range(1, 20)] + [report(0, None)]
    other = Report(FormRow("x.csv", 99, base, "課", ["師"], None, "112-2"), (112, 2, "60001"))
    reports.append(other)

    class NoRandom(random.Random):
        def random(self) -> float:  # pragma: no cover - 不應該被呼叫
            raise AssertionError("不審核時不用亂數")

    assign_statuses(reports, published_at={}, admins=[], as_of=AS_OF, rng=NoRandom(), review=False)
    first = min((r for r in reports if r is not other), key=lambda r: r.row.submitted_at)
    assert first.status == "Published" and other.status == "Published"
    assert {r.status for r in reports if r not in (first, other)} == {"Pending"}
    assert {(r.reviewer_id, r.reviewed_at) for r in reports} == {(None, None)}


def test_offline_fetcher_reads_only_the_cache(tmp_path) -> None:
    """藍圖 3.0.40：只讀快取時，快取有的頁面照常讀取，沒有的直接失敗、不連網。"""
    from etl.fetch import Fetcher, FetchError

    cached = tmp_path / "page.html"
    cached.write_text("快取的頁面", encoding="utf-8")
    fetcher = Fetcher(offline=True)
    assert fetcher.get("https://example.invalid/a", cache_path=cached) == "快取的頁面"
    with pytest.raises(FetchError, match="只讀快取"):
        fetcher.get("https://example.invalid/b", cache_path=tmp_path / "missing.html")
    with pytest.raises(FetchError, match="只讀快取"):
        fetcher.get("https://example.invalid/c")
    assert fetcher.requests == 0
