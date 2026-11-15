"""M02 教師搜尋（docs/spec/query_catalog.md）。"""

from tests.queries.support.harness import Runner, column, one
from tests.queries.support.scenarios import campus

QUERY_ID = "M02"
DATASET, C = campus()
# 另外加幾位教師：與關鍵字完全相同的姓名、英文姓名、含萬用字元的姓名、系所已刪除。
LIN_SHORT = DATASET.instructor("林", "EE")  # 沒有班次
SMITH = DATASET.instructor("John Smith", "MATH")
PERCENT = DATASET.instructor("100%老師", None)
UNDERSCORE = DATASET.instructor("A_B 老師", None)
OLD_DEPT = DATASET.instructor("舊系教師", "OLDD")
# 姓名包含「John Smith」、而且班次比 John Smith 多的另一位教師。
SMITHSON = DATASET.instructor("John Smithson", "MATH")
DATASET.offering("MA1000", 115, 2, "50001", [SMITHSON])


def test_partial_match_and_known_row(run: Runner) -> None:
    assert run.check(q="張", include_deleted=False, limit=20) == [
        {
            "instructor_id": C.chang,
            "instructor_name": "張老師",
            "dept_code": None,
            "dept_name": None,
            "status": "Active",
            "offering_count": 1,
        }
    ]


def test_same_name_instructors_are_listed_separately(run: Runner) -> None:
    rows = run.check(q="王老師", include_deleted=False, limit=20)
    # 兩位都與 q 完全相同，依班次數由多到少：數學系的王老師 2 個班次，電機系 1 個。
    assert [(r["instructor_id"], r["dept_code"], r["offering_count"]) for r in rows] == [
        (C.wang_math, "MATH", 2),
        (C.wang_ee, "EE", 1),
    ]


def test_exact_match_first_then_offering_count_then_id(run: Runner) -> None:
    # 「林」與 q 完全相同，雖然沒有班次仍排在有 5 個班次的「林老師」之前。
    rows = run.check(q="林", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [LIN_SHORT, C.lin]
    rows = run.check(q="老師", include_deleted=False, limit=20)
    assert [(r["instructor_id"], r["offering_count"]) for r in rows] == [
        (C.lin, 5),
        (C.chen, 3),
        (C.wang_math, 2),
        (C.wang_ee, 1),
        (C.chang, 1),
        (PERCENT, 0),
        (UNDERSCORE, 0),
    ]


def test_trim_and_case_insensitive(run: Runner) -> None:
    # 兩位都只是部分符合，依班次數：John Smithson 1 個、John Smith 0 個。
    rows = run.check(q="  smith ", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [SMITHSON, SMITH]
    rows = run.check(q="JOHN", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [SMITHSON, SMITH]


def test_exact_match_ignores_case_and_surrounding_spaces(run: Runner) -> None:
    # 「完全相同」的比對方式與要求 1 相同：去掉前後空白、英文不分大小寫。
    for q in ("John Smith", " JOHN SMITH ", "john smith"):
        rows = run.check(q=q, include_deleted=False, limit=20)
        assert column(rows, "instructor_id") == [SMITH, SMITHSON]


def test_wildcards_are_literal(run: Runner) -> None:
    rows = run.check(q="%", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [PERCENT]
    rows = run.check(q="_", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [UNDERSCORE]
    assert run.check(q="A%B", include_deleted=False, limit=20) == []
    assert run.check(q="\\", include_deleted=False, limit=20) == []


def test_department_filter(run: Runner) -> None:
    rows = run.check(q="王", dept_code="MATH", include_deleted=False, limit=20)
    assert column(rows, "instructor_id") == [C.wang_math]
    assert run.check(q="王", dept_code="HIST", include_deleted=False, limit=20) == []


def test_deleted_instructors_only_when_requested(run: Runner) -> None:
    assert run.check(q="退休", include_deleted=False, limit=20) == []
    row = one(run.check(q="退休", include_deleted=True, limit=20))
    assert (row["instructor_id"], row["status"]) == (C.retired, "Deleted")


def test_deleted_department_is_still_shown(run: Runner) -> None:
    row = one(run.check(q="舊系", include_deleted=False, limit=20))
    assert (row["dept_code"], row["dept_name"]) == ("OLDD", "舊系所")


def test_limit(run: Runner) -> None:
    rows = run.check(q="老師", include_deleted=False, limit=2)
    assert column(rows, "instructor_id") == [C.lin, C.chen]
