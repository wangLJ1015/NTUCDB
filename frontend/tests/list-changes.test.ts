// 後臺佇列同步後的比對（藍圖 P10）：新出現與不見的項目、換列表不比對、遞補不算新增、自己處理的不算。
import assert from "node:assert/strict";
import { test } from "node:test";

import { listChanges } from "../src/lib/listChanges.ts";

const none = () => false;

test("第一次載入與換了一份列表時不比對", () => {
  assert.deepEqual(listChanges(null, { scope: "a", ids: [1, 2], hasMore: false }, none), { added: [], removed: [] });
  assert.deepEqual(listChanges({ scope: "a", ids: [1, 2], hasMore: false }, { scope: "b", ids: [3], hasMore: false }, none), {
    added: [],
    removed: [],
  });
});

test("同一份列表：別人處理掉的項目算不見，新的投稿算新增", () => {
  const prev = { scope: "a", ids: [1, 2, 3], hasMore: false };
  assert.deepEqual(listChanges(prev, { scope: "a", ids: [1, 3, 4], hasMore: false }, none), { added: [4], removed: [2] });
});

test("自己處理的項目不提示", () => {
  const prev = { scope: "a", ids: [1, 2], hasMore: false };
  assert.deepEqual(listChanges(prev, { scope: "a", ids: [1], hasMore: false }, (id) => id === 2), { added: [], removed: [] });
});

test("上一份列表還有下一頁時，往前遞補的項目不算新增", () => {
  const prev = { scope: "a", ids: [1, 2], hasMore: true };
  assert.deepEqual(listChanges(prev, { scope: "a", ids: [2, 3], hasMore: false }, none), { added: [], removed: [1] });
});
