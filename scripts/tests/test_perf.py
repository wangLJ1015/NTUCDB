"""scripts/perf.py 的純函式與設定（不連資料庫）。"""

from __future__ import annotations

import json

import perf
import pytest


def test_median_and_nearest_rank_percentile() -> None:
    assert perf.median([5, 1, 3]) == 3
    assert perf.median([4, 1, 3, 2]) == 2.5
    values = list(range(1, 21))  # 1..20
    assert perf.percentile(values, 95) == 19
    assert perf.percentile(values, 100) == 20
    assert perf.percentile([7], 95) == 7
    with pytest.raises(ValueError):
        perf.percentile([], 95)


SAMPLE_PLAN = [
    {
        "Plan": {
            "Node Type": "Limit",
            "Actual Rows": 21,
            "Shared Hit Blocks": 120,
            "Shared Read Blocks": 7,
            "Temp Read Blocks": 9,
            "Temp Written Blocks": 4,
            "Plans": [
                {
                    "Node Type": "Index Only Scan",
                    "Relation Name": "remark",
                    "Index Name": "ix_remark_published_offering_scores",
                    "Heap Fetches": 3,
                },
                {
                    "Node Type": "Seq Scan",
                    "Relation Name": "course",
                    "Plans": [
                        {
                            "Node Type": "Bitmap Index Scan",
                            "Index Name": "ix_course_dept_code",
                        }
                    ],
                },
            ],
        },
        "Planning Time": 1.5,
        "Execution Time": 42.25,
    }
]


def test_run_counts_follow_query_catalog_1_1() -> None:
    """使用者操作的查詢 20 次取 p95，分析查詢至少 5 次取中位數；慢查詢只省略直接執行。"""
    assert perf.USER_RUNS == 20 and perf.ANALYSIS_RUNS >= 5
    assert perf.runs_for("p95", 100.0) == (20, perf.PLAIN_RUNS)
    assert perf.runs_for("p95", perf.SLOW_MS + 1) == (20, 0)
    assert perf.runs_for("median", 100.0) == (perf.ANALYSIS_RUNS, perf.PLAIN_RUNS)
    for case in perf.CASES:
        assert case.metric == ("p95" if case.query_id in {"U01", "U04"} else "median")


def test_plan_summary_collects_indexes_scans_and_buffers() -> None:
    summary = perf.plan_summary(SAMPLE_PLAN)
    assert summary["execution_ms"] == 42.25
    assert summary["planning_ms"] == 1.5
    assert summary["shared_hit"] == 120 and summary["shared_read"] == 7
    assert summary["temp_read"] == 9 and summary["temp_written"] == 4
    assert summary["indexes"] == ["ix_course_dept_code", "ix_remark_published_offering_scores"]
    assert "Seq Scan:course" in summary["scans"]
    assert "Index Only Scan:remark" in summary["scans"]
    assert summary["heap_fetches"] == 3
    assert summary["top_node"] == "Limit" and summary["rows"] == 21


def test_summarize_runs_uses_the_median_run_for_the_plan() -> None:
    runs = []
    for ms in (30.0, 10.0, 20.0, 50.0, 40.0):
        plan = json.loads(json.dumps(SAMPLE_PLAN))
        plan[0]["Execution Time"] = ms
        plan[0]["Plan"]["Actual Rows"] = int(ms)
        runs.append(perf.plan_summary(plan))
    result = perf.summarize_runs(runs)
    assert result["execution_ms_median"] == 30.0 and result["metric_ms"] == 30.0
    assert result["execution_ms_min"] == 10.0 and result["execution_ms_max"] == 50.0
    assert result["plan"]["rows"] == 30  # 中位數那一次的計畫
    assert result["runs"] == 5
    assert result["temp_read_median"] == 9 and result["temp_written_median"] == 4
    p95 = perf.summarize_runs(runs, "p95")
    assert p95["metric"] == "p95" and p95["metric_ms"] == 50.0 == p95["execution_ms_p95"]


def test_target_spread_and_execution_time_helpers() -> None:
    assert perf.meets_target(299.9, 300) is True
    assert perf.meets_target(300.0, 300) is False
    assert perf.meets_target(5.0, None) is None
    assert perf.spread([10.0, 12.0, 11.0]) == pytest.approx(2 / 11)
    assert perf.execution_ms_in_text("Planning Time: 1 ms\nExecution Time: 12.345 ms") == 12.345
    assert perf.execution_ms_in_text("no timing") is None


def test_as_of_must_carry_a_time_zone() -> None:
    value = perf.parse_as_of("2026-12-07 07:08:15.680950+00:00")
    assert value.utcoffset() is not None and value.microsecond == 680950
    with pytest.raises(Exception, match="時區"):
        perf.parse_as_of("2026-12-07 07:08:15")


def test_same_database_ignores_pooler_suffix() -> None:
    direct = "postgresql://u@ep-abc-123.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    pooled = "postgresql://u@ep-abc-123-pooler.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    other = "postgresql://u@ep-xyz-999.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    assert perf.same_database(direct, pooled)
    assert not perf.same_database(direct, other)
    assert not perf.same_database(direct, None)


def test_perf_target_must_be_explicit_and_differ_from_other_databases(
    tmp_path, monkeypatch
) -> None:
    """--env-file 必填；perf 的 DATABASE_URL_DIRECT 不可以是 .env、.env.prod 或 test 的資料庫。"""
    # Settings 讓環境變數蓋過設定檔（CI 以環境變數設定 TEST_DATABASE_URL 等），
    # 所以先清掉設定相關的環境變數，只讓這裡寫的暫存設定檔生效。
    from app.config import ENV_FILE_VAR, Settings

    for name in [*Settings.model_fields, ENV_FILE_VAR]:
        monkeypatch.delenv(name.upper(), raising=False)
    perf_url = "postgresql://u@ep-perf-1.example.neon.tech/ntucdb"
    dev_url = "postgresql://u@ep-dev-1.example.neon.tech/ntucdb"
    test_url = "postgresql://u@ep-test-1.example.neon.tech/ntucdb"
    dev = tmp_path / "dev.env"
    dev.write_text(
        f"DATABASE_URL_DIRECT={dev_url}\nTEST_DATABASE_URL_DIRECT={test_url}\n", encoding="utf-8"
    )
    env = tmp_path / "perf.env"
    env.write_text(
        f"DATABASE_URL_DIRECT={perf_url}\nTEST_DATABASE_URL_DIRECT={test_url}\n", encoding="utf-8"
    )
    assert perf.perf_conninfo(str(env), references=[dev]) == perf_url

    with pytest.raises(perf.UsageError, match="--env-file"):
        perf.perf_conninfo(None, references=[dev])
    with pytest.raises(perf.UsageError, match="不是 perf branch"):
        perf.perf_conninfo(str(dev), references=[dev])
    pooled_dev = dev_url.replace("ep-dev-1", "ep-dev-1-pooler")
    env.write_text(f"DATABASE_URL_DIRECT={pooled_dev}\n", encoding="utf-8")
    with pytest.raises(perf.UsageError, match="同一個資料庫"):
        perf.perf_conninfo(str(env), references=[dev])
    env.write_text(
        f"DATABASE_URL_DIRECT={test_url}\nTEST_DATABASE_URL_DIRECT={test_url}\n", encoding="utf-8"
    )
    with pytest.raises(perf.UsageError, match="TEST_DATABASE_URL_DIRECT"):
        perf.perf_conninfo(str(env), references=[])
    env.write_text("APP_ENV=development\n", encoding="utf-8")
    with pytest.raises(perf.UsageError, match="缺少 DATABASE_URL_DIRECT"):
        perf.perf_conninfo(str(env), references=[])


def test_perf_target_reads_only_the_env_file_and_rejects_environment_databases(
    tmp_path, monkeypatch
) -> None:
    """環境變數不可以蓋過 --env-file 的值（P11-r3 建議 1）；
    perf 也不可以和環境變數中的資料庫相同。"""
    from app.config import ENV_FILE_VAR, Settings

    for name in [*Settings.model_fields, ENV_FILE_VAR]:
        monkeypatch.delenv(name.upper(), raising=False)
    perf_url = "postgresql://u@ep-perf-1.example.neon.tech/ntucdb"
    dev_url = "postgresql://u@ep-dev-1.example.neon.tech/ntucdb"
    test_url = "postgresql://u@ep-test-1.example.neon.tech/ntucdb"
    env = tmp_path / "perf.env"
    env.write_text(f"DATABASE_URL_DIRECT={perf_url}\n", encoding="utf-8")

    # 只準備了 .env.perf 的環境（沒有參考設定檔），shell 中有另一個資料庫：仍只用設定檔的值。
    monkeypatch.setenv("DATABASE_URL_DIRECT", dev_url)
    monkeypatch.setenv("TEST_DATABASE_URL_DIRECT", test_url)
    assert perf.perf_conninfo(str(env), references=[]) == perf_url

    # 參考設定檔也只讀檔案本身的值：環境變數不會把 .env 的資料庫換成別的而漏掉比對。
    dev = tmp_path / "dev.env"
    dev.write_text(f"DATABASE_URL_DIRECT={perf_url}\n", encoding="utf-8")
    with pytest.raises(perf.UsageError, match="dev.env 的 DATABASE_URL_DIRECT"):
        perf.perf_conninfo(str(env), references=[dev])

    # perf 的資料庫和環境變數中的任一個資料庫相同時拒絕執行。
    for name in ("DATABASE_URL", "TEST_DATABASE_URL_DIRECT", "TEST_DATABASE_URL"):
        monkeypatch.setenv(name, perf_url.replace("ep-perf-1", "ep-perf-1-pooler"))
        with pytest.raises(perf.UsageError, match=f"環境變數 的 {name}"):
            perf.perf_conninfo(str(env), references=[])
        monkeypatch.delenv(name)


def test_resume_requires_same_commit_and_clean_trees() -> None:
    saved = {"commit": "abc", "dirty": False}
    assert perf.can_resume(saved, "abc", dirty=False)
    assert not perf.can_resume(saved, "def", dirty=False)
    assert not perf.can_resume(saved, "abc", dirty=True)
    assert not perf.can_resume({"commit": "abc", "dirty": True}, "abc", dirty=False)
    assert not perf.can_resume(saved, None, dirty=False)


def test_migration_0005_matches_the_adopted_candidates() -> None:
    """0005 只建立 ADOPTED 的索引，語句和量測時用的 DDL 相同（每個索引都有量測依據）。"""
    text = perf.MIGRATION_0005.read_text(encoding="utf-8")
    expected = [" ".join(perf.CANDIDATES[key].ddl.split()) for key in perf.ADOPTED]
    assert perf.migration_index_ddls(text) == expected


def test_configs_cover_baseline_each_candidate_and_adopted() -> None:
    names = [c.name for c in perf.CONFIGS]
    assert names[0] == "baseline" and "adopted" in names
    for key in perf.CANDIDATES:
        assert key in names, f"候選索引 {key} 沒有單獨量測"
    assert perf.config_by_name("adopted").add == perf.ADOPTED
    for config in perf.CONFIGS:
        assert set(config.add) <= set(perf.CANDIDATES)
        assert set(config.drop) <= set(perf.BASE_INDEXES)
    with pytest.raises(perf.UsageError):
        perf.config_by_name("nope")


def test_cases_cover_every_members_tuning_target() -> None:
    """藍圖 P11：至少包含每位組員的調校對象（X02、U01、U04 或 X01）。"""
    queries = {case.query_id for case in perf.CASES}
    assert {"X02", "U01"} <= queries and queries & {"U04", "X01"}
    ctx = perf.Context(top_course="A", typical_course="B", top_instructor=1, viewer_id=2)
    from app.queries import QueryCatalog

    catalog = QueryCatalog()
    for case in perf.CASES:
        names = set(catalog.sql(case.query_id).param_names)
        assert set(case.params(ctx)) <= names, case.case_id


def test_render_results_lists_cases_writes_and_indexes() -> None:
    case = {
        "case": "U01-all", "metric": "p95", "metric_ms": 14.0, "meets_target": True,
        "execution_ms_median": 12.0, "execution_ms_min": 10.0, "execution_ms_max": 15.0,
        "timing_on_ms": 18.0, "client_ms_median": 40.0, "client_ms_p95": 55.0,
        "target_ms": 300, "shared_hit_median": 100, "shared_read_median": 0,
        "temp_read_median": 7, "temp_written_median": 3,
        "plan": {"indexes": ["ix_x"], "heap_fetches": 0},
    }  # fmt: skip
    write = {
        "write": "W2-update-like-count", "execution_ms_median": 80.0, "per_row_us_median": 16.0,
        "execution_ms_min": 76.0, "execution_ms_max": 92.0, "spread": 0.2,
        "runs": [{"trigger_ms": 0.0, "updated": 5000, "hot_updated": 4900}],
    }  # fmt: skip
    data = {
        "commit": "abc", "dirty": False, "server_version": "17", "context": {"top_course": "A"},
        "cases": [case], "writes": [write],
        "built": [{"name": "ix_x", "build_seconds": 1.25, "bytes": 3 * 2**20}],
        "storage": {"after_build": 490_000_000, "write_peak": 495_000_000,
                    "after": 491_000_000, "peak": 495_000_000},
    }  # fmt: skip
    text = perf.render_results({"I1": data})
    assert (
        "| U01-all | I1 | 原查詢 | p95 14.0 | 300.0 | 是 | 12.0 | 10.0～15.0 | 18.0 | 40.0 | "
        "55.0 | 100 | 0 | 7 | 3 | ix_x | 0 |" in text
    )
    row = "| W2-update-like-count | I1 | 80.0 | 76.0～92.0 | 20% | 16.00 | 0.0 | 5,000 | 4,900 |"
    assert row in text
    assert "| I1 | `ix_x` | 1.2 | 3.0 |" in text or "| I1 | `ix_x` | 1.3 | 3.0 |" in text
    assert "| I1 | 490.0（467.3） | 495.0（472.1） | 491.0（468.3） | 495.0（472.1） |" in text
    assert "量測期間的峰值：495.0（472.1）。" in text

    assert "說明與結論見 [`../performance.md`](../performance.md)" in text
    nested = perf.render_results({"I1": data}, "../../performance.md")
    assert "說明與結論見 [`../../performance.md`](../../performance.md)" in nested

    variant = {**case, "variant": "U01_alt", "same_result": False, "meets_target": False}
    text = perf.render_results({"I1": {**data, "variant_cases": [variant]}})
    assert "| U01-all | I1 | `U01_alt`（**結果不同**） | p95 14.0 | 300.0 | **否** |" in text


def test_parse_variant_reads_marker_body_and_checks_names(tmp_path) -> None:
    path = tmp_path / "U04_keyset.sql"
    text = "-- variant-of: U04\n-- author: x\n-- BEGIN SQL\nSELECT 1\n-- END SQL\n"
    variant = perf.parse_variant(path, text)
    assert (variant.name, variant.query_id, variant.body) == ("U04_keyset", "U04", "SELECT 1")
    with pytest.raises(perf.UsageError, match="variant-of"):
        perf.parse_variant(path, "-- BEGIN SQL\nSELECT 1\n-- END SQL\n")
    with pytest.raises(perf.UsageError, match="U01_"):
        perf.parse_variant(path, text.replace("U04", "U01", 1))
    with pytest.raises(perf.UsageError, match="沒有查詢"):
        perf.parse_variant(path, "-- variant-of: U04\n-- BEGIN SQL\n\n-- END SQL\n")
    assert variant.cursor == ()
    keyset = text.replace("-- author: x", "-- cursor: remark_id=after_id, like_count=after_likes")
    assert perf.parse_variant(path, keyset).cursor == (
        ("remark_id", "after_id"),
        ("like_count", "after_likes"),
    )
    with pytest.raises(perf.UsageError, match="cursor"):
        perf.parse_variant(path, text.replace("-- author: x", "-- cursor: remark_id"))


def test_variants_in_the_repository_are_well_formed() -> None:
    from app.queries import QueryCatalog

    catalog = QueryCatalog()
    for variant in perf.load_variants():
        assert variant.query_id in {case.query_id for case in perf.CASES}, variant.name
        returns = {f.name for f in catalog.sql(variant.query_id).returns}
        for column, _param in variant.cursor:
            assert column in returns, f"{variant.name}：游標欄位 {column} 不是原查詢的回傳欄位"


def _result(commit: str, dirty: bool = False) -> dict:
    case = {
        "case": "U01-all", "metric": "p95", "metric_ms": 14.0, "meets_target": True,
        "execution_ms_median": 12.0, "execution_ms_min": 10.0, "execution_ms_max": 15.0,
        "timing_on_ms": 18.0, "client_ms_median": 40.0, "client_ms_p95": 55.0,
        "target_ms": 300, "shared_hit_median": 100, "shared_read_median": 0,
        "temp_read_median": 0, "temp_written_median": 0,
        "plan": {"indexes": [], "heap_fetches": 0},
        "plan_text": "Seq Scan", "plan_json": [{}],
    }  # fmt: skip
    return {"commit": commit, "dirty": dirty, "server_version": "18", "context": {},
            "cases": [case]}  # fmt: skip


def _write_results(directory, **results) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in results.items():
        (directory / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def test_export_selects_only_the_requested_configs(tmp_path) -> None:
    """3.0.32 J28-variants-r1-3：只量部分設定時，舊的其他設定不會混進匯出。"""
    results = tmp_path / "results"
    _write_results(
        results,
        baseline=_result("new"),
        adopted=_result("new"),
        I1=_result("old"),
        I2=_result("old"),
    )
    chosen = perf.select_results(results, ["baseline", "adopted"])
    assert list(chosen) == ["baseline", "adopted"]
    assert {d["commit"] for d in chosen.values()} == {"new"}
    with pytest.raises(perf.UsageError, match="沒有這組設定"):
        perf.select_results(results, ["nope"])
    with pytest.raises(perf.UsageError, match="I3"):
        perf.select_results(results, ["baseline", "I3"])


def test_export_rejects_results_from_different_commits(tmp_path) -> None:
    results = tmp_path / "results"
    _write_results(results, baseline=_result("new"), I1=_result("old"))
    with pytest.raises(perf.UsageError, match=r"baseline（new）、I1（old）"):
        perf.select_results(results, None)
    with pytest.raises(perf.UsageError, match="不是同一個 commit"):
        perf.select_results(results, ["baseline", "I1"])
    assert list(perf.select_results(results, ["I1"])) == ["I1"]
    with pytest.raises(perf.UsageError, match="還沒有量測結果"):
        perf.select_results(tmp_path / "empty", None)


def test_export_rejects_dirty_results_unless_allowed(tmp_path) -> None:
    results = tmp_path / "results"
    _write_results(results, baseline=_result("a", dirty=True))
    with pytest.raises(perf.UsageError, match="未提交"):
        perf.select_results(results, None)
    assert list(perf.select_results(results, None, allow_dirty=True)) == ["baseline"]


def test_export_dir_must_stay_under_docs_report_perf() -> None:
    assert perf.resolve_export_dir(None) == perf.EXPORT_DIR
    assert perf.resolve_export_dir("docs/report/perf/j28") == perf.EXPORT_DIR / "j28"
    for outside in ("docs/report", "docs/report/perf/../x", "backend", "../elsewhere"):
        with pytest.raises(perf.UsageError, match="docs/report/perf"):
            perf.resolve_export_dir(outside)


def test_export_writes_only_selected_configs(tmp_path, monkeypatch) -> None:
    root = tmp_path / "repo"
    export_root = root / "docs" / "report" / "perf"
    results = root / ".perf" / "results"
    _write_results(results, baseline=_result("new"), adopted=_result("new"), I1=_result("old"))
    monkeypatch.setattr(perf, "REPO_ROOT", root)
    monkeypatch.setattr(perf, "OUT_DIR", root / ".perf")
    monkeypatch.setattr(perf, "RESULTS_DIR", results)
    monkeypatch.setattr(perf, "EXPORT_DIR", export_root)

    def run(*argv: str) -> int:
        return perf.cmd_export(None, perf_args(*argv))

    def perf_args(*argv: str):
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument("--config", action="append")
        parser.add_argument("--allow-dirty", action="store_true")
        parser.add_argument("--export-dir")
        return parser.parse_args(argv)

    with pytest.raises(perf.UsageError, match="不是同一個 commit"):
        run()
    assert not export_root.exists()

    assert (
        run("--config", "baseline", "--config", "adopted", "--export-dir", "docs/report/perf/j")
        == 0
    )
    out = export_root / "j"
    assert sorted(p.name for p in out.glob("*.json")) == ["adopted.json", "baseline.json"]
    assert sorted(p.name for p in (out / "plans").iterdir()) == [
        "U01-all__adopted.txt",
        "U01-all__baseline.txt",
    ]
    text = (out / "results.md").read_text(encoding="utf-8")
    assert "`new`" in text and "`old`" not in text
    assert "| U01-all | I1 |" not in text
    assert "../../performance.md" in text
    saved = json.loads((out / "baseline.json").read_text(encoding="utf-8"))
    assert "plan_text" not in saved["cases"][0] and "plan_json" not in saved["cases"][0]
