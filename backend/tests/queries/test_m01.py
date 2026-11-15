"""M01 系所列表（docs/spec/query_catalog.md）。"""

from tests.queries.support.harness import Runner, column
from tests.queries.support.scenarios import ARTS, ENGINEERING, SCIENCE, campus

QUERY_ID = "M01"
DATASET, C = campus()


def test_active_departments_with_course_counts(run: Runner) -> None:
    rows = run.check(include_deleted=False)
    assert [tuple(row.values()) for row in rows] == [
        ("HIST", "歷史學系", ARTS, "Active", 0),
        ("MATH", "數學系", SCIENCE, "Active", 1),
        ("CSIE", "資訊工程學系", ENGINEERING, "Active", 4),
        ("EE", "電機工程學系", ENGINEERING, "Active", 1),
    ]
    assert list(rows[0]) == ["dept_code", "dept_name", "college_name", "status", "course_count"]


def test_department_without_courses_is_listed_with_zero(run: Runner) -> None:
    rows = {row["dept_code"]: row for row in run.check(include_deleted=False)}
    assert rows["HIST"]["course_count"] == 0


def test_merged_and_deleted_courses_are_not_counted(run: Runner) -> None:
    rows = {row["dept_code"]: row for row in run.check(include_deleted=False)}
    # CSIE 有 6 門課，其中 CS3001、CS3002 已併入他課；MATH 的 MA9000 已刪除。
    assert rows["CSIE"]["course_count"] == 4
    assert rows["MATH"]["course_count"] == 1


def test_deleted_departments_only_when_requested(run: Runner) -> None:
    assert "OLDD" not in column(run.check(include_deleted=False), "dept_code")
    rows = run.check(include_deleted=True)
    assert column(rows, "dept_code") == ["HIST", "MATH", "OLDD", "CSIE", "EE"]
    deleted = rows[2]
    assert (deleted["status"], deleted["course_count"]) == ("Deleted", 0)
