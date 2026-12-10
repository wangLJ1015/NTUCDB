"""scripts/perf_mvp.py：MVP 資料量的量測工具（藍圖 3.0.28 P11-r2-3）。"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import perf_mvp
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def ctx() -> perf_mvp.Context:
    return perf_mvp.Context(
        now=datetime(2026, 12, 9, 20, 0, tzinfo=UTC),
        top_course="A", typical_course="B", top_instructor=1, admin_user_id=2,
        admin_login="admin1", member_user_id=3, top_remark=4, dept_code="9010",
    )  # fmt: skip


def test_every_query_file_has_a_case_and_a_target() -> None:
    from app.queries import QueryCatalog

    catalog = QueryCatalog()
    files = {p.name.split(".")[0] for p in (REPO_ROOT / "backend/app/sql/queries").glob("*.*")}
    files -= {"README"}
    cases = {c.query_id for c in (*perf_mvp.SQL_CASES, *perf_mvp.MONGO_CASES)}
    assert cases == files
    assert set(perf_mvp.TARGETS) == files | {"N02.sql"}
    for case in perf_mvp.SQL_CASES:
        assert set(case.params(ctx())) <= set(catalog.sql(case.query_id).param_names), case.case_id
    for case in perf_mvp.MONGO_CASES:
        assert set(case.params(ctx())) <= set(catalog.mongo(case.query_id).param_names)
    n02 = perf_mvp.n02_sql_params(ctx(), [])
    assert set(n02) == set(catalog.sql("N02").param_names)


def test_targets_match_the_performance_line_of_each_query_file() -> None:
    """TARGETS 的數字與查詢檔檔頭 performance 欄一致（不另外發明目標）。"""
    for path in (REPO_ROOT / "backend/app/sql/queries").glob("*.*"):
        if path.name == "README.md" or path.name == "N02.mongo.jsonc":
            continue
        query_id = path.name.split(".")[0]
        line = next(x for x in path.read_text(encoding="utf-8").splitlines() if "performance:" in x)
        target = perf_mvp.TARGETS[query_id]
        numbers = [float(n) for n in re.findall(r"< (\d+(?:\.\d+)?) ?(?:ms|s)", line)]
        units = re.findall(r"< \d+(?:\.\d+)? ?(ms|s)", line)
        values = {n * (1000 if u == "s" else 1) for n, u in zip(numbers, units, strict=True)}
        declared = {v for v in (target.mvp_ms, target.perf_ms) if v is not None}
        if query_id == "N02":
            declared |= {perf_mvp.TARGETS["N02.sql"].mvp_ms}
        assert declared == values, (query_id, line)
        assert ("中位數" in line) == (target.metric == "median") or query_id in {"N01", "N02"}


def test_judge_separates_mvp_and_perf_targets() -> None:
    assert perf_mvp.judge(150, perf_mvp.TARGETS["U01"])["meets_mvp_target"] is True
    assert perf_mvp.judge(250, perf_mvp.TARGETS["U01"])["meets_mvp_target"] is False
    only_perf = perf_mvp.judge(20, perf_mvp.TARGETS["U04"])
    assert only_perf["meets_mvp_target"] is None and only_perf["below_perf_target"] is True
    assert perf_mvp.runs_for("p95") == 20 and perf_mvp.runs_for("median") >= 5


def test_admin_page_dates_follow_taipei_midnight() -> None:
    # 台北 12/10 04:00（UTC 12/9 20:00）：明天是 12/11 的台北 00:00
    assert perf_mvp._day(ctx(), 1) == datetime(2026, 12, 10, 16, 0, tzinfo=UTC)
    assert perf_mvp._day(ctx(), -28) == datetime(2026, 11, 11, 16, 0, tzinfo=UTC)


def test_settings_are_required(tmp_path: Path) -> None:
    with pytest.raises(perf_mvp.perf.UsageError, match="--env-file"):
        perf_mvp.read_settings(None)
    env = tmp_path / ".env.x"
    env.write_text("MONGODB_URI=mongodb://127.0.0.1:1\n", encoding="utf-8")
    with pytest.raises(perf_mvp.perf.UsageError, match="DATABASE_URL_DIRECT"):
        perf_mvp.read_settings(str(env))


def test_render_results_marks_targets() -> None:
    sql_case = {
        "case": "U02", "query_id": "U02", "kind": "sql", "metric": "p95", "metric_ms": 12.0,
        "execution_ms_median": 10.0, "execution_ms_min": 9.0, "execution_ms_max": 13.0,
        "client_ms_median": 60.0, "client_ms_p95": 70.0, "rows_returned": 1,
        "shared_hit_median": 50, "shared_read_median": 0, "temp_read_median": 0,
        **perf_mvp.judge(12.0, perf_mvp.TARGETS["U02"]),
    }  # fmt: skip
    perf_only = {**sql_case, "case": "U04-top-newest", "query_id": "U04",
                 **perf_mvp.judge(12.0, perf_mvp.TARGETS["U04"])}  # fmt: skip
    mongo_case = {
        "case": "N01", "query_id": "N01", "kind": "mongo", "metric": "median", "metric_ms": 120.0,
        "client_ms_median": 120.0, "client_ms_min": 100.0, "client_ms_max": 150.0,
        "rows_returned": 3, **perf_mvp.judge(120.0, perf_mvp.TARGETS["N01"]),
    }  # fmt: skip
    data = {
        "commit": "abc", "dirty": False, "started_at": "s", "finished_at": "f",
        "env_file": ".env.prod", "server_version": "18.7", "database_bytes": 1,
        "context": {}, "counts": {"tables": {"remark": {"rows": 5, "total_bytes": 2**20}}},
        "behavior_counts": {"search_events": 7}, "cases": [sql_case, perf_only, mongo_case],
    }  # fmt: skip
    text = perf_mvp.render_results(data)
    assert "| U02 | U02 | 評價最多的課程 | p95 12.0 | MVP p95 < 50 ms | 是 |" in text
    assert "—（只訂 perf 目標；MVP 低於它）" in text
    assert "| N01 | N01 |" in text and "中位數（用戶端） 120.0" in text
    assert "| `remark` | 5 | 1.0 |" in text and "| MongoDB `search_events` | 7 | — |" in text


def test_only_network_errors_count_as_connection_errors() -> None:
    """AGENTS.md：連線錯誤和查詢錯誤分開；OperationFailure 是伺服器回傳的指令錯誤。"""
    from pymongo.errors import (
        AutoReconnect,
        ConnectionFailure,
        NetworkTimeout,
        OperationFailure,
        ServerSelectionTimeoutError,
    )

    from app.queries import MongoResultError

    for exc in (
        AutoReconnect("x"),
        NetworkTimeout("x"),
        ServerSelectionTimeoutError("x"),
        ConnectionFailure("x"),
    ):
        assert isinstance(perf_mvp.classify_mongo_error("N02", exc), perf_mvp.perf.ConnectionLost)

    failure = OperationFailure(
        "boom",
        code=292,
        details={"ok": 0, "errmsg": "Exceeded memory limit for $group", "code": 292,
                 "codeName": "QueryExceededMemoryLimitNoDiskUseAllowed"},
    )  # fmt: skip
    error = perf_mvp.classify_mongo_error("N02", failure)
    assert isinstance(error, perf_mvp.MongoQueryError)
    text = str(error)
    assert "N02" in text and "code 292" in text
    assert "QueryExceededMemoryLimitNoDiskUseAllowed" in text
    assert "Exceeded memory limit for $group" in text
    result = perf_mvp.classify_mongo_error("N01", MongoResultError("欄位不同"))
    assert isinstance(result, perf_mvp.MongoQueryError) and "欄位不同" in str(result)


def test_main_reports_mongo_query_errors_with_exit_code_1(monkeypatch, capsys) -> None:
    from pymongo.errors import AutoReconnect, OperationFailure

    def fail(exc):
        def run(args):
            raise perf_mvp.classify_mongo_error("N02", exc)

        return run

    details = {"errmsg": "bad pipeline", "codeName": "Location40324"}
    monkeypatch.setattr(perf_mvp, "cmd_measure", fail(OperationFailure("x", 40324, details)))
    assert perf_mvp.main(["measure"]) == perf_mvp.perf.EXIT_QUERY_ERROR
    err = capsys.readouterr().err
    assert "查詢錯誤（MongoDB）" in err and "bad pipeline" in err and "Location40324" in err

    monkeypatch.setattr(perf_mvp, "cmd_measure", fail(AutoReconnect("reset")))
    assert perf_mvp.main(["measure"]) == perf_mvp.perf.EXIT_CONNECTION
    assert "連線錯誤" in capsys.readouterr().err
