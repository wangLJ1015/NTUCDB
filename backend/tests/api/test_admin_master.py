"""API-47～API-60、API-64～API-67：整併、主檔維護、帳號管理、AI 摘要與分析（W-23、W-24、W-30）。"""

from __future__ import annotations


def _course(world, code):
    return world.row("SELECT * FROM course WHERE course_code = %(c)s", c=code)


# ----------------------------------------------------------------------
# 7.5 課程整併
# ----------------------------------------------------------------------


def test_merge_preview_and_merge(world, events) -> None:
    source = world.offering(academic_year=112, term=1)
    target = world.offering(academic_year=115, term=1)
    world.conn.execute(
        "UPDATE course SET ai_summary = '舊', ai_summary_updated_at = now() WHERE course_code = "
        "%(c)s",
        {"c": target["course_code"]},
    )
    author = world.user()
    r1 = world.internal(source, author)
    r2 = world.internal(source, author, status="Pending", published_at=None)
    admin = world.user(admin=True)
    client = world.client(admin)
    src, dst = source["course_code"], target["course_code"]
    preview = client.get(f"/api/admin/courses/{src}/merge-preview", params={"into": dst}).json()
    assert preview["from"] == src and preview["into"] == dst
    assert len(preview["offerings"]) == 1
    assert (
        preview["totals"]["internal_count"] == 2
        and preview["totals"]["published_remark_count"] == 1
    )
    assert (
        client.get(f"/api/admin/courses/{src}/merge-preview", params={"into": src}).status_code
        == 422
    )
    assert (
        client.get(f"/api/admin/courses/{src}/merge-preview", params={"into": "NOPE"}).status_code
        == 404
    )

    assert (
        client.post(f"/api/admin/courses/{src}/merge", json={"into": dst}).status_code == 422
    )  # reason 必填
    res = client.post(f"/api/admin/courses/{src}/merge", json={"into": dst, "reason": "改課號"})
    assert res.status_code == 200, res.text
    assert res.json() == {
        "from": src,
        "into": dst,
        "moved_offering_count": 1,
        "logged_remark_count": 2,
    }
    assert _course(world, src)["merged_into"] == dst
    assert _course(world, dst)["ai_summary"] is None
    moved = world.row(
        "SELECT course_code FROM course_offering WHERE offering_id = %(o)s", o=source["offering_id"]
    )
    assert moved["course_code"] == dst
    logs = world.rows(
        "SELECT remark_id FROM moderation_log WHERE action = 'Move' ORDER BY remark_id"
    )
    assert [r["remark_id"] for r in logs] == sorted([r1["remark_id"], r2["remark_id"]])
    assert ("course.changed", {"course_code": dst}) in events
    # 來源已併入他課
    res = client.post(f"/api/admin/courses/{src}/merge", json={"into": dst, "reason": "x"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    # 搜尋舊課號導向新課程
    assert world.client().get(f"/api/courses/{src}").json()["redirect_to"] == dst


def test_merge_conflicts(world) -> None:
    a = world.offering(academic_year=115, term=1)
    b = world.offering(academic_year=115, term=1)
    client = world.client(world.user(admin=True))
    res = client.post(
        f"/api/admin/courses/{a['course_code']}/merge",
        json={"into": b["course_code"], "reason": "x"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "term_conflict"
    assert res.json()["error"]["details"] == [{"academic_year": 115, "term": 1}]
    c = world.f.insert("course")
    d = world.f.insert("course", merged_into=c["course_code"])
    res = client.post(
        f"/api/admin/courses/{c['course_code']}/merge",
        json={"into": d["course_code"], "reason": "x"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "merge_cycle"
    deleted = world.f.insert("course", status="Deleted")
    res = client.post(
        f"/api/admin/courses/{c['course_code']}/merge",
        json={"into": deleted["course_code"], "reason": "x"},
    )
    assert res.status_code == 422
    res = client.post(
        f"/api/admin/courses/{deleted['course_code']}/merge",
        json={"into": c["course_code"], "reason": "x"},
    )
    assert res.status_code == 409
    assert (
        client.post(
            "/api/admin/courses/NOPE/merge", json={"into": c["course_code"], "reason": "x"}
        ).status_code
        == 404
    )


def test_merge_syncs_target_course_name_when_newer_terms_move_in(world) -> None:
    """P4-33：整併移入較新的學期時，目標課程的 course_name 跟著最新學期的課名。"""
    old = world.f.insert("course", course_name="舊名")
    world.f.insert(
        "course_term", course_code=old["course_code"], academic_year=113, term=1, course_name="舊名"
    )
    new = world.f.insert("course", course_name="新名")
    world.f.insert("course_offering", course_code=new["course_code"], academic_year=116, term=1)
    world.conn.execute(
        "UPDATE course_term SET course_name = '新名' WHERE course_code = %(c)s",
        {"c": new["course_code"]},
    )
    world.client(world.user(admin=True)).post(
        f"/api/admin/courses/{old['course_code']}/merge",
        json={"into": new["course_code"], "reason": "x"},
    )
    assert _course(world, new["course_code"])["course_name"] == "新名"


# ----------------------------------------------------------------------
# 7.6 主檔維護
# ----------------------------------------------------------------------


def test_department_create_update_and_status(world, events) -> None:
    client = world.client(world.user(admin=True))
    body = {"dept_code": "9990", "dept_name": "新系", "college_name": "新學院"}
    assert client.post("/api/admin/departments", json=body).json() == {"dept_code": "9990"}
    assert client.post("/api/admin/departments", json=body).status_code == 409
    assert (
        client.patch("/api/admin/departments/9990", json={"dept_name": "改名系"}).status_code == 200
    )
    assert (
        world.row("SELECT dept_name FROM department WHERE dept_code = '9990'")["dept_name"]
        == "改名系"
    )
    assert client.patch("/api/admin/departments/NOPE", json={"dept_name": "x"}).status_code == 404
    course = world.f.insert("course", dept_code="9990")
    path = "/api/admin/departments/9990/status"
    res = client.put(path, json={"status": "Deleted"})  # 仍有 Active 課程
    assert res.status_code == 409
    # P-17 顯示 409 的原因：訊息指出是哪一項刪除前提（state_machines.md M2）
    assert res.json()["error"]["message"] == "不符合刪除的前提：系所底下仍有使用中的課程"
    world.conn.execute(
        "UPDATE course SET status = 'Deleted' WHERE course_code = %(c)s",
        {"c": course["course_code"]},
    )
    assert client.put(path, json={"status": "Deleted"}).json() == {
        "dept_code": "9990",
        "status": "Deleted",
    }
    assert client.put(path, json={"status": "Deleted"}).status_code == 409
    assert client.patch("/api/admin/departments/9990", json={"dept_name": "x"}).status_code == 409
    assert client.put(path, json={"status": "Active"}).status_code == 200
    assert ("department.changed", {"dept_code": "9990"}) in events


def test_instructor_create_update_and_status(world) -> None:
    dept = world.f.insert("department")
    client = world.client(world.user(admin=True))
    res = client.post(
        "/api/admin/instructors", json={"instructor_name": "新老師", "dept_code": dept["dept_code"]}
    )
    iid = res.json()["instructor_id"]
    assert (
        client.post(
            "/api/admin/instructors", json={"instructor_name": "x", "dept_code": "NOPE"}
        ).status_code
        == 422
    )
    assert (
        client.patch(f"/api/admin/instructors/{iid}", json={"dept_code": None}).status_code == 200
    )
    assert (
        world.row("SELECT dept_code FROM instructor WHERE instructor_id = %(i)s", i=iid)[
            "dept_code"
        ]
        is None
    )
    assert (
        client.patch(
            f"/api/admin/instructors/{iid}", json={"dept_code": dept["dept_code"]}
        ).status_code
        == 200
    )
    path = f"/api/admin/instructors/{iid}/status"
    assert client.put(path, json={"status": "Deleted"}).status_code == 200
    world.conn.execute(
        "UPDATE department SET status = 'Deleted' WHERE dept_code = %(d)s", {"d": dept["dept_code"]}
    )
    assert client.put(path, json={"status": "Active"}).status_code == 409  # 系所已刪除
    busy = world.offering()
    res = client.put(
        f"/api/admin/instructors/{busy['instructor_id']}/status", json={"status": "Deleted"}
    )
    assert res.status_code == 409
    assert res.json()["error"]["message"] == "不符合刪除的前提：教師仍參與開課班次"


def test_course_create_update_invalidates_summary_and_syncs_term(world) -> None:
    dept = world.f.insert("department")
    client = world.client(world.user(admin=True))
    body = {
        "course_code": "NEW101",
        "course_identifier": "999 N0010",
        "course_name": "新課",
        "credits": 0,
        "dept_code": dept["dept_code"],
    }
    assert client.post("/api/admin/courses", json=body).status_code == 201
    assert client.post("/api/admin/courses", json=body).status_code == 409
    assert (
        client.post(
            "/api/admin/courses",
            json={**body, "course_code": "X", "course_identifier": "Y", "dept_code": "NOPE"},
        ).status_code
        == 422
    )
    world.f.insert(
        "course_term", course_code="NEW101", academic_year=114, term=2, course_name="新課"
    )
    world.f.insert(
        "course_term", course_code="NEW101", academic_year=115, term=1, course_name="新課"
    )
    world.conn.execute(
        "UPDATE course SET ai_summary = 'S', ai_summary_updated_at = now() WHERE course_code = "
        "'NEW101'"
    )
    assert client.patch("/api/admin/courses/NEW101", json={"credits": 0}).status_code == 200
    assert _course(world, "NEW101")["ai_summary"] == "S"  # 值沒有改變，不失效
    assert (
        client.patch("/api/admin/courses/NEW101", json={"course_name": "新課改"}).status_code == 200
    )
    assert _course(world, "NEW101")["ai_summary"] is None
    terms = {
        (r["academic_year"], r["term"]): r["course_name"]
        for r in world.rows("SELECT * FROM course_term WHERE course_code = 'NEW101'")
    }
    assert terms == {(114, 2): "新課", (115, 1): "新課改"}
    assert client.patch("/api/admin/courses/NOPE", json={"credits": 2}).status_code == 404


def test_course_status_preconditions(world) -> None:
    client = world.client(world.user(admin=True))
    offering = world.offering()
    assert (
        client.put(
            f"/api/admin/courses/{offering['course_code']}/status", json={"status": "Deleted"}
        ).status_code
        == 409
    )
    lonely = world.f.insert("course")
    assert (
        client.put(
            f"/api/admin/courses/{lonely['course_code']}/status", json={"status": "Deleted"}
        ).status_code
        == 200
    )
    assert (
        client.patch(f"/api/admin/courses/{lonely['course_code']}", json={"credits": 1}).status_code
        == 409
    )
    assert (
        client.put(
            f"/api/admin/courses/{lonely['course_code']}/status", json={"status": "Active"}
        ).status_code
        == 200
    )


def test_offering_create_and_name_rules(world, events) -> None:
    course = world.f.insert("course", course_name="原名")
    instructor = world.f.insert("instructor")
    client = world.client(world.user(admin=True))
    base = {
        "course_code": course["course_code"],
        "academic_year": 116,
        "term": 1,
        "serial_no": "90001",
        "instructor_ids": [instructor["instructor_id"]],
    }
    assert (
        client.post("/api/admin/offerings", json=base).status_code == 422
    )  # 沒有課程學期又沒給課名
    res = client.post("/api/admin/offerings", json={**base, "offering_course_name": "新學期課名"})
    assert res.status_code == 201
    oid = res.json()["offering_id"]
    assert _course(world, course["course_code"])["course_name"] == "新學期課名"  # 最新學期（P4-33）
    res = client.post(
        "/api/admin/offerings",
        json={**base, "serial_no": "90002", "class_code": "01", "offering_course_name": "別的名字"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "name_conflict"
    assert (
        client.post(
            "/api/admin/offerings", json={**base, "serial_no": "90002", "class_code": "01"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/admin/offerings", json={**base, "serial_no": "90001", "class_code": "02"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/admin/offerings", json={**base, "serial_no": "90003", "instructor_ids": []}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/admin/offerings",
            json={**base, "serial_no": "90003", "class_code": "03", "instructor_ids": [999]},
        ).status_code
        == 422
    )
    links = world.rows(
        "SELECT instructor_id FROM offering_instructor WHERE offering_id = %(o)s", o=oid
    )
    assert links == [{"instructor_id": instructor["instructor_id"]}]


def test_offering_update(world) -> None:
    offering = world.offering(academic_year=115, term=1)
    code = offering["course_code"]
    world.conn.execute(
        "UPDATE course SET ai_summary = 'S', ai_summary_updated_at = now() WHERE course_code = "
        "%(c)s",
        {"c": code},
    )
    other_teacher = world.f.insert("instructor")
    client = world.client(world.user(admin=True))
    path = f"/api/admin/offerings/{offering['offering_id']}"
    res = client.patch(
        path, json={"location_text": "新教室", "instructor_ids": [other_teacher["instructor_id"]]}
    )
    assert res.status_code == 200
    assert _course(world, code)["ai_summary"] == "S"
    links = world.rows(
        "SELECT instructor_id FROM offering_instructor WHERE offering_id = %(o)s",
        o=offering["offering_id"],
    )
    assert links == [{"instructor_id": other_teacher["instructor_id"]}]
    assert client.patch(path, json={"offering_course_name": "全班改名"}).status_code == 200
    assert (
        world.row(
            "SELECT course_name FROM course_term WHERE course_code = %(c)s AND academic_year = 115",
            c=code,
        )["course_name"]
        == "全班改名"
    )
    assert _course(world, code)["course_name"] == "全班改名"
    res = client.patch(path, json={"academic_year": 116})
    assert res.status_code == 200
    row = world.row(
        "SELECT academic_year, location_text FROM course_offering WHERE offering_id = %(o)s",
        o=offering["offering_id"],
    )
    assert row == {"academic_year": 116, "location_text": "新教室"}
    assert (
        world.row(
            "SELECT course_name FROM course_term WHERE course_code = %(c)s AND academic_year = 116",
            c=code,
        )["course_name"]
        == "全班改名"
    )
    assert _course(world, code)["ai_summary"] is None
    assert client.patch(path, json={"instructor_ids": []}).status_code == 422
    assert client.patch("/api/admin/offerings/999", json={"location_text": "x"}).status_code == 404


def test_offering_cancel_and_restore(world) -> None:
    offering = world.offering()
    client = world.client(world.user(admin=True))
    path = f"/api/admin/offerings/{offering['offering_id']}/status"
    assert client.put(path, json={"status": "Deleted"}).status_code == 422
    assert client.put(path, json={"status": "Cancelled"}).json()["status"] == "Cancelled"
    assert (
        client.patch(
            f"/api/admin/offerings/{offering['offering_id']}", json={"location_text": "x"}
        ).status_code
        == 409
    )
    assert client.put(path, json={"status": "Cancelled"}).status_code == 409
    assert client.put(path, json={"status": "Active"}).status_code == 200


# ----------------------------------------------------------------------
# 7.7 帳號管理
# ----------------------------------------------------------------------


def test_suspend_and_grant_admin(world) -> None:
    admin = world.user(admin=True)
    target = world.user(username="target")
    client = world.client(admin)
    res = client.put("/api/admin/users/target/status", json={"status": "Suspended"})
    assert res.json() == {
        "user_id": target["user_id"],
        "username": "target",
        "account_status": "Suspended",
    }
    assert world.client(target).get("/api/me/activity").status_code == 403
    assert (
        client.put("/api/admin/users/target/status", json={"status": "Suspended"}).status_code
        == 409
    )
    assert client.post("/api/admin/users/target/admin").status_code == 409
    assert (
        client.put("/api/admin/users/target/status", json={"status": "Active"}).status_code == 200
    )
    res = client.post("/api/admin/users/target/admin")
    assert res.status_code == 201 and res.json()["user_id"] == target["user_id"]
    assert client.post("/api/admin/users/target/admin").json()["error"]["code"] == "duplicate"
    assert (
        client.put(
            f"/api/admin/users/{admin['username']}/status", json={"status": "Suspended"}
        ).status_code
        == 422
    )
    assert (
        client.put("/api/admin/users/system/status", json={"status": "Active"}).status_code == 422
    )
    assert client.post("/api/admin/users/system/admin").status_code == 422
    assert client.post("/api/admin/users/nobody/admin").status_code == 404
    deleted = world.user(status="Deleted", username="ghost")
    assert (
        client.put(
            f"/api/admin/users/{deleted['username']}/status", json={"status": "Active"}
        ).status_code
        == 409
    )


def test_suspended_admin_loses_admin_access(world) -> None:
    admin = world.user(admin=True, status="Suspended")
    res = world.client(admin).get("/api/admin/remarks")
    assert res.status_code == 403 and res.json()["error"]["code"] == "account_suspended"


# ----------------------------------------------------------------------
# 7.8 AI 摘要、7.9 分析
# ----------------------------------------------------------------------


def test_ai_summary_endpoint_queues_job(world, app, fake_ai) -> None:
    offering = world.offering()
    world.internal(offering, world.user())
    client = world.client(world.user(admin=True))
    res = client.post(f"/api/admin/courses/{offering['course_code']}/ai-summary")
    assert res.status_code == 202 and res.json() == {
        "course_code": offering["course_code"],
        "queued": True,
    }
    app.state.jobs.submit(lambda: None).result(timeout=30)  # 等前一個工作完成
    course = _course(world, offering["course_code"])
    assert course["ai_summary"].startswith("摘要：")
    assert course["ai_summary_updated_at"] is not None
    assert client.post("/api/admin/courses/NOPE/ai-summary").status_code == 404
    merged = world.f.insert("course", merged_into=offering["course_code"])
    assert client.post(f"/api/admin/courses/{merged['course_code']}/ai-summary").status_code == 409


def test_analytics(world) -> None:
    client = world.client(world.user(admin=True))
    assert client.get("/api/admin/analytics/Z99").status_code == 404
    # 分析查詢尚未完成時回 501 與查詢代號（藍圖第 4 節）
    res = client.get("/api/admin/analytics/X02", params={"min_remarks": 1, "limit": 5})
    if res.status_code == 501:
        assert res.json()["error"]["query_id"] == "X02"
    else:
        assert res.status_code == 200 and res.json()["query_id"] == "X02"
    assert client.get("/api/admin/analytics/X02", params={"limit": 5}).status_code == 422
    assert (
        client.get(
            "/api/admin/analytics/X02", params={"min_remarks": "abc", "limit": 5}
        ).status_code
        == 422
    )
    res = client.get(
        "/api/admin/analytics/N01",
        params={
            "since": "2026-01-01T00:00:00+08:00",
            "until": "2026-02-01T00:00:00+08:00",
            "min_count": 1,
            "limit": 5,
        },
    )
    assert res.status_code == 501 and res.json()["error"]["query_id"] == "N01"
    assert world.client(world.user()).get("/api/admin/analytics/X01").status_code == 403


def test_course_name_sync_invalidates_summary(world) -> None:
    """P5-11：API-55、API-56 的課名同步實際改變 COURSE.course_name 時讓摘要失效。"""
    offering = world.offering(academic_year=115, term=1)
    code = offering["course_code"]
    client = world.client(world.user(admin=True))

    def set_summary() -> None:
        world.conn.execute(
            "UPDATE course SET ai_summary = 'S', ai_summary_updated_at = now() "
            "WHERE course_code = %(c)s",
            {"c": code},
        )

    set_summary()
    res = client.post(
        "/api/admin/offerings",
        json={
            "course_code": code,
            "academic_year": 115,
            "term": 1,
            "serial_no": "70001",
            "class_code": "02",
            "instructor_ids": [offering["instructor_id"]],
        },
    )
    assert res.status_code == 201
    assert _course(world, code)["ai_summary"] == "S"  # 沿用既有學期，課名沒變
    res = client.post(
        "/api/admin/offerings",
        json={
            "course_code": code,
            "academic_year": 115,
            "term": 2,
            "serial_no": "70002",
            "offering_course_name": "下學期新名",
            "instructor_ids": [offering["instructor_id"]],
        },
    )
    assert res.status_code == 201
    assert _course(world, code)["course_name"] == "下學期新名"
    assert _course(world, code)["ai_summary"] is None
    set_summary()
    path = f"/api/admin/offerings/{offering['offering_id']}"
    assert client.patch(path, json={"offering_course_name": "舊學期改名"}).status_code == 200
    assert _course(world, code)["ai_summary"] == "S"  # 不是最新學期，COURSE 不變
    new_id = res.json()["offering_id"]
    res = client.patch(
        f"/api/admin/offerings/{new_id}", json={"offering_course_name": "最新學期改名"}
    )
    assert res.status_code == 200
    assert _course(world, code)["course_name"] == "最新學期改名"
    assert _course(world, code)["ai_summary"] is None
