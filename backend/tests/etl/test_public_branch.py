"""public branch 的整理（藍圖 3.0.40，`etl/public_branch.py`）：Neon test branch 上名稱隨機的
專用 schema，結束時刪除。外部服務（課程網、PTT、Gemini）以假物件取代，不連網。

驗收：① 重新匯入的（班次, 十個比例）多重集合和刪除前相同；② `etl.py report` 的檢查全部為 0；
③ 合成資料相關的表與 `syn_` 使用者都是 0 筆；④ 任何一步失敗或驗收不通過就整個回滾。
另外確認 `grades.import_grades(synthetic=False)`：投稿者一律是 system，第一份直接公開、
其餘 Pending。
"""

from __future__ import annotations

import csv
import secrets
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from etl import courses, grades, public_branch, report, synthetic
from etl.articles import run as run_articles
from etl.fetch import FetchError

from app.config import Settings
from tests.etl.test_load import (
    ARTICLES,
    CURRENT,
    DEPTS,
    PCT_HEADER,
    FakeGemini,
    FakeNol,
    FakePtt,
    pipeline,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import migrate  # noqa: E402

PCTS = ["20%", "30%", "50%", "", "", "", "", "", "", ""]
OTHER = ["10%", "40%", "50%", "", "", "", "", "", "", ""]
THIRD = ["15%", "35%", "50%", "", "", "", "", "", "", ""]


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    url_ = Settings().test_database_url_direct
    if not url_:
        pytest.fail("缺少環境變數 TEST_DATABASE_URL_DIRECT。", pytrace=False)
    schema = f"schema_test_public_{secrets.token_hex(4)}"
    with psycopg.connect(url_, autocommit=True, connect_timeout=15) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    connection = psycopg.connect(url_, connect_timeout=15)
    try:
        migrate.use_schema(connection, schema)
        connection.commit()
        connection.autocommit = True
        migrate.apply_migrations(connection)
        connection.autocommit = False
        yield connection
    finally:
        connection.close()
        with psycopg.connect(url_, autocommit=True, connect_timeout=15) as admin:
            admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


@pytest.fixture(scope="module")
def forms(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("grades")
    with (directory / "a.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["時間戳記", "課程名稱", "授課教師", "班次", "學期", *PCT_HEADER, "備註"])
        writer.writerows(
            [
                ["2024/3/1 下午 1:00:00", "演算法", "王五", "", "1121", *PCTS, ""],  # system
                ["2025/12/1 上午 9:00:00", "演算法", "王五", "", "1121", *OTHER, ""],  # 合成
                ["2025/12/3 上午 9:00:00", "演算法", "王五", "", "1121", *THIRD, ""],  # 合成
                ["2025/12/4 上午 9:00:00", "演算法", "王五", "", "1121", *PCTS, ""],  # 重複
                ["2025/12/5 上午 9:00:00", "資料結構", "王五", "", "1121", *OTHER, ""],  # 合成
                ["2024/3/1 下午 1:00:00", "不存在的課", "查無此人", "", "1121", *PCTS, ""],
            ]
        )
    with (directory / "b.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["課程名稱", "老師(班次)", "學期", *[h[:-2] for h in PCT_HEADER], ""])
        writer.writerow(["資料結構", "王五", "112-1", *PCTS, ""])  # 沒有時間：system
    return directory


def kwargs(**extra: Any) -> dict[str, Any]:
    fake = FakeNol()
    return {
        "by_teacher": fake.teacher_offerings,
        "by_course": fake.course_offerings,
        "departments": DEPTS,
        **extra,
    }


@pytest.fixture(scope="module")
def loaded(conn: psycopg.Connection, forms: Path) -> psycopg.Connection:
    """production 的縮影：課程、站外評價、合成資料、表單成績（預設模式）、AI 摘要。"""
    courses.load_plan(conn, courses.plan_offerings(CURRENT, DEPTS))
    conn.commit()
    run_articles(pipeline(conn, FakePtt(ARTICLES), FakeGemini()), datetime(2020, 1, 1, tzinfo=UTC))
    as_of = conn.execute("SELECT now()").fetchone()[0]
    volumes = synthetic.Volumes(
        users=40, internal_reviews=120, comments=150, likes=300, bookmarks=80
    )
    assert not synthetic.generate(conn, as_of=as_of, volumes=volumes).skipped
    conn.commit()
    result = grades.import_grades(conn, grades.read_forms(forms), as_of=as_of, **kwargs())
    conn.commit()
    assert result.inserted == 5 and result.submitter["合成使用者"] == 3
    # 合成使用者對站外評價按讚（like_count 一併更新），以及 AI 摘要
    conn.execute(
        """
        INSERT INTO remark_like (user_id, remark_id, created_at)
        SELECT u.user_id, e.remark_id, now()
        FROM external_review AS e, (
            SELECT user_id FROM app_user
            WHERE username LIKE 'syn\\_%%' AND account_status = 'Active'
            ORDER BY user_id LIMIT 2
        ) AS u
        """
    )
    conn.execute(
        "UPDATE remark SET like_count = 2 "
        "WHERE remark_id IN (SELECT remark_id FROM external_review)"
    )
    conn.execute(
        "UPDATE course SET ai_summary = '合成評價生成的摘要', ai_summary_updated_at = now() "
        "WHERE course_code IN ('CSIE1212', 'MATH1211')"
    )
    conn.commit()
    assert report.collect(conn)["checks"] == {name: 0 for name in report.CHECKS}
    return conn


def snapshot(conn: psycopg.Connection) -> dict[str, Any]:
    state = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in report.TABLES}
    state["grades"] = conn.execute(
        "SELECT offering_id, submitter_id, reviewer_id, status, submitted_at, pct_a "
        "FROM grade_report ORDER BY report_id"
    ).fetchall()
    state["summaries"] = conn.execute(
        "SELECT course_code, ai_summary, ai_summary_updated_at FROM course ORDER BY course_code"
    ).fetchall()
    state["likes"] = conn.execute(
        "SELECT remark_id, like_count FROM remark ORDER BY remark_id"
    ).fetchall()
    conn.rollback()
    return state


def test_dry_run_passes_and_changes_nothing(loaded: psycopg.Connection, forms: Path) -> None:
    before = snapshot(loaded)
    assert before["app_user"] > 3 and before["internal_review"] > 0
    result = public_branch.run(loaded, grades.read_forms(forms), commit=False, **kwargs())
    assert result.passed, result.failures
    assert not result.committed
    assert result.acceptance["grades_same_multiset"]["before"] == 5
    assert snapshot(loaded) == before


def test_failed_acceptance_rolls_back(loaded: psycopg.Connection, forms: Path) -> None:
    """不是合成資料的站內評價不會被刪除；驗收 ③ 不通過，整個回滾（④）。"""
    remark_id = loaded.execute(
        """
        INSERT INTO remark (offering_id, quality_score, coolness_score, sweetness_score,
                            substance_score, score_source, status, like_count, created_at,
                            updated_at)
        SELECT min(offering_id), 3, 3, 3, 3, 'User', 'Pending', 0, now(), now()
        FROM course_offering
        RETURNING remark_id
        """
    ).fetchone()[0]
    loaded.execute(
        "INSERT INTO internal_review (remark_id, author_id, content, is_anonymous) "
        "SELECT %(r)s, user_id, '手動發表的評價', false FROM app_user WHERE username = 'admin1'",
        {"r": remark_id},
    )
    loaded.commit()
    before = snapshot(loaded)
    try:
        result = public_branch.run(loaded, grades.read_forms(forms), commit=True, **kwargs())
        assert not result.passed and not result.committed
        assert any(f.startswith("③") for f in result.failures)
        assert result.acceptance["synthetic_rows"]["internal_review"] == 1
        assert snapshot(loaded) == before
    finally:
        # 測試自己加的列（專用 schema），還原成 fixture 的狀態
        loaded.execute("DELETE FROM remark WHERE remark_id = %(r)s", {"r": remark_id})
        loaded.commit()


def test_error_midway_rolls_back(loaded: psycopg.Connection, forms: Path) -> None:
    """重新匯入時課程網的快取缺頁：例外往外丟，刪除也一起回滾（④）。"""
    before = snapshot(loaded)

    def missing(semester: str, name: str):
        raise FetchError("只讀快取，但快取中沒有這個頁面")

    with pytest.raises(FetchError):
        public_branch.run(
            loaded, grades.read_forms(forms), commit=True, **kwargs(by_teacher=missing)
        )
    assert snapshot(loaded) == before


def test_clean_commits_and_meets_acceptance(loaded: psycopg.Connection, forms: Path) -> None:
    before = snapshot(loaded)
    result = public_branch.run(loaded, grades.read_forms(forms), commit=True, **kwargs())
    assert result.passed, result.failures
    assert result.committed
    assert result.deleted["app_user"] == 40 and result.deleted["grade_report"] == 5
    assert result.summaries_cleared == 2
    assert result.like_counts_fixed == before["external_review"] == 2  # 每份都有合成的讚
    assert result.grades["submitter"] == {"system": 5}

    after = snapshot(loaded)
    for table in public_branch.SYNTHETIC_TABLES:
        assert after[table] == 0, table
    assert after["remark"] == after["external_review"] == before["external_review"]
    for table in public_branch.REAL_TABLES:
        assert after[table] == before[table], table
    assert {(r[0], r[5]) for r in after["grades"]} == {(r[0], r[5]) for r in before["grades"]}
    assert {n for _, n in after["likes"]} == {0}
    for code, summary, updated in after["summaries"]:
        assert summary is None
        if code in ("CSIE1212", "MATH1211"):
            assert updated is not None

    users = loaded.execute("SELECT username FROM app_user ORDER BY username").fetchall()
    rows = loaded.execute(
        """
        SELECT o.serial_no, u.username, g.status, g.reviewer_id, g.reviewed_at, g.submitted_at
        FROM grade_report AS g
        JOIN course_offering AS o ON o.offering_id = g.offering_id
        JOIN app_user AS u ON u.user_id = g.submitter_id
        ORDER BY o.serial_no, g.submitted_at
        """
    ).fetchall()
    loaded.rollback()
    assert users == [("admin1",), ("admin2",), ("system",)]
    assert {r[1] for r in rows} == {"system"}
    assert {(r[3], r[4]) for r in rows} == {(None, None)}  # 沒有審核者與審核時間
    # 每個班次依送出時間的第一份直接公開，其餘 Pending（50001：資料結構；50002：演算法）
    assert [(r[0], r[2]) for r in rows] == [
        ("50001", "Published"),
        ("50001", "Pending"),
        ("50002", "Published"),
        ("50002", "Pending"),
        ("50002", "Pending"),
    ]
    assert rows[0][5] == grades.UNDATED_AT
    assert report.collect(loaded)["checks"] == {name: 0 for name in report.CHECKS}


def test_rerun_keeps_the_same_result(loaded: psycopg.Connection, forms: Path) -> None:
    before = snapshot(loaded)
    result = public_branch.run(loaded, grades.read_forms(forms), commit=True, **kwargs())
    assert result.passed, result.failures
    assert {t: n for t, n in result.deleted.items() if n} == {"grade_report": 5}
    after = snapshot(loaded)
    assert [g[:4] for g in after["grades"]] == [g[:4] for g in before["grades"]]
    assert after["summaries"] == before["summaries"]
