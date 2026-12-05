// 台北時間的日期：圖表標籤與日期參數的預設值（P8-r6 問題 1、建議 2）。
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatDate, taipeiDateInput } from "../src/lib/dates.ts";

test("period_start 以 UTC 表示時，標籤仍顯示台北日期", () => {
  // 台北 2025-11-17（週一）00:00 = 2025-11-16T16:00:00Z
  assert.equal(formatDate("2025-11-16T16:00:00Z"), "2025/11/17");
  assert.equal(formatDate("2025-11-17T00:00:00+08:00"), "2025/11/17");
  // 台北 23:59 仍是同一天
  assert.equal(formatDate("2025-11-17T15:59:00Z"), "2025/11/17");
});

test("台北 00:00～08:00 時，日期參數的預設值依台北日期計算（UTC 還是前一天）", () => {
  // 台北 2026-12-06 01:30 = UTC 2026-12-05 17:30
  const early = new Date("2026-12-05T17:30:00Z");
  assert.equal(early.toISOString().slice(0, 10), "2026-12-05");
  assert.equal(taipeiDateInput(early), "2026-12-06");
  assert.equal(taipeiDateInput(early, 1), "2026-12-07");
  assert.equal(taipeiDateInput(early, -28), "2026-11-08");
  // 台北 00:00 整與 07:59
  assert.equal(taipeiDateInput(new Date("2026-12-05T16:00:00Z")), "2026-12-06");
  assert.equal(taipeiDateInput(new Date("2026-12-05T23:59:00Z")), "2026-12-06");
  // 台北 08:00 之後與 UTC 同一天
  assert.equal(taipeiDateInput(new Date("2026-12-06T00:00:00Z")), "2026-12-06");
});

test("跨月與跨年的預設期間", () => {
  // 台北 2027-01-01 03:00 = UTC 2026-12-31 19:00
  const newYear = new Date("2026-12-31T19:00:00Z");
  assert.equal(taipeiDateInput(newYear), "2027-01-01");
  assert.equal(taipeiDateInput(newYear, -1), "2026-12-31");
  assert.equal(taipeiDateInput(newYear, -30), "2026-12-02");
});
