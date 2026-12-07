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
            "Temp Written Blocks": 0,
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


def test_slow_cases_run_the_minimum_five_explains_only() -> None:
    assert perf.runs_for(100.0) == (perf.EXPLAIN_RUNS, perf.PLAIN_RUNS)
    assert perf.runs_for(perf.SLOW_MS + 1) == (5, 0)
    assert perf.EXPLAIN_RUNS >= 5 and perf.SLOW_EXPLAIN_RUNS >= 5


def test_plan_summary_collects_indexes_scans_and_buffers() -> None:
    summary = perf.plan_summary(SAMPLE_PLAN)
    assert summary["execution_ms"] == 42.25
    assert summary["planning_ms"] == 1.5
    assert summary["shared_hit"] == 120 and summary["shared_read"] == 7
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
    assert result["execution_ms_median"] == 30.0
    assert result["execution_ms_min"] == 10.0 and result["execution_ms_max"] == 50.0
    assert result["plan"]["rows"] == 30  # 中位數那一次的計畫
    assert result["runs"] == 5


def test_same_database_ignores_pooler_suffix() -> None:
    direct = "postgresql://u:p@ep-abc-123.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    pooled = (
        "postgresql://u:p@ep-abc-123-pooler.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    )
    other = "postgresql://u:p@ep-xyz-999.ap-southeast-1.aws.neon.tech/ntucdb?sslmode=require"
    assert perf.same_database(direct, pooled)
    assert not perf.same_database(direct, other)
    assert not perf.same_database(direct, None)


def test_perf_target_must_be_explicit_and_differ_from_other_databases(tmp_path) -> None:
    """--env-file 必填；perf 的 DATABASE_URL_DIRECT 不可以是 .env、.env.prod 或 test 的資料庫。"""
    perf_url = "postgresql://u:p@ep-perf-1.example.neon.tech/ntucdb"
    dev_url = "postgresql://u:p@ep-dev-1.example.neon.tech/ntucdb"
    test_url = "postgresql://u:p@ep-test-1.example.neon.tech/ntucdb"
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
        "case": "U01-all", "execution_ms_median": 12.0, "execution_ms_min": 10.0,
        "execution_ms_max": 15.0, "client_ms_median": 40.0, "client_ms_p95": 55.0,
        "target_ms": 300, "shared_hit_median": 100, "shared_read_median": 0,
        "plan": {"indexes": ["ix_x"], "heap_fetches": 0},
    }  # fmt: skip
    write = {
        "write": "W2-update-like-count", "execution_ms_median": 80.0, "per_row_us_median": 16.0,
        "runs": [{"trigger_ms": 0.0, "updated": 5000, "hot_updated": 4900}],
    }  # fmt: skip
    data = {
        "commit": "abc", "dirty": False, "server_version": "17", "context": {"top_course": "A"},
        "cases": [case], "writes": [write],
        "built": [{"name": "ix_x", "build_seconds": 1.25, "bytes": 3 * 2**20}],
    }  # fmt: skip
    text = perf.render_results({"I1": data})
    assert (
        "| U01-all | I1 | 原查詢 | 12.0 | 10.0～15.0 | 40.0 | 55.0 | 300.0 | 100 | 0 | ix_x | 0 |"
        in text
    )
    assert "| W2-update-like-count | I1 | 80.0 | 16.00 | 0.0 | 5,000 | 4,900 |" in text
    assert "| I1 | `ix_x` | 1.2 | 3.0 |" in text or "| I1 | `ix_x` | 1.3 | 3.0 |" in text

    variant = {**case, "variant": "U01_alt", "same_result": False}
    text = perf.render_results({"I1": {**data, "variant_cases": [variant]}})
    assert "| U01-all | I1 | `U01_alt`（**結果不同**） | 12.0 |" in text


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


def test_variants_in_the_repository_are_well_formed() -> None:
    for variant in perf.load_variants():
        assert variant.query_id in {case.query_id for case in perf.CASES}, variant.name
