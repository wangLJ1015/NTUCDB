"""MongoDB 備份與還原腳本中不需要連線的部分：連線設定檔、指令內容、拒絕覆寫。"""

from __future__ import annotations

import json
from pathlib import Path

import mongo_backup
import mongo_restore
import mongotools
import pytest


def fake_uri() -> str:
    # 執行時才組合，原始碼中不出現完整的連線字串。
    return "mongodb+srv://" + "alice" + ":" + 'p"w:#' + "@cluster.example.test/?retryWrites=true"


def test_config_file_keeps_the_uri_off_the_command_line() -> None:
    with mongotools.private_config(fake_uri()) as config:
        text = config.read_text(encoding="utf-8")
        assert text.startswith("uri: ")
        assert json.loads(text[len("uri: ") :]) == fake_uri()  # YAML 的雙引號字串
        command = mongo_backup.dump_command("mongodump", config, "ntucdb", Path("out.gz"))
        assert not any("alice" in part for part in command)
    assert not config.exists() and not config.parent.exists()


def test_dump_command() -> None:
    command = mongo_backup.dump_command("mongodump", Path("c.yaml"), "ntucdb", Path("x.gz"))
    assert command == ["mongodump", "--config=c.yaml", "--db=ntucdb", "--archive=x.gz", "--gzip"]


def test_restore_command_renames_the_database() -> None:
    same = mongo_restore.restore_command(
        "mongorestore", Path("c.yaml"), Path("x.gz"), "ntucdb", "ntucdb"
    )
    assert same == [
        "mongorestore",
        "--config=c.yaml",
        "--archive=x.gz",
        "--gzip",
        "--nsInclude=ntucdb.*",
    ]
    renamed = mongo_restore.restore_command(
        "mongorestore", Path("c.yaml"), Path("x.gz"), "ntucdb", "ntucdb_test"
    )
    assert renamed[-2:] == ["--nsFrom=ntucdb.*", "--nsTo=ntucdb_test.*"]


def test_missing_tool_explains_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MONGO_TOOLS_BIN", "")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(mongotools.ToolError, match="MongoDB Database Tools"):
        mongotools.find_tool("mongodump")


def test_backup_refuses_to_overwrite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    existing = tmp_path / "old.archive.gz"
    existing.write_bytes(b"x")
    monkeypatch.setattr(
        mongotools,
        "load_target",
        lambda *a: mongotools.Target(None, tmp_path, fake_uri(), "ntucdb"),  # type: ignore[arg-type]
    )
    monkeypatch.setattr(mongotools, "find_tool", lambda name: name)
    with pytest.raises(mongotools.ToolError, match="不覆寫"):
        mongo_backup.backup(existing)
    assert existing.read_bytes() == b"x"


class FakeCollection:
    def __init__(self, count: int) -> None:
        self.count = count

    def estimated_document_count(self) -> int:
        return self.count


class FakeDb(dict):
    def list_collection_names(self) -> list[str]:
        return list(self)


def test_restore_only_into_empty_collections() -> None:
    db = FakeDb(search_events=FakeCollection(0), other=FakeCollection(9))
    assert mongo_restore.non_empty_collections(db) == {}
    db["interaction_events"] = FakeCollection(2)
    assert mongo_restore.non_empty_collections(db) == {"interaction_events": 2}


def test_restore_rejects_a_missing_archive(tmp_path: Path) -> None:
    with pytest.raises(mongotools.ToolError, match="找不到備份檔"):
        mongo_restore.restore(tmp_path / "nope.gz", "test", "ntucdb")
