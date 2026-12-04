// 歷年成績的比例取整、「A 以上」「及格」，以及四項分數的顯示值、強調與點數（藍圖 3.0.16 與 12/4 補記）。
import assert from "node:assert/strict";
import { test } from "node:test";

import { aOrAbove, dotCount, isHighScore, passRate, roundPct, roundScore } from "../src/lib/pct.ts";

test("成績比例四捨五入到整數，並消去二進位誤差", () => {
  assert.equal(roundPct(21.5), 22);
  assert.equal(roundPct(17.49), 17);
  assert.equal(roundPct(0.5), 1);
  assert.equal(roundPct(0.49), 0);
  assert.equal(roundPct(2.5), 3);
});

test("A 以上是 A+、A、A- 顯示值的合計，任一項沒有提供時為 null", () => {
  assert.equal(aOrAbove(25, 22, 16), 63);
  // 12 + 22 + 21.5 → 12 + 22 + 22，和畫面上的整數加總一致
  assert.equal(aOrAbove(12, 22, 21.5), 56);
  assert.equal(aOrAbove(null, 30, null), null);
  assert.equal(aOrAbove(12, 18, null), null);
});

test("及格是 100% 減去 F 的顯示值，F 沒有提供時為 null", () => {
  assert.equal(passRate(3), 97);
  assert.equal(passRate(0), 100);
  assert.equal(passRate(2.5), 97);
  assert.equal(passRate(null), null);
});

test("分數的顯示值四捨五入到一位小數，並消去二進位誤差", () => {
  assert.equal(roundScore(1.45), 1.5);
  assert.equal(roundScore(4.25), 4.3);
  assert.equal(roundScore(4.24), 4.2);
});

test("≥4.3 以顯示值判斷：畫面上寫 4.3 的分數一定用強調色", () => {
  assert.equal(isHighScore(4.3), true);
  assert.equal(isHighScore(4.5), true);
  assert.equal(isHighScore(4.25), true); // 顯示為 4.3
  assert.equal(isHighScore(4.24), false); // 顯示為 4.2
  assert.equal(isHighScore(3.8), false);
  assert.equal(isHighScore(null), false);
});

test("點數為顯示值四捨五入到整數", () => {
  assert.equal(dotCount(4.3), 4);
  assert.equal(dotCount(4.5), 5);
  assert.equal(dotCount(4.45), 5); // 顯示為 4.5
  assert.equal(dotCount(1.45), 2); // 顯示為 1.5
  assert.equal(dotCount(3.1), 3);
  assert.equal(dotCount(null), 0);
});
