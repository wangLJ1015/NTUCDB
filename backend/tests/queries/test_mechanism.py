"""P3 關卡：用不在查詢目錄內的示範查詢（demo/）驗證測試機制。

示範查詢的功能不屬於 docs/spec/query_catalog.md 的任何查詢：D01 各學院的系所數、
D02（MongoDB）每位訪客的搜尋次數、D03 各帳號狀態的使用者名單。D03 的回傳欄位含
numeric、timestamptz 與內含時間的 jsonb，用來驗證這些型態在真正執行查詢時的比對。
這裡確認合約測試在三種情況下的反應都正確：

* 查詢檔空白：測試標記為待完成（xfail），API 回 501 與查詢代號。
* 查詢寫對：通過。
* 查詢寫錯（欄位、型態、內容、參數、寫入資料）：失敗，而且訊息指出錯在哪裡。
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_error_handlers
from app.queries import (
    QueryCatalog,
    QueryFile,
    QueryFileError,
    QueryNotImplemented,
    QueryParamError,
    SqlQueryRepository,
    parse_query_file,
    render_pipeline,
)
from tests.queries.conftest import FAKE_NOW, build_runner
from tests.queries.support.dataset import T0, ts
from tests.queries.support.harness import ContractViolation, Runner
from tests.queries.support.scenarios import ARTS, ENGINEERING, SCIENCE, campus
from tests.queries.support.world import World, order_by, rnd

DEMO_FILE = Path(__file__).parent / "demo" / "D01.sql"
MONGO_DEMO_FILE = Path(__file__).parent / "demo" / "D02.mongo.jsonc"
STATUS_DEMO_FILE = Path(__file__).parent / "demo" / "D03.sql"
QUERY_ID = "D01"
EVENT_COLLECTION = "search_events"
DATASET, C = campus()
for _visitor, _minute in (("v1", 1), ("v1", 2), ("v1", 3), ("v2", 4), ("v2", 5), ("v3", 6)):
    DATASET.search_event("demo", ts(f"2026-03-02 10:0{_minute}"), _visitor, 1)
DATASET.search_event("demo", ts("2026-02-01 10:00"), "v3", 1)
# D03 用：兩位建立時間較晚的使用者（其餘七位都在 2026-01-01 09:00 建立）。
GINA = DATASET.user("gina", created_at=ts("2026-02-10 08:30"))
HANK = DATASET.user("hank", status="Deleted", created_at=ts("2026-02-11 21:15"))


def demo_oracle(w: World, p: dict[str, Any]) -> list[dict[str, Any]]:
    """示範查詢的預期結果，寫法與 support/oracles.py 相同。"""
    colleges: dict[str, list[str]] = {}
    for dept in w.depts.values():
        if dept["status"] == "Active" or p["include_deleted"]:
            colleges.setdefault(dept["college_name"], []).append(dept["dept_code"])
    rows = [
        {"college_name": name, "dept_count": len(codes), "dept_codes": sorted(codes)}
        for name, codes in colleges.items()
        if len(codes) >= p["min_depts"]
    ]
    return order_by(rows, (lambda r: r["dept_count"], "desc"), (lambda r: r["college_name"], "asc"))


ORACLE = demo_oracle


def variant(tmp_path: Path, edit: Callable[[str], str]) -> QueryFile:
    """把示範查詢改寫後存成另一個查詢檔。"""
    path = tmp_path / "D01.sql"
    path.write_text(edit(DEMO_FILE.read_text(encoding="utf-8")), encoding="utf-8")
    return parse_query_file(path)


def blank(text: str) -> str:
    head, rest = text.split("-- BEGIN SQL\n")
    return head + "-- BEGIN SQL\n\n-- END SQL\n"


@pytest.fixture(params=["fake", "sql"])
def demo(request: pytest.FixtureRequest) -> Runner:
    return build_runner(request, parse_query_file(DEMO_FILE), request.param)


@pytest.fixture
def sql_runner(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[..., Runner]:
    """以改寫過的示範查詢建立真正連資料庫的 Runner。"""

    def make(edit: Callable[[str], str]) -> Runner:
        return build_runner(request, variant(tmp_path, edit), "sql")

    return make


# ---- 查詢寫對 --------------------------------------------------------------


def test_correct_query_matches_known_answers(demo: Runner) -> None:
    assert demo.check(include_deleted=False, min_depts=1) == [
        {"college_name": ENGINEERING, "dept_count": 2, "dept_codes": ["CSIE", "EE"]},
        {"college_name": ARTS, "dept_count": 1, "dept_codes": ["HIST"]},
        {"college_name": SCIENCE, "dept_count": 1, "dept_codes": ["MATH"]},
    ]
    assert demo.check(include_deleted=True, min_depts=2) == [
        {"college_name": SCIENCE, "dept_count": 2, "dept_codes": ["MATH", "OLDD"]},
        {"college_name": ENGINEERING, "dept_count": 2, "dept_codes": ["CSIE", "EE"]},
    ]
    assert demo.check(include_deleted=True, min_depts=3) == []


def test_missing_or_extra_parameters_are_rejected(demo: Runner) -> None:
    with pytest.raises(QueryParamError, match="缺少 min_depts"):
        demo(include_deleted=False)
    with pytest.raises(QueryParamError, match="多了 limit"):
        demo(include_deleted=False, min_depts=1, limit=5)


# ---- 查詢檔空白 ------------------------------------------------------------


def test_blank_query_is_marked_pending(request: pytest.FixtureRequest, tmp_path: Path) -> None:
    query = variant(tmp_path, blank)
    assert query.is_blank
    with pytest.raises(pytest.xfail.Exception, match="等待 D01"):
        build_runner(request, query, "sql")
    # fake 那一輪不受影響：查詢檔空白時 agent 的測試照常進行。
    runner = build_runner(request, query, "fake")
    assert len(runner(include_deleted=False, min_depts=1)) == 3


def test_blank_query_raises_not_implemented(tmp_path: Path) -> None:
    variant(tmp_path, blank)
    repository = SqlQueryRepository(conn=None, catalog=QueryCatalog(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(QueryNotImplemented) as excinfo:
        repository.run("D01", {"include_deleted": False, "min_depts": 1})
    assert excinfo.value.query_id == "D01"


def test_api_answers_501_with_query_id(tmp_path: Path) -> None:
    variant(tmp_path, blank)
    repository = SqlQueryRepository(conn=None, catalog=QueryCatalog(tmp_path))  # type: ignore[arg-type]
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/api/demo")
    def read_demo() -> list[dict[str, Any]]:
        return repository.run("D01", {"include_deleted": False, "min_depts": 1})

    @app.get("/api/other")
    def read_other() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app)
    response = client.get("/api/demo")
    assert response.status_code == 501
    assert response.json() == {
        "error": {
            "code": "query_not_implemented",
            "message": "查詢 D01 尚未完成",
            "query_id": "D01",
            "details": [],
        }
    }
    # 其餘端點照常運作（藍圖第 4 節）。
    assert client.get("/api/other").json() == {"ok": True}


# ---- 查詢寫錯 --------------------------------------------------------------


def test_wrong_rows_fail_with_a_readable_diff(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(lambda text: text.replace(" OR %(include_deleted)s", " OR true"))
    with pytest.raises(AssertionError) as excinfo:
        runner.check(include_deleted=False, min_depts=1)
    message = str(excinfo.value)
    assert "D01 的結果與預期不同" in message
    assert "dept_count：預期 1，實際 2" in message
    assert "include_deleted" in message


def test_wrong_order_fails(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(lambda text: text.replace("dept_count DESC", "dept_count ASC"))
    with pytest.raises(AssertionError, match="college_name：預期"):
        runner.check(include_deleted=False, min_depts=1)


def test_column_order_must_match(sql_runner: Callable[..., Runner]) -> None:
    def swap(text: str) -> str:
        return text.replace(
            "    college_name::text AS college_name,\n    count(*) AS dept_count,\n",
            "    count(*) AS dept_count,\n    college_name::text AS college_name,\n",
        )

    with pytest.raises(ContractViolation, match="順序不同"):
        sql_runner(swap)(include_deleted=False, min_depts=1)


def test_missing_and_extra_columns_are_reported(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(
        lambda text: text.replace("AS dept_count", "AS n").replace("BY dept_count", "BY n")
    )
    with pytest.raises(ContractViolation, match="缺少 dept_count；多了 n"):
        runner(include_deleted=False, min_depts=1)


def test_column_types_must_match(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(lambda text: text.replace("count(*) AS", "count(*)::int AS"))
    with pytest.raises(ContractViolation, match="dept_count 應為 bigint，實際是 integer"):
        runner(include_deleted=False, min_depts=1)


def test_undeclared_parameters_are_rejected(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(lambda text: text.replace("%(min_depts)s", "%(threshold)s"))
    with pytest.raises(ContractViolation, match="檔頭沒有列出的參數：threshold"):
        runner(include_deleted=False, min_depts=1)


def test_unescaped_percent_is_explained(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(
        lambda text: text.replace("WHERE status", "WHERE dept_code LIKE '%' AND status")
    )
    with pytest.raises(ContractViolation, match="百分號要寫成 %%"):
        runner(include_deleted=False, min_depts=1)


def test_queries_must_be_read_only(sql_runner: Callable[..., Runner]) -> None:
    def write(text: str) -> str:
        head = text.split("-- BEGIN SQL\n")[0]
        return (
            head
            + "-- BEGIN SQL\n"
            + "DELETE FROM department WHERE %(include_deleted)s AND %(min_depts)s > 0\n"
            + "RETURNING college_name::text, 1::bigint AS dept_count, "
            + "ARRAY[dept_code::text] AS dept_codes\n"
            + "-- END SQL\n"
        )

    runner = sql_runner(write)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        runner(include_deleted=True, min_depts=1)
    # 失敗的查詢不影響同一個交易中後續的查詢，資料也還在。
    correct = sql_runner(lambda text: text)
    assert len(correct.check(include_deleted=True, min_depts=1)) == 3


def test_sql_errors_do_not_break_later_queries(sql_runner: Callable[..., Runner]) -> None:
    runner = sql_runner(lambda text: text.replace("FROM department", "FROM no_such_table"))
    with pytest.raises(psycopg.errors.UndefinedTable):
        runner(include_deleted=False, min_depts=1)
    correct = sql_runner(lambda text: text)
    assert len(correct.check(include_deleted=False, min_depts=1)) == 3


# ---- numeric、timestamptz 與內含時間的 jsonb（D03）-------------------------


def status_demo_oracle(w: World, p: dict[str, Any]) -> list[dict[str, Any]]:
    since = p["created_since"]
    picked = [u for u in w.users.values() if since is None or u["created_at"] >= since]
    groups: dict[str, list[dict[str, Any]]] = {}
    for user in picked:
        groups.setdefault(user["account_status"], []).append(user)
    rows = [
        {
            "account_status": status,
            "user_count": len(users),
            "share": rnd(Fraction(len(users), len(picked))),
            "first_created_at": min(u["created_at"] for u in users),
            "users": [
                {"user_id": u["user_id"], "username": u["username"], "created_at": u["created_at"]}
                for u in sorted(users, key=lambda u: u["user_id"])
            ],
        }
        for status, users in groups.items()
    ]
    return order_by(
        rows, (lambda r: r["user_count"], "desc"), (lambda r: r["account_status"], "asc")
    )


@pytest.fixture
def status_runner(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[..., Runner]:
    """D03 的 Runner；`mode` 是 fake 或 sql，`edit` 可以把查詢改壞。"""

    def make(mode: str = "sql", edit: Callable[[str], str] = lambda text: text) -> Runner:
        path = tmp_path / "D03.sql"
        path.write_text(edit(STATUS_DEMO_FILE.read_text(encoding="utf-8")), encoding="utf-8")
        query = parse_query_file(path)
        if mode == "fake":
            return Runner(query, "fake", DATASET, now=FAKE_NOW, oracle=status_demo_oracle)
        conn, now = request.getfixturevalue("loaded_db")
        return Runner(query, "sql", DATASET, now=now, conn=conn, oracle=status_demo_oracle)

    return make


@pytest.mark.parametrize("mode", ["fake", "sql"])
def test_known_answers_with_times_inside_json(
    status_runner: Callable[..., Runner], mode: str
) -> None:
    """已知答案直接寫成 datetime 與 Decimal，兩種執行方式都要能用 == 比較。"""
    runner = status_runner(mode)
    rows = runner.check(created_since=ts("2026-02-01 00:00"))
    assert rows == [
        {
            "account_status": "Active",
            "user_count": 1,
            "share": Decimal("0.50"),
            "first_created_at": ts("2026-02-10 08:30"),
            "users": [{"user_id": GINA, "username": "gina", "created_at": ts("2026-02-10 08:30")}],
        },
        {
            "account_status": "Deleted",
            "user_count": 1,
            "share": Decimal("0.50"),
            "first_created_at": ts("2026-02-11 21:15"),
            "users": [{"user_id": HANK, "username": "hank", "created_at": ts("2026-02-11 21:15")}],
        },
    ]
    rows = runner.check()  # created_since 省略，視為空值
    assert [(r["account_status"], r["user_count"], r["share"]) for r in rows] == [
        ("Active", 5, Decimal("0.56")),
        ("Deleted", 2, Decimal("0.22")),
        ("Suspended", 2, Decimal("0.22")),
    ]
    assert rows[1]["first_created_at"] == T0
    assert rows[1]["users"] == [
        {"user_id": C.frank, "username": "frank", "created_at": T0},
        {"user_id": HANK, "username": "hank", "created_at": ts("2026-02-11 21:15")},
    ]


def test_wrong_time_inside_json_fails(status_runner: Callable[..., Runner]) -> None:
    runner = status_runner(
        edit=lambda text: text.replace(
            "'created_at', created_at)", "'created_at', created_at + interval '1 hour')"
        )
    )
    with pytest.raises(AssertionError, match="第 1 列的 users"):
        runner.check()


def test_time_inside_json_needs_a_time_zone(status_runner: Callable[..., Runner]) -> None:
    runner = status_runner(
        edit=lambda text: text.replace(
            "'created_at', created_at)",
            "'created_at', to_char(created_at, 'YYYY-MM-DD\"T\"HH24:MI:SS'))",
        )
    )
    with pytest.raises(AssertionError, match="第 1 列的 users"):
        runner.check()


def test_wrong_rounding_and_wrong_timestamp_fail(status_runner: Callable[..., Runner]) -> None:
    runner = status_runner(edit=lambda text: text.replace("picked), 2) AS share", "picked), 1)"))
    with pytest.raises(ContractViolation, match="缺少 share"):
        runner.check()
    runner = status_runner(
        edit=lambda text: text.replace("picked), 2) AS share", "picked), 1) AS share")
    )
    with pytest.raises(AssertionError, match="share：預期 0.56，實際 0.6"):
        runner.check()
    runner = status_runner(edit=lambda text: text.replace("min(created_at)", "max(created_at)"))
    with pytest.raises(AssertionError, match="first_created_at：預期"):
        runner.check()
    runner = status_runner(
        edit=lambda text: text.replace("min(created_at) AS", "min(created_at)::date AS")
    )
    with pytest.raises(ContractViolation, match="first_created_at 應為 timestamptz，實際是 date"):
        runner.check()
    runner = status_runner(edit=lambda text: text.replace("jsonb_agg(", "json_agg("))
    with pytest.raises(ContractViolation, match="users 應為 jsonb，實際是 json"):
        runner.check()


# ---- MongoDB 查詢檔 --------------------------------------------------------


def mongo_demo_oracle(w: World, p: dict[str, Any]) -> list[dict[str, Any]]:
    visitors: dict[str, list[Any]] = {}
    for event in w.events["search_events"]:
        if event["ts"] >= p["since"]:
            visitors.setdefault(event["visitor_id"], []).append(event["ts"])
    rows = [
        {"visitor_id": visitor, "search_count": len(times), "last_searched_at": max(times)}
        for visitor, times in visitors.items()
        if len(times) >= p["min_searches"]
    ]
    return order_by(rows, (lambda r: r["search_count"], "desc"), (lambda r: r["visitor_id"], "asc"))


@pytest.fixture
def mongo_runner(request: pytest.FixtureRequest, tmp_path: Path) -> Callable[..., Runner]:
    def make(edit: Callable[[str], str] = lambda text: text) -> Runner:
        path = tmp_path / "D02.mongo.jsonc"
        path.write_text(edit(MONGO_DEMO_FILE.read_text(encoding="utf-8")), encoding="utf-8")
        return Runner(
            parse_query_file(path),
            "mongo",
            DATASET,
            now=FAKE_NOW,
            collection=request.getfixturevalue("loaded_collection"),
            oracle=mongo_demo_oracle,
        )

    return make


def test_mongo_query_matches_known_answers(mongo_runner: Callable[..., Runner]) -> None:
    runner = mongo_runner()
    assert runner.check(since=ts("2026-03-01 00:00"), min_searches=2) == [
        {"visitor_id": "v1", "search_count": 3, "last_searched_at": ts("2026-03-02 10:03")},
        {"visitor_id": "v2", "search_count": 2, "last_searched_at": ts("2026-03-02 10:05")},
    ]
    rows = runner.check(since=ts("2026-01-01 00:00"), min_searches=1)
    assert [(row["visitor_id"], row["search_count"]) for row in rows] == [
        ("v1", 3),
        ("v2", 2),
        ("v3", 2),
    ]


def test_mongo_wrong_result_fails(mongo_runner: Callable[..., Runner]) -> None:
    runner = mongo_runner(lambda text: text.replace('"search_count": -1', '"search_count": 1'))
    with pytest.raises(AssertionError, match="D02 的結果與預期不同"):
        runner.check(since=ts("2026-03-01 00:00"), min_searches=1)


def test_mongo_extra_fields_are_reported(mongo_runner: Callable[..., Runner]) -> None:
    runner = mongo_runner(lambda text: text.replace('"_id": 0, ', ""))
    with pytest.raises(ContractViolation, match="記得去掉 _id"):
        runner(since=ts("2026-03-01 00:00"), min_searches=1)


def test_mongo_undeclared_parameter_and_bad_json(mongo_runner: Callable[..., Runner]) -> None:
    runner = mongo_runner(lambda text: text.replace("%(min_searches)s", "%(threshold)s"))
    with pytest.raises(ContractViolation, match="檔頭沒有列出的參數：threshold"):
        runner(since=ts("2026-03-01 00:00"), min_searches=1)
    runner = mongo_runner(lambda text: text.replace('{"$sort"', "{$sort"))
    with pytest.raises(QueryFileError, match="不是合法的 JSON"):
        runner(since=ts("2026-03-01 00:00"), min_searches=1)


def test_blank_mongo_query_is_pending(request: pytest.FixtureRequest, tmp_path: Path) -> None:
    path = tmp_path / "D02.mongo.jsonc"
    head = MONGO_DEMO_FILE.read_text(encoding="utf-8").split("// BEGIN MONGO\n")[0]
    path.write_text(head + "// BEGIN MONGO\n\n// END MONGO\n", encoding="utf-8")
    query = parse_query_file(path)
    assert query.is_blank
    with pytest.raises(pytest.xfail.Exception, match="等待 D02"):
        build_runner(request, query, "mongo")
    with pytest.raises(QueryNotImplemented):
        render_pipeline(query, {"since": ts("2026-03-01 00:00"), "min_searches": 1})
