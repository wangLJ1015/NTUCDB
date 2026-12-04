// 成績熱度分階（藍圖 3.0.15）：≥22 第 5 階、18–21 第 4 階、14–17 第 3 階、10–13 第 2 階、5–9 第 1 階、<5 不上色。
import assert from "node:assert/strict";
import { test } from "node:test";

import { heatLevel } from "../src/design/heat.ts";

test("各階的上下界", () => {
  const cases: [number | null, number][] = [
    [null, 0],
    [0, 0],
    [4.99, 0],
    [5, 1],
    [9, 1],
    [9.99, 1],
    [10, 2],
    [13, 2],
    [14, 3],
    [17, 3],
    [18, 4],
    [21, 4],
    [21.5, 4],
    [22, 5],
    [100, 5],
  ];
  for (const [pct, level] of cases) {
    assert.equal(heatLevel(pct), level, `${pct}% 應為第 ${level} 階`);
  }
});
