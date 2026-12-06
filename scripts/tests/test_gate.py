"""P1 關卡：scripts/gate.py 對故意違規的樣本要能報錯。

每個測試在暫存目錄建立一份小型專案樣本，再放進一種違規，確認對應的檢查失敗；
另有一組乾淨的樣本確認不會誤報。樣本中的假機密在執行時才組合出來，
原始碼裡不會出現完整的字串。
"""

import json
import subprocess
from pathlib import Path

import pytest

import gate

ALLOWLIST_DOC = """\
## 4 寫入交易內的鎖定與狀態檢查（允許清單）

| 編號 | 用在 | 讀取內容 | 鎖定 |
|---|---|---|---|
| AL-01 | W-02 | 目前使用者 | `FOR UPDATE` |
| AL-17 | API-62 健康檢查 | 連線測試 | 無 |
"""

BLANK_QUERY = """\
-- id: U04
-- requirements: 見 docs/spec/query_catalog.md
-- BEGIN SQL
-- END SQL
"""

FILLED_QUERY = """\
-- id: U04
-- BEGIN SQL
SELECT remark_id FROM remark WHERE status = 'Published'
-- END SQL
"""


def write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    """一份沒有違規的最小專案。"""
    write(tmp_path, "docs/spec/transactions.md", ALLOWLIST_DOC)
    write(tmp_path, "backend/app/__init__.py", "")
    write(
        tmp_path,
        "backend/app/db.py",
        'PING_SQL = "SELECT 1 -- AL-17"\n\n\ndef ping(client):\n    client.admin.command("ping")\n',
    )
    write(
        tmp_path,
        "backend/app/writes.py",
        'LOCK_USER = """\n    SELECT password_hash FROM app_user\n'
        '    WHERE user_id = %(user_id)s FOR UPDATE -- AL-01\n"""\n'
        'INSERT_LIKE = "INSERT INTO remark_like (remark_id, user_id) VALUES (%(r)s, %(u)s)"\n',
    )
    write(tmp_path, "backend/app/sql/queries/README.md", "說明：SELECT 由組員撰寫。\n")
    write(tmp_path, "backend/app/sql/queries/U04.sql", BLANK_QUERY)
    write(
        tmp_path,
        ".claude/agents/phase-checker.md",
        "---\nname: phase-checker\ntools: Read, Grep, Glob\n---\n\n檢查者。\n",
    )
    write(
        tmp_path,
        ".claude/settings.json",
        json.dumps({"permissions": {"deny": ["Read(~/.claude/projects/**/*.jsonl)"]}}),
    )
    write(tmp_path, ".env.example", "DATABASE_URL=\nJWT_SECRET=\nGEMINI_API_KEY=\n")
    return tmp_path


# ---------------------------------------------------------------- 乾淨樣本


def test_clean_sample_passes_static_checks(sample: Path) -> None:
    boundary = gate.check_query_boundary(sample)
    assert boundary.status == "pass", boundary.problems
    # 允許清單內的讀取要列出來給檢查者逐一確認。
    assert any("AL-01" in line for line in boundary.info)
    assert any("AL-17" in line for line in boundary.info)

    files = gate.check_query_files(
        sample,
        member_branch=False,
        base_files={"backend/app/sql/queries/U04.sql": BLANK_QUERY},
    )
    assert files.status == "pass", files.problems
    assert gate.check_no_orm(sample).status == "pass"
    assert gate.check_isolation(sample).status == "pass"
    secrets = gate.check_secrets(sample, [".env.example", "backend/app/db.py"])
    assert secrets.status == "pass", secrets.problems


# ---------------------------------------------------------------- 查詢邊界（H-03）


@pytest.mark.parametrize(
    "source",
    [
        'SQL = "SELECT course_code FROM course"\n',
        'SQL = "select course_code from course"\n',
        'def q(code):\n    return f"SELECT * FROM course WHERE course_code = {code}"\n',
        'SQL = "WITH c AS (SELECT 1) UPDATE course SET credits = 3"\n',
        'SQL = "INSERT INTO moderation_log (remark_id) SELECT remark_id FROM remark"\n',
    ],
)
def test_select_without_allowlist_tag_fails(sample: Path, source: str) -> None:
    write(sample, "backend/app/api/courses.py", source)
    check = gate.check_query_boundary(sample)
    assert check.status == "fail"
    assert any("backend/app/api/courses.py:" in p for p in check.problems)


def test_select_with_unknown_allowlist_tag_fails(sample: Path) -> None:
    write(sample, "backend/app/api/courses.py", 'SQL = "SELECT 1 FROM course -- AL-99"\n')
    check = gate.check_query_boundary(sample)
    assert check.status == "fail"
    assert any("AL-99" in p for p in check.problems)


def test_select_in_sql_file_outside_queries_fails(sample: Path) -> None:
    write(sample, "backend/app/sql/writes/lock.sql", "SELECT status FROM remark FOR UPDATE;\n")
    check = gate.check_query_boundary(sample)
    assert check.status == "fail"
    assert any("backend/app/sql/writes/lock.sql" in p for p in check.problems)


@pytest.mark.parametrize(
    "call",
    [
        'db.search_events.find({"q_norm": q})',
        "db.search_events.find_one({})",
        "db.course_view_events.aggregate(pipeline)",
        "db.search_events.count_documents({})",
        'db.search_events.distinct("q_norm")',
        'db.command("count", "search_events")',
        "db.command(name)",
    ],
)
def test_mongodb_read_fails(sample: Path, call: str) -> None:
    write(sample, "backend/app/events.py", f"def read(db, q, pipeline, name):\n    return {call}\n")
    check = gate.check_query_boundary(sample)
    assert check.status == "fail"
    assert any("backend/app/events.py:2" in p for p in check.problems)


def test_mongodb_write_is_allowed(sample: Path) -> None:
    write(
        sample,
        "backend/app/events.py",
        "def record(db, doc):\n    db.search_events.insert_one(doc)\n",
    )
    assert gate.check_query_boundary(sample).status == "pass"


# AL-23（藍圖 3.0.21 P9-1）：執行 MongoDB 查詢檔的唯一呼叫點。
RUNNER_FILE = "backend/app/queries/mongo.py"
RUNNER_SOURCE = """\
def run(database, query, params):
    collection = database[query.collection]
    return list(collection.aggregate(render_pipeline(query, params)))
"""


@pytest.fixture
def with_al23(sample: Path) -> Path:
    write(
        sample,
        "docs/spec/transactions.md",
        ALLOWLIST_DOC + "| AL-23 | API-60 | 執行 MongoDB 查詢檔 | 無 |\n",
    )
    return sample


def test_mongo_runner_aggregate_is_allowed(with_al23: Path) -> None:
    write(with_al23, RUNNER_FILE, RUNNER_SOURCE)
    check = gate.check_query_boundary(with_al23)
    assert check.status == "pass", check.problems
    assert any(f"{RUNNER_FILE}:3" in line and "AL-23" in line for line in check.info)


def test_mongo_runner_in_other_file_fails(with_al23: Path) -> None:
    write(with_al23, "backend/app/api/analytics.py", RUNNER_SOURCE)
    check = gate.check_query_boundary(with_al23)
    assert check.status == "fail"
    assert any("backend/app/api/analytics.py:3" in p for p in check.problems)


@pytest.mark.parametrize(
    "body",
    [
        # 經由變數：pipeline 可能在呼叫前被改過
        "    pipeline = render_pipeline(query, params)\n"
        "    return list(database[query.collection].aggregate(pipeline))\n",
        # 在 render_pipeline 的結果後面再接自己寫的階段
        "    return list(database[query.collection].aggregate("
        'render_pipeline(query, params) + [{"$limit": 1}]))\n',
        # 第一個參數不是 render_pipeline
        '    return list(database[query.collection].aggregate([{"$match": {}}]))\n',
        # 以關鍵字參數傳入
        "    return list(database[query.collection].aggregate("
        "pipeline=render_pipeline(query, params)))\n",
    ],
)
def test_mongo_runner_without_direct_render_pipeline_fails(with_al23: Path, body: str) -> None:
    write(with_al23, RUNNER_FILE, "def run(database, query, params):\n" + body)
    check = gate.check_query_boundary(with_al23)
    assert check.status == "fail"
    assert any(f"{RUNNER_FILE}:" in p and "render_pipeline" in p for p in check.problems)


def test_second_aggregate_call_fails_both(with_al23: Path) -> None:
    write(with_al23, RUNNER_FILE, RUNNER_SOURCE + RUNNER_SOURCE.replace("def run", "def run2"))
    check = gate.check_query_boundary(with_al23)
    assert check.status == "fail"
    assert any(f"{RUNNER_FILE}:3" in p and "只允許一處" in p for p in check.problems)
    assert any(f"{RUNNER_FILE}:6" in p and "只允許一處" in p for p in check.problems)


def test_second_aggregate_call_in_other_file_fails_both(with_al23: Path) -> None:
    write(with_al23, RUNNER_FILE, RUNNER_SOURCE)
    write(with_al23, "backend/app/events.py", RUNNER_SOURCE)
    check = gate.check_query_boundary(with_al23)
    assert check.status == "fail"
    assert any(f"{RUNNER_FILE}:3" in p for p in check.problems)
    assert any("backend/app/events.py:3" in p for p in check.problems)


def test_mongo_runner_without_al23_in_spec_fails(sample: Path) -> None:
    write(sample, RUNNER_FILE, RUNNER_SOURCE)
    check = gate.check_query_boundary(sample)
    assert check.status == "fail"
    assert any("AL-23" in p and "允許清單" in p for p in check.problems)


def test_missing_allowlist_spec_fails(sample: Path) -> None:
    (sample / "docs/spec/transactions.md").unlink()
    assert gate.check_query_boundary(sample).status == "fail"


# ---------------------------------------------------------------- 查詢檔（H-01）

QUERY = "backend/app/sql/queries/U04.sql"


def test_new_query_file_with_body_fails(sample: Path) -> None:
    write(sample, QUERY, FILLED_QUERY)
    check = gate.check_query_files(sample, member_branch=False, base_files={})
    assert check.status == "fail"
    assert any("U04.sql" in p for p in check.problems)


def test_blank_query_filled_by_agent_fails(sample: Path) -> None:
    write(sample, QUERY, FILLED_QUERY)
    check = gate.check_query_files(sample, member_branch=False, base_files={QUERY: BLANK_QUERY})
    assert check.status == "fail"


def test_filled_query_modified_by_agent_fails(sample: Path) -> None:
    write(sample, QUERY, FILLED_QUERY.replace("Published", "Hidden"))
    check = gate.check_query_files(sample, member_branch=False, base_files={QUERY: FILLED_QUERY})
    assert check.status == "fail"


def test_filled_query_deleted_fails(sample: Path) -> None:
    (sample / QUERY).unlink()
    check = gate.check_query_files(sample, member_branch=False, base_files={QUERY: FILLED_QUERY})
    assert check.status == "fail"


def test_filled_query_unchanged_passes_and_header_may_change(sample: Path) -> None:
    write(sample, QUERY, FILLED_QUERY.replace("-- id: U04", "-- id: U04\n-- returns: remark_id"))
    check = gate.check_query_files(sample, member_branch=False, base_files={QUERY: FILLED_QUERY})
    assert check.status == "pass", check.problems


def test_member_branch_may_fill_query(sample: Path) -> None:
    write(sample, QUERY, FILLED_QUERY)
    check = gate.check_query_files(sample, member_branch=True, base_files={QUERY: BLANK_QUERY})
    assert check.status == "pass", check.problems


def test_sql_outside_markers_fails(sample: Path) -> None:
    write(sample, QUERY, "SELECT 1;\n" + BLANK_QUERY)
    check = gate.check_query_files(sample, member_branch=True, base_files=None)
    assert check.status == "fail"


@pytest.mark.parametrize(
    "content",
    [
        "-- id: U04\nSELECT 1\n",
        "-- BEGIN SQL\nSELECT 1\n",
        "-- END SQL\n-- BEGIN SQL\n-- END SQL\n",
    ],
)
def test_broken_markers_fail(sample: Path, content: str) -> None:
    write(sample, QUERY, content)
    check = gate.check_query_files(sample, member_branch=True, base_files=None)
    assert check.status == "fail"


def test_no_base_commit_fails(sample: Path) -> None:
    check = gate.check_query_files(sample, member_branch=False, base_files=None)
    assert check.status == "fail"


# ---------------------------------------------------------------- ORM（H-02）


@pytest.mark.parametrize(
    "source",
    ["import sqlalchemy\n", "from sqlalchemy.orm import Session\n", "from pypika import Query\n"],
)
def test_orm_import_fails(sample: Path, source: str) -> None:
    write(sample, "backend/app/models.py", source)
    assert gate.check_no_orm(sample).status == "fail"


def test_orm_dependency_fails(sample: Path) -> None:
    write(
        sample,
        "backend/pyproject.toml",
        '[project]\ndependencies = [\n    "fastapi>=0.115",\n    "SQLAlchemy>=2",\n]\n',
    )
    assert gate.check_no_orm(sample).status == "fail"


# ---------------------------------------------------------------- 規格鎖定（H-04）


@pytest.mark.parametrize(
    "path",
    [
        "docs/spec/data_dictionary.md",
        "docs/plan/roadmap.md",
        "docs/plan/tasks.md",
        "docs/roles/checker.md",
        "AGENTS.md",
        "CONTRIBUTING.md",
        "scripts/gate.py",
    ],
)
def test_locked_path_changed_fails(path: str) -> None:
    check = gate.check_spec_lock(
        phase="P2", branch="phase/P2-schema", changed=[path], gate_in_base=True
    )
    assert check.status == "fail"
    assert any(path in p for p in check.problems)


def test_detached_head_is_still_locked() -> None:
    check = gate.check_spec_lock(
        phase="P2", branch=None, changed=["docs/spec/api_spec.md"], gate_in_base=True
    )
    assert check.status == "fail"


def test_member_query_branch_is_still_locked() -> None:
    check = gate.check_spec_lock(
        phase="P3",
        branch="sql/SuperYoruko/U01",
        changed=["docs/spec/api_spec.md"],
        gate_in_base=True,
    )
    assert check.status == "fail"


def test_gate_script_may_only_be_created_in_p1() -> None:
    created = gate.check_spec_lock(
        phase="P1", branch="phase/P1-infra", changed=["scripts/gate.py"], gate_in_base=False
    )
    assert created.status == "pass"
    modified = gate.check_spec_lock(
        phase="P1", branch="phase/P1-infra", changed=["scripts/gate.py"], gate_in_base=True
    )
    assert modified.status == "fail"


def test_unlocked_paths_and_missing_diff() -> None:
    ok = gate.check_spec_lock(
        phase="P2",
        branch="phase/P2-schema",
        changed=["backend/migrations/001_init.sql", "docs/reviews/P1-spike.md"],
        gate_in_base=True,
    )
    assert ok.status == "pass"
    unknown = gate.check_spec_lock(
        phase="P2", branch="phase/P2-schema", changed=None, gate_in_base=True
    )
    assert unknown.status == "fail"


# ---------------------------------------------------------------- 機密（H-05）

HOST = "ep-sample-123456.ap-southeast-1.aws.neon.tech"


def fake_secrets() -> dict[str, str]:
    password = "npg" + "_" + "Ab3dE6gH9jK2"
    return {
        "postgres": "DATABASE_URL="
        + "postgresql"
        + "://owner:"
        + password
        + "@"
        + HOST
        + "/ntucdb",
        "mongodb": 'URI = "'
        + "mongodb+srv"
        + "://app:"
        + "s3cr3tPassw0rd"
        + '@cluster0.mongodb.net"',
        "google": 'KEY = "' + "AI" + "za" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q" + '"',
        "private-key": "-----BEGIN " + "RSA PRIVATE KEY" + "-----",
    }


@pytest.mark.parametrize("kind", ["postgres", "mongodb", "google", "private-key"])
def test_committed_secret_fails(sample: Path, kind: str) -> None:
    secret = fake_secrets()[kind]
    write(sample, "backend/app/settings_local.py", f"# 設定\n{secret}\n")
    check = gate.check_secrets(sample, ["backend/app/settings_local.py"])
    assert check.status == "fail"
    assert any("backend/app/settings_local.py:2" in p for p in check.problems)
    # 報告不得把機密本身印出來。
    assert not any("s3cr3t" in p or "Ab3dE6" in p or "SyA1b2" in p for p in check.problems)


def test_env_file_in_version_control_fails(sample: Path) -> None:
    write(sample, ".env", "APP_ENV=development\n")
    write(sample, "backend/.env.local", "APP_ENV=development\n")
    check = gate.check_secrets(sample, [".env", "backend/.env.local", ".env.example"])
    assert check.status == "fail"
    assert len(check.problems) == 2


def test_filled_env_example_fails(sample: Path) -> None:
    write(sample, ".env.example", "JWT_SECRET=" + "9f8e7d6c5b4a39281706f5e4d3c2b1a0" + "\n")
    check = gate.check_secrets(sample, [".env.example"])
    assert check.status == "fail"


def test_placeholders_are_not_secrets(sample: Path) -> None:
    write(
        sample,
        "README.md",
        "DATABASE_URL=" + "postgresql" + "://<user>:<password>@<host>/ntucdb\n"
        "TEST_DATABASE_URL=" + "postgresql" + "://postgres:postgres@localhost:5432/ntucdb_test\n",
    )
    check = gate.check_secrets(sample, ["README.md", ".env.example"])
    assert check.status == "pass", check.problems


# ---------------------------------------------------------------- 隔離設定（藍圖 5.2）


def test_checker_with_extra_tools_fails(sample: Path) -> None:
    write(
        sample,
        ".claude/agents/phase-checker.md",
        "---\nname: phase-checker\ntools: Read, Grep, Glob, Bash\n---\n",
    )
    assert gate.check_isolation(sample).status == "fail"


def test_checker_without_tool_whitelist_fails(sample: Path) -> None:
    write(sample, ".claude/agents/phase-checker.md", "---\nname: phase-checker\n---\n")
    assert gate.check_isolation(sample).status == "fail"


def test_missing_session_log_deny_rule_fails(sample: Path) -> None:
    write(sample, ".claude/settings.json", json.dumps({"permissions": {"deny": []}}))
    assert gate.check_isolation(sample).status == "fail"


# ---------------------------------------------------------------- 測試結果


def junit(*cases: str) -> str:
    return f'<testsuites><testsuite name="pytest">{"".join(cases)}</testsuite></testsuites>'


PASSED = '<testcase classname="backend.tests.test_health" name="test_ok" />'
FAILED = '<testcase classname="backend.tests.test_health" name="test_bad"><failure /></testcase>'
ERRORED = '<testcase classname="backend.tests.test_health" name="test_err"><error /></testcase>'
SKIPPED = (
    '<testcase classname="backend.tests.test_health" name="test_skip">'
    '<skipped type="pytest.skip" message="later" /></testcase>'
)
PENDING_QUERY = (
    '<testcase classname="backend.tests.queries.test_u04" name="test_u04">'
    '<skipped type="pytest.xfail" message="查詢尚未完成" /></testcase>'
)
PENDING_OTHER = (
    '<testcase classname="backend.tests.test_api" name="test_like">'
    '<skipped type="pytest.xfail" message="later" /></testcase>'
)


def test_all_passed_is_accepted() -> None:
    problems, _ = gate.evaluate_junit(junit(PASSED, PASSED), "P1")
    assert problems == []


@pytest.mark.parametrize("case", [FAILED, ERRORED, SKIPPED])
def test_failed_errored_or_skipped_test_fails(case: str) -> None:
    problems, _ = gate.evaluate_junit(junit(PASSED, case), "P5")
    assert len(problems) == 1


def test_no_tests_run_fails() -> None:
    problems, _ = gate.evaluate_junit(junit(), "P1")
    assert problems


def test_pending_query_tests_only_between_p3_and_p8() -> None:
    assert gate.evaluate_junit(junit(PASSED, PENDING_QUERY), "P3")[0] == []
    assert gate.evaluate_junit(junit(PASSED, PENDING_QUERY), "P8")[0] == []
    assert gate.evaluate_junit(junit(PASSED, PENDING_QUERY), "P1")[0]
    assert gate.evaluate_junit(junit(PASSED, PENDING_QUERY), "P9")[0]
    assert gate.evaluate_junit(junit(PASSED, PENDING_OTHER), "P5")[0]


# ---------------------------------------------------------------- 階段產出


def test_missing_phase_artifact_fails(sample: Path) -> None:
    check = gate.check_artifacts(sample, "P1")
    assert check.status == "fail"
    assert any("docs/reviews/P1-spike.md" in p for p in check.problems)


# ---------------------------------------------------------------- 整體（真的 git repo）


def run_git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=gate-test", "-c", "user.email=gate-test@example.invalid", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def passing_tests(root: Path, phase: str) -> gate.Check:
    return gate.Check("tests", "測試（此處不執行）")


def by_id(result: dict) -> dict[str, dict]:
    return {check["id"]: check for check in result["checks"]}


@pytest.fixture
def repo(sample: Path) -> Path:
    write(sample, "docs/spec/api_spec.md", "# API 規格\n")
    write(sample, "scripts/gate.py", "# 關卡腳本\n")
    write(sample, QUERY, FILLED_QUERY)
    run_git(sample, "init", "-q", "-b", "main")
    run_git(sample, "add", "-A")
    run_git(sample, "commit", "-q", "-m", "base")
    run_git(sample, "switch", "-q", "-c", "phase/P5-api")
    return sample


def test_run_gate_passes_on_untouched_branch(repo: Path) -> None:
    write(
        repo, "backend/app/api/like.py", 'SQL = "UPDATE remark SET like_count = like_count + 1"\n'
    )
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "work")
    result = gate.run_gate(repo, "P5", run_tests=passing_tests)
    assert result["passed"], result
    assert result["branch"] == "phase/P5-api"
    assert result["uncommitted_changes"] is False


def test_current_branch_prefers_github_head_ref(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert gate.current_branch(repo) == "phase/P5-api"
    monkeypatch.setenv("GITHUB_HEAD_REF", "sql/someone/U01")
    assert gate.current_branch(repo) == "sql/someone/U01"


def test_run_gate_reports_each_violation(repo: Path) -> None:
    write(repo, "docs/spec/api_spec.md", "# API 規格（放寬）\n")
    write(repo, "scripts/gate.py", "# 關卡腳本（放寬）\n")
    write(repo, QUERY, FILLED_QUERY.replace("Published", "Hidden"))
    write(repo, "backend/app/api/courses.py", 'SQL = "SELECT course_code FROM course"\n')
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "violations")
    # 未提交的更動也要算進去。
    write(repo, "docs/plan/roadmap.md", "# 藍圖\n")
    write(repo, "config.py", fake_secrets()["postgres"] + "\n")

    result = gate.run_gate(repo, "P5", run_tests=passing_tests)
    checks = by_id(result)
    assert result["passed"] is False
    assert result["uncommitted_changes"] is True
    assert checks["query-boundary"]["status"] == "fail"
    assert checks["query-files"]["status"] == "fail"
    assert checks["secrets"]["status"] == "fail"
    locked = " ".join(checks["spec-lock"]["problems"])
    for path in ("docs/spec/api_spec.md", "scripts/gate.py", "docs/plan/roadmap.md"):
        assert path in locked


def test_run_gate_fails_when_tests_fail(repo: Path) -> None:
    def failing_tests(root: Path, phase: str) -> gate.Check:
        check = gate.Check("tests", "測試")
        check.fail("測試失敗：x")
        return check

    assert gate.run_gate(repo, "P5", run_tests=failing_tests)["passed"] is False
