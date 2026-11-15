"""P3 關卡：查詢檔與 docs/spec/query_catalog.md 一致。

* 查詢檔的數量與目錄一致：26 個查詢，N02 有 MongoDB 與 SQL 兩個部分，所以共 27 個檔。
* 每個查詢檔的檔頭逐字等於由目錄產生的內容（參數、回傳欄位、要求都抄自目錄）。
* 每個查詢都有測試檔、對應的業務規則與 Python 預期答案。

「查詢檔本體是否空白、有沒有被 agent 填寫」不在這裡檢查：那需要和基準 commit 比對，
由 scripts/gate.py 的 query-files 檢查負責（新建立的查詢檔必須是空白，已填的不得被改動）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.queries import QueryCatalog
from app.queries.contract import MONGO_TYPES, SQL_TYPES
from tests.queries.support import catalog as spec
from tests.queries.support.dataset import Dataset
from tests.queries.support.fake import FakeQueryRepository
from tests.queries.support.oracles import MONGO_ORACLES, SQL_ORACLES

ENTRIES = spec.parse_catalog()
EXPECTED_FILES = spec.expected_files(ENTRIES)
QUERY_IDS = sorted(ENTRIES)
TESTS_DIR = Path(__file__).parent
BUSINESS_RULES = (spec.REPO_ROOT / "docs" / "spec" / "business_rules.md").read_text(
    encoding="utf-8"
)


def test_catalog_lists_26_queries() -> None:
    assert len(ENTRIES) == 26
    overview = spec.CATALOG_PATH.read_text(encoding="utf-8")
    assert "共 26 個查詢" in overview


def test_query_files_match_the_catalog(catalog: QueryCatalog) -> None:
    present = sorted(query.path.name for query in catalog.files())
    assert present == sorted(EXPECTED_FILES)
    assert len(present) == 27
    assert catalog.ids() == QUERY_IDS
    # 目錄下除了查詢檔只有說明文件。
    others = {path.name for path in spec.QUERIES_DIR.iterdir()} - set(present)
    assert others <= {"README.md"}


@pytest.mark.parametrize("name", sorted(EXPECTED_FILES))
def test_header_is_copied_from_the_catalog(name: str) -> None:
    text = (spec.QUERIES_DIR / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    parts = spec.split_body(text)
    assert parts is not None, "找不到 BEGIN／END 標記"
    expected_header = spec.split_body(EXPECTED_FILES[name])[0]
    assert parts[0] == expected_header, (
        "檔頭與 docs/spec/query_catalog.md 不一致。目錄修改後請執行\n"
        "  uv run --project backend python -m tests.queries.support.catalog --sync-headers"
    )


@pytest.mark.parametrize("query_id", QUERY_IDS)
def test_fields_use_known_types_and_match_the_catalog(query_id: str, catalog: QueryCatalog) -> None:
    entry = ENTRIES[query_id]
    for part in entry.parts:
        query = catalog.get(query_id, part)
        params, returns = spec.entry_fields(entry, part, ENTRIES)
        assert query.params == params
        assert query.returns == returns
        assert params and returns
        allowed = SQL_TYPES if part == "sql" else MONGO_TYPES
        assert {field.type for field in params + returns} <= allowed
        # 目錄中以反引號標出的每個「名稱 型態」都被讀到（沒有因為格式而漏掉欄位）。
        cell = entry.cell("回傳欄位", part)
        named = re.findall(r"`([a-z_0-9]+) [a-z]+(?:\[\])?(?: NULL)?`", cell)
        assert set(named) - {"numeric"} <= {field.name for field in returns}
    if "mongo" in entry.parts:
        assert catalog.mongo(query_id).collection in ("search_events", "course_view_events")


@pytest.mark.parametrize("query_id", QUERY_IDS)
def test_requirements_trace_to_business_rules(query_id: str) -> None:
    entry = ENTRIES[query_id]
    assert entry.requirements, "目錄沒有列出要求"
    assert entry.test_points, "目錄沒有列出測試要點"
    assert entry.owner in {"wangLJ1015", "SuperYoruko", "MC-Chiang-777"}
    assert re.fullmatch(r"T[123]", entry.batch)
    assert entry.api
    rules = entry.rows["相關 BR"]
    numbers = [int(n) for n in re.findall(r"BR-(\d+)", rules)]
    for low, high in re.findall(r"BR-(\d+)～BR-(\d+)", rules):
        numbers.extend(range(int(low), int(high) + 1))
    assert numbers, "沒有對應的業務規則"
    for number in numbers:
        assert f"| BR-{number:02d} |" in BUSINESS_RULES, f"BR-{number:02d} 不在 business_rules.md"


@pytest.mark.parametrize("query_id", QUERY_IDS)
def test_every_query_has_a_test_module_and_an_oracle(query_id: str) -> None:
    entry = ENTRIES[query_id]
    module = TESTS_DIR / f"test_{query_id.lower()}.py"
    assert module.is_file()
    text = module.read_text(encoding="utf-8")
    assert f'QUERY_ID = "{query_id}"' in text
    assert "DATASET" in text
    if "sql" in entry.parts:
        assert query_id in SQL_ORACLES and "run: Runner" in text
    if "mongo" in entry.parts:
        assert query_id in MONGO_ORACLES and "run_mongo: Runner" in text


def test_no_oracle_or_test_module_outside_the_catalog() -> None:
    assert set(SQL_ORACLES) | set(MONGO_ORACLES) == set(QUERY_IDS)
    modules = {
        path.stem.removeprefix("test_").upper()
        for path in TESTS_DIR.glob("test_*.py")
        if re.fullmatch(r"test_[a-z]\d{2}", path.stem)
    }
    assert modules == set(QUERY_IDS)


def test_demo_queries_are_not_in_the_catalog() -> None:
    demo = {path.name.split(".")[0] for path in (TESTS_DIR / "demo").iterdir()}
    assert demo == {"D01", "D02", "D03"}
    assert demo.isdisjoint(QUERY_IDS)


def test_loader_rejects_two_files_for_the_same_query(tmp_path: Path) -> None:
    from app.queries import QueryFileError

    source = (TESTS_DIR / "demo" / "D01.sql").read_text(encoding="utf-8")
    (tmp_path / "D01.sql").write_text(source, encoding="utf-8")
    assert QueryCatalog(tmp_path).ids() == ["D01"]
    (tmp_path / "D01.old.sql").write_text(source, encoding="utf-8")
    with pytest.raises(QueryFileError, match="同一個查詢（D01）"):
        QueryCatalog(tmp_path)


def test_fake_repository_answers_with_the_contract_columns(catalog: QueryCatalog) -> None:
    """fake repository 對每個查詢都能回答，欄位與查詢檔的 returns 相同（空資料時回傳空清單）。"""
    from tests.queries.support.scenarios import reviews

    dataset, c = reviews()
    repository = FakeQueryRepository(dataset, catalog=catalog)
    rows = repository.run("U04", {
        "course_code": "CS1010", "kind": None, "offering_id": None, "instructor_id": None,
        "tag": None, "sort": "newest", "viewer_id": None, "limit": 10, "offset": 0,
    })  # fmt: skip
    assert [tuple(row) for row in rows] == [catalog.sql("U04").column_names] * 4
    assert repository.run("A02", {"user_id": c.carol})[0]["username"] == "carol"
    assert (
        FakeQueryRepository(Dataset(), catalog=catalog).run("M01", {"include_deleted": True}) == []
    )


def test_fake_repository_can_simulate_a_pending_query(catalog: QueryCatalog) -> None:
    from app.queries import QueryNotImplemented, QueryParamError

    repository = FakeQueryRepository(Dataset(), catalog=catalog, pending=["A02"])
    with pytest.raises(QueryNotImplemented) as excinfo:
        repository.run("A02", {"user_id": 1})
    assert excinfo.value.query_id == "A02"
    with pytest.raises(QueryParamError):
        repository.run("M01", {})
