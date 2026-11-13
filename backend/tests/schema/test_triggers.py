"""P2 關卡：G 系列的 trigger 各有該失敗的負面測試。

G-01　REMARK 互斥且完全特化（提交時檢查，SQLSTATE NT001）
G-10　同文章同班次的站外評價唯一（SQLSTATE 23505）
G-12　課程併入不可成環（SQLSTATE NT012）

G-01 是 DEFERRABLE INITIALLY DEFERRED；多數測試用 SET CONSTRAINTS ALL IMMEDIATE 讓它在
交易中立刻檢查，另有測試真的提交，確認提交會失敗而且什麼都沒留下。
"""

import psycopg
import pytest
from psycopg import errors

from tests.schema.factory import Factory

CHECK_NOW = "SET CONSTRAINTS ALL IMMEDIATE"

MOVE_REMARK = "UPDATE remark SET offering_id = %(offering_id)s WHERE remark_id = %(remark_id)s"


def assert_sqlstate(excinfo: pytest.ExceptionInfo[psycopg.Error], sqlstate: str, name: str) -> None:
    assert excinfo.value.sqlstate == sqlstate
    assert excinfo.value.diag.constraint_name == name


# ---------------------------------------------------------------------------
# G-01
# ---------------------------------------------------------------------------


def test_g01_remark_without_subclass_is_rejected(factory: Factory, db) -> None:
    factory.insert("remark")
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(CHECK_NOW)
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


def test_g01_remark_in_both_subclasses_is_rejected(factory: Factory, db) -> None:
    remark = factory.insert("remark")
    factory.insert("internal_review", remark_id=remark["remark_id"])
    factory.insert("external_review", remark_id=remark["remark_id"])
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(CHECK_NOW)
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


def test_g01_accepts_exactly_one_subclass(factory: Factory, db) -> None:
    factory.internal_remark()
    factory.external_remark(factory.insert("external_article")["article_id"])
    db.execute(CHECK_NOW)


def test_g01_check_is_deferred_until_commit(factory: Factory, db) -> None:
    """父類別列先寫入、子類別列後寫入，中間不會被擋。"""
    remark = factory.insert("remark")
    db.execute("SELECT 1")  # 另一個語句：若不是延後檢查，這之前就會失敗
    factory.insert("internal_review", remark_id=remark["remark_id"])
    db.execute(CHECK_NOW)


def test_g01_deleting_the_subclass_row_is_rejected(factory: Factory, db) -> None:
    remark = factory.internal_remark()
    db.execute(CHECK_NOW)
    db.execute("SET CONSTRAINTS ALL DEFERRED")
    db.execute("DELETE FROM internal_review WHERE remark_id = %(id)s", {"id": remark["remark_id"]})
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(CHECK_NOW)
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


def test_g01_deleting_the_external_subclass_row_is_rejected(factory: Factory, db) -> None:
    remark = factory.external_remark(factory.insert("external_article")["article_id"])
    db.execute("DELETE FROM external_review WHERE remark_id = %(id)s", {"id": remark["remark_id"]})
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(CHECK_NOW)
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


def test_g01_moving_a_subclass_row_to_another_remark_is_rejected(factory: Factory, db) -> None:
    """子類別列的 remark_id 被改掉：原本的評價沒有子類別，新的評價有兩個。"""
    first = factory.internal_remark()
    second = factory.internal_remark()
    article = factory.insert("external_article")
    third = factory.external_remark(article["article_id"])
    db.execute("DELETE FROM internal_review WHERE remark_id = %(id)s", {"id": second["remark_id"]})
    db.execute(
        "UPDATE internal_review SET remark_id = %(new)s WHERE remark_id = %(old)s",
        {"new": second["remark_id"], "old": first["remark_id"]},
    )
    assert third  # 不相干的站外評價不受影響
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(CHECK_NOW)
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


def test_g01_switching_subclass_within_one_transaction_is_allowed(factory: Factory, db) -> None:
    """同一交易內刪掉一個子類別列再補上另一個，提交時仍是恰好一列。"""
    remark = factory.internal_remark()
    db.execute("DELETE FROM internal_review WHERE remark_id = %(id)s", {"id": remark["remark_id"]})
    factory.insert("internal_review", remark_id=remark["remark_id"])
    db.execute(CHECK_NOW)


def test_g01_deleting_the_whole_remark_is_not_a_violation(factory: Factory, db) -> None:
    """REMARK 連同子類別列一起消失時沒有要檢查的對象（子類別的 Cascade）。"""
    remark = factory.internal_remark()
    db.execute("DELETE FROM remark WHERE remark_id = %(id)s", {"id": remark["remark_id"]})
    db.execute(CHECK_NOW)


def test_g01_commit_fails_and_nothing_is_stored(
    committed_db: psycopg.Connection, factory: Factory
) -> None:
    remark = factory.insert("remark")
    with pytest.raises(psycopg.Error) as excinfo:
        committed_db.commit()
    assert_sqlstate(excinfo, "NT001", "remark_specialization")
    committed_db.rollback()
    stored = committed_db.execute(
        "SELECT count(*) AS n FROM remark WHERE remark_id = %(id)s", {"id": remark["remark_id"]}
    ).fetchone()
    assert stored == {"n": 0}


def test_g01_concurrent_checks_on_the_same_remark_are_serialized(
    committed_db: psycopg.Connection, other_conn: psycopg.Connection, factory: Factory
) -> None:
    """兩個交易交錯地改同一份評價的子類別列：檢查時鎖住 REMARK 列，後檢查的一方要等。

    交易 A 通過檢查後還沒提交，交易 B 的檢查必須等 A（這裡用逾時證明它被擋住）；
    A 提交之後，B 以新的 snapshot 看到兩個子類別列而失敗。
    """
    remark = factory.internal_remark()
    article = factory.insert("external_article")
    committed_db.commit()
    remark_id = remark["remark_id"]

    # 交易 A：把站內的子類別列換成另一列（刪除再新增）並通過檢查，尚未提交。
    committed_db.execute("DELETE FROM internal_review WHERE remark_id = %(id)s", {"id": remark_id})
    factory.insert("internal_review", remark_id=remark_id)
    committed_db.execute(CHECK_NOW)

    # 交易 B：A 還沒提交時，替同一份評價加上站外的子類別列。寫入不會被擋，
    # 但檢查要鎖同一列 REMARK，必須等 A。
    other = Factory(other_conn)
    other.insert("external_review", remark_id=remark_id, article_id=article["article_id"])
    other_conn.execute("SET LOCAL lock_timeout = '1500ms'")
    with pytest.raises(errors.LockNotAvailable):
        other_conn.execute(CHECK_NOW)
    other_conn.rollback()

    # A 提交之後，B 重做同樣的寫入，提交時看到 A 的站內子類別列而失敗。
    committed_db.commit()
    other.insert("external_review", remark_id=remark_id, article_id=article["article_id"])
    with pytest.raises(psycopg.Error) as excinfo:
        other_conn.commit()
    assert_sqlstate(excinfo, "NT001", "remark_specialization")


# ---------------------------------------------------------------------------
# G-10
# ---------------------------------------------------------------------------


def test_g10_second_review_of_same_article_and_offering_is_rejected(factory: Factory) -> None:
    article = factory.insert("external_article")
    offering = factory.insert("course_offering")
    factory.external_remark(article["article_id"], offering_id=offering["offering_id"])
    with pytest.raises(errors.UniqueViolation) as excinfo:
        factory.external_remark(article["article_id"], offering_id=offering["offering_id"])
    assert_sqlstate(excinfo, "23505", "external_review_article_offering_unique")


def test_g10_same_article_may_review_different_offerings(factory: Factory) -> None:
    """一篇文章可評論多個班次。"""
    article = factory.insert("external_article")
    factory.external_remark(article["article_id"])
    factory.external_remark(article["article_id"])


def test_g10_different_articles_may_review_the_same_offering(factory: Factory) -> None:
    offering = factory.insert("course_offering")
    for _ in range(2):
        article = factory.insert("external_article")
        factory.external_remark(article["article_id"], offering_id=offering["offering_id"])


def test_g10_deleted_review_does_not_count(factory: Factory) -> None:
    """只算狀態不是 Deleted 的站外評價（BR-54）。"""
    article = factory.insert("external_article")
    offering = factory.insert("course_offering")
    factory.external_remark(
        article["article_id"], offering_id=offering["offering_id"], status="Deleted"
    )
    factory.external_remark(article["article_id"], offering_id=offering["offering_id"])


def test_g10_hidden_review_still_counts(factory: Factory) -> None:
    article = factory.insert("external_article")
    offering = factory.insert("course_offering")
    factory.external_remark(
        article["article_id"], offering_id=offering["offering_id"], status="Hidden"
    )
    with pytest.raises(errors.UniqueViolation) as excinfo:
        factory.external_remark(article["article_id"], offering_id=offering["offering_id"])
    assert_sqlstate(excinfo, "23505", "external_review_article_offering_unique")


def test_g10_moving_a_review_onto_an_occupied_offering_is_rejected(factory: Factory, db) -> None:
    """移動評價（BR-42）：修改站外評價的 REMARK.offering_id 也要檢查。"""
    article = factory.insert("external_article")
    occupied = factory.external_remark(article["article_id"])
    moving = factory.external_remark(article["article_id"])
    with pytest.raises(errors.UniqueViolation) as excinfo:
        db.execute(
            MOVE_REMARK,
            {"offering_id": occupied["offering_id"], "remark_id": moving["remark_id"]},
        )
    assert_sqlstate(excinfo, "23505", "external_review_article_offering_unique")


def test_g10_moving_a_review_to_a_free_offering_is_allowed(factory: Factory, db) -> None:
    article = factory.insert("external_article")
    factory.external_remark(article["article_id"])
    moving = factory.external_remark(article["article_id"])
    free = factory.insert("course_offering")
    moved = db.execute(
        MOVE_REMARK, {"offering_id": free["offering_id"], "remark_id": moving["remark_id"]}
    )
    assert moved.rowcount == 1


def test_g10_changing_the_article_of_a_review_is_checked(factory: Factory, db) -> None:
    offering = factory.insert("course_offering")
    first_article = factory.insert("external_article")
    second_article = factory.insert("external_article")
    factory.external_remark(first_article["article_id"], offering_id=offering["offering_id"])
    other = factory.external_remark(
        second_article["article_id"], offering_id=offering["offering_id"]
    )
    with pytest.raises(errors.UniqueViolation) as excinfo:
        db.execute(
            "UPDATE external_review SET article_id = %(article_id)s WHERE remark_id = %(id)s",
            {"article_id": first_article["article_id"], "id": other["remark_id"]},
        )
    assert_sqlstate(excinfo, "23505", "external_review_article_offering_unique")


def test_g10_does_not_apply_to_internal_reviews(factory: Factory, db) -> None:
    """站內評價沒有文章，同一班次可以有很多份，也可以移到已有評價的班次。"""
    offering = factory.insert("course_offering")
    factory.internal_remark(offering_id=offering["offering_id"])
    factory.internal_remark(offering_id=offering["offering_id"])
    elsewhere = factory.internal_remark()
    db.execute(
        MOVE_REMARK,
        {"offering_id": offering["offering_id"], "remark_id": elsewhere["remark_id"]},
    )


def test_g10_writes_on_the_same_article_are_serialized(
    committed_db: psycopg.Connection, other_conn: psycopg.Connection, factory: Factory
) -> None:
    """READ COMMITTED 下兩個交易不會同時通過檢查：trigger 先鎖住文章列。"""
    article = factory.insert("external_article")
    offering = factory.insert("course_offering")
    committed_db.commit()
    article_id, offering_id = article["article_id"], offering["offering_id"]

    # 交易 A 建立站外評價，尚未提交。
    factory.external_remark(article_id, offering_id=offering_id)

    # 交易 B 對同一篇文章、同一班次建立站外評價：必須等 A，這裡用逾時證明它被擋住。
    other = Factory(other_conn)
    other_conn.execute("SET LOCAL lock_timeout = '1500ms'")
    with pytest.raises(errors.LockNotAvailable):
        other.external_remark(article_id, offering_id=offering_id)
    other_conn.rollback()

    # A 提交之後，B 重試會看到 A 的評價而被拒絕。
    committed_db.commit()
    with pytest.raises(errors.UniqueViolation) as excinfo:
        other.external_remark(article_id, offering_id=offering_id)
    assert_sqlstate(excinfo, "23505", "external_review_article_offering_unique")


# ---------------------------------------------------------------------------
# G-12
# ---------------------------------------------------------------------------

MERGE = "UPDATE course SET merged_into = %(target)s WHERE course_code = %(source)s"


def test_g12_two_course_cycle_is_rejected(factory: Factory, db) -> None:
    a = factory.insert("course")
    b = factory.insert("course", merged_into=a["course_code"])
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(MERGE, {"source": a["course_code"], "target": b["course_code"]})
    assert_sqlstate(excinfo, "NT012", "course_merge_no_cycle")


def test_g12_longer_cycle_is_rejected(factory: Factory, db) -> None:
    """A→B→C 之後 C→A：環不只兩門課時也要擋。"""
    c = factory.insert("course")
    b = factory.insert("course", merged_into=c["course_code"])
    a = factory.insert("course", merged_into=b["course_code"])
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(MERGE, {"source": c["course_code"], "target": a["course_code"]})
    assert_sqlstate(excinfo, "NT012", "course_merge_no_cycle")


def test_g12_cycle_created_by_one_statement_is_rejected(factory: Factory, db) -> None:
    a = factory.insert("course")
    b = factory.insert("course")
    with pytest.raises(psycopg.Error) as excinfo:
        db.execute(
            """
            UPDATE course
            SET merged_into = CASE course_code WHEN %(a)s THEN %(b)s ELSE %(a)s END
            WHERE course_code IN (%(a)s, %(b)s)
            """,
            {"a": a["course_code"], "b": b["course_code"]},
        )
    assert_sqlstate(excinfo, "NT012", "course_merge_no_cycle")


def test_g12_multi_level_chain_without_cycle_is_allowed(factory: Factory, db) -> None:
    """鏈可以多層，只要不回到自己。"""
    c = factory.insert("course")
    b = factory.insert("course", merged_into=c["course_code"])
    a = factory.insert("course", merged_into=b["course_code"])
    d = factory.insert("course")
    merged = db.execute(MERGE, {"source": c["course_code"], "target": d["course_code"]})
    assert merged.rowcount == 1
    assert a["merged_into"] == b["course_code"]


def test_g12_self_merge_is_rejected_by_the_check_constraint(factory: Factory, db) -> None:
    """指向自己由 CHECK 擋下（23514），不是 trigger。"""
    a = factory.insert("course")
    with pytest.raises(errors.CheckViolation) as excinfo:
        db.execute(MERGE, {"source": a["course_code"], "target": a["course_code"]})
    assert excinfo.value.diag.constraint_name == "ck_course_merged_into"
