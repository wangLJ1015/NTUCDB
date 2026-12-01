"""API-07～API-15：公開的讀取端點（組裝、404 規則、身分對可見範圍的影響）。

查詢本身的正確性由 backend/tests/queries/ 的合約測試負責；這裡確認 API 傳給查詢的參數、
回應的組裝，以及 api_spec.md 規定由 API 判斷的部分（404、Admin 才有效的參數、匿名）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.api.common import previous_term


def test_departments_include_deleted_only_for_admin(world) -> None:
    world.f.insert("department", dept_code="D1", dept_name="甲系")
    world.f.insert("department", dept_code="D2", dept_name="乙系", status="Deleted")

    def codes(client):
        items = client.get("/api/departments?include_deleted=true").json()["items"]
        return {d["dept_code"] for d in items}

    assert codes(world.client()) == {"D1"}
    assert codes(world.client(world.user())) == {"D1"}
    assert codes(world.client(world.user(admin=True))) == {"D1", "D2"}


def test_instructors_requires_q(world) -> None:
    world.f.insert("instructor", instructor_name="王小明")
    assert world.client().get("/api/instructors").status_code == 422
    items = world.client().get("/api/instructors", params={"q": "小明"}).json()["items"]
    assert [i["instructor_name"] for i in items] == ["王小明"]


def test_offerings_needs_a_condition(world) -> None:
    offering = world.offering()
    client = world.client()
    assert client.get("/api/offerings", params={"academic_year": 115, "term": 1}).status_code == 422
    res = client.get(
        "/api/offerings",
        params={"academic_year": 115, "term": 1, "course_code": offering["course_code"]},
    )
    item = res.json()["items"][0]
    assert item["offering_id"] == offering["offering_id"]
    assert item["instructors"] == [
        {"instructor_id": offering["instructor_id"], "instructor_name": "測試教師"}
    ]
    assert set(item) >= {
        "course_code",
        "course_name",
        "offering_course_name",
        "serial_no",
        "class_code",
    }


def test_course_search_shape_paging_and_event_id(world) -> None:
    for _ in range(3):
        world.offering()
    client = world.client()
    res = client.get("/api/courses", params={"limit": 2, "sort": "course_code", "order": "asc"})
    body = res.json()
    assert res.status_code == 200
    assert len(body["items"]) == 2 and body["has_more"] is True
    assert body["limit"] == 2 and body["offset"] == 0
    assert len(body["search_event_id"]) == 24
    item = body["items"][0]
    assert set(item["avg"]) == {"quality", "coolness", "sweetness", "substance", "avg_score"}
    assert item["last_offered"] == {"academic_year": 115, "term": 1}
    assert item["is_recently_offered"] is True
    page2 = client.get(
        "/api/courses", params={"limit": 2, "offset": 2, "sort": "course_code", "order": "asc"}
    ).json()
    assert page2["has_more"] is False and len(page2["items"]) == 1
    assert page2["search_event_id"] is None


def test_course_search_validation(world) -> None:
    client = world.client()
    assert client.get("/api/courses", params={"sort": "bogus"}).status_code == 422
    assert client.get("/api/courses", params={"min_avg": 6}).status_code == 422
    assert client.get("/api/courses", params={"limit": 101}).status_code == 422
    assert client.get("/api/courses", params={"term": 1}).status_code == 422


def test_previous_term_rule() -> None:
    assert previous_term(115, 1) == (114, 2)
    assert previous_term(115, 2) == (115, 1)


def test_course_detail_and_recently_offered(world) -> None:
    old = world.offering(academic_year=113, term=1)
    recent = world.offering(academic_year=114, term=2)
    client = world.client()
    body = client.get(f"/api/courses/{old['course_code']}").json()
    assert body["is_recently_offered"] is False
    assert body["last_offered"] == {"academic_year": 113, "term": 1}
    assert body["redirect_to"] is None and body["merged_from"] == []
    assert body["ai_summary"] is None and body["ai_summary_updated_at"] is None
    assert client.get(f"/api/courses/{recent['course_code']}").json()["is_recently_offered"] is True


def test_course_detail_hides_invalidated_summary_time(world) -> None:
    offering = world.offering()
    world.conn.execute(
        "UPDATE course SET ai_summary = NULL, ai_summary_updated_at = now() WHERE course_code = "
        "%(c)s",
        {"c": offering["course_code"]},
    )
    body = world.client().get(f"/api/courses/{offering['course_code']}").json()
    assert body["ai_summary_updated_at"] is None


def test_course_redirect_for_merged_course(world) -> None:
    target = world.f.insert("course")
    source = world.f.insert("course", merged_into=target["course_code"])
    body = world.client().get(f"/api/courses/{source['course_code']}").json()
    assert body["redirect_to"] == target["course_code"]
    target_body = world.client().get(f"/api/courses/{target['course_code']}").json()
    assert target_body["merged_from"] == [
        {"course_code": source["course_code"], "course_name": "測試課程"}
    ]


def test_deleted_course_is_404_except_for_admin(world) -> None:
    course = world.f.insert("course", status="Deleted")
    code = course["course_code"]
    for path in ("", "/offerings", "/remarks", "/grades"):
        assert world.client().get(f"/api/courses/{code}{path}").status_code == 404, path
        assert world.client(world.user()).get(f"/api/courses/{code}{path}").status_code == 404, path
        res = world.client(world.user(admin=True)).get(f"/api/courses/{code}{path}")
        assert res.status_code == 200, path
    assert world.client().get("/api/courses/NOPE/remarks").status_code == 404


def test_course_offerings_lists_cancelled(world) -> None:
    offering = world.offering()
    world.f.insert(
        "course_offering",
        course_code=offering["course_code"],
        status="Cancelled",
        academic_year=114,
        term=2,
    )
    items = world.client().get(f"/api/courses/{offering['course_code']}/offerings").json()["items"]
    assert [i["status"] for i in items] == ["Active", "Cancelled"]
    assert items[0]["instructors"][0]["instructor_id"] == offering["instructor_id"]
    assert set(items[0]) >= {
        "schedule_text",
        "location_text",
        "remark_count",
        "avg_score",
        "has_grade_report",
    }


def test_remark_list_anonymity_and_viewer_flags(world) -> None:
    offering = world.offering()
    author = world.user(username="writer")
    remark = world.internal(offering, author)
    world.conn.execute(
        "UPDATE internal_review SET is_anonymous = true WHERE remark_id = %(r)s",
        {"r": remark["remark_id"]},
    )
    world.external(offering)
    world.internal(offering, author, status="Pending")
    for viewer in (None, world.user(admin=True), author):
        res = world.client(viewer).get(f"/api/courses/{offering['course_code']}/remarks")
        body = res.json()
        assert len(body["items"]) == 2
        text = res.text
        assert "writer" not in text and str(author["email"]) not in text
        internal = next(i for i in body["items"] if i["kind"] == "internal")
        assert internal["author_display"] == "匿名"
        assert internal["is_mine"] is (viewer is author)
        external = next(i for i in body["items"] if i["kind"] == "external")
        assert (
            external["is_ai_generated"] is True and external["article"]["link_status"] == "Active"
        )
        assert external["content"] is None and internal["article"] is None


def test_remark_list_liked_by_me(world) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    fan = world.user()
    world.f.insert("remark_like", user_id=fan["user_id"], remark_id=remark["remark_id"])
    world.conn.execute(
        "UPDATE remark SET like_count = 1 WHERE remark_id = %(r)s", {"r": remark["remark_id"]}
    )
    item = (
        world.client(fan).get(f"/api/courses/{offering['course_code']}/remarks").json()["items"][0]
    )
    assert item["liked_by_me"] is True and item["like_count"] == 1
    item = world.client().get(f"/api/courses/{offering['course_code']}/remarks").json()["items"][0]
    assert item["liked_by_me"] is False


def test_grades_grouped_by_offering(world) -> None:
    offering = world.offering()
    submitter = world.user()
    t = datetime.now(UTC)
    older = world.f.insert(
        "grade_report",
        offering_id=offering["offering_id"],
        submitter_id=submitter["user_id"],
        submitted_at=t - timedelta(days=1),
    )
    newer = world.f.insert(
        "grade_report",
        offering_id=offering["offering_id"],
        submitter_id=submitter["user_id"],
        submitted_at=t,
    )
    world.f.insert(
        "grade_report",
        offering_id=offering["offering_id"],
        submitter_id=submitter["user_id"],
        status="Pending",
    )
    items = world.client().get(f"/api/courses/{offering['course_code']}/grades").json()["items"]
    assert len(items) == 1
    reports = items[0]["reports"]
    assert [r["report_id"] for r in reports] == [newer["report_id"], older["report_id"]]
    assert reports[0]["is_latest"] is True
    assert set(reports[0]["pct"]) == {
        "a_plus",
        "a",
        "a_minus",
        "b_plus",
        "b",
        "b_minus",
        "c_plus",
        "c",
        "c_minus",
        "f",
    }


def test_remark_detail_visibility(world) -> None:
    offering = world.offering()
    author = world.user()
    pending = world.internal(offering, author, status="Pending", published_at=None)
    path = f"/api/remarks/{pending['remark_id']}"
    assert world.client().get(path).status_code == 404
    assert world.client(world.user()).get(path).status_code == 404
    assert world.client(author).get(path).json()["status"] == "Pending"
    assert world.client(world.user(admin=True)).get(path).status_code == 200


def test_remark_detail_comments_hidden_only_for_admin(world) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    commenter = world.user()
    world.f.insert("comment", remark_id=remark["remark_id"], user_id=commenter["user_id"])
    world.f.insert(
        "comment", remark_id=remark["remark_id"], user_id=commenter["user_id"], status="Hidden"
    )
    world.f.insert(
        "comment", remark_id=remark["remark_id"], user_id=commenter["user_id"], status="Deleted"
    )
    path = f"/api/remarks/{remark['remark_id']}"
    assert [c["status"] for c in world.client().get(path).json()["comments"]] == ["Visible"]
    statuses = [
        c["status"] for c in world.client(world.user(admin=True)).get(path).json()["comments"]
    ]
    assert statuses == ["Visible", "Hidden"]
