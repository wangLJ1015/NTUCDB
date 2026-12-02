"""API-16～API-25：發表、修改、撤回評價，按讚、收藏與留言（state_machines.md 第 1、3 節）。"""

from __future__ import annotations

SCORES = {"quality": 4, "coolness": 3, "sweetness": 5, "substance": 2}


def _post(world, user, offering, **extra):
    body = {
        "offering_id": offering["offering_id"],
        **SCORES,
        "content": "很好的課",
        "is_anonymous": False,
        **extra,
    }
    return world.client(user).post("/api/remarks", json=body)


def test_create_internal_remark(world, events) -> None:
    offering = world.offering()
    user = world.user()
    res = _post(world, user, offering, is_anonymous=True)
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "Pending" and body["updated_at"]
    row = world.row(
        "SELECT r.status, r.score_source, r.like_count, r.published_at, r.created_at = "
        "r.updated_at AS same, "
        "ir.author_id, ir.is_anonymous, ir.content FROM remark r JOIN internal_review ir USING "
        "(remark_id) "
        "WHERE r.remark_id = %(r)s",
        r=body["remark_id"],
    )
    assert row == {
        "status": "Pending",
        "score_source": "User",
        "like_count": 0,
        "published_at": None,
        "same": True,
        "author_id": user["user_id"],
        "is_anonymous": True,
        "content": "很好的課",
    }
    assert (
        "remark.changed",
        {"remark_id": body["remark_id"], "course_code": offering["course_code"]},
    ) in events
    assert ("queue.changed", {"queue": "remarks"}) in events


def test_create_remark_validation(world) -> None:
    offering = world.offering()
    user = world.user()
    assert _post(world, user, offering, quality=6).status_code == 422
    assert _post(world, user, offering, content="   ").status_code == 422
    assert _post(world, user, offering, content="x" * 5001).status_code == 422
    res = _post(world, user, {"offering_id": 999})
    assert res.status_code == 422 and res.json()["error"]["details"][0]["field"] == "offering_id"
    cancelled = world.offering(status="Cancelled")
    assert _post(world, user, cancelled).status_code == 422
    assert world.client().post("/api/remarks", json={}).status_code == 401


def test_author_edit_goes_back_to_pending(world) -> None:
    offering = world.offering()
    author = world.user()
    remark = world.internal(offering, author)
    client = world.client(author)
    res = client.patch(
        f"/api/remarks/{remark['remark_id']}",
        json={
            "expected_updated_at": remark["updated_at"].isoformat(),
            "quality": 1,
            "content": "改過了",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "Pending"
    row = world.row(
        "SELECT r.quality_score, r.coolness_score, r.status, r.published_at IS NOT NULL AS kept, "
        "ir.content "
        "FROM remark r JOIN internal_review ir USING (remark_id) WHERE remark_id = %(r)s",
        r=remark["remark_id"],
    )
    assert row == {
        "quality_score": 1,
        "coolness_score": 3,
        "status": "Pending",
        "kept": True,
        "content": "改過了",
    }
    # 舊版本再送一次：409 stale_version（T-04）
    res = client.patch(
        f"/api/remarks/{remark['remark_id']}",
        json={"expected_updated_at": remark["updated_at"].isoformat(), "quality": 2},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "stale_version"


def test_author_edit_rules(world) -> None:
    offering = world.offering()
    author = world.user()
    remark = world.internal(offering, author)
    path = f"/api/remarks/{remark['remark_id']}"
    version = remark["updated_at"].isoformat()
    assert (
        world.client(world.user())
        .patch(path, json={"expected_updated_at": version, "quality": 2})
        .status_code
        == 403
    )
    assert (
        world.client(author).patch(path, json={"expected_updated_at": version}).status_code == 422
    )
    assert (
        world.client(author)
        .patch("/api/remarks/999", json={"expected_updated_at": version, "quality": 2})
        .status_code
        == 404
    )
    hidden = world.internal(offering, author, status="Hidden")
    res = world.client(author).patch(
        f"/api/remarks/{hidden['remark_id']}",
        json={"expected_updated_at": hidden["updated_at"].isoformat(), "quality": 2},
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"
    external = world.external(offering)
    res = world.client(author).patch(
        f"/api/remarks/{external['remark_id']}",
        json={"expected_updated_at": external["updated_at"].isoformat(), "quality": 2},
    )
    assert res.status_code == 409


def test_author_withdraw(world) -> None:
    offering = world.offering()
    author = world.user()
    remark = world.internal(offering, author, status="Rejected")
    path = f"/api/remarks/{remark['remark_id']}"
    assert world.client(world.user()).delete(path).status_code == 403
    assert world.client(author).delete(path).status_code == 204
    row = world.row(
        "SELECT status, updated_at > %(t)s AS touched FROM remark WHERE remark_id = %(r)s",
        r=remark["remark_id"],
        t=remark["updated_at"],
    )
    assert row == {"status": "Deleted", "touched": True}
    res = world.client(author).delete(path)
    assert res.status_code == 409 and res.json()["error"]["code"] == "state_conflict"


def test_like_is_idempotent_and_counts(world, events) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    fan = world.user()
    client = world.client(fan)
    path = f"/api/remarks/{remark['remark_id']}/like"
    assert client.put(path).json() == {"remark_id": remark["remark_id"], "liked": True}
    assert client.put(path).status_code == 200

    def count():
        sql = "SELECT like_count FROM remark WHERE remark_id = %(r)s"
        return world.row(sql, r=remark["remark_id"])["like_count"]

    assert count() == 1
    liked = [e for e in events if e[0] == "remark.liked"]
    assert liked == [
        ("remark.liked", {"remark_id": remark["remark_id"], "course_code": offering["course_code"]})
    ]
    assert client.delete(path).json() == {"remark_id": remark["remark_id"], "liked": False}
    assert client.delete(path).status_code == 200
    assert count() == 0


def test_like_requires_published(world) -> None:
    offering = world.offering()
    pending = world.internal(offering, world.user(), status="Pending")
    client = world.client(world.user())
    assert client.put(f"/api/remarks/{pending['remark_id']}/like").status_code == 404
    assert client.put("/api/remarks/999/like").status_code == 404
    assert client.put(f"/api/remarks/{pending['remark_id']}/bookmark").status_code == 404
    assert world.client().put(f"/api/remarks/{pending['remark_id']}/like").status_code == 401


def test_interaction_events_only_when_a_row_changed(world, app) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    recorded: list[dict] = []

    class Sink:
        def search(self, *a): ...
        def course_view(self, *a): ...
        def interaction(self, request, payload):
            recorded.append(payload)

    original = app.state.behavior
    app.state.behavior = Sink()
    try:
        client = world.client(world.user())
        for _ in range(2):
            client.put(f"/api/remarks/{remark['remark_id']}/like")
        client.delete(f"/api/remarks/{remark['remark_id']}/like")
        client.delete(f"/api/remarks/{remark['remark_id']}/like")
        client.put(f"/api/remarks/{remark['remark_id']}/bookmark")
        client.put(f"/api/remarks/{remark['remark_id']}/bookmark")
        client.delete(f"/api/remarks/{remark['remark_id']}/bookmark")
    finally:
        app.state.behavior = original
    assert [p["event_type"] for p in recorded] == ["like", "unlike", "bookmark", "unbookmark"]
    assert (
        recorded[0]["course_code"] == offering["course_code"]
        and recorded[0]["remark_kind"] == "internal"
    )
    # 取消按讚、取消收藏也經由班次讀出 course_code（AL-03，P5-10）
    assert {p["course_code"] for p in recorded} == {offering["course_code"]}


def test_bookmark(world) -> None:
    offering = world.offering()
    remark = world.external(offering)
    user = world.user()
    client = world.client(user)
    path = f"/api/remarks/{remark['remark_id']}/bookmark"
    assert client.put(path).json() == {"remark_id": remark["remark_id"], "bookmarked": True}
    assert client.put(path).status_code == 200
    assert len(world.rows("SELECT * FROM bookmark WHERE user_id = %(u)s", u=user["user_id"])) == 1
    assert client.delete(path).json()["bookmarked"] is False
    assert world.rows("SELECT * FROM bookmark WHERE user_id = %(u)s", u=user["user_id"]) == []


def test_comment_lifecycle(world, events) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    commenter = world.user()
    client = world.client(commenter)
    res = client.post(f"/api/remarks/{remark['remark_id']}/comments", json={"content": "同意"})
    assert res.status_code == 201
    comment_id = res.json()["comment_id"]
    assert (
        "comment.changed",
        {"remark_id": remark["remark_id"], "comment_id": comment_id},
    ) in events
    assert (
        client.post(
            f"/api/remarks/{remark['remark_id']}/comments", json={"content": " "}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/remarks/{remark['remark_id']}/comments", json={"content": "x" * 1001}
        ).status_code
        == 422
    )
    other = world.client(world.user())
    assert other.patch(f"/api/comments/{comment_id}", json={"content": "改"}).status_code == 403
    res = client.patch(f"/api/comments/{comment_id}", json={"content": "改過了"})
    assert res.status_code == 200 and res.json()["comment_id"] == comment_id
    assert other.delete(f"/api/comments/{comment_id}").status_code == 403
    assert client.delete(f"/api/comments/{comment_id}").status_code == 204
    assert client.delete(f"/api/comments/{comment_id}").status_code == 409
    assert client.patch(f"/api/comments/{comment_id}", json={"content": "再改"}).status_code == 409
    assert client.patch("/api/comments/999", json={"content": "x"}).status_code == 404
    row = world.row("SELECT status, content FROM comment WHERE comment_id = %(c)s", c=comment_id)
    assert row == {"status": "Deleted", "content": "改過了"}


def test_comment_requires_published_remark(world) -> None:
    offering = world.offering()
    hidden = world.internal(offering, world.user(), status="Hidden")
    res = world.client(world.user()).post(
        f"/api/remarks/{hidden['remark_id']}/comments", json={"content": "嗨"}
    )
    assert res.status_code == 404


def test_hidden_comment_can_be_deleted_by_owner(world) -> None:
    offering = world.offering()
    remark = world.internal(offering, world.user())
    owner = world.user()
    comment = world.f.insert(
        "comment", remark_id=remark["remark_id"], user_id=owner["user_id"], status="Hidden"
    )
    assert world.client(owner).delete(f"/api/comments/{comment['comment_id']}").status_code == 204
