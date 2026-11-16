"""匯入規則（藍圖 3.0.4 P4-5～P4-9）、文章對應（三種情況）與 Gemini 輸出的驗證。"""

from collections.abc import Callable

import pytest
from etl import courses
from etl.gemini import TAG_VOCABULARY, GeminiError, build_prompt, parse_extraction
from etl.matching import (
    CASE_MATCHED,
    CASE_NO_SEMESTER,
    CASE_NOT_FOUND,
    find_semester,
    match_article,
    parse_meta,
    teacher_matches,
)
from etl.nol import NolOffering, Teacher

DEPTS = {"2000": "理學院", "2010": "數學系", "9000": "電機資訊學院", "9020": "資訊工程學系"}


def offering(
    serial: str = "10001",
    *,
    semester: str = "115-1",
    code: str = "MATH1211",
    name: str = "微積分一",
    ident: str = "201 49570",
    credits: str = "3.0",
    teachers: list[Teacher] | None = None,
    class_code: str = "",
) -> NolOffering:
    return NolOffering(
        semester=semester,
        serial_no=serial,
        course_code=code,
        class_code=class_code,
        course_name=name,
        credits_text=credits,
        course_identifier=ident,
        teachers=[Teacher("201249", "郭孝豪")] if teachers is None else teachers,
        schedule_text="二6,7",
        location_text="新204",
    )


# ---- P4-5～P4-9 ------------------------------------------------------------


def test_identifier_e_variant_is_normalized() -> None:
    assert courses.normalize_identifier("002E50010") == "002 50010"
    assert courses.normalize_identifier("201 49570") == "201 49570"


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"ident": "TA0EUG004"}, courses.EXCLUDE_CROSS_SCHOOL),
        ({"ident": "TB11320009"}, courses.EXCLUDE_CROSS_SCHOOL),
        ({"teachers": []}, courses.EXCLUDE_NO_TEACHER),
        ({"credits": "0.0", "code": "MATH8000"}, courses.EXCLUDE_ZERO_CREDIT),
        ({"credits": "1.5"}, courses.EXCLUDE_FRACTIONAL),
        ({"ident": "P01 12345"}, courses.EXCLUDE_NO_DEPT),
    ],
)
def test_exclusion_rules(kwargs: dict, reason: str) -> None:
    plan = courses.plan_offerings([offering(**kwargs)], DEPTS)
    assert plan.offerings == []
    assert plan.excluded == {reason: 1}


@pytest.mark.parametrize("code", ["MilTr1006", "AdvEng2005"])
def test_zero_credit_military_training_and_advanced_english_are_kept(code: str) -> None:
    plan = courses.plan_offerings([offering(code=code, credits="0.0")], DEPTS)
    assert len(plan.offerings) == 1
    assert plan.courses[code]["credits"] == 0


def test_plan_builds_departments_courses_terms_and_instructors() -> None:
    plan = courses.plan_offerings(
        [
            offering("10001", class_code="01"),
            offering("10002", class_code="02", ident="201E49570",
                     teachers=[Teacher("902001", "王小明"), Teacher("000001", "兼任老師")]),
        ],
        DEPTS,
    )  # fmt: skip
    assert set(plan.departments) == {"2010", "9020"}
    assert plan.departments["2010"] == ("數學系", "理學院")
    assert plan.courses["MATH1211"]["course_identifier"] == "201 49570"
    assert plan.courses["MATH1211"]["dept_code"] == "2010"
    assert plan.terms == {("MATH1211", 115, 1): "微積分一"}
    assert plan.instructors == {
        courses.InstructorKey("郭孝豪", "2010"),
        courses.InstructorKey("王小明", "9020"),
        courses.InstructorKey("兼任老師", None),  # P4-6：共用代號 000001 → 系所為空
    }


def test_one_identifier_for_two_course_codes_keeps_the_first() -> None:
    plan = courses.plan_offerings([offering("1", code="A1"), offering("2", code="B2")], DEPTS)
    assert list(plan.courses) == ["A1"]
    assert plan.excluded == {courses.EXCLUDE_CONFLICT: 1}


def test_long_text_is_clipped_to_the_column_length() -> None:
    off = offering()
    off.schedule_text = "一" * 120
    plan = courses.plan_offerings([off], DEPTS)
    assert len(plan.offerings[0].schedule_text) == 100


# ---- 文章的學期、教師與課名 -------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("114-2", "114-2"),
        ("110 - 1", "110-1"),
        ("110上", "110-1"),
        ("109學年度第2學期", "109-2"),
        ("(111-1)", "111-1"),
        ("沒有學期", None),
        ("2023-1", None),
    ],
)
def test_find_semester(text: str, expected: str | None) -> None:
    assert find_semester(text) == expected


def test_parse_meta_from_title() -> None:
    meta = parse_meta("[評價] 114-2 郭昱瑩 社會科學研究方法", "")
    assert (meta.semester, meta.teacher, meta.course_name, meta.multi_course) == (
        "114-2",
        "郭昱瑩",
        "社會科學研究方法",
        False,
    )


def test_parse_meta_takes_the_semester_from_the_body_template() -> None:
    body = "      哪一學年度修課：\n\n        112-1\n\n      ψ 授課教師\n\n        王小明\n"
    meta = parse_meta("[評價] 王小明 資料結構", body)
    assert meta.semester == "112-1"
    assert "學期取自內文" in meta.notes


@pytest.mark.parametrize(
    "title",
    ["[評價] 113-1 王小明 微積分、線性代數", "[評價] 113-1 王小明 普物+普化"],
)
def test_multi_course_titles(title: str) -> None:
    assert parse_meta(title, "").multi_course


def test_two_templates_in_the_body_mean_two_courses() -> None:
    body = "哪一學年度修課：\n 113-1\n...\n哪一學年度修課：\n 113-2\n"
    assert parse_meta("[評價] 113-1 王小明 微積分", body).multi_course


def test_masked_teacher_names() -> None:
    assert teacher_matches("王○明", "王小明")
    assert not teacher_matches("王○明", "王大華")
    assert not teacher_matches("王小", "王小明")


# ---- 三種對應情況 ----------------------------------------------------------


def lookups(table: dict[str, list[NolOffering]]) -> dict[str, Callable]:
    def by_teacher(semester: str, teacher: str) -> list[NolOffering]:
        return [o for o in table.get(semester, []) if any(t.name == teacher for t in o.teachers)]

    def by_course(semester: str, name: str) -> list[NolOffering]:
        return [o for o in table.get(semester, []) if name in o.course_name]

    return {"by_teacher": by_teacher, "by_course": by_course}


TABLE = {
    "114-2": [
        offering("29346", semester="114-2", code="LAW1", name="法律史", ident="A01 00001",
                 teachers=[Teacher("A01001", "王泰升")]),
        offering("28303", semester="114-2", code="LAW2", name="法律史專題研究一",
                 ident="A01 00002", teachers=[Teacher("A01001", "王泰升")]),
        offering("15886", semester="114-2", code="FOOD", name="可可與巧克力學",
                 ident="B01 00003", teachers=[Teacher("B01001", "王裕文")]),
        offering("40001", semester="114-2", code="PE1", name="健康體適能", ident="002 50010",
                 class_code="01", teachers=[Teacher("002001", "魏均珩")]),
        offering("40002", semester="114-2", code="PE1", name="健康體適能", ident="002 50010",
                 class_code="02", teachers=[Teacher("002001", "魏均珩")]),
    ],
    "114-1": [
        offering("30001", semester="114-1", code="ECON", name="計量經濟理論一", ident="C01 1",
                 teachers=[Teacher("C01001", "楊睿中")]),
    ],
}  # fmt: skip
FALLBACK = ["114-2", "114-1"]


def run_match(title: str):
    return match_article(parse_meta(title, ""), **lookups(TABLE), fallback_semesters=FALLBACK)


def test_case_1_exact_course_name_wins_over_partial_matches() -> None:
    result = run_match("[評價] 114-2 王泰升 法律史")
    assert result.case == CASE_MATCHED
    assert result.offering.serial_no == "29346"


def test_case_1_nickname_matches_when_the_teacher_has_only_that_course() -> None:
    result = run_match("[評價] 114-2 王裕文 那些年巧克力教會我的事")
    assert result.case == CASE_MATCHED
    assert result.offering.serial_no == "15886"


def test_case_1_any_of_several_teachers() -> None:
    result = run_match("[評價] 114-1 謝志昇/楊睿中 計量經濟理論一")
    assert result.case == CASE_MATCHED
    assert result.offering.serial_no == "30001"


def test_case_1_masked_teacher_uses_the_course_name() -> None:
    result = run_match("[評價] 114-2 王○升 法律史")
    assert result.case == CASE_MATCHED
    assert result.offering.serial_no == "29346"


def test_case_2_several_classes_in_the_semester() -> None:
    result = run_match("[評價] 114-2 魏均珩 健康體適能")
    assert result.case == CASE_NO_SEMESTER
    assert result.offering is None


def test_case_2_no_semester_but_course_and_teacher_exist() -> None:
    result = run_match("[評價] 王泰升 法律史")
    assert result.case == CASE_NO_SEMESTER


def test_case_2_wrong_semester_but_found_in_another() -> None:
    assert run_match("[評價] 114-2 楊睿中 計量經濟理論一").case == CASE_NO_SEMESTER


def test_case_3_not_found_anywhere() -> None:
    result = run_match("[評價] 114-2 不存在 某某課")
    assert result.case == CASE_NOT_FOUND
    assert result.offering is None
    assert run_match("[評價] 只有一個詞").case == CASE_NOT_FOUND


# ---- Gemini 輸出 -----------------------------------------------------------


def test_prompt_contains_the_scale_and_the_vocabulary() -> None:
    prompt = build_prompt("[評價] 標題", "內文")
    assert "分數越高負擔越輕" in prompt  # BR-15
    assert all(tag in prompt for tag in TAG_VOCABULARY)


def test_extraction_is_validated() -> None:
    result = parse_extraction(
        {"quality": 4, "coolness": 2, "sweetness": 5, "substance": 3,
         "tags": ["涼課", "不存在的標籤", "涼課", "甜課"], "course_count": 1},
        "model-x",
    )  # fmt: skip
    assert result.scores == (4, 2, 5, 3)
    assert result.tags == ("涼課", "甜課")
    assert result.model == "model-x"
    with pytest.raises(GeminiError):
        parse_extraction(
            {"quality": 6, "coolness": 2, "sweetness": 5, "substance": 3, "tags": [],
             "course_count": 1},
            "m",
        )  # fmt: skip
    with pytest.raises(GeminiError):
        parse_extraction({"quality": 3}, "m")


# ---- 查其他學期的範圍與對應紀錄 -----------------------------------------------


def test_fallback_semesters_are_limited_to_neighbours() -> None:
    from datetime import UTC, datetime

    from etl.articles import fallback_for, semester_of_date

    posted = datetime(2025, 3, 1, tzinfo=UTC)
    assert fallback_for(parse_meta("[評價] 113-1 王小明 微積分", ""), posted, "115-1") == [
        "112-2",
        "112-1",
        "113-2",
        "114-1",
    ]
    assert fallback_for(parse_meta("[評價] 114-2 王小明 微積分", ""), posted, "115-1") == [
        "114-1",
        "113-2",
        "115-1",
    ]
    assert fallback_for(parse_meta("[評價] 王小明 微積分", ""), posted, "115-1") == [
        "113-2",
        "113-1",
        "112-2",
        "112-1",
    ]
    assert semester_of_date(datetime(2026, 1, 10, tzinfo=UTC)) == "114-1"
    assert semester_of_date(datetime(2026, 8, 31, 20, tzinfo=UTC)) == "115-1"  # 台北已是 9/1


def test_outcome_log_survives_interruptions(tmp_path) -> None:
    from datetime import UTC, datetime

    from etl import articles

    log = tmp_path / "outcomes.csv"
    now = datetime(2026, 1, 1, tzinfo=UTC)
    articles.append_outcomes(
        log, [articles.ArticleOutcome("u1", "t1", now, 1, articles.OUTCOME_REVIEW)]
    )
    articles.append_outcomes(
        log,
        [
            articles.ArticleOutcome("u2", "t2", now, None, articles.OUTCOME_FAILED, "x"),
            articles.ArticleOutcome("u3", "t3", now, None, articles.OUTCOME_EXISTING),
            articles.ArticleOutcome("u4", "t4", now, 3, articles.OUTCOME_PENDING, "114-1 查不到"),
            articles.ArticleOutcome("u1", "t1", now, None, articles.OUTCOME_EXISTING),
        ],
    )
    assert articles.known_outcome_urls(log) == {"u1", "u4"}
    summary = articles.summarize_outcomes(log)
    assert summary["articles"] == 2
    assert summary["cases"] == {"1": 1, "3": 1}
    assert summary["details_case_2_3"] == {"3：S 查不到": 1}
