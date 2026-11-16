#!/usr/bin/env python3
"""由 docs/spec/data_dictionary.md 產生圖 5 的 relational schema（Graphviz dot）。

    uv run --project backend python scripts/draw_schema.py
    cd docs/figures && dot -Tpng -Gdpi=110 fig5_relational_schema.dot -o fig5_relational_schema.png

每張表一列欄位（課堂的表示法：主鍵加底線），外部鍵以箭頭從參照欄位指向被參照的主鍵。
欄位、主鍵與外鍵都取自資料字典（解析器與 P2 的 schema 測試共用，
backend/tests/schema/dictionary.py），所以圖與資料字典、migration 一致。
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from tests.schema.dictionary import load_dictionary  # noqa: E402

OUTPUT = REPO_ROOT / "docs" / "figures" / "fig5_relational_schema.dot"
MAX_COLUMNS_PER_ROW = 12  # 欄位太多的表（GRADE_REPORT）折成兩列
DISPLAY_NAME = {"app_user": "USER"}  # 圖上沿用 ERD 的實體名稱；表名見資料字典


def table_label(name: str, columns: list[str], primary_key: list[str]) -> str:
    step = MAX_COLUMNS_PER_ROW
    rows = [columns[i : i + step] for i in range(0, len(columns), step)]
    width = max(len(r) for r in rows)
    title = DISPLAY_NAME.get(name, name.upper())
    parts = [
        '<table border="0" cellborder="1" cellspacing="0" cellpadding="5">',
        f'<tr><td colspan="{width}" border="0" align="left"><b>{html.escape(title)}</b></td></tr>',
    ]
    for row in rows:
        cells = []
        for column in row:
            text = html.escape(column)
            if column in primary_key:
                text = f"<u>{text}</u>"
            cells.append(f'<td port="{column}" bgcolor="#f2f2f2">{text}</td>')
        if len(row) < width:
            cells.append(f'<td border="0" colspan="{width - len(row)}"></td>')
        parts.append("<tr>" + "".join(cells) + "</tr>")
    parts.append("</table>")
    return "".join(parts)


def render() -> str:
    tables = load_dictionary()
    lines = [
        "// 圖 5：relational schema。由 scripts/draw_schema.py 依資料字典",
        "// （docs/spec/data_dictionary.md）產生，不要手改；改資料字典後重新產生。",
        "digraph fig5 {",
        "    graph [rankdir=TB, splines=spline, nodesep=0.3, ranksep=0.35, bgcolor=white,",
        '           fontname="Consolas", pad=0.3];',
        '    node [shape=plaintext, fontname="Consolas", fontsize=13];',
        "    edge [arrowsize=0.6, penwidth=1.1];",
    ]
    names = list(tables)
    for name in names:
        table = tables[name]
        label = table_label(name, [c.name for c in table.columns], table.primary_key)
        lines.append(f"    {name} [label=<{label}>];")
    # 依資料字典的順序由上而下排列（不可見的邊只用來排版）。
    lines.append("    edge [style=invis];")
    lines.append("    " + " -> ".join(names) + ";")
    lines.append("    edge [style=solid, constraint=false];")
    for name in names:
        for fk in tables[name].foreign_keys:
            target = tables[fk.ref_table].primary_key
            for column, ref_column in zip(fk.columns, target, strict=True):
                lines.append(f"    {name}:{column}:s -> {fk.ref_table}:{ref_column}:n;")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"已寫入 {OUTPUT.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
