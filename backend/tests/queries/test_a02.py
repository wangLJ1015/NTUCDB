"""A02 目前使用者、狀態與 Admin 身分（docs/spec/query_catalog.md）。"""

from tests.queries.support.dataset import T0
from tests.queries.support.harness import Runner, one
from tests.queries.support.scenarios import campus

QUERY_ID = "A02"
DATASET, C = campus()


def test_regular_user(run: Runner) -> None:
    assert one(run.check(user_id=C.carol)) == {
        "user_id": C.carol,
        "username": "carol",
        "email": "carol@example.invalid",
        "account_status": "Active",
        "created_at": T0,
        "admin_id": None,
    }


def test_admin(run: Runner) -> None:
    assert one(run.check(user_id=C.alice))["admin_id"] == C.admin_alice
    assert one(run.check(user_id=C.bob))["admin_id"] == C.admin_bob


def test_suspended_and_deleted_accounts_are_returned(run: Runner) -> None:
    assert one(run.check(user_id=C.erin))["account_status"] == "Suspended"
    assert one(run.check(user_id=C.frank))["account_status"] == "Deleted"


def test_unknown_user_returns_no_rows(run: Runner) -> None:
    assert run.check(user_id=999_999) == []


def test_password_hash_is_not_returned(run: Runner) -> None:
    row = one(run.check(user_id=C.dave))
    assert "password_hash" not in row
    assert "hash-of-dave" not in [str(value) for value in row.values()]
