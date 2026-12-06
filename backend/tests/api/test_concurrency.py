"""T-01～T-07 的多執行緒測試（transactions.md 第 2 節；藍圖 P5 關卡：重複跑 20 次皆穩定）。

每個情境在一個測試中跑 ROUNDS 輪，每輪建立新的資料。兩類做法：
- 競賽：多個執行緒以 Barrier 同時送出 API 請求，檢查結果的不變量（只有一方成功、計數一致等）。
- 指定交錯：以另一條連線開著交易持有鎖，確認 API 請求會被擋住，再提交，檢查結果。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any

import pytest

from app.db import Tx
from app.jobs import read_summary_rows, summarize_rows
from app.writes import master
from app.writes.summary import INVALIDATE
from tests.api.conftest import connect

ROUNDS = 20


def race(*calls: Callable[[], Any]) -> list[Any]:
    """讓所有呼叫在同一時間開始，回傳各自的結果（依參數順序）。"""
    barrier = threading.Barrier(len(calls))

    def run(call: Callable[[], Any]) -> Any:
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return [f.result() for f in [pool.submit(run, call) for call in calls]]


def blocked(future, seconds: float = 1.5) -> bool:
    """請求在這段時間內都沒有完成，表示它在等鎖。"""
    time.sleep(seconds)
    return not future.done()


@pytest.fixture
def manual(api_db):
    """另一條非 autocommit 的連線，用來開著交易持有鎖。"""
    url, schema = api_db
    conn = connect(url, schema, autocommit=False)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


# ----------------------------------------------------------------------
# T-01 同一人連按兩次讚或收藏；多人同時按讚
# ----------------------------------------------------------------------


def test_t01_concurrent_likes_keep_like_count_consistent(world) -> None:
    offering = world.offering()
    fans = [world.user() for _ in range(6)]
    clients = [world.client(fan) for fan in fans]
    for round_no in range(ROUNDS):
        remark = world.internal(offering, fans[0])
        path = f"/api/remarks/{remark['remark_id']}/like"
        # 每位使用者同時按兩次讚，其中兩位隨即再同時取消一次
        calls = [partial(c.put, path) for c in clients for _ in range(2)]
        results = race(*calls)
        assert all(r.status_code == 200 for r in results), round_no
        results = race(
            *(partial(c.delete, path) for c in clients[:2]),
            *(partial(c.put, path) for c in clients[2:4]),
        )
        assert all(r.status_code == 200 for r in results), round_no
        row = world.row(
            "SELECT r.like_count, (SELECT count(*) FROM remark_like l WHERE l.remark_id = "
            "r.remark_id) AS n "
            "FROM remark r WHERE r.remark_id = %(r)s",
            r=remark["remark_id"],
        )
        assert row == {"like_count": 4, "n": 4}, round_no


def test_t01_double_bookmark(world) -> None:
    offering = world.offering()
    user = world.user()
    client = world.client(user)
    for round_no in range(ROUNDS):
        remark = world.internal(offering, user)
        path = f"/api/remarks/{remark['remark_id']}/bookmark"
        results = race(*(partial(client.put, path) for _ in range(3)))
        assert [r.status_code for r in results] == [200, 200, 200], round_no
        rows = world.rows("SELECT 1 FROM bookmark WHERE remark_id = %(r)s", r=remark["remark_id"])
        assert len(rows) == 1, round_no


# ----------------------------------------------------------------------
# T-02 兩位 Admin 同時審同一份評價（成績同理）
# ----------------------------------------------------------------------


def test_t02_two_admins_review_same_remark(world) -> None:
    offering = world.offering()
    author = world.user()
    a, b = world.client(world.user(admin=True)), world.client(world.user(admin=True))
    for round_no in range(ROUNDS):
        remark = world.internal(offering, author, status="Pending", published_at=None)
        body = {"expected_updated_at": remark["updated_at"].isoformat(), "reason": "審核"}
        path = f"/api/admin/remarks/{remark['remark_id']}"
        results = race(
            partial(a.post, f"{path}/approve", json=body),
            partial(b.post, f"{path}/reject", json=body),
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [200, 409], round_no
        loser = next(r for r in results if r.status_code == 409)
        assert loser.json()["error"]["code"] == "state_conflict"
        winner = next(r for r in results if r.status_code == 200).json()["status"]
        logs = world.rows(
            "SELECT action FROM moderation_log WHERE remark_id = %(r)s", r=remark["remark_id"]
        )
        assert len(logs) == 1, round_no
        assert (
            world.row("SELECT status FROM remark WHERE remark_id = %(r)s", r=remark["remark_id"])[
                "status"
            ]
            == winner
        )
        assert logs[0]["action"] == ("Approve" if winner == "Published" else "Reject")


def test_t02_two_admins_review_same_grade(world) -> None:
    offering = world.offering()
    submitter = world.user()
    world.f.insert(
        "grade_report", offering_id=offering["offering_id"], submitter_id=submitter["user_id"]
    )
    admins = [world.user(admin=True), world.user(admin=True)]
    a, b = (world.client(x) for x in admins)
    for round_no in range(ROUNDS):
        report = world.f.insert(
            "grade_report",
            offering_id=offering["offering_id"],
            submitter_id=submitter["user_id"],
            status="Pending",
        )
        path = f"/api/admin/grade-reports/{report['report_id']}"
        results = race(partial(a.post, f"{path}/approve"), partial(b.post, f"{path}/approve"))
        assert sorted(r.status_code for r in results) == [200, 409], round_no
        row = world.row(
            "SELECT status, reviewer_id FROM grade_report WHERE report_id = %(r)s",
            r=report["report_id"],
        )
        assert row["status"] == "Published" and row["reviewer_id"] in {
            x["admin_id"] for x in admins
        }


def test_t02_approve_and_reject_same_pending_grade(world) -> None:
    """同時核准與退回同一份待審成績：恰好一方成功，退回不會變成下架（藍圖 3.0.24 J17-1）。"""
    offering = world.offering()
    submitter = world.user()
    world.f.insert(
        "grade_report", offering_id=offering["offering_id"], submitter_id=submitter["user_id"]
    )
    a, b = world.client(world.user(admin=True)), world.client(world.user(admin=True))
    for round_no in range(ROUNDS):
        report = world.f.insert(
            "grade_report",
            offering_id=offering["offering_id"],
            submitter_id=submitter["user_id"],
            status="Pending",
        )
        path = f"/api/admin/grade-reports/{report['report_id']}"
        approve, reject = race(
            partial(a.post, f"{path}/approve"),
            partial(b.post, f"{path}/reject", json={"expected_status": "Pending"}),
        )
        assert sorted([approve.status_code, reject.status_code]) == [200, 409], round_no
        loser = approve if approve.status_code == 409 else reject
        assert loser.json()["error"]["code"] == "state_conflict", round_no
        final = world.row(
            "SELECT status FROM grade_report WHERE report_id = %(r)s", r=report["report_id"]
        )["status"]
        # 核准成功時最終必為 Published；不會是「先公開再被退回」
        assert final == ("Published" if approve.status_code == 200 else "Rejected"), round_no
    # 已公開的成績以 Published 下架照常成功
    published = world.f.insert(
        "grade_report",
        offering_id=offering["offering_id"],
        submitter_id=submitter["user_id"],
        status="Published",
    )
    res = b.post(
        f"/api/admin/grade-reports/{published['report_id']}/reject",
        json={"expected_status": "Published"},
    )
    assert res.status_code == 200 and res.json()["status"] == "Rejected"


def test_t02_reject_waits_for_approval_then_conflicts(world, manual) -> None:
    """指定交錯（J17-fix-r1 建議 2）：另一位 Admin 的核准交易持有班次與成績的鎖時，退回待審成績的
    請求會在 AL-05 等鎖；核准提交後，退回讀到 Published，回 409，不會變成下架。"""
    from app.writes import grades

    offering = world.offering()
    submitter = world.user()
    world.f.insert(
        "grade_report", offering_id=offering["offering_id"], submitter_id=submitter["user_id"]
    )
    report = world.f.insert(
        "grade_report",
        offering_id=offering["offering_id"],
        submitter_id=submitter["user_id"],
        status="Pending",
    )
    approver = world.user(admin=True)
    client = world.client(world.user(admin=True))
    approved = grades.review(
        Tx(manual), approver["admin_id"], approver["user_id"], report["report_id"], "Pending", True
    )
    assert approved["status"] == "Published"
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            lambda: client.post(
                f"/api/admin/grade-reports/{report['report_id']}/reject",
                json={"expected_status": "Pending"},
            )
        )
        assert blocked(future)
        manual.commit()
        res = future.result(timeout=30)
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    row = world.row(
        "SELECT status, reviewer_id FROM grade_report WHERE report_id = %(r)s",
        r=report["report_id"],
    )
    assert row == {"status": "Published", "reviewer_id": approver["admin_id"]}


# ----------------------------------------------------------------------
# T-03 兩人同時送出同班次第一份成績
# ----------------------------------------------------------------------


def test_t03_only_one_first_report_is_published(world) -> None:
    users = [world.client(world.user()) for _ in range(4)]
    for round_no in range(ROUNDS):
        offering = world.offering()
        body = {"offering_id": offering["offering_id"], "pct": {"a": 50, "b": 50}}
        results = race(*(partial(c.post, "/api/grade-reports", json=body) for c in users))
        assert all(r.status_code == 201 for r in results), round_no
        statuses = sorted(r.json()["status"] for r in results)
        assert statuses == ["Pending", "Pending", "Pending", "Published"], round_no
        published = world.rows(
            "SELECT 1 FROM grade_report WHERE offering_id = %(o)s AND status = 'Published'",
            o=offering["offering_id"],
        )
        assert len(published) == 1, round_no


def test_t03_submission_waits_for_offering_lock(world, manual) -> None:
    """指定交錯：另一個交易鎖住班次時，投稿會等它結束後才檢查是否已有 Published。"""
    offering = world.offering()
    first = world.user()
    client = world.client(world.user())
    manual.execute(
        "SELECT status FROM course_offering WHERE offering_id = %(o)s FOR NO KEY UPDATE",
        {"o": offering["offering_id"]},
    )
    manual.execute(
        "INSERT INTO grade_report (class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b, "
        "pct_b_minus, "
        "pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id, submitter_id, reviewer_id, status, "
        "submitted_at, "
        "reviewed_at) VALUES (NULL, 50, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
        "%(o)s, %(u)s, NULL, "
        "'Published', now(), NULL)",
        {"o": offering["offering_id"], "u": first["user_id"]},
    )
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            lambda: client.post(
                "/api/grade-reports",
                json={"offering_id": offering["offering_id"], "pct": {"a": 10}},
            )
        )
        assert blocked(future)
        manual.commit()
        assert future.result(timeout=30).json()["status"] == "Pending"


# ----------------------------------------------------------------------
# T-04 作者修改時 Admin 正在審核
# ----------------------------------------------------------------------


def test_t04_author_edit_races_with_approval(world) -> None:
    offering = world.offering()
    author = world.user()
    author_client = world.client(author)
    admin_client = world.client(world.user(admin=True))
    for round_no in range(ROUNDS):
        remark = world.internal(offering, author, status="Pending", published_at=None)
        version = remark["updated_at"].isoformat()
        path = f"/api/remarks/{remark['remark_id']}"
        edit, approve = race(
            partial(
                author_client.patch,
                path,
                json={"expected_updated_at": version, "content": f"改過 {round_no}"},
            ),
            partial(
                admin_client.post,
                f"/api/admin/remarks/{remark['remark_id']}/approve",
                json={"expected_updated_at": version},
            ),
        )
        assert edit.status_code == 200, (round_no, edit.text)
        row = world.row(
            "SELECT r.status, ir.content FROM remark r JOIN internal_review ir USING (remark_id) "
            "WHERE remark_id = %(r)s",
            r=remark["remark_id"],
        )
        # 修改過的內容一定回到待審，不會被當成已審核的內容公開（BR-23）
        assert row == {"status": "Pending", "content": f"改過 {round_no}"}, round_no
        if approve.status_code != 200:
            assert approve.status_code == 409
            assert approve.json()["error"]["code"] == "stale_version"


def test_t04_approval_with_old_version_is_rejected(world) -> None:
    offering = world.offering()
    author = world.user()
    remark = world.internal(offering, author, status="Pending", published_at=None)
    old = remark["updated_at"].isoformat()
    world.client(author).patch(
        f"/api/remarks/{remark['remark_id']}", json={"expected_updated_at": old, "quality": 1}
    )
    res = world.client(world.user(admin=True)).post(
        f"/api/admin/remarks/{remark['remark_id']}/approve", json={"expected_updated_at": old}
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "stale_version"


# ----------------------------------------------------------------------
# T-05 課程整併時有新評價寫入
# ----------------------------------------------------------------------


def _merge_in_tx(conn, admin_id: int, source: str, target: str) -> dict[str, Any]:
    return master.merge(Tx(conn), admin_id, source, target, "整併")


def test_t05_merge_races_with_new_remarks(world) -> None:
    admin = world.user(admin=True)
    admin_client = world.client(admin)
    writers = [world.client(world.user()) for _ in range(3)]
    author = world.user()
    for round_no in range(ROUNDS):
        source = world.offering(academic_year=110, term=1)
        target = world.offering(academic_year=115, term=1)
        existing = [world.internal(source, author)["remark_id"] for _ in range(2)]
        body = {
            "offering_id": source["offering_id"],
            "quality": 3,
            "coolness": 3,
            "sweetness": 3,
            "substance": 3,
            "content": "新評價",
            "is_anonymous": False,
        }
        results = race(
            partial(
                admin_client.post,
                f"/api/admin/courses/{source['course_code']}/merge",
                json={"into": target["course_code"], "reason": "整併"},
            ),
            *(partial(c.post, "/api/remarks", json=body) for c in writers),
        )
        merge_res, posts = results[0], results[1:]
        assert merge_res.status_code == 200, (round_no, merge_res.text)
        assert all(p.status_code == 201 for p in posts), round_no
        logged = {
            r["remark_id"]
            for r in world.rows(
                "SELECT remark_id FROM moderation_log WHERE action = 'Move' AND remark_id IN "
                "(SELECT remark_id FROM remark WHERE offering_id = %(o)s)",
                o=source["offering_id"],
            )
        }
        assert merge_res.json()["logged_remark_count"] == len(logged), round_no
        assert set(existing) <= logged, round_no  # 整併前就存在的評價一定有 Move 紀錄
        on_offering = {
            r["remark_id"]
            for r in world.rows(
                "SELECT remark_id FROM remark WHERE offering_id = %(o)s", o=source["offering_id"]
            )
        }
        assert on_offering == set(existing) | {p.json()["remark_id"] for p in posts}, round_no
        moved = world.row(
            "SELECT course_code FROM course_offering WHERE offering_id = %(o)s",
            o=source["offering_id"],
        )
        assert moved["course_code"] == target["course_code"], round_no


def test_t05_remark_written_before_merge_is_logged(world, manual) -> None:
    """指定交錯一：評價交易先拿到班次的 FOR SHARE 鎖，整併等它提交後才記錄，所以會記到它。"""
    admin = world.user(admin=True)
    source = world.offering(academic_year=110, term=1)
    target = world.offering(academic_year=115, term=1)
    author = world.user()
    from app.writes import remarks

    created = remarks.create_internal(
        Tx(manual),
        author["user_id"],
        source["offering_id"],
        {"quality": 3, "coolness": 3, "sweetness": 3, "substance": 3},
        "早一步",
        False,
    )
    client = world.client(admin)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            lambda: client.post(
                f"/api/admin/courses/{source['course_code']}/merge",
                json={"into": target["course_code"], "reason": "x"},
            )
        )
        assert blocked(future)
        manual.commit()
        res = future.result(timeout=30)
    assert res.status_code == 200 and res.json()["logged_remark_count"] == 1
    assert (
        world.row(
            "SELECT action FROM moderation_log WHERE remark_id = %(r)s", r=created["remark_id"]
        )["action"]
        == "Move"
    )


def test_t05_remark_waits_for_merge_and_is_not_logged(world, manual) -> None:
    """指定交錯二：整併先鎖住班次，新評價等整併提交後才寫入，掛在已移到新課程的班次上。"""
    admin = world.user(admin=True)
    source = world.offering(academic_year=110, term=1)
    target = world.offering(academic_year=115, term=1)
    result = _merge_in_tx(manual, admin["admin_id"], source["course_code"], target["course_code"])
    assert result["logged_remark_count"] == 0
    client = world.client(world.user())
    body = {
        "offering_id": source["offering_id"],
        "quality": 3,
        "coolness": 3,
        "sweetness": 3,
        "substance": 3,
        "content": "晚一步",
        "is_anonymous": False,
    }
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(lambda: client.post("/api/remarks", json=body))
        assert blocked(future)
        manual.commit()
        res = future.result(timeout=30)
    assert res.status_code == 201
    assert (
        world.rows(
            "SELECT 1 FROM moderation_log WHERE remark_id = %(r)s", r=res.json()["remark_id"]
        )
        == []
    )
    assert (
        world.row(
            "SELECT course_code FROM course_offering WHERE offering_id = %(o)s",
            o=source["offering_id"],
        )["course_code"]
        == target["course_code"]
    )


def test_t05_concurrent_merges_cannot_form_a_cycle(world) -> None:
    a, b = world.client(world.user(admin=True)), world.client(world.user(admin=True))
    for round_no in range(ROUNDS):
        x = world.f.insert("course")
        y = world.f.insert("course")
        results = race(
            partial(
                a.post,
                f"/api/admin/courses/{x['course_code']}/merge",
                json={"into": y["course_code"], "reason": "1"},
            ),
            partial(
                b.post,
                f"/api/admin/courses/{y['course_code']}/merge",
                json={"into": x["course_code"], "reason": "2"},
            ),
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [200, 409], round_no
        loser = next(r for r in results if r.status_code == 409).json()["error"]["code"]
        assert loser in {"merge_cycle", "state_conflict"}, round_no


# ----------------------------------------------------------------------
# T-06 狀態變更與管理紀錄在同一交易
# ----------------------------------------------------------------------


def test_t06_concurrent_moderation_leaves_one_log_per_change(world) -> None:
    offering = world.offering()
    author = world.user()
    admins = [world.client(world.user(admin=True)) for _ in range(3)]
    for round_no in range(ROUNDS):
        remark = world.internal(offering, author)
        path = f"/api/admin/remarks/{remark['remark_id']}"
        results = race(
            partial(admins[0].post, f"{path}/hide", json={"reason": "a"}),
            partial(admins[1].post, f"{path}/hide", json={"reason": "b"}),
            partial(admins[2].post, f"{path}/delete", json={"reason": "c"}),
        )
        ok = [r for r in results if r.status_code == 200]
        assert all(r.status_code in {200, 409} for r in results), round_no
        logs = world.rows(
            "SELECT action FROM moderation_log WHERE remark_id = %(r)s ORDER BY log_id",
            r=remark["remark_id"],
        )
        assert len(logs) == len(ok), round_no
        final = world.row(
            "SELECT status FROM remark WHERE remark_id = %(r)s", r=remark["remark_id"]
        )["status"]
        # 依管理紀錄的順序核對最終狀態：最後一筆紀錄的動作決定最終狀態（藍圖 3.0.24 J17-3）
        after = {"Hide": "Hidden", "Delete": "Deleted"}
        assert final == after[logs[-1]["action"]], (round_no, logs, final)
        if any(r.json()["status"] == "Deleted" for r in ok):
            assert final == "Deleted", round_no
            assert logs[-1]["action"] == "Delete", round_no
        assert sorted(after[log["action"]] for log in logs) == sorted(
            r.json()["status"] for r in ok
        ), round_no


def test_t06_failure_after_status_change_rolls_back_everything(world, monkeypatch) -> None:
    from app.writes import remarks

    offering = world.offering()
    remark = world.internal(offering, world.user())

    def broken_log(*args, **kwargs):
        raise RuntimeError("寫入紀錄失敗")

    monkeypatch.setattr(remarks, "_log", broken_log)
    client = world.client(world.user(admin=True))
    with pytest.raises(RuntimeError):
        client.post(f"/api/admin/remarks/{remark['remark_id']}/hide", json={"reason": "x"})
    assert (
        world.row("SELECT status FROM remark WHERE remark_id = %(r)s", r=remark["remark_id"])[
            "status"
        ]
        == "Published"
    )
    assert (
        world.rows("SELECT 1 FROM moderation_log WHERE remark_id = %(r)s", r=remark["remark_id"])
        == []
    )


# ----------------------------------------------------------------------
# T-07 舊的 AI 摘要工作蓋掉新的；摘要工作與摘要失效交錯
# ----------------------------------------------------------------------


def _summary(world, code):
    return world.row(
        "SELECT ai_summary, ai_summary_updated_at FROM course WHERE course_code = %(c)s", c=code
    )


def test_t07_two_jobs_read_same_version(world, app, fake_ai) -> None:
    db = app.state.db
    for round_no in range(ROUNDS):
        offering = world.offering()
        world.internal(offering, world.user())
        code = offering["course_code"]
        first = read_summary_rows(db, code, 1, 10)
        second = read_summary_rows(db, code, 1, 10)
        assert first[0]["summary_version"] == second[0]["summary_version"]
        outcomes = race(
            partial(summarize_rows, db, fake_ai, first),
            partial(summarize_rows, db, fake_ai, second),
        )
        written = sorted(o[0].written for o in outcomes)
        assert written == [False, True], round_no
        assert _summary(world, code)["ai_summary"] is not None


def test_t07_invalidation_before_readback_rejects_write(world, app, fake_ai, manual) -> None:
    db = app.state.db
    for round_no in range(ROUNDS):
        offering = world.offering()
        world.internal(offering, world.user())
        code = offering["course_code"]
        world.conn.execute(
            "UPDATE course SET ai_summary = '舊摘要', ai_summary_updated_at = now() - interval '1 "
            "hour' WHERE course_code = %(c)s",
            {"c": code},
        )
        manual.execute(INVALIDATE, {"course_code": code})  # 失效交易先開始、尚未提交
        rows = read_summary_rows(db, code, 1, 10)  # 讀到失效前的資料
        assert rows[0]["summary_version"] is not None
        manual.commit()
        invalidated = _summary(world, code)
        outcomes = summarize_rows(db, fake_ai, rows)
        assert outcomes[0].written is False, round_no
        assert _summary(world, code) == invalidated and invalidated["ai_summary"] is None, round_no


def test_t07_read_after_invalidation_succeeds(world, app, fake_ai) -> None:
    db = app.state.db
    for round_no in range(ROUNDS):
        offering = world.offering()
        world.internal(offering, world.user())
        code = offering["course_code"]
        world.conn.execute(INVALIDATE, {"course_code": code})
        rows = read_summary_rows(db, code, 1, 10)
        outcomes = summarize_rows(db, fake_ai, rows)
        assert outcomes[0].written is True, round_no
        after = _summary(world, code)
        assert after["ai_summary"].startswith("摘要：")
        assert after["ai_summary_updated_at"] == rows[0]["data_as_of"]


def test_t07_course_without_public_data_gets_empty_summary(world, app) -> None:
    offering = world.offering()
    world.internal(offering, world.user(), status="Hidden")
    code = offering["course_code"]
    world.conn.execute(
        "UPDATE course SET ai_summary = '舊', ai_summary_updated_at = now() - interval '1 day' "
        "WHERE course_code = %(c)s",
        {"c": code},
    )
    rows = read_summary_rows(app.state.db, code, 1, 10)
    outcomes = summarize_rows(app.state.db, None, rows)
    assert outcomes[0].written is True and outcomes[0].cleared is True
    assert _summary(world, code)["ai_summary"] is None


# ----------------------------------------------------------------------
# W-24 API-54 的課名冗餘（藍圖 3.0.12 P5-12）
# ----------------------------------------------------------------------


def test_api54_concurrent_renames_keep_course_name_redundancy(world) -> None:
    """兩位 Admin 同時改同一門課（一位拿著舊畫面送回原課名）：後寫入者的課名同時寫進
    COURSE 與最新學期的 COURSE_TERM，兩者不會各留一個版本。"""
    a, b = world.client(world.user(admin=True)), world.client(world.user(admin=True))
    for round_no in range(ROUNDS):
        course = world.f.insert("course", course_name="原名")
        world.f.insert(
            "course_term",
            course_code=course["course_code"],
            academic_year=114,
            term=2,
            course_name="原名",
        )
        world.f.insert(
            "course_term",
            course_code=course["course_code"],
            academic_year=115,
            term=1,
            course_name="原名",
        )
        path = f"/api/admin/courses/{course['course_code']}"
        results = race(
            partial(a.patch, path, json={"course_name": f"新名 {round_no}"}),
            partial(b.patch, path, json={"course_name": "原名", "credits": 2}),
        )
        assert [r.status_code for r in results] == [200, 200], round_no
        current = world.row(
            "SELECT course_name FROM course WHERE course_code = %(c)s", c=course["course_code"]
        )
        latest = world.row(
            "SELECT course_name FROM course_term WHERE course_code = %(c)s "
            "AND academic_year = 115 AND term = 1",
            c=course["course_code"],
        )
        older = world.row(
            "SELECT course_name FROM course_term WHERE course_code = %(c)s "
            "AND academic_year = 114 AND term = 2",
            c=course["course_code"],
        )
        assert current["course_name"] == latest["course_name"], round_no
        assert current["course_name"] in {f"新名 {round_no}", "原名"}, round_no
        assert older["course_name"] == "原名", round_no  # 只改最新學期


def test_api54_rename_waits_for_concurrent_rename_and_keeps_redundancy(world, manual) -> None:
    """指定交錯（P5-r3 建議 1）：另一個交易已把課名改成 B（含最新學期）但尚未提交，
    API-54 送回原課名 A 時會等課程列的鎖；對方提交後，API-54 的課名同時寫進 COURSE
    與最新學期的 COURSE_TERM，舊學期不受影響。"""
    client = world.client(world.user(admin=True))
    course = world.f.insert("course", course_name="原名", credits=3)
    code = course["course_code"]
    for year, term in ((114, 2), (115, 1)):
        world.f.insert(
            "course_term", course_code=code, academic_year=year, term=term, course_name="原名"
        )
    manual.execute("UPDATE course SET course_name = '改名' WHERE course_code = %(c)s", {"c": code})
    manual.execute(
        "UPDATE course_term SET course_name = '改名' "
        "WHERE course_code = %(c)s AND academic_year = 115 AND term = 1",
        {"c": code},
    )
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            client.patch, f"/api/admin/courses/{code}", json={"course_name": "原名", "credits": 2}
        )
        assert blocked(future)
        manual.commit()
        assert future.result(timeout=30).status_code == 200
    current = world.row("SELECT course_name, credits FROM course WHERE course_code = %(c)s", c=code)
    terms = {
        (r["academic_year"], r["term"]): r["course_name"]
        for r in world.rows(
            "SELECT academic_year, term, course_name FROM course_term WHERE course_code = %(c)s",
            c=code,
        )
    }
    assert current == {"course_name": "原名", "credits": 2}
    assert terms[(115, 1)] == current["course_name"]
    assert terms[(114, 2)] == "原名"  # 只改最新學期
