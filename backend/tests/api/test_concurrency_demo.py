"""scripts/concurrency_demo.py（藍圖 P10：T-01～T-05 的展示腳本）。

腳本只透過 API 操作；這裡以 TestClient 代替瀏覽器與 httpx，對測試用的後端跑完五個情境，
確認每個情境都符合預期、廣播了兩個前端同步需要的事件，並以資料庫核對沒有資料遺失。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import ORIGIN, PASSWORD

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import concurrency_demo  # noqa: E402

DEMO_PASSWORD = "demo-password-1"


@pytest.fixture
def demo(world):
    world.seed_admins()

    def client():
        return TestClient(world.app, headers={"Origin": ORIGIN})

    admins = tuple(
        concurrency_demo.login(client(), name, PASSWORD) for name in ("admin1", "admin2")
    )
    users = tuple(
        concurrency_demo.register_or_login(client(), name, DEMO_PASSWORD)
        for name in ("demo_a", "demo_b")
    )
    lines: list[str] = []
    pauses: list[str] = []
    return (
        concurrency_demo.Demo(
            admins, users, year=115, term=1, out=lines.append, pause=pauses.append
        ),
        lines,
        pauses,
    )


def test_all_scenarios_behave_as_documented(world, demo, events) -> None:
    runner, lines, pauses = demo
    results = runner.run(concurrency_demo.SCENARIOS)
    assert [r.scenario for r in results] == list(concurrency_demo.SCENARIOS)
    assert all(r.ok for r in results), "\n".join(lines)
    # 每個情境在同時送出前都先暫停，讓兩個瀏覽器就位
    assert len(pauses) >= len(concurrency_demo.SCENARIOS)

    facts = {r.scenario: r.facts for r in results}
    t01 = world.row(
        "SELECT r.like_count, "
        "(SELECT count(*) FROM remark_like l WHERE l.remark_id = r.remark_id) AS n "
        "FROM remark r WHERE r.remark_id = %(id)s",
        id=facts["t01"]["remark_id"],
    )
    assert t01["like_count"] == t01["n"] == facts["t01"]["after_unlike"] == 2
    t02 = world.row(
        "SELECT count(*) AS n FROM moderation_log WHERE remark_id = %(id)s",
        id=facts["t02"]["remark_id"],
    )
    assert t02["n"] == 1
    t03 = world.rows(
        "SELECT status FROM grade_report WHERE offering_id = %(id)s ORDER BY status",
        id=facts["t03"]["offering_id"],
    )
    assert [r["status"] for r in t03] == ["Pending", "Published"]
    t05 = world.row(
        "SELECT count(*) AS n FROM remark r "
        "JOIN course_offering o ON o.offering_id = r.offering_id "
        "WHERE o.course_code = %(source)s",
        source=facts["t05"]["source"],
    )
    assert t05["n"] == 0  # 來源課程不留下任何評價

    names = {name for name, _ in events}
    # 兩個前端同步所需的事件（api_spec.md 第 8 節）
    assert {
        "remark.liked",
        "remark.changed",
        "queue.changed",
        "grade.changed",
        "course.changed",
    } <= names


def test_register_or_login_reuses_existing_account(world) -> None:
    first = concurrency_demo.register_or_login(
        TestClient(world.app, headers={"Origin": ORIGIN}), "demo_x", DEMO_PASSWORD
    )
    again = concurrency_demo.register_or_login(
        TestClient(world.app, headers={"Origin": ORIGIN}), "demo_x", DEMO_PASSWORD
    )
    assert again.ok("GET", "/auth/me")["user"]["username"] == first.username == "demo_x"
    with pytest.raises(concurrency_demo.DemoError):
        concurrency_demo.register_or_login(
            TestClient(world.app, headers={"Origin": ORIGIN}), "demo_x", "wrong-password"
        )


def test_demo_has_no_password_argument() -> None:
    with pytest.raises(SystemExit):
        concurrency_demo.main(["t01", "--password", "x"])
