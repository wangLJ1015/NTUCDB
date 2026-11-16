"""解析 docs/spec/data_dictionary.md，取出每張表的欄位、鍵、外鍵動作與值域。

測試以這裡的結果為預期值，和資料庫的系統目錄比對（藍圖 P2 關卡：欄位型態與值域和
資料字典自動比對一致）。格式不符合預期時直接報錯，不會靜靜略過某一列。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DICTIONARY_PATH = Path(__file__).resolve().parents[3] / "docs" / "spec" / "data_dictionary.md"

COLUMN_HEADER = ["Column", "Meaning", "Type", "Key", "Constraint", "Domain"]
FK_HEADER = ["FK", "References", "On Delete", "On Update"]
TABLE_NAME_OVERRIDE_RE = re.compile(r"表名\s*`(\w+)`")
ACTIONS = {"Cascade": "c", "Restrict": "r", "Set Null": "n"}
INT_RE = re.compile(r"-?\d+")


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    key: str
    constraint: str
    domain: str

    @property
    def not_null(self) -> bool:
        return "Not Null" in self.constraint

    @property
    def is_pk(self) -> bool:
        return "PK" in [part.strip() for part in self.key.split(",")]

    @property
    def fk_table(self) -> str | None:
        match = re.search(r"FK:\s*(\w+)", self.key)
        return match.group(1).lower() if match else None

    @property
    def _constraint_parts(self) -> list[str]:
        return [part.strip() for part in self.constraint.split(",") if part.strip()]

    @property
    def unique_alone(self) -> bool:
        return "Unique" in self._constraint_parts

    @property
    def unique_group(self) -> bool:
        return "Unique*" in self._constraint_parts

    @property
    def unique_group2(self) -> bool:
        """第二組組合唯一（`Unique**`，例如 COURSE_OFFERING 的註 **）。"""
        return "Unique**" in self._constraint_parts

    @property
    def _domain_set(self) -> list[str] | None:
        match = re.fullmatch(r"\{(.+)\}", self.domain)
        return [value.strip() for value in match.group(1).split(",")] if match else None

    @property
    def enum_values(self) -> list[str] | None:
        """文字列舉的值域，例如 {Active, Deleted}；數字的集合不算。"""
        values = self._domain_set
        if values is None or all(INT_RE.fullmatch(v) for v in values):
            return None
        return values

    @property
    def numeric_set(self) -> list[int] | None:
        """數字的集合，例如 {1, 2, 3}。"""
        values = self._domain_set
        if values is None or not all(INT_RE.fullmatch(v) for v in values):
            return None
        return [int(v) for v in values]

    @property
    def numeric_range(self) -> tuple[int, int | None] | None:
        """（下限, 上限），含端點，沒有上限時為 None；`> 0` 表示成下限 1。"""
        if match := re.fullmatch(r"(-?\d+)\s*–\s*(-?\d+)", self.domain):
            return int(match.group(1)), int(match.group(2))
        if match := re.fullmatch(r"≥\s*(-?\d+)", self.domain):
            return int(match.group(1)), None
        for part in self._constraint_parts:
            if match := re.fullmatch(r">\s*(-?\d+)", part):
                return int(match.group(1)) + 1, None
        return None

    @property
    def check_expression(self) -> str | None:
        """數值的值域或欄位間的限制，寫成正規化後的 CHECK 運算式；沒有就回傳 None。"""
        name = self.name
        if self.enum_values is not None:
            return None
        if self.numeric_set is not None:
            return f"{name} = ANY ARRAY[{', '.join(str(v) for v in self.numeric_set)}]"
        if match := re.fullmatch(r"(-?\d+)\s*–\s*(-?\d+)", self.domain):
            return f"{name} >= {match.group(1)} AND {name} <= {match.group(2)}"
        if match := re.fullmatch(r"≥\s*(-?\d+)", self.domain):
            return f"{name} >= {match.group(1)}"
        if self.domain:
            raise ValueError(f"看不懂的值域：{name} {self.domain!r}")
        for part in self._constraint_parts:
            if match := re.fullmatch(r">\s*(-?\d+)", part):
                return f"{name} > {match.group(1)}"
            if match := re.fullmatch(r"≠\s*(\w+)", part):
                return f"{name} <> {match.group(1)}"
        return None


@dataclass(frozen=True)
class ForeignKey:
    columns: tuple[str, ...]  # 複合外鍵寫成 `(a, b, c)`，依資料字典的順序
    ref_table: str
    on_delete: str  # pg_constraint 的代碼：c、r、n
    on_update: str

    @property
    def column(self) -> str:
        """第一個欄位（外鍵基本索引的開頭欄位）。"""
        return self.columns[0]


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)

    def column(self, name: str) -> Column:
        return next(c for c in self.columns if c.name == name)

    @property
    def primary_key(self) -> list[str]:
        return [c.name for c in self.columns if c.is_pk]

    @property
    def unique_sets(self) -> list[tuple[str, ...]]:
        sets = [(c.name,) for c in self.columns if c.unique_alone]
        for group in (
            tuple(c.name for c in self.columns if c.unique_group),
            tuple(c.name for c in self.columns if c.unique_group2),
        ):
            if group:
                sets.append(group)
        return sets


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _clean(cell: str) -> str:
    return cell.replace("`", "").replace("\\*", "*").strip()


def _table_name(heading: str) -> str:
    override = TABLE_NAME_OVERRIDE_RE.search(heading)
    if override:
        return override.group(1)
    return heading.split("（")[0].strip().lower()


@lru_cache
def load_dictionary() -> dict[str, Table]:
    """表名 → 定義；只收錄有欄位表格的章節，順序同資料字典。"""
    tables: dict[str, Table] = {}
    current: Table | None = None
    mode: str | None = None
    for raw in DICTIONARY_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("## "):
            current = Table(_table_name(line[3:]))
            mode = None
            continue
        if not line.startswith("|"):
            mode = None
            continue
        cells = _cells(line)
        if cells == COLUMN_HEADER:
            mode = "columns"
            continue
        if cells == FK_HEADER:
            mode = "fks"
            continue
        if mode is None or set(line) <= set("|-: "):
            continue
        assert current is not None
        if mode == "columns":
            if len(cells) != len(COLUMN_HEADER):
                raise ValueError(f"欄位列的格數不對：{raw}")
            name, _meaning, type_, key, constraint, domain = (_clean(c) for c in cells)
            current.columns.append(Column(name, type_, key, constraint, domain))
            tables[current.name] = current
        else:
            if len(cells) != len(FK_HEADER):
                raise ValueError(f"外鍵列的格數不對：{raw}")
            column, ref, on_delete, on_update = (_clean(c) for c in cells)
            columns = tuple(part.strip() for part in column.strip("()").split(","))
            current.foreign_keys.append(
                ForeignKey(columns, ref.lower(), ACTIONS[on_delete], ACTIONS[on_update])
            )
    return tables
