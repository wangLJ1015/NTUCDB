"""API-26 投稿成績、API-43～45 成績審核（state_machines.md 第 4 節），以及 API-27、API-28。"""

from __future__ import annotations

PCT = {"a_plus": 20, "a": 30.5, "b": 49.5}


def _submit(world, user, offering, **extra):
    body = {"offering_id": offering["offering_id"], "pct": PCT, **extra}
    return world.client(user).post("/api/grade-reports", json=body)


def _report(world, report_id):
    return world.row(
        "SELECT status, reviewer_id, reviewed_at, submitted_at, class_size, pct_a, pct_f "
        "FROM grade_report WHERE report_id = %(r)s",
        r=report_id,
    )


def test_first_report_is_published_then_pending(world, events) -> None:
    offering = world.offering()
    first = _submit(world, world.user(), offering, class_size=40)
    assert first.status_code == 201 and first.json()["status"] == "Published"
    row = _report(world, first.json()["report_id"])
    assert row["reviewer_id"] is None and row["reviewed_at"] is None
    assert row["class_size"] == 40 and float(row["pct_a"]) == 30.5 and row["pct_f"] is None
    second = _submit(world, world.user(), offering)
    assert second.json()["status"] == "Pending"
    assert (
        "grade.changed",
        {"course_code": offering["course_code"], "offering_id": offering["offering_id"]},
    ) in events


def test_admin_report_is_always_published(world) -> None:
    offering = world.offering()
    _submit(world, world.user(), offering)
    admin = world.user(admin=True)
    res = _submit(world, admin, offering)
    assert res.json()["status"] == "Published"
    row = _report(world, res.json()["report_id"])
    assert row["reviewer_id"] == admin["admin_id"] and row["reviewed_at"] == row["submitted_at"]


def test_grade_validation(world) -> None:
    offering = world.offering()
    user = world.user()
    for body in (
        {"pct": {}},
        {"pct": {"a": 101}},
        {"pct": {"a": -1}},
        {"pct": {"a": 60, "b": 42.01}},
        {"pct": {"a": 10.001}},
        {"pct": PCT, "class_size": 0},
    ):
        res = world.client(user).post(
            "/api/grade-reports", json={"offering_id": offering["offering_id"], **body}
        )
        assert res.status_code == 422, body
    assert (
        _submit(world, user, offering, pct={"a": 60, "b": 42}).status_code == 201
    )  # 加總 102 可以
    cancelled = world.offering(status="Cancelled")
    assert _submit(world, user, cancelled).status_code == 422


def test_grade_review_flow(world, events) -> None:
    offering = world.offering()
    admin1, admin2 = world.seed_admins()
    _submit(world, world.user(), offering)
    pending = _submit(world, world.user(), offering).json()["report_id"]
    client = world.client(admin1)
    queue = client.get("/api/admin/grade-reports").json()["items"]
    assert [q["report_id"] for q in queue] == [pending]
    item = queue[0]
    assert item["current"]["pct"]["a"] == 30.5 and item["published_count"] == 1
    assert item["offering"]["course_code"] == offering["course_code"]
    res = client.post(f"/api/admin/grade-reports/{pending}/approve")
    assert res.status_code == 200 and res.json()["status"] == "Published"
    assert _report(world, pending)["reviewer_id"] == admin1["admin_id"]
    res = world.client(admin2).post(f"/api/admin/grade-reports/{pending}/approve")
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    # 要退回的待審成績已被核准：不會變成下架（T-02，藍圖 3.0.24 J17-1）
    path = f"/api/admin/grade-reports/{pending}/reject"
    res = world.client(admin2).post(path, json={"expected_status": "Pending"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    assert _report(world, pending)["status"] == "Published"
    # 下架（G4）
    res = client.post(path, json={"expected_status": "Published", "reason": "資料有誤"})
    assert res.status_code == 200 and res.json()["status"] == "Rejected"
    for expected in ("Published", "Pending"):
        assert client.post(path, json={"expected_status": expected}).status_code == 409
    # expected_status 缺少或不合法
    for body in (None, {}, {"expected_status": "Rejected"}, {"reason": "x"}):
        assert client.post(path, json=body).status_code == 422, body
    assert client.post("/api/admin/grade-reports/999/approve").status_code == 404
    assert ("queue.changed", {"queue": "grades"}) in events


def test_cannot_review_own_report_even_after_becoming_admin(world) -> None:
    """R-13：投稿時還不是 Admin、之後才被設為 Admin。"""
    offering = world.offering()
    _submit(world, world.user(), offering)
    member = world.user()
    report_id = _submit(world, member, offering).json()["report_id"]
    admin_id = world.f.insert("admin", user_id=member["user_id"])["admin_id"]
    client = world.client({**member, "admin_id": admin_id})
    for action, body in (("approve", None), ("reject", {"expected_status": "Pending"})):
        res = client.post(f"/api/admin/grade-reports/{report_id}/{action}", json=body)
        assert res.status_code == 403 and res.json()["error"]["code"] == "self_review"
    # 已公開的自己的成績可以下架
    own_published = _submit(world, {**member, "admin_id": admin_id}, offering).json()["report_id"]
    res = client.post(
        f"/api/admin/grade-reports/{own_published}/reject", json={"expected_status": "Published"}
    )
    assert res.status_code == 200


def test_grade_queue_is_admin_only(world) -> None:
    assert world.client(world.user()).get("/api/admin/grade-reports").status_code == 403
    assert world.client().get("/api/admin/grade-reports").status_code == 401


def test_my_activity_and_bookmarks(world) -> None:
    offering = world.offering()
    me = world.user()
    client = world.client(me)
    remark_id = client.post(
        "/api/remarks",
        json={
            "offering_id": offering["offering_id"],
            "quality": 3,
            "coolness": 3,
            "sweetness": 3,
            "substance": 3,
            "content": "我的評價",
            "is_anonymous": True,
        },
    ).json()["remark_id"]
    _submit(world, me, offering)
    other = world.internal(offering, world.user())
    client.post(f"/api/remarks/{other['remark_id']}/comments", json={"content": "我的留言"})
    body = client.get("/api/me/activity").json()
    assert {i["item_type"] for i in body["items"]} == {"remark", "comment", "grade"}
    mine = next(i for i in body["items"] if i["item_type"] == "remark")
    assert (
        mine["item_id"] == remark_id
        and mine["is_anonymous"] is True
        and mine["status"] == "Pending"
    )
    assert set(mine["offering"]) == {"academic_year", "term", "serial_no"}
    only = client.get("/api/me/activity", params={"type": "grade"}).json()["items"]
    assert [i["item_type"] for i in only] == ["grade"]
    assert client.get("/api/me/activity", params={"type": "bad"}).status_code == 422

    client.put(f"/api/remarks/{other['remark_id']}/bookmark")
    hidden = world.internal(offering, world.user())
    client.put(f"/api/remarks/{hidden['remark_id']}/bookmark")
    world.conn.execute(
        "UPDATE remark SET status = 'Hidden' WHERE remark_id = %(r)s", {"r": hidden["remark_id"]}
    )
    items = client.get("/api/me/bookmarks").json()["items"]
    by_id = {i["remark"]["remark_id"]: i for i in items}
    assert by_id[hidden["remark_id"]] == {
        "bookmarked_at": by_id[hidden["remark_id"]]["bookmarked_at"],
        "is_available": False,
        "remark": {"remark_id": hidden["remark_id"]},
    }
    assert by_id[other["remark_id"]]["remark"]["bookmarked_by_me"] is True
