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


ECHOED = "合成的文章內文：這段文字不能出現在任何錯誤訊息裡"


def _message_chain(exc: BaseException) -> str:
    """例外與它串接的所有例外（traceback 會印出的部分）的訊息。"""
    import traceback

    return "".join(traceback.format_exception(exc))


@pytest.mark.parametrize(
    "payload",
    [
        {"quality": ECHOED, "coolness": 2, "sweetness": 5, "substance": 3, "tags": [],
         "course_count": 1},
        {"quality": 3, "coolness": 2, "sweetness": 5, "substance": 3, "tags": ECHOED,
         "course_count": {"text": ECHOED}},
        {"quality": 3, "coolness": 2, "sweetness": 5, "substance": 3, "tags": [],
         "note": ECHOED},
        [ECHOED],
    ],
)  # fmt: skip
def test_extraction_errors_do_not_echo_the_model_output(payload) -> None:
    """藍圖 3.0.24 J17-2：錯誤訊息只留欄位名稱與型態，不帶模型輸出（H-14）。"""
    with pytest.raises(GeminiError) as info:
        parse_extraction(payload, "m")
    assert ECHOED not in _message_chain(info.value)


def test_extraction_error_names_the_field() -> None:
    with pytest.raises(GeminiError, match="quality.*str"):
        parse_extraction({"quality": ECHOED}, "m")
    with pytest.raises(GeminiError) as info:  # 只寫哪些欄位超出範圍，不帶模型回傳的值
        parse_extraction(
            {"quality": 6, "coolness": 2, "sweetness": 0, "substance": 3, "tags": [],
             "course_count": 1},
            "m",
        )  # fmt: skip
    assert str(info.value) == "分數超出 1–5：quality、sweetness"
    with pytest.raises(GeminiError, match="缺少欄位 tags"):
        parse_extraction(
            {"quality": 3, "coolness": 2, "sweetness": 5, "substance": 3, "course_count": 1}, "m"
        )


def test_http_error_keeps_only_the_status_code(monkeypatch, tmp_path) -> None:
    """非重試的 HTTP 錯誤：錯誤訊息只有狀態碼，不帶服務商的回應（J17-2）。"""
    import io
    import urllib.error

    from etl import gemini

    def fail(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 400, "Bad Request", {}, io.BytesIO(ECHOED.encode())
        )

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fail)
    client = gemini.GeminiClient("key", tmp_path, min_interval=0)
    with pytest.raises(GeminiError) as info:
        client.extract("https://example.test/a", "標題", ECHOED)
    assert str(info.value) == "Gemini 回應 HTTP 400"
    assert ECHOED not in _message_chain(info.value)
    assert list(tmp_path.iterdir()) == []  # 失敗時不寫快取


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
    assert summary["case_1_outcomes"] == {articles.OUTCOME_REVIEW: 1}


def test_case_1_outcomes_name_the_backfill_failure(tmp_path) -> None:
    """P4-r1 建議 3：情況 1 卻沒有建立評價的文章，單獨列出原因。"""
    from datetime import UTC, datetime

    from etl import articles

    log = tmp_path / "outcomes.csv"
    now = datetime(2026, 1, 1, tzinfo=UTC)
    failed = articles.BACKFILL_FAILED + courses.EXCLUDE_NO_DEPT
    articles.append_outcomes(
        log,
        [
            articles.ArticleOutcome("u1", "t", now, 1, articles.OUTCOME_REVIEW),
            articles.ArticleOutcome("u2", "t", now, 1, articles.OUTCOME_PENDING, failed),
            articles.ArticleOutcome("u3", "t", now, 1, articles.OUTCOME_MULTI, "Gemini 判斷"),
            articles.ArticleOutcome("u4", "t", now, 1, articles.OUTCOME_EXISTING, "補記對應情況"),
        ],
    )
    assert articles.summarize_outcomes(log)["case_1_outcomes"] == {
        articles.OUTCOME_REVIEW: 1,
        f"{articles.OUTCOME_PENDING}（{failed}）": 1,
        articles.OUTCOME_MULTI: 1,
        "已收錄，補記對應情況（本次未寫入）": 1,
    }


# ---- 3.0.5 P4-10、P4-11 與 P4-r1 建議 ----------------------------------------

PROGRAMS = {"P010": "中等學校教育學程", "P370": "創意創業學程"}


def test_program_course_gets_a_program_department() -> None:
    """P4-10：識別碼對不到系所時改對學程，學院記為「未隸屬學院」。"""
    plan = courses.plan_offerings(
        [offering(code="EduTch5102", ident="P01 U0010", teachers=[Teacher("P01001", "某老師")])],
        DEPTS,
        programs=PROGRAMS,
    )
    assert plan.courses["EduTch5102"]["dept_code"] == "P010"
    assert plan.departments == {"P010": ("中等學校教育學程", courses.NO_COLLEGE)}
    # 教師的所屬系所仍只對系所（P4-6），不對學程
    assert plan.instructors == {courses.InstructorKey("某老師", None)}


def test_unit_without_a_name_on_the_course_site_is_excluded() -> None:
    """系所與學程都查不到單位名稱（例：405）時才不匯入。"""
    plan = courses.plan_offerings([offering(ident="405 50900")], DEPTS, programs=PROGRAMS)
    assert plan.offerings == []
    assert plan.excluded == {courses.EXCLUDE_NO_DEPT: 1}


def test_identifier_that_belongs_to_another_course_code_is_excluded() -> None:
    """P4-11：同一個課號在後面的班次換了識別碼，衝突的班次不匯入。"""
    plan = courses.plan_offerings([offering("1"), offering("2", ident="201 99999")], DEPTS)
    assert len(plan.offerings) == 1
    assert plan.excluded == {courses.EXCLUDE_CONFLICT: 1}


def test_different_names_for_one_course_term_are_recorded() -> None:
    """P4-r1 建議 11：保留第一個課名，差異記在 term_name_conflicts。"""
    plan = courses.plan_offerings(
        [offering("1", class_code="01"), offering("2", class_code="02", name="微積分甲")], DEPTS
    )
    assert plan.terms == {("MATH1211", 115, 1): "微積分一"}
    assert plan.term_name_conflicts == [
        courses.TermNameConflict("MATH1211", 115, 1, "微積分一", "微積分甲")
    ]


def test_output_files_are_named_after_the_env_file() -> None:
    """P4-r1 建議 7：production 與開發 branch 的對應紀錄分開。"""
    from pathlib import Path

    from etl.cli import run_label

    assert run_label(Path(".env"), "dev") == "env_dev"
    assert run_label(Path(".env.prod"), "dev") == "env-prod_dev"
    assert run_label(Path("/x/.env"), "test") == "env_test"


class _FakeSheetConn:
    def __init__(self, with_review: int, without: int) -> None:
        self.results = [
            [(f"https://r/{i:03d}", f"有評價 {i}") for i in range(with_review)],
            [(f"https://n/{i:03d}", f"只存文章 {i}") for i in range(without)],
        ]

    def execute(self, sql: str):
        rows = self.results.pop(0)

        class _Cursor:
            def fetchall(self):
                return rows

        return _Cursor()

    def rollback(self) -> None:
        pass


def test_annotation_sheet_does_not_reveal_the_group(tmp_path) -> None:
    """P4-r1 建議 6：洗牌後才編號；雙人標註兩組都有。"""
    import csv

    from etl import annotation

    path = annotation.write_sheet(_FakeSheetConn(100, 30), tmp_path)
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["sample_id"] for r in rows] == [f"S{i:02d}" for i in range(1, 51)]
    doubles = [r for r in rows if r["double"] == "是"]
    assert rows[: len(doubles)] == doubles  # 雙人的放最前面
    assert sum(r["url"].startswith("https://r/") for r in doubles) == 8
    assert sum(r["url"].startswith("https://n/") for r in doubles) == 2
    without = [i for i, r in enumerate(rows) if r["url"].startswith("https://n/")]
    assert len(without) == 10 and without != list(range(40, 50))  # 不是集中在最後 10 個編號


def test_annotation_mapping_uses_semester_teacher_and_course_name() -> None:
    """3.0.10 P4-26：以學期、教師、課名比對，不用流水號；課名正規化後相同或互相包含。"""
    from etl.annotation import course_names_match, human_offering, offering_matches

    def row(**values: str) -> dict[str, str]:
        base = {"semester": "109-2", "serial_no": "99999", "teacher": "崔茂培",
                "course_name": "微積分4-在經濟商管的應用", "multi_course": ""}  # fmt: skip
        return {**base, **values}

    teachers = ["崔茂培"]
    assert offering_matches(human_offering(row()), "109-2", teachers, "微積分4 ─ 在經濟商管的應用")
    assert offering_matches(human_offering(row(semester="109-2 ")), "109-2", teachers, "微積分4")
    assert not offering_matches(human_offering(row()), "109-1", teachers, "微積分4")
    assert not offering_matches(human_offering(row()), "109-2", ["陳炳宇"], "微積分4")
    assert not offering_matches(human_offering(row()), "109-2", teachers, "線性代數")
    assert offering_matches(
        human_offering(row(teacher="陳炳宇")), "109-2", ["崔茂培", "陳炳宇"], "微積分4"
    )  # 標註的教師在授課教師中即可
    # P4-29：先去掉全形與半形括號及括號內的文字，再正規化比較
    assert course_names_match("日文一上 (A)", "日文一上（A）")
    assert course_names_match("運動與體重管理 (專項體育)", "運動與體重管理（選修體育）")
    assert course_names_match("壁球初級（選修體育(A)）", "壁球初級")
    assert not course_names_match("(專項體育)", "（專項體育）")  # 去掉後是空字串，不算相同
    assert not course_names_match("日文一上（A）", "日文二上（A）")
    assert not course_names_match("", "日文一上")
    # 多個學期、空白學期或多課：標註者認為無法對應到單一班次
    assert human_offering(row(semester="110-1, 110-2")) is None
    assert human_offering(row(semester="")) is None
    assert human_offering(row(multi_course="是")) is None
    assert not offering_matches(None, "109-2", teachers, "微積分4")


def test_fetch_retries_an_incomplete_response(monkeypatch, tmp_path) -> None:
    """回應讀到一半中斷（http.client.IncompleteRead）時重試，不讓整批中止。"""
    import http.client

    from etl import fetch

    calls = []

    class _Response:
        headers = type("H", (), {"get_content_charset": staticmethod(lambda: "utf-8")})()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            calls.append(1)
            if len(calls) == 1:
                raise http.client.IncompleteRead(b"partial", 10)
            return "完整".encode()

    monkeypatch.setattr(fetch.urllib.request, "urlopen", lambda *a, **k: _Response())
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    fetcher = fetch.Fetcher(delay=0)
    assert fetcher.get("https://example.invalid/", cache_path=tmp_path / "x.html") == "完整"
    assert len(calls) == 2
