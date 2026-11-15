"""讀 docs/spec/query_catalog.md，並依它產生查詢檔的檔頭。

查詢檔檔頭的每一項都抄自查詢目錄（query_catalog.md 開頭的說明）。這裡把目錄解析成
結構化的資料，`render_query_file` 產生檔頭；`test_contract.py` 用它確認每個查詢檔的
檔頭與目錄一致。目錄修改後（需經 wangLJ1015 同意，H-04），在專案根目錄執行

    uv run --project backend python -m tests.queries.support.catalog --sync-headers

會重寫每個查詢檔的檔頭；開始標記與結束標記之間的內容原樣保留，不會被更動。
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.queries.contract import MONGO_SUFFIX, MONGO_TYPES, SQL_SUFFIX, SQL_TYPES, Field

REPO_ROOT = Path(__file__).resolve().parents[4]
CATALOG_PATH = REPO_ROOT / "docs" / "spec" / "query_catalog.md"
QUERIES_DIR = REPO_ROOT / "backend" / "app" / "sql" / "queries"

GRADE_COLUMNS = (
    "pct_a_plus",
    "pct_a",
    "pct_a_minus",
    "pct_b_plus",
    "pct_b",
    "pct_b_minus",
    "pct_c_plus",
    "pct_c",
    "pct_c_minus",
    "pct_f",
)
GENERAL_REQUIREMENT_COUNT = 14

_HEADING_RE = re.compile(r"^### ([A-Z]\d{2}) (.+)$")
_ROW_RE = re.compile(r"^\| (.+?) \| (.+) \|$")
_OVERVIEW_RE = re.compile(
    r"^\| ([A-Z]\d{2}) \| (\S+) \| (T\d) \| (\S+) \| (.+?) \| (.+?) \|$", re.MULTILINE
)
_TOKEN_RE = re.compile(
    r"(?P<all_u04>U04 的全部欄位)"
    r"|`(?P<prefix>current_)?pct_a_plus`～`(?:current_)?pct_f`"
    r"|`(?P<name>[a-z_0-9]+) (?P<type>[a-z]+(?:\[\])?)(?P<null> NULL)?`"
)
_COLLECTION_RE = re.compile(r"MongoDB 集合 `(\w+)`")


@dataclass
class CatalogEntry:
    query_id: str
    title: str
    owner: str = ""
    batch: str = ""
    difficulty: str = ""
    api: str = ""
    rows: dict[str, str] = field(default_factory=dict)
    requirements: list[str] = field(default_factory=list)
    edge_cases: str = ""
    test_points: str = ""

    @property
    def parts(self) -> tuple[str, ...]:
        """這個查詢有哪些查詢檔：sql、mongo，或兩者（N02）。"""
        source = self.rows.get("資料來源", "")
        if "MongoDB" not in source:
            return ("sql",)
        return ("mongo", "sql") if "PostgreSQL" in source else ("mongo",)

    @property
    def collection(self) -> str | None:
        match = _COLLECTION_RE.search(self.rows.get("資料來源", ""))
        return match.group(1) if match else None

    def cell(self, key: str, part: str) -> str:
        """表格中某一列的內容；N02 這種兩段式的查詢只取該部分。"""
        text = self.rows[key]
        if len(self.parts) == 1 or "SQL 部分：" not in text:
            return text
        mongo_text, sql_text = text.split("SQL 部分：", 1)
        if part == "sql":
            return sql_text.strip()
        return mongo_text.replace("MongoDB 部分：", "").strip().rstrip("。")


def parse_catalog(path: Path = CATALOG_PATH) -> dict[str, CatalogEntry]:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    entries: dict[str, CatalogEntry] = {}
    current: CatalogEntry | None = None
    block: str | None = None
    for line in text.split("\n"):
        heading = _HEADING_RE.match(line)
        if heading:
            current = CatalogEntry(heading.group(1), heading.group(2).strip())
            entries[current.query_id] = current
            block = None
            continue
        if line.startswith("#"):
            current, block = None, None
            continue
        if current is None:
            continue
        row = _ROW_RE.match(line)
        if row and block is None:
            if row.group(1) not in ("項目", "---"):
                current.rows[row.group(1)] = row.group(2).strip()
            continue
        if line.startswith("要求："):
            block = "requirements"
        elif line.startswith("邊界情況："):
            block = None
            current.edge_cases = line.removeprefix("邊界情況：").strip()
        elif line.startswith("測試要點："):
            block = None
            current.test_points = line.removeprefix("測試要點：").strip()
        elif block == "requirements" and line.strip():
            current.requirements.append(line.rstrip())

    for match in _OVERVIEW_RE.finditer(text):
        query_id, owner, batch, difficulty, _feature, api = match.groups()
        if query_id in entries:
            entry = entries[query_id]
            entry.owner, entry.batch, entry.difficulty, entry.api = owner, batch, difficulty, api
    return entries


def parse_fields(
    text: str, kind: str, entries: dict[str, CatalogEntry] | None = None
) -> tuple[Field, ...]:
    """把「參數」或「回傳欄位」的文字轉成欄位清單，展開「U04 的全部欄位」與十個等第。"""
    allowed = SQL_TYPES if kind == "sql" else MONGO_TYPES
    fields: list[Field] = []
    for match in _TOKEN_RE.finditer(text):
        if match.group("all_u04"):
            assert entries is not None
            fields.extend(parse_fields(entries["U04"].rows["回傳欄位"], "sql"))
        elif match.group("name") is None:
            prefix = match.group("prefix") or ""
            fields.extend(Field(prefix + name, "numeric", True) for name in GRADE_COLUMNS)
        elif match.group("type") in allowed:
            fields.append(
                Field(match.group("name"), match.group("type"), bool(match.group("null")))
            )
    return tuple(fields)


def entry_fields(
    entry: CatalogEntry, part: str, entries: dict[str, CatalogEntry]
) -> tuple[tuple[Field, ...], tuple[Field, ...]]:
    params = parse_fields(entry.cell("參數", part), part)
    returns = parse_fields(entry.cell("回傳欄位", part), part, entries)
    return params, returns


def file_name(query_id: str, part: str) -> str:
    return query_id + (SQL_SUFFIX if part == "sql" else MONGO_SUFFIX)


def test_file(query_id: str) -> str:
    return f"backend/tests/queries/test_{query_id.lower()}.py"


def render_header(entry: CatalogEntry, part: str, entries: dict[str, CatalogEntry]) -> list[str]:
    """查詢檔的檔頭（不含註解符號），一行一個字串。"""
    params, returns = entry_fields(entry, part, entries)
    lines = [f"id: {entry.query_id}"]
    if len(entry.parts) > 1:
        other = "mongo" if part == "sql" else "sql"
        names = {"sql": "SQL 部分", "mongo": "MongoDB 部分"}
        lines.append(f"part: {names[part]}（{names[other]}在 {file_name(entry.query_id, other)}）")
    lines.append(f"feature: {entry.title}")
    lines.append(f"owner: {entry.owner}（{entry.batch}，{entry.difficulty}）")
    lines.append(f"api: {entry.api}")
    lines.append(f"rules: {entry.rows['相關 BR']}")
    if "資料來源" in entry.rows:
        lines.append(f"source: {entry.rows['資料來源']}")
    if part == "mongo":
        lines.append(f"collection: {entry.collection}")
    lines.append("params:")
    lines.extend(f"  {item}" for item in params)
    lines.append("returns:")
    lines.extend(f"  {item}" for item in returns)
    lines.append(f"order: {entry.cell('排序與分頁', part)}")
    lines.append(f"performance: {entry.rows['效能目標']}")
    lines.append("requirements:")
    lines.extend(f"  {item}" for item in entry.requirements)
    if entry.edge_cases:
        lines.append("edge cases:")
        lines.append(f"  {entry.edge_cases}")
    lines.append("test points:")
    lines.append(f"  {entry.test_points}")
    lines.append("general:")
    lines.append(
        "  另須符合 docs/spec/query_catalog.md 第 1 節的通用要求"
        f"（共 {GENERAL_REQUIREMENT_COUNT} 條），例如具名參數、排序完全確定、匿名規則。"
    )
    lines.append(f"tests: {test_file(entry.query_id)}")
    lines.append("guide: docs/team/sql_guide.md")
    return lines


def render_query_file(
    entry: CatalogEntry, part: str, entries: dict[str, CatalogEntry], body: str = ""
) -> str:
    comment = "--" if part == "sql" else "//"
    marker = "SQL" if part == "sql" else "MONGO"
    lines = [f"{comment} {line}".rstrip() for line in render_header(entry, part, entries)]
    lines.append(f"{comment} BEGIN {marker}")
    lines.extend(body.split("\n"))
    lines.append(f"{comment} END {marker}")
    return "\n".join(lines) + "\n"


def expected_files(entries: dict[str, CatalogEntry] | None = None) -> dict[str, str]:
    """查詢目錄應有的每個查詢檔（空白本體）：檔名 → 內容。"""
    entries = entries or parse_catalog()
    return {
        file_name(entry.query_id, part): render_query_file(entry, part, entries)
        for entry in entries.values()
        for part in entry.parts
    }


def split_body(text: str) -> tuple[str, str] | None:
    """把查詢檔拆成（開始標記之前的檔頭, 兩個標記之間的本體）；沒有標記時回傳 None。"""
    match = re.search(
        r"^(?:--|//) BEGIN (?:SQL|MONGO)\n(.*?)^(?:--|//) END (?:SQL|MONGO)\n",
        text.replace("\r\n", "\n"),
        re.DOTALL | re.MULTILINE,
    )
    if not match:
        return None
    return text.replace("\r\n", "\n")[: match.start()], match.group(1).removesuffix("\n")


def sync_headers(directory: Path = QUERIES_DIR) -> list[str]:
    """重寫每個查詢檔的檔頭，本體原樣保留；回傳有變動的檔名。"""
    entries = parse_catalog()
    changed: list[str] = []
    for entry in entries.values():
        for part in entry.parts:
            path = directory / file_name(entry.query_id, part)
            body = ""
            if path.exists():
                parts = split_body(path.read_text(encoding="utf-8"))
                if parts is None:
                    raise SystemExit(f"{path.name}：找不到 BEGIN／END 標記，請先手動修正")
                body = parts[1]
            content = render_query_file(entry, part, entries, body)
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                path.write_text(content, encoding="utf-8", newline="\n")
                changed.append(path.name)
    return changed


if __name__ == "__main__":
    if sys.argv[1:] != ["--sync-headers"]:
        raise SystemExit("用法：python -m tests.queries.support.catalog --sync-headers")
    for name in sync_headers() or ["（沒有需要更新的檔頭）"]:
        print(name)
