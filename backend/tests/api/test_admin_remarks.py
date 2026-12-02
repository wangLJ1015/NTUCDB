"""API-29～API-42、API-46、API-63：評價與留言的管理、站外文章、管理紀錄。

每個管理動作都要在同一個交易寫下管理紀錄（T-06）；匿名作者在管理端點也不得出現（BR-24）。
"""

from __future__ import annotations


def _logs(world, remark_id):
    return [
        (r["action"], r["reason"])
        for r in world.rows(
            "SELECT action, reason FROM moderation_log WHERE remark_id = %(r)s ORDER BY log_id",
            r=remark_id,
        )
    ]


def _status(world, remark_id):
    return world.row("SELECT status FROM remark WHERE remark_id = %(r)s", r=remark_id)["status"]


def _approve(client, remark, **body):
    return client.post(
        f"/api/admin/remarks/{remark['remark_id']}/approve",
        json={"expected_updated_at": remark["updated_at"].isoformat(), **body},
    )


def test_queue_hides_anonymous_author_and_marks_own(world) -> None:
    offering = world.offering()
    admin = world.user(admin=True, username="adminx")
    author = world.user(username="secret_author")
    anon = world.internal(offering, author, status="Pending", published_at=None)
    world.conn.execute(
        "UPDATE internal_review SET is_anonymous = true WHERE remark_id = %(r)s",
        {"r": anon["remark_id"]},
    )
    own = world.internal(offering, admin, status="Pending", published_at=None)
    res = world.client(admin).get("/api/admin/remarks")
    assert "secret_author" not in res.text
    items = {i["remark_id"]: i for i in res.json()["items"]}
    assert items[anon["remark_id"]]["author_display"] == "匿名"
    assert items[own["remark_id"]]["is_own"] is True
    assert items[anon["remark_id"]]["is_own"] is False
    assert items[anon["remark_id"]]["last_log"] is None
    assert world.client(world.user()).get("/api/admin/remarks").status_code == 403
    assert (
        world.client(admin).get("/api/admin/remarks", params={"status": "Bogus"}).status_code == 422
    )


def test_approve_and_reject(world, events, app) -> None:
    offering = world.offering()
    admin = world.user(admin=True)
    author = world.user()
    pending = world.internal(offering, author, status="Pending", published_at=None)
    client = world.client(admin)
    res = _approve(client, pending, reason="OK")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "Published" and body["published_at"]
    assert _logs(world, pending["remark_id"]) == [("Approve", "OK")]
    row = world.row("SELECT updated_at FROM remark WHERE remark_id = %(r)s", r=pending["remark_id"])
    assert row["updated_at"] == pending["updated_at"]  # 只改狀態不更新 updated_at
    other = world.internal(offering, author, status="Pending", published_at=None)
    res = client.post(
        f"/api/admin/remarks/{other['remark_id']}/reject",
        json={"expected_updated_at": other["updated_at"].isoformat()},
    )
    assert res.status_code == 422  # reason 必填
    res = client.post(
        f"/api/admin/remarks/{other['remark_id']}/reject",
        json={"expected_updated_at": other["updated_at"].isoformat(), "reason": "內容不當"},
    )
    assert res.json() == {"remark_id": other["remark_id"], "status": "Rejected"}
    assert _logs(world, other["remark_id"]) == [("Reject", "內容不當")]


def test_approve_errors(world) -> None:
    offering = world.offering()
    admin = world.user(admin=True)
    own = world.internal(offering, admin, status="Pending", published_at=None)
    res = _approve(world.client(admin), own)
    assert res.status_code == 403 and res.json()["error"]["code"] == "self_review"
    published = world.internal(offering, world.user())
    res = _approve(world.client(admin), published)
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    pending = world.internal(offering, world.user(), status="Pending", published_at=None)
    res = world.client(admin).post(
        f"/api/admin/remarks/{pending['remark_id']}/approve",
        json={"expected_updated_at": "2000-01-01T00:00:00+00:00"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "stale_version"
    assert (
        _approve(
            world.client(admin), {"remark_id": 999, "updated_at": pending["updated_at"]}
        ).status_code
        == 404
    )
    assert _logs(world, pending["remark_id"]) == []


def test_hide_restore_delete(world) -> None:
    offering = world.offering()
    admin = world.user(admin=True)
    remark = world.internal(offering, world.user())
    client = world.client(admin)
    rid = remark["remark_id"]
    assert client.post(f"/api/admin/remarks/{rid}/hide", json={}).status_code == 422
    assert client.post(f"/api/admin/remarks/{rid}/restore", json={}).status_code == 409
    assert (
        client.post(f"/api/admin/remarks/{rid}/hide", json={"reason": "檢舉"}).json()["status"]
        == "Hidden"
    )
    assert client.post(f"/api/admin/remarks/{rid}/hide", json={"reason": "檢舉"}).status_code == 409
    assert client.post(f"/api/admin/remarks/{rid}/restore", json={}).json() == {
        "remark_id": rid,
        "status": "Published",
    }
    assert (
        client.post(f"/api/admin/remarks/{rid}/delete", json={"reason": "違規"}).json()["status"]
        == "Deleted"
    )
    assert (
        client.post(f"/api/admin/remarks/{rid}/delete", json={"reason": "違規"}).status_code == 409
    )
    assert client.post(f"/api/admin/remarks/{rid}/restore", json={}).status_code == 409
    assert _logs(world, rid) == [("Hide", "檢舉"), ("Restore", None), ("Delete", "違規")]


def test_pending_cannot_be_hidden(world) -> None:
    offering = world.offering()
    pending = world.internal(offering, world.user(), status="Pending", published_at=None)
    res = world.client(world.user(admin=True)).post(
        f"/api/admin/remarks/{pending['remark_id']}/hide", json={"reason": "x"}
    )
    assert res.status_code == 409


def test_restore_external_requires_article_not_removed(world) -> None:
    offering = world.offering()
    article = world.f.insert("external_article")
    remark = world.external(offering, article)
    client = world.client(world.user(admin=True))
    res = client.put(
        f"/api/admin/articles/{article['article_id']}/status",
        json={"status": "Removed", "reason": "原文刪除"},
    )
    assert res.json() == {
        "article_id": article["article_id"],
        "status": "Removed",
        "hidden_remark_ids": [remark["remark_id"]],
    }
    assert _status(world, remark["remark_id"]) == "Hidden"
    assert _logs(world, remark["remark_id"]) == [
        ("Hide", f"文章 {article['article_id']} 下架：原文刪除")
    ]
    assert (
        client.post(f"/api/admin/remarks/{remark['remark_id']}/restore", json={}).status_code == 409
    )
    client.put(f"/api/admin/articles/{article['article_id']}/status", json={"status": "Active"})
    assert _status(world, remark["remark_id"]) == "Hidden"  # A5 不自動恢復
    assert (
        client.post(f"/api/admin/remarks/{remark['remark_id']}/restore", json={}).status_code == 200
    )


def test_article_status_transitions(world, events) -> None:
    article = world.f.insert("external_article")
    client = world.client(world.user(admin=True))
    path = f"/api/admin/articles/{article['article_id']}/status"
    assert client.put(path, json={"status": "Active"}).status_code == 409
    assert client.put(path, json={"status": "Broken"}).status_code == 200
    assert client.put(path, json={"status": "Removed"}).status_code == 422
    assert (
        client.put(path, json={"status": "Removed", "reason": "x"}).json()["hidden_remark_ids"]
        == []
    )
    assert client.put(path, json={"status": "Broken"}).status_code == 409
    assert (
        client.put("/api/admin/articles/999/status", json={"status": "Broken"}).status_code == 404
    )
    assert ("article.changed", {"article_id": article["article_id"]}) in events
    # Active 與 Broken 互轉也通知後臺佇列（link_status 改變）
    assert ("queue.changed", {"queue": "remarks"}) in events


def test_move_remark_and_invalidate_source_summary(world, events) -> None:
    source = world.offering()
    same_course = world.f.insert(
        "course_offering", course_code=source["course_code"], academic_year=114, term=2
    )
    other_course = world.offering()
    world.conn.execute(
        "UPDATE course SET ai_summary = '舊摘要', ai_summary_updated_at = now() - interval '1 day' "
        "WHERE course_code = %(c)s",
        {"c": source["course_code"]},
    )
    remark = world.internal(source, world.user())
    client = world.client(world.user(admin=True))
    path = f"/api/admin/remarks/{remark['remark_id']}/move"
    assert (
        client.post(
            path, json={"target_offering_id": source["offering_id"], "reason": "x"}
        ).status_code
        == 422
    )
    assert (
        client.post(path, json={"target_offering_id": same_course["offering_id"]}).status_code
        == 422
    )
    res = client.post(
        path, json={"target_offering_id": same_course["offering_id"], "reason": "同課換班"}
    )
    assert res.status_code == 200 and res.json()["offering_id"] == same_course["offering_id"]

    def summary():
        sql = "SELECT ai_summary FROM course WHERE course_code = %(c)s"
        return world.row(sql, c=source["course_code"])["ai_summary"]

    assert summary() == "舊摘要"
    res = client.post(
        path, json={"target_offering_id": other_course["offering_id"], "reason": "跨課"}
    )
    assert res.status_code == 200
    assert summary() is None
    assert ("course.changed", {"course_code": source["course_code"]}) in events
    assert [a for a, _ in _logs(world, remark["remark_id"])] == ["Move", "Move"]
    cancelled = world.offering(status="Cancelled")
    assert (
        client.post(
            path, json={"target_offering_id": cancelled["offering_id"], "reason": "x"}
        ).status_code
        == 422
    )


def test_move_external_violating_br54(world) -> None:
    a, b = world.offering(), world.offering()
    article = world.f.insert("external_article")
    world.external(a, article)
    second = world.external(b, article)
    res = world.client(world.user(admin=True)).post(
        f"/api/admin/remarks/{second['remark_id']}/move",
        json={"target_offering_id": a["offering_id"], "reason": "x"},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "duplicate"
    assert _logs(world, second["remark_id"]) == []


def test_edit_external_scores_and_tags(world) -> None:
    offering = world.offering()
    external = world.external(offering)
    internal = world.internal(offering, world.user())
    client = world.client(world.user(admin=True))
    scores = {"quality": 5, "coolness": 4, "sweetness": 3, "substance": 2}
    res = client.put(f"/api/admin/remarks/{external['remark_id']}/scores", json=scores)
    assert res.status_code == 200 and res.json()["score_source"] == "Admin"
    assert (
        client.put(f"/api/admin/remarks/{internal['remark_id']}/scores", json=scores).status_code
        == 422
    )
    res = client.put(
        f"/api/admin/remarks/{external['remark_id']}/tags",
        json={"tags": [" 甜課 ", "涼課", "甜課"], "reason": "整理"},
    )
    assert res.json()["tags"] == ["涼課", "甜課"]
    tags = [
        r["tag"]
        for r in world.rows(
            "SELECT tag FROM remark_tag WHERE remark_id = %(r)s ORDER BY tag",
            r=external["remark_id"],
        )
    ]
    assert tags == ["涼課", "甜課"]
    assert (
        client.put(
            f"/api/admin/remarks/{external['remark_id']}/tags", json={"tags": ["x" * 31]}
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/admin/remarks/{external['remark_id']}/tags",
            json={"tags": [str(i) for i in range(11)]},
        ).status_code
        == 422
    )
    assert [a for a, _ in _logs(world, external["remark_id"])] == ["EditScore", "EditTag"]
    world.conn.execute(
        "UPDATE remark SET status = 'Deleted' WHERE remark_id = %(r)s", {"r": external["remark_id"]}
    )
    assert (
        client.put(f"/api/admin/remarks/{external['remark_id']}/scores", json=scores).status_code
        == 409
    )


def test_comment_hide_and_restore(world) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    comment = world.f.insert(
        "comment", remark_id=remark["remark_id"], user_id=world.user()["user_id"]
    )
    admin = world.user(admin=True)
    client = world.client(admin)
    cid = comment["comment_id"]
    assert client.post(f"/api/admin/comments/{cid}/hide", json={}).status_code == 422
    assert client.post(f"/api/admin/comments/{cid}/hide", json={"reason": "人身攻擊"}).json() == {
        "comment_id": cid,
        "status": "Hidden",
    }
    assert client.post(f"/api/admin/comments/{cid}/hide", json={"reason": "x"}).status_code == 409
    assert client.post(f"/api/admin/comments/{cid}/restore", json={}).json()["status"] == "Visible"
    assert client.post(f"/api/admin/comments/{cid}/restore", json={}).status_code == 409
    logs = world.rows(
        "SELECT action, admin_id FROM comment_moderation_log WHERE comment_id = %(c)s ORDER BY "
        "log_id",
        c=cid,
    )
    assert logs == [
        {"action": "Hide", "admin_id": admin["admin_id"]},
        {"action": "Restore", "admin_id": admin["admin_id"]},
    ]
    # B04 同時列出評價與留言的紀錄
    res = client.get("/api/admin/logs", params={"target_type": "comment"}).json()
    assert [i["comment_id"] for i in res["items"]] == [cid, cid]
    assert res["items"][0]["remark"]["remark_id"] == remark["remark_id"]


def test_articles_create_list_and_review(world) -> None:
    offering = world.offering()
    client = world.client(world.user(admin=True))
    body = {
        "platform": "PTT",
        "url": "http://ptt.cc/bbs/NTUcourse/M.1700000000.A.ABC.html?x=1",
        "title": "[評價] 測試",
        "is_multi_course": True,
    }
    res = client.post("/api/admin/articles", json=body)
    assert res.status_code == 201
    article_id = res.json()["article_id"]
    assert res.json()["url"] == "https://www.ptt.cc/bbs/NTUcourse/M.1700000000.A.ABC.html"
    assert client.post("/api/admin/articles", json=body).status_code == 409
    assert client.post("/api/admin/articles", json={**body, "platform": "Dcard"}).status_code == 422
    assert (
        client.post(
            "/api/admin/articles", json={**body, "url": "https://example.com/x"}
        ).status_code
        == 422
    )
    pending = client.get("/api/admin/articles", params={"pending_only": True}).json()["items"]
    assert [a["article_id"] for a in pending] == [article_id] and pending[0]["is_pending"] is True
    review = {
        "offering_id": offering["offering_id"],
        "quality": 4,
        "coolness": 4,
        "sweetness": 4,
        "substance": 4,
        "tags": ["涼課"],
    }
    res = client.post(f"/api/admin/articles/{article_id}/reviews", json=review)
    assert res.status_code == 201 and res.json()["status"] == "Published"
    remark_id = res.json()["remark_id"]
    assert _logs(world, remark_id) == [("Create", None)]
    row = world.row(
        "SELECT score_source, published_at IS NOT NULL AS p FROM remark WHERE remark_id = %(r)s",
        r=remark_id,
    )
    assert row == {"score_source": "Admin", "p": True}
    assert client.post(f"/api/admin/articles/{article_id}/reviews", json=review).status_code == 409
    assert client.post("/api/admin/articles/999/reviews", json=review).status_code == 404
    assert client.get("/api/admin/articles", params={"pending_only": True}).json()["items"] == []
    client.put(
        f"/api/admin/articles/{article_id}/status", json={"status": "Removed", "reason": "x"}
    )
    other = world.offering()
    res = client.post(
        f"/api/admin/articles/{article_id}/reviews",
        json={**review, "offering_id": other["offering_id"]},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"


def test_logs_filters(world) -> None:
    offering = world.offering()
    admin = world.user(admin=True)
    remark = world.internal(offering, world.user())
    client = world.client(admin)
    client.post(f"/api/admin/remarks/{remark['remark_id']}/hide", json={"reason": "a"})
    client.post(f"/api/admin/remarks/{remark['remark_id']}/restore", json={})
    body = client.get("/api/admin/logs", params={"remark_id": remark["remark_id"]}).json()
    assert [i["action"] for i in body["items"]] == ["Restore", "Hide"]
    item = body["items"][0]
    assert item["admin"]["admin_id"] == admin["admin_id"] and item["target_type"] == "remark"
    assert item["remark"]["course_code"] == offering["course_code"]
    assert (
        client.get("/api/admin/logs", params={"action": "Hide"}).json()["items"][0]["action"]
        == "Hide"
    )
    assert client.get("/api/admin/logs", params={"from": "not-a-date"}).status_code == 422
