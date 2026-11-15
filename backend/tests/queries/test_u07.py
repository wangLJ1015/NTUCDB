"""U07 我的評價、留言、投稿與狀態（docs/spec/query_catalog.md）。資料見 scenarios.reviews()。"""

from tests.queries.support.dataset import ts
from tests.queries.support.harness import Runner
from tests.queries.support.scenarios import reviews

QUERY_ID = "U07"
DATASET, C = reviews()
# dave 另有一則留言，建立時間與他的評價 r2 相同，用來檢查同時間的排序。
TIE_COMMENT = DATASET.comment(C.r4, C.dave, "同一時間的留言", created_at=ts("2026-02-03 10:00"))


def keys(rows: list[dict]) -> list[tuple[str, int]]:
    return [(row["item_type"], row["item_id"]) for row in rows]


def test_all_three_kinds_newest_first(run: Runner) -> None:
    rows = run.check(user_id=C.carol, limit=50, offset=0)
    assert keys(rows) == [
        ("remark", C.r7),
        ("remark", C.r5),
        ("comment", C.c5),
        ("grade", C.g4),
        ("grade", C.g2),
        ("comment", C.c3),
        ("comment", C.c6),
        ("remark", C.r1),
        ("remark", C.r10),
    ]
    assert [row["status"] for row in rows] == [
        "Deleted", "Pending", "Visible", "Rejected", "Published", "Hidden", "Visible",
        "Published", "Published",
    ]  # fmt: skip


def test_remark_item(run: Runner) -> None:
    row = run.check(user_id=C.carol, item_type="remark", limit=50, offset=0)[2]
    content = "老師教得很清楚。" + "作業每週都有。" * 20
    assert row == {
        "item_type": "remark",
        "item_id": C.r1,
        "remark_id": C.r1,
        "course_code": "CS1010",
        "course_name": "程式設計",
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "status": "Published",
        "is_anonymous": False,
        "excerpt": content[:100],
        "created_at": ts("2026-02-01 10:00"),
        "updated_at": ts("2026-02-01 10:00"),
    }
    assert len(row["excerpt"]) == 100 < len(content)


def test_comment_item(run: Runner) -> None:
    row = run.check(user_id=C.carol, item_type="comment", limit=50, offset=0)[0]
    assert row == {
        "item_type": "comment",
        "item_id": C.c5,
        "remark_id": C.r3,
        "course_code": "CS1010",
        "course_name": "程式設計",
        "academic_year": 114,
        "term": 2,
        "serial_no": "20001",
        "status": "Visible",
        "is_anonymous": None,
        "excerpt": "感謝整理",
        "created_at": ts("2026-03-02 10:00"),
        "updated_at": ts("2026-03-02 10:30"),
    }


def test_grade_item(run: Runner) -> None:
    rows = run.check(user_id=C.carol, item_type="grade", limit=50, offset=0)
    assert keys(rows) == [("grade", C.g4), ("grade", C.g2)]
    assert rows[1] == {
        "item_type": "grade",
        "item_id": C.g2,
        "remark_id": None,
        "course_code": "CS1010",
        "course_name": "程式設計",
        "academic_year": 114,
        "term": 1,
        "serial_no": "10001",
        "status": "Published",
        "is_anonymous": None,
        "excerpt": None,
        "created_at": ts("2026-02-15 10:00"),
        "updated_at": ts("2026-02-16 10:00"),
    }


def test_anonymous_flag_and_pending_grade(run: Runner) -> None:
    rows = {
        (r["item_type"], r["item_id"]): r for r in run.check(user_id=C.dave, limit=50, offset=0)
    }
    assert rows[("remark", C.r2)]["is_anonymous"] is True
    assert rows[("remark", C.r11)]["is_anonymous"] is False
    pending = rows[("grade", C.g3)]
    assert (pending["status"], pending["updated_at"]) == ("Pending", None)
    # 第一份直接公開的成績沒有審核時間。
    assert rows[("grade", C.g6)]["updated_at"] is None


def test_same_time_orders_by_type_then_id_descending(run: Runner) -> None:
    rows = run.check(user_id=C.dave, limit=50, offset=0)
    tied = [row for row in rows if row["created_at"] == ts("2026-02-03 10:00")]
    assert keys(tied) == [("remark", C.r2), ("comment", TIE_COMMENT)]


def test_other_users_items_do_not_appear(run: Runner) -> None:
    assert keys(run.check(user_id=C.frank, limit=50, offset=0)) == [
        ("remark", C.r4),
        ("comment", C.c2),
    ]
    assert run.check(user_id=C.erin, limit=50, offset=0) == []


def test_items_follow_the_offering_to_its_current_course(run: Runner) -> None:
    row = run.check(user_id=C.carol, item_type="remark", limit=50, offset=0)[3]
    assert (row["item_id"], row["course_code"], row["course_name"]) == (
        C.r10,
        "CS3030",
        "資料庫管理",
    )


def test_paging(run: Runner) -> None:
    assert keys(run.check(user_id=C.carol, limit=2, offset=3)) == [
        ("grade", C.g4),
        ("grade", C.g2),
    ]
