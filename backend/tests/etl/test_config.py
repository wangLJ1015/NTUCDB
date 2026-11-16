"""藍圖 3.0.3 P4-1：啟動時可指定設定檔，未指定時用專案根目錄的 .env。"""

from pathlib import Path

import pytest

from app import config


def test_default_is_the_repo_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(config.ENV_FILE_VAR, raising=False)
    assert config.resolve_env_file() == config.REPO_ROOT / ".env"


def test_argument_wins_over_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chosen = tmp_path / "chosen.env"
    chosen.write_text("APP_ENV=production\n", encoding="utf-8")
    other = tmp_path / "other.env"
    other.write_text("APP_ENV=development\n", encoding="utf-8")
    monkeypatch.setenv(config.ENV_FILE_VAR, str(other))
    assert config.resolve_env_file(chosen) == chosen


def test_environment_variable_selects_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prod = tmp_path / ".env.prod"
    prod.write_text("CURRENT_ACADEMIC_YEAR=120\nAPP_ENV=production\n", encoding="utf-8")
    monkeypatch.setenv(config.ENV_FILE_VAR, str(prod))
    monkeypatch.delenv("CURRENT_ACADEMIC_YEAR", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    settings = config.load_settings()
    assert settings.current_academic_year == 120
    assert settings.is_production


def test_relative_paths_are_resolved_from_the_repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(config.ENV_FILE_VAR, raising=False)
    assert config.resolve_env_file(".env.example") == config.REPO_ROOT / ".env.example"


def test_missing_file_is_an_error_not_a_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """打錯檔名時不得默默改用開發用的 .env。"""
    monkeypatch.setenv(config.ENV_FILE_VAR, ".env.does-not-exist")
    with pytest.raises(FileNotFoundError):
        config.resolve_env_file()
    with pytest.raises(FileNotFoundError):
        config.resolve_env_file("no/such/file.env")
