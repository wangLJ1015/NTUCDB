// 成績熱度分階（藍圖 3.0.15）：≥22 第 5 階、18–21 第 4 階、14–17 第 3 階、10–13 第 2 階、5–9 第 1 階、<5 不上色。
import assert from "node:assert/strict";
import { test } from "node:test";

import { heatLevel, roundPct } from "../src/design/heat.ts";

test("各階的上下界", () => {
  const cases: [number | null, number][] = [
    [null, 0],
    [0, 0],
    // 分階以顯示值（四捨五入到一位）判斷，P7 第一輪檢查建議 2：
    // 4.94 顯示 4.9 不上色，4.99 顯示 5 屬第 1 階；9.99 顯示 10 屬第 2 階
    [4.94, 0],
    [4.99, 1],
    [5, 1],
    [9, 1],
    [9.94, 1],
    [9.99, 2],
    [10, 2],
    [13, 2],
    [14, 3],
    [17, 3],
    [18, 4],
    [21, 4],
    [21.5, 4],
    [21.94, 4],
    // 顯示到小數一位：21.96 顯示為 22，必須和顯示值一致屬第 5 階
    [21.96, 5],
    [4.96, 1],
    [22, 5],
    [100, 5],
  ];
  for (const [pct, level] of cases) {
    assert.equal(heatLevel(pct), level, `${pct}% 應為第 ${level} 階`);
  }
});

test("顯示值與分階用同一種取整", () => {
  assert.equal(roundPct(21.96), 22);
  assert.equal(roundPct(17.54), 17.5);
  assert.equal(roundPct(17.55), 17.6);
  assert.equal(roundPct(0.04), 0);
});
