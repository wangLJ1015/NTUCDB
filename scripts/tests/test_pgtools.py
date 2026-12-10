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


def _fake_psql(script: str) -> list[str]:
    """以 Python 代替 psql：從標準輸入讀資料，行為由 script 決定。"""
    import sys

    return [sys.executable, "-c", script]


def _gzip_file(path: Path, data: bytes) -> Path:
    import gzip

    with gzip.open(path, "wb") as f:
        f.write(data)
    return path


def _env() -> dict[str, str]:
    import os

    return dict(os.environ)


def test_run_psql_streams_the_decompressed_file(tmp_path: Path) -> None:
    """解壓縮後的內容經標準輸入交給 psql（Linux 與 Windows 都要通過，P12 PR #144 的 CI）。"""
    backup_file = _gzip_file(tmp_path / "b.sql.gz", "SELECT '還原';\n".encode())
    out = tmp_path / "received.sql"
    script = f"import sys, pathlib; pathlib.Path({str(out)!r}).write_bytes(sys.stdin.buffer.read())"
    code, _ = restore.run_psql(_fake_psql(script), _env(), backup_file)
    assert code == 0
    assert out.read_text(encoding="utf-8") == "SELECT '還原';\n"


def test_run_psql_does_not_deadlock_on_large_output(tmp_path: Path) -> None:
    """psql 在讀完輸入之前就寫出大量 stdout 與 stderr（超過管線緩衝區）也不會互相等待。"""
    data = b"x" * (8 << 20)
    backup_file = _gzip_file(tmp_path / "big.sql.gz", data)
    script = (
        "import sys\n"
        "sys.stdout.buffer.write(b'o' * (4 << 20)); sys.stdout.flush()\n"
        "sys.stderr.buffer.write(b'e' * (1 << 20) + 'NOTICE 完成'.encode()); sys.stderr.flush()\n"
        "n = len(sys.stdin.buffer.read())\n"
        "sys.exit(0 if n == 8 << 20 else 5)\n"
    )
    code, stderr = restore.run_psql(_fake_psql(script), _env(), backup_file)
    assert code == 0
    assert len(stderr) > 1 << 20 and stderr.endswith("NOTICE 完成")


def test_run_psql_reports_psql_stopping_early(tmp_path: Path) -> None:
    """psql 因錯誤先結束（ON_ERROR_STOP）時，回傳它的結束碼與錯誤訊息，不丟出例外。"""
    backup_file = _gzip_file(tmp_path / "b.sql.gz", b"y" * (16 << 20))
    script = (
        "import sys\n"
        "sys.stdin.buffer.read(1024)\n"
        "sys.stderr.write('ERROR: syntax error')\n"
        "sys.exit(3)\n"
    )
    code, stderr = restore.run_psql(_fake_psql(script), _env(), backup_file)
    assert code == 3
    assert "ERROR: syntax error" in stderr


def test_run_psql_aborts_psql_when_the_backup_is_corrupt(tmp_path: Path) -> None:
    """備份檔讀到一半出錯時，psql 在讀到結尾（提交交易）之前就被結束，不留下一半的資料。"""
    import gzip

    good = gzip.compress(b"z" * (4 << 20))
    backup_file = tmp_path / "truncated.sql.gz"
    backup_file.write_bytes(good[: len(good) // 2])
    committed = tmp_path / "committed"
    script = (
        "import sys, pathlib\n"
        "sys.stdin.buffer.read()\n"
        f"pathlib.Path({str(committed)!r}).write_text('reached EOF')\n"
    )
    with pytest.raises(pgtools.ToolError, match="讀取備份檔失敗"):
        restore.run_psql(_fake_psql(script), _env(), backup_file)
    assert not committed.exists()
