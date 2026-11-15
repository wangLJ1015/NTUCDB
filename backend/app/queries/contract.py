"""查詢檔的格式與檔頭的解析。

一個查詢檔由「檔頭」與「本體」組成。檔頭全部是註解，逐項抄錄
docs/spec/query_catalog.md 的要求；本體是開始標記與結束標記之間的內容，由組員撰寫。

    -- id: U04
    -- params:
    --   course_code text
    --   kind text NULL
    -- returns:
    --   remark_id bigint
    -- BEGIN SQL
    （組員撰寫的查詢）
    -- END SQL

SQL 查詢檔的副檔名是 .sql，註解符號是 `--`，標記是 BEGIN SQL／END SQL。
MongoDB 查詢檔的副檔名是 .mongo.jsonc，註解符號是 `//`，標記是 BEGIN MONGO／END MONGO，
檔頭另有 `collection`。檔名第一個句點之前是查詢代號。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SQL_SUFFIX = ".sql"
MONGO_SUFFIX = ".mongo.jsonc"

SQL_TYPES = frozenset(
    {
        "text",
        "bigint",
        "smallint",
        "int",
        "numeric",
        "boolean",
        "timestamptz",
        "text[]",
        "bigint[]",
        "jsonb",
    }
)
MONGO_TYPES = frozenset({"string", "int", "double", "date"})

_MARKER_RE = re.compile(r"^\s*(?:--|//)\s*(BEGIN|END)\s+(SQL|MONGO)\s*$")
_KEY_RE = re.compile(r"^([a-z][a-z ]*):\s*(.*)$")
_FIELD_RE = re.compile(r"^(\w+)\s+(\S+)(\s+NULL)?$")
_ID_RE = re.compile(r"^[A-Z]\d{2}$")
_SQL_PLACEHOLDER_RE = re.compile(r"%\((\w+)\)s")
# 一般字元的百分號在帶參數執行時要寫成 %%；單獨的 % 會讓 psycopg 報錯。
_SQL_STRAY_PERCENT_RE = re.compile(r"%(?!%|\(\w+\)s)")


class QueryFileError(ValueError):
    """查詢檔的格式不對（檔頭缺項、標記不成對、型態不在清單內）。"""


@dataclass(frozen=True)
class Field:
    """一個參數或回傳欄位：名稱、型態、是否可為空值。"""

    name: str
    type: str
    nullable: bool = False

    def __str__(self) -> str:
        return f"{self.name} {self.type}" + (" NULL" if self.nullable else "")


@dataclass(frozen=True)
class QueryFile:
    query_id: str
    kind: str  # "sql" 或 "mongo"
    path: Path
    params: tuple[Field, ...]
    returns: tuple[Field, ...]
    collection: str | None  # 只有 MongoDB 查詢檔有
    header: dict[str, str]
    body: str

    @property
    def is_blank(self) -> bool:
        return not self.body.strip()

    @property
    def param_names(self) -> tuple[str, ...]:
        return tuple(field.name for field in self.params)

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(field.name for field in self.returns)

    def placeholders(self) -> set[str]:
        """本體中用到的具名參數。"""
        if self.kind == "sql":
            return set(_SQL_PLACEHOLDER_RE.findall(self.body.replace("%%", "")))
        return set(re.findall(r'"%\((\w+)\)s"', self.body))

    def stray_percent_lines(self) -> list[int]:
        """SQL 本體中沒有寫成 %% 的百分號所在的行（從本體第一行起算）。"""
        if self.kind != "sql":
            return []
        return [
            lineno
            for lineno, line in enumerate(self.body.splitlines(), start=1)
            if _SQL_STRAY_PERCENT_RE.search(line.replace("%%", ""))
        ]


def file_kind(path: Path) -> str | None:
    if path.name.endswith(MONGO_SUFFIX):
        return "mongo"
    if path.name.endswith(SQL_SUFFIX):
        return "sql"
    return None


def _parse_fields(text: str, allowed: frozenset[str], where: str) -> tuple[Field, ...]:
    fields: list[Field] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = _FIELD_RE.match(line)
        if not match:
            raise QueryFileError(f"{where}：看不懂這一行：{line!r}")
        name, type_name, nullable = match.group(1), match.group(2), bool(match.group(3))
        if type_name not in allowed:
            raise QueryFileError(f"{where}：{name} 的型態 {type_name!r} 不在清單內")
        fields.append(Field(name, type_name, nullable))
    names = [field.name for field in fields]
    duplicated = sorted({name for name in names if names.count(name) > 1})
    if duplicated:
        raise QueryFileError(f"{where}：名稱重複：{'、'.join(duplicated)}")
    return tuple(fields)


def parse_query_text(text: str, path: Path) -> QueryFile:
    kind = file_kind(path)
    if kind is None:
        raise QueryFileError(f"{path.name}：副檔名必須是 {SQL_SUFFIX} 或 {MONGO_SUFFIX}")
    comment = "--" if kind == "sql" else "//"
    marker_word = "SQL" if kind == "sql" else "MONGO"
    query_id = path.name.split(".", 1)[0]
    if not _ID_RE.match(query_id):
        raise QueryFileError(f"{path.name}：檔名開頭必須是查詢代號（例如 U04）")

    header: dict[str, list[str]] = {}
    current_key: str | None = None
    body_lines: list[str] | None = None
    body: str | None = None
    for lineno, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        marker = _MARKER_RE.match(raw)
        if marker:
            if marker.group(2) != marker_word:
                raise QueryFileError(f"{path.name}:{lineno}：這種查詢檔的標記是 {marker_word}")
            if marker.group(1) == "BEGIN":
                if body_lines is not None or body is not None:
                    raise QueryFileError(f"{path.name}:{lineno}：BEGIN 只能出現一次")
                body_lines = []
            else:
                if body_lines is None:
                    raise QueryFileError(f"{path.name}:{lineno}：END 之前沒有 BEGIN")
                body = "\n".join(body_lines)
                body_lines = None
            continue
        if body_lines is not None:
            body_lines.append(raw)
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        if not stripped.startswith(comment):
            raise QueryFileError(f"{path.name}:{lineno}：標記以外只能是註解")
        if body is not None:
            continue  # END 之後的註解不屬於檔頭
        content = raw.strip()[len(comment) :]
        key_match = _KEY_RE.match(content.strip()) if not content.startswith("  ") else None
        if key_match:
            current_key = key_match.group(1)
            if current_key in header:
                raise QueryFileError(f"{path.name}:{lineno}：檔頭的 {current_key} 重複")
            header[current_key] = [key_match.group(2)] if key_match.group(2) else []
        elif current_key is not None:
            header[current_key].append(content[1:] if content.startswith(" ") else content)
    if body_lines is not None:
        raise QueryFileError(f"{path.name}：BEGIN 之後沒有 END")
    if body is None:
        raise QueryFileError(f"{path.name}：找不到 BEGIN／END 標記")

    joined = {key: "\n".join(lines) for key, lines in header.items()}
    for key in ("id", "params", "returns"):
        if key not in joined:
            raise QueryFileError(f"{path.name}：檔頭缺少 {key}")
    if joined["id"].strip() != query_id:
        raise QueryFileError(f"{path.name}：檔頭的 id 是 {joined['id']!r}，與檔名不符")
    allowed = SQL_TYPES if kind == "sql" else MONGO_TYPES
    collection = joined.get("collection", "").strip() or None
    if kind == "mongo" and collection is None:
        raise QueryFileError(f"{path.name}：MongoDB 查詢檔的檔頭缺少 collection")
    return QueryFile(
        query_id=query_id,
        kind=kind,
        path=path,
        params=_parse_fields(joined["params"], allowed, f"{path.name} 的 params"),
        returns=_parse_fields(joined["returns"], allowed, f"{path.name} 的 returns"),
        collection=collection,
        header=joined,
        body=body,
    )


def parse_query_file(path: Path) -> QueryFile:
    return parse_query_text(path.read_text(encoding="utf-8"), path)
