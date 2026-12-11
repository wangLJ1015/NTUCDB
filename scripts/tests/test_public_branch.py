"""scripts/public_branch.py 的目標檢查與確認參數（藍圖 3.0.40），不連資料庫。"""

from __future__ import annotations

import public_branch
import pytest

PUBLIC = "postgresql://u@ep-public-1.example.neon.tech/ntucdb"
DEV = "postgresql://u@ep-dev-1.example.neon.tech/ntucdb"
PROD = "postgresql://u@ep-prod-1.example.neon.tech/ntucdb"
TEST = "postgresql://u@ep-test-1.example.neon.tech/ntucdb"


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings 讓環境變數蓋過設定檔（CI 以環境變數設定 TEST_DATABASE_URL 等），
    先清掉設定相關的環境變數，只讓這裡寫的暫存設定檔生效。"""
    from app.config import ENV_FILE_VAR, Settings

    for name in [*Settings.model_fields, ENV_FILE_VAR]:
        monkeypatch.delenv(name.upper(), raising=False)


def write(path, **values: str):
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


def test_target_must_be_explicit_and_differ_from_other_databases(tmp_path) -> None:
    dev = write(tmp_path / "dev.env", DATABASE_URL_DIRECT=DEV, TEST_DATABASE_URL_DIRECT=TEST)
    prod = write(tmp_path / "prod.env", DATABASE_URL_DIRECT=PROD)
    env = write(tmp_path / "public.env", DATABASE_URL_DIRECT=PUBLIC)
    conninfo, path = public_branch.public_target(str(env), references=[dev, prod])
    assert conninfo == PUBLIC and path == env

    with pytest.raises(public_branch.UsageError, match="--env-file"):
        public_branch.public_target(None, references=[dev, prod])
    with pytest.raises(public_branch.UsageError, match="不是 public branch"):
        public_branch.public_target(str(prod), references=[dev, prod])
    for url, var in ((PROD, "DATABASE_URL_DIRECT"), (TEST, "TEST_DATABASE_URL_DIRECT")):
        write(env, DATABASE_URL_DIRECT=url.replace("-1.", "-1-pooler."))
        with pytest.raises(public_branch.UsageError, match=f"的 {var} 指向同一個資料庫"):
            public_branch.public_target(str(env), references=[dev, prod])
    write(env, DATABASE_URL_DIRECT=TEST, TEST_DATABASE_URL=TEST)
    with pytest.raises(public_branch.UsageError, match="TEST_DATABASE_URL"):
        public_branch.public_target(str(env), references=[])
    write(env, APP_ENV="production")
    with pytest.raises(public_branch.UsageError, match="缺少 DATABASE_URL_DIRECT"):
        public_branch.public_target(str(env), references=[])


def test_target_ignores_and_rejects_environment_databases(tmp_path, monkeypatch) -> None:
    """環境變數不蓋過 --env-file 的值，且目標不可以和環境變數中的資料庫相同。"""
    env = write(tmp_path / "public.env", DATABASE_URL_DIRECT=PUBLIC)
    monkeypatch.setenv("DATABASE_URL_DIRECT", DEV)
    assert public_branch.public_target(str(env), references=[])[0] == PUBLIC
    monkeypatch.setenv("DATABASE_URL", PUBLIC.replace("-1.", "-1-pooler."))
    with pytest.raises(public_branch.UsageError, match="環境變數 的 DATABASE_URL"):
        public_branch.public_target(str(env), references=[])


def test_commit_needs_the_matching_endpoint_id() -> None:
    pooled = "postgresql://u@ep-public-1-pooler.ap-southeast-1.aws.neon.tech/ntucdb"
    assert public_branch.endpoint_id(pooled) == "ep-public-1"
    assert public_branch.endpoint_id(PUBLIC) == "ep-public-1"

    public_branch.check_confirm(PUBLIC, None, dry_run=True)
    public_branch.check_confirm(PUBLIC, "ep-public-1", dry_run=False)
    with pytest.raises(public_branch.UsageError, match="--confirm"):
        public_branch.check_confirm(PUBLIC, None, dry_run=False)
    with pytest.raises(public_branch.UsageError, match="應為 ep-public-1"):
        public_branch.check_confirm(PUBLIC, "ep-dev-1", dry_run=False)
    with pytest.raises(public_branch.UsageError, match="擇一"):
        public_branch.check_confirm(PUBLIC, "ep-public-1", dry_run=True)


def test_main_refuses_without_env_file(capsys) -> None:
    assert public_branch.main([]) == 2
    assert "--env-file" in capsys.readouterr().err


def test_main_refuses_to_commit_without_confirm(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(public_branch, "reference_env_files", lambda: [])
    env = write(tmp_path / "public.env", DATABASE_URL_DIRECT=PUBLIC)
    assert public_branch.main(["--env-file", str(env)]) == 2
    assert "--confirm" in capsys.readouterr().err
