"""A01 登入：依帳號或信箱取得使用者（docs/spec/query_catalog.md）。"""

from tests.queries.support.harness import Runner, one
from tests.queries.support.scenarios import campus

QUERY_ID = "A01"
DATASET, C = campus()


def test_login_by_username(run: Runner) -> None:
    row = one(run.check(login="carol"))
    assert row == {
        "user_id": C.carol,
        "username": "carol",
        "email": "carol@example.invalid",
        "password_hash": "hash-of-carol",
        "account_status": "Active",
        "admin_id": None,
    }


def test_username_is_case_sensitive(run: Runner) -> None:
    assert run.check(login="Carol") == []


def test_login_by_email_ignores_case(run: Runner) -> None:
    assert one(run.check(login="CAROL@Example.Invalid"))["user_id"] == C.carol


def test_unknown_login_returns_no_rows(run: Runner) -> None:
    assert run.check(login="nobody") == []
    assert run.check(login="") == []


def test_suspended_and_deleted_accounts_are_still_returned(run: Runner) -> None:
    assert one(run.check(login="erin"))["account_status"] == "Suspended"
    assert one(run.check(login="frank"))["account_status"] == "Deleted"
    assert one(run.check(login="system"))["account_status"] == "Suspended"


def test_admin_id(run: Runner) -> None:
    assert one(run.check(login="alice"))["admin_id"] == C.admin_alice
    assert one(run.check(login="bob@example.invalid"))["admin_id"] == C.admin_bob
    assert one(run.check(login="dave"))["admin_id"] is None


def test_wildcards_in_login_are_literal(run: Runner) -> None:
    assert run.check(login="%") == []
    assert run.check(login="caro_") == []
    assert run.check(login="c%@example.invalid") == []
