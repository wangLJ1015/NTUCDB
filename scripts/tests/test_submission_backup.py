"""scripts/submission_backup.py：繳交用備份的密碼清除、筆數與 Docker 指令。"""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
import submission_backup as sb

REPO_ROOT = Path(__file__).resolve().parents[2]

DUMP = (
    "-- Dumped from database version 18.7 (84da7d8)\n"
    "-- Dumped by pg_dump version 18.6\n"
    "SET client_encoding = 'UTF8';\n"
    "COPY public.app_user (user_id, username, email, password_hash, account_status, created_at)"
    " FROM stdin;\n"
    "1\tsystem\tsystem@ntucdb.invalid\t!\tActive\t2026-11-01\n"
    "2\tadmin1\twang@example.com\t$2b$12$abcdefghijklmnopqrstuv\tActive\t2026-11-01\n"
    "3\tsyn_u00001\tsyn_u00001@ntucdb.invalid\t!\tActive\t2026-11-02\n"
    "\\.\n"
    "\n"
    "COPY public.remark (remark_id, offering_id) FROM stdin;\n"
    "1\t10\n"
    "2\t11\n"
    "\\.\n"
    "COPY public.bookmark (user_id, remark_id) FROM stdin;\n"
    "\\.\n"
)


def run(text: str) -> tuple[str, dict]:
    items = list(sb.redact_dump(text.splitlines(keepends=True)))
    stats = items.pop()
    assert isinstance(stats, dict)
    return "".join(items), stats


def test_redacts_password_hashes_and_real_emails_and_counts_rows() -> None:
    """藍圖 3.0.35：只改 password_hash 與 email 兩欄，筆數不變。"""
    out, stats = run(DUMP)
    assert stats == {
        "tables": {"app_user": 3, "remark": 2, "bookmark": 0},
        "redacted_passwords": 1,
        "redacted_emails": 1,
        "dropped_neon_options": 0,
    }
    assert "$2b$" not in out and "example.com" not in out
    assert "2\tadmin1\tadmin1@ntucdb.invalid\t!\tActive\t2026-11-01\n" in out
    # 其他行一字不改
    expected = DUMP.replace("$2b$12$abcdefghijklmnopqrstuv", "!").replace(
        "wang@example.com", "admin1@ntucdb.invalid"
    )
    assert out == expected
    assert len(out.splitlines()) == len(DUMP.splitlines())


def test_drops_neon_column_options_only() -> None:
    """Neon 的 SET (pg_attver=…) 只有 postgres:18.7 認得；刪掉後其他行一字不改。"""
    neon = (
        "ALTER TABLE ONLY public.admin ALTER COLUMN admin_id SET (pg_attver=51095856);\n"
        "ALTER TABLE ONLY public.app_user ALTER COLUMN user_id SET (pg_attver=51107072);\n"
    )
    dump = DUMP.replace("SET client_encoding = 'UTF8';\n", "SET client_encoding = 'UTF8';\n" + neon)
    out, stats = run(dump)
    assert stats["dropped_neon_options"] == 2
    assert "pg_attver" not in out
    assert out == run(DUMP)[0]
    out, stats = run(dump.replace("\n", "\r\n"))
    assert stats["dropped_neon_options"] == 2 and "pg_attver" not in out


def test_rejects_an_unrecognized_neon_option() -> None:
    dump = "ALTER TABLE ONLY public.admin ALTER COLUMN admin_id SET (pg_attver=1, n_distinct=5);\n"
    with pytest.raises(sb.BackupError, match="pg_attver"):
        run(dump)


def test_column_order_comes_from_the_copy_header() -> None:
    dump = (
        "COPY public.app_user (email, password_hash, username) FROM stdin;\n"
        "a@b.c\t$2b$x\tsomeone\n"
        "\\.\n"
    )
    out, stats = run(dump)
    assert "someone@ntucdb.invalid\t!\tsomeone\n" in out
    assert (stats["redacted_passwords"], stats["redacted_emails"]) == (1, 1)


def test_handles_windows_line_endings() -> None:
    out, stats = run(DUMP.replace("\n", "\r\n"))
    assert stats["tables"] == {"app_user": 3, "remark": 2, "bookmark": 0}
    assert stats["redacted_passwords"] == 1 and stats["redacted_emails"] == 1
    assert "2\tadmin1\tadmin1@ntucdb.invalid\t!\tActive\t2026-11-01\r\n" in out
    assert "$2b$" not in out


def test_rejects_a_truncated_dump() -> None:
    with pytest.raises(sb.BackupError, match="remark"):
        run(DUMP.split("2\t11\n")[0])


def test_write_redacted_gzip_and_dump_versions(tmp_path: Path) -> None:
    source = tmp_path / "dump.sql"
    source.write_text(DUMP, encoding="utf-8")
    out = tmp_path / "out.sql.gz"
    stats = sb.write_redacted_gzip(source, out)
    assert stats["redacted_passwords"] == 1 and stats["redacted_emails"] == 1
    text = gzip.decompress(out.read_bytes()).decode("utf-8")
    assert "$2b$" not in text and "example.com" not in text and text.count("\n") == DUMP.count("\n")
    # mtime=0：同樣的內容產生同樣的檔案
    again = tmp_path / "again.sql.gz"
    sb.write_redacted_gzip(source, again)
    assert sb.sha256(out) == sb.sha256(again)
    assert sb.dump_versions(source) == {"server": "18.7 (84da7d8)", "pg_dump": "18.6"}


def test_compare_reports_each_difference() -> None:
    assert sb.compare({"a": 1, "b": 2}, {"a": 1, "b": 2}) == []
    assert sb.compare({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}) == [
        "b：備份 2，還原後 3",
        "c：備份 None，還原後 4",
    ]


def test_docker_mongodump_keeps_the_uri_off_the_command_line(tmp_path: Path) -> None:
    command = sb.docker_mongodump_command(tmp_path, tmp_path / "x.archive.gz", "ntucdb")
    assert not any("://" in part for part in command)
    assert "--config=/cfg/tools.yaml" in command and "--gzip" in command
    assert "--db=ntucdb" in command and "--archive=/out/x.archive.gz" in command


def test_docker_files_match_the_backup_names() -> None:
    compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert f"image: {sb.MONGO_IMAGE}" in compose
    pg_script = (REPO_ROOT / "docker" / "postgres" / "10_restore.sh").read_text(encoding="utf-8")
    mongo_script = (REPO_ROOT / "docker" / "mongo" / "10_restore.sh").read_text(encoding="utf-8")
    assert f"/backups/{sb.PG_FILE}" in pg_script
    assert f"/backups/{sb.MONGO_FILE}" in mongo_script
    # 容器內的 shell 腳本不能有 CRLF（.gitattributes 的 *.sh eol=lf）
    for script in ("postgres", "mongo"):
        raw = (REPO_ROOT / "docker" / script / "10_restore.sh").read_bytes()
        assert b"\r\n" not in raw


def test_docker_api_role_grants_match_api_role_script() -> None:
    """Docker 還原時建立的 ntucdb_api 角色和 scripts/api_role.py 的授權相同。"""
    import api_role

    script = (REPO_ROOT / "docker" / "postgres" / "10_restore.sh").read_text(encoding="utf-8")
    for template in api_role.GRANTS:
        statement = template.format(schema="public", role="ntucdb_api") + ";"
        assert statement in script, statement


def test_original_backups_must_not_be_versioned(tmp_path: Path) -> None:
    """未遮蔽的備份只能放在不進版控的地方（3.0.35）。"""
    assert sb.is_versioned_location(REPO_ROOT / "backups")
    assert sb.is_versioned_location(REPO_ROOT / "docs")
    assert not sb.is_versioned_location(REPO_ROOT / "data" / "backups")
    assert not sb.is_versioned_location(tmp_path)
