// 歷年成績的比例取整、「A 以上」「及格」與四項分數的強調、點數（藍圖 3.0.16）。
import assert from "node:assert/strict";
import { test } from "node:test";

import { aOrAbove, dotCount, isHighScore, passRate, roundPct } from "../src/lib/pct.ts";

test("比例四捨五入到一位，並消去二進位誤差", () => {
  assert.equal(roundPct(21.96), 22);
  assert.equal(roundPct(17.54), 17.5);
  assert.equal(roundPct(17.55), 17.6);
  assert.equal(roundPct(0.04), 0);
});

test("A 以上是 A+、A、A- 合計，任一項沒有提供時為 null", () => {
  assert.equal(aOrAbove(25, 22, 16), 63);
  assert.equal(aOrAbove(12, 22, 21.5), 55.5);
  assert.equal(aOrAbove(null, 30, null), null);
  assert.equal(aOrAbove(12, 18, null), null);
});

test("及格是 100% 減去 F，F 沒有提供時為 null", () => {
  assert.equal(passRate(3), 97);
  assert.equal(passRate(0), 100);
  assert.equal(passRate(2.25), 97.7);
  assert.equal(passRate(null), null);
});

test("四項分數 ≥4.3 才用強調色，以一位小數的顯示值判斷", () => {
  assert.equal(isHighScore(4.3), true);
  assert.equal(isHighScore(4.5), true);
  assert.equal(isHighScore(4.25), true); // 顯示為 4.3
  assert.equal(isHighScore(4.24), false); // 顯示為 4.2
  assert.equal(isHighScore(3.8), false);
  assert.equal(isHighScore(null), false);
});

test("點數為分數四捨五入", () => {
  assert.equal(dotCount(4.3), 4);
  assert.equal(dotCount(4.5), 5);
  assert.equal(dotCount(3.1), 3);
  assert.equal(dotCount(3.8), 4);
  assert.equal(dotCount(1), 1);
  assert.equal(dotCount(null), 0);
});
