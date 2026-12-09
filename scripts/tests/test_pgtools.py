"""備份與還原腳本中不需要資料庫的部分：連線參數、版本判讀、指令內容。"""

from pathlib import Path

import pytest

import backup
import pgtools
import restore


def fake_conninfo() -> str:
    # 執行時才組合，原始碼中不出現完整的連線字串。
    return "postgresql://" + "alice" + ":" + "pw-for-test" + "@db.example.test:5433/shop"


def test_libpq_env_splits_the_connection_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGHOST", "stale.example.test")
    monkeypatch.setenv("PGSERVICE", "stale")
    env = pgtools.libpq_env(fake_conninfo() + "?sslmode=require")
    assert env["PGHOST"] == "db.example.test"
    assert env["PGPORT"] == "5433"
    assert env["PGDATABASE"] == "shop"
    assert env["PGUSER"] == "alice"
    assert env["PGPASSWORD"] == "pw-for-test"
    assert env["PGSSLMODE"] == "require"
    # 原有的 PG* 變數不會混進來。
    assert "PGSERVICE" not in env


def test_libpq_env_rejects_unknown_parameters() -> None:
    with pytest.raises(pgtools.ToolError, match="不支援"):
        pgtools.libpq_env(fake_conninfo() + "?keepalives=1")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pg_dump (PostgreSQL) 17.2", 17),
        ("psql (PostgreSQL) 16.4 (Ubuntu 16.4-1.pgdg22.04+1)", 16),
        ("pg_dump (PostgreSQL) 18beta1", 18),
        ("18.6 (ac70818)", 18),
    ],
)
def test_major_version(text: str, expected: int) -> None:
    assert pgtools.major_version(text) == expected


def test_major_version_rejects_garbage() -> None:
    with pytest.raises(pgtools.ToolError):
        pgtools.major_version("not a version")


def test_find_tool_reports_missing_tool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("PG_BIN", raising=False)
    with pytest.raises(pgtools.ToolError, match="找不到 pg_dump"):
        pgtools.find_tool("pg_dump")


def test_commands_never_contain_the_connection_string(tmp_path: Path) -> None:
    """連線資訊只經由環境變數傳遞，不出現在命令列。"""
    dump = backup.dump_command("pg_dump", tmp_path / "out.sql")
    load = restore.restore_command("psql", tmp_path / "out.sql")
    for command in (dump, load):
        assert not any("://" in part or "password" in part.lower() for part in command)
    assert "--no-owner" in dump and "--no-privileges" in dump
    assert "--single-transaction" in load and "--set=ON_ERROR_STOP=1" in load


def test_restore_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(pgtools.ToolError, match="找不到備份檔"):
        restore.restore("test", tmp_path / "nope.sql")


def test_default_backup_path_is_not_versioned() -> None:
    """預設輸出在 data/ 之下，.gitignore 已排除。"""
    output = backup.default_output()
    assert output.parent == pgtools.REPO_ROOT / "data" / "backups"
    assert output.suffix == ".sql"


def test_gzip_backups_are_read_from_standard_input(tmp_path: Path) -> None:
    plain = restore.restore_command("psql", tmp_path / "out.sql")
    packed = restore.restore_command("psql", tmp_path / "ntucdb_pg.sql.gz")
    assert f"--file={tmp_path / 'out.sql'}" in plain
    assert "--file=-" in packed
    assert restore.is_gzip(tmp_path / "x.SQL.GZ") and not restore.is_gzip(tmp_path / "x.sql")


def test_run_psql_streams_the_decompressed_file(tmp_path: Path) -> None:
    """解壓縮後的內容經標準輸入交給 psql；用 Python 代替 psql 檢查收到的內容。"""
    import gzip
    import sys

    backup_file = tmp_path / "b.sql.gz"
    with gzip.open(backup_file, "wb") as f:
        f.write("SELECT '還原';\n".encode())
    out = tmp_path / "received.sql"
    command = [
        sys.executable,
        "-c",
        f"import sys, pathlib; pathlib.Path({str(out)!r}).write_bytes(sys.stdin.buffer.read())",
    ]
    code, _ = restore.run_psql(command, dict(__import__("os").environ), backup_file)
    assert code == 0
    assert out.read_text(encoding="utf-8") == "SELECT '還原';\n"
