#!/usr/bin/env python3
"""由 docs/spec/data_dictionary.md 產生圖 5 的 relational schema（Graphviz dot）。

    uv run --project backend python scripts/draw_schema.py
    cd docs/figures
    dot -Kneato -n2 -Tpng -Gdpi=110 fig5_relational_schema.dot -o fig5_relational_schema.png

版面比照原本的圖 5：每張表一列欄位（課堂的表示法：主鍵加底線），由上而下排成一欄；
外部鍵從參照欄位往下拉出，經表格右側各自的直線通道，從被參照主鍵的下方以箭頭指入。
所有座標都在這裡算好（儲存格固定寬度、`-n2` 不重新排版），所以線段一定落在欄位上。
欄位、主鍵與外鍵都取自資料字典（解析器與 P2 的 schema 測試共用，
backend/tests/schema/dictionary.py），所以圖與資料字典、migration 一致。
"""

from __future__ import annotations

import html
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from tests.schema.dictionary import load_dictionary  # noqa: E402

OUTPUT = REPO_ROOT / "docs" / "figures" / "fig5_relational_schema.dot"
DISPLAY_NAME = {"app_user": "USER"}  # 圖上沿用 ERD 的實體名稱；表名見資料字典
FONT = "Consolas"
FONT_SIZE = 13
CHAR_WIDTH = 7.3  # Consolas 13pt 一個字元的寬度（pt），略放寬
CELL_PADDING = 16
ROW_HEIGHT = 22
TITLE_HEIGHT = 20
MAX_COLUMNS_PER_ROW = 12  # 欄位太多的表（GRADE_REPORT）折成兩列
LEFT = 20
STUB_STEP = 6  # 同一張表拉出的外鍵線之間的間距
INCOMING_STEP = 5  # 指入同一張表的箭頭，水平線之間的間距
TABLE_GAP = 22
BORDER = 1  # 儲存格框線佔的寬度；固定寬度不含框線
LANE_GAP = 12
LANE_STEP = 9


@dataclass
class Cell:
    column: str
    x0: float
    x1: float
    row: int

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Box:
    name: str
    columns: list[str]
    primary_key: list[str]
    top: float = 0  # 標題列上緣（往下為正）
    cells: dict[str, Cell] = field(default_factory=dict)
    rows: int = 1
    width: float = 0

    @property
    def body_top(self) -> float:
        return self.top + TITLE_HEIGHT

    @property
    def bottom(self) -> float:
        return self.body_top + self.rows * (ROW_HEIGHT + BORDER) + BORDER


def cell_width(text: str) -> int:
    return math.ceil(len(text) * CHAR_WIDTH + CELL_PADDING)


def layout_box(box: Box) -> None:
    rows = [
        box.columns[i : i + MAX_COLUMNS_PER_ROW]
        for i in range(0, len(box.columns), MAX_COLUMNS_PER_ROW)
    ]
    box.rows = len(rows)
    for r, row in enumerate(rows):
        x = LEFT + BORDER
        for column in row:
            w = cell_width(column)
            box.cells[column] = Cell(column, x, x + w, r)
            x += w + BORDER
        box.width = max(box.width, x - LEFT)


def table_label(box: Box) -> str:
    """外層表格一列一個內層表格，內層靠左，欄位多的表折成兩列時不必補空白儲存格。"""
    rows: list[list[str]] = [[] for _ in range(box.rows)]
    for column in box.columns:
        rows[box.cells[column].row].append(column)
    title = DISPLAY_NAME.get(box.name, box.name.upper())
    parts = [
        '<table border="0" cellborder="0" cellspacing="0" cellpadding="0">',
        f'<tr><td height="{TITLE_HEIGHT}" width="{int(box.width)}" fixedsize="true" '
        f'align="left"><b>{html.escape(title)}</b></td></tr>',
    ]
    for row in rows:
        cells = []
        for column in row:
            cell = box.cells[column]
            text = html.escape(column)
            if column in box.primary_key:
                text = f"<u>{text}</u>"
            cells.append(
                f'<td width="{int(cell.x1 - cell.x0)}" height="{ROW_HEIGHT}" fixedsize="true" '
                f'bgcolor="#f2f2f2">{text}</td>'
            )
        row_width = box.cells[row[-1]].x1 + BORDER - LEFT
        if row_width < box.width:
            pad = int(box.width - row_width)
            cells.append(
                f'<td border="0" width="{pad}" height="{ROW_HEIGHT}" fixedsize="true"></td>'
            )
        inner = (
            '<table border="0" cellborder="1" cellspacing="0" cellpadding="0"><tr>'
            + "".join(cells)
            + "</tr></table>"
        )
        parts.append(f'<tr><td align="left" balign="left">{inner}</td></tr>')
    parts.append("</table>")
    return "".join(parts)


def render() -> str:
    tables = load_dictionary()
    boxes = {
        name: Box(name, [c.name for c in t.columns], t.primary_key) for name, t in tables.items()
    }
    links = [
        (child, column, fk.ref_table, ref_column)
        for child, table in tables.items()
        for fk in table.foreign_keys
        for column, ref_column in zip(fk.columns, tables[fk.ref_table].primary_key, strict=True)
    ]
    outgoing = {name: [link for link in links if link[0] == name] for name in boxes}
    incoming = {name: [link for link in links if link[2] == name] for name in boxes}

    y = 20.0
    for name, box in boxes.items():
        layout_box(box)
        box.top = y
        band = INCOMING_STEP * (len(incoming[name]) + 1) + STUB_STEP * (len(outgoing[name]) + 1)
        y = box.bottom + band + TABLE_GAP
    height = y
    lane_start = LEFT + max(box.width for box in boxes.values()) + LANE_GAP

    def gy(value: float) -> float:  # Graphviz 的 y 軸朝上
        return round(height - value, 1)

    lines = [
        "// 圖 5：relational schema。由 scripts/draw_schema.py 依資料字典",
        "// （docs/spec/data_dictionary.md）產生，不要手改；改資料字典後重新產生。",
        "// 轉出 PNG（在 docs/figures/ 執行）：",
        "//   dot -Kneato -n2 -Tpng -Gdpi=110 fig5_relational_schema.dot \\",
        "//       -o fig5_relational_schema.png",
        "digraph fig5 {",
        f'    graph [bgcolor=white, pad=0.3, splines=false, fontname="{FONT}"];',
        f'    node [shape=plaintext, margin=0, fontname="{FONT}", fontsize={FONT_SIZE}];',
        "    edge [arrowsize=0.55, penwidth=1.1, dir=none];",
    ]
    for name, box in boxes.items():
        cx = LEFT + box.width / 2
        cy = (box.top + box.bottom) / 2
        lines.append(f'    {name} [pos="{cx:.1f},{gy(cy)}", label=<{table_label(box)}>];')

    lines.append('    node [shape=point, width=0, height=0, label=""];')
    incoming_seen = {name: 0 for name in boxes}
    outgoing_seen = {name: 0 for name in boxes}
    for index, (child, column, parent, ref_column) in enumerate(links):
        source, target = boxes[child], boxes[parent]
        cell, ref = source.cells[column], target.cells[ref_column]
        j = incoming_seen[parent]
        incoming_seen[parent] += 1
        k = outgoing_seen[child]
        outgoing_seen[child] += 1
        lane = lane_start + index * LANE_STEP
        # 拉出：參照欄位的下緣 → 表格下方的水平線（在指入箭頭的水平線之下）
        drop = source.bottom + INCOMING_STEP * (len(incoming[child]) + 1) + STUB_STEP * (k + 1)
        # 指入：主鍵欄位下方，每條箭頭錯開一點
        rise = target.bottom + INCOMING_STEP * (j + 1)
        span = ref.x1 - ref.x0
        arrow_x = ref.x0 + span * (j + 1) / (len(incoming[parent]) + 1)
        source_row_bottom = source.body_top + (cell.row + 1) * (ROW_HEIGHT + BORDER)
        target_row_bottom = target.body_top + (ref.row + 1) * (ROW_HEIGHT + BORDER)
        points = [
            (cell.center, source_row_bottom),
            (cell.center, drop),
            (lane, drop),
            (lane, rise),
            (arrow_x, rise),
            (arrow_x, target_row_bottom),
        ]
        ids = []
        for n, (px, py) in enumerate(points):
            pid = f"p{index}_{n}"
            ids.append(pid)
            lines.append(f'    {pid} [pos="{px:.1f},{gy(py)}"];')
        for a, b in zip(ids, ids[1:], strict=False):
            arrow = " [dir=forward]" if b == ids[-1] else ""
            lines.append(f"    {a} -> {b}{arrow};")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"已寫入 {OUTPUT.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
