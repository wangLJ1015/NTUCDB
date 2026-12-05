// UI-1：逐一計算設計 token 中前景與背景的配對（藍圖 3.0.14），並確認 token 的值與 3.0.15 一致。
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { contrast, readRootTokens, resolve } from "./tokens.ts";

const tokens = readRootTokens();
const color = (name: string) => resolve(tokens, name).toLowerCase();

describe("token 的值與藍圖 3.0.15、3.0.16 一致", () => {
  const expected: Record<string, string> = {
    "--paper": "#f8f3eb",
    "--paper2": "#ede3d5",
    "--ink": "#251e18",
    "--mute": "#6a615b",
    "--accent": "#b14420",
    "--hair": "#ece5da",
  };
  for (const [name, value] of Object.entries(expected)) {
    test(name, () => assert.equal(color(name), value));
  }

  test("--line 是 ink 與 paper 以 OKLCH 混合 18%", () => {
    assert.equal(tokens.get("--line"), "color-mix(in oklch, var(--ink) 18%, var(--paper))");
  });

  // 3.0.16：熱度 1～5 階的顏色與分階不再使用
  test("沒有熱度 token", () => {
    assert.deepEqual(
      [...tokens.keys()].filter((k) => k.startsWith("--heat")),
      [],
    );
  });
});

/** [前景, 背景, 最低對比, 用途] */
const TEXT = 4.5;
const NON_TEXT = 3;
const pairs: [string, string, number, string][] = [
  ["--ink", "--paper", TEXT, "內文"],
  ["--ink", "--paper2", TEXT, "AI 摘要內文、「展開」按鈕"],
  ["--ink", "--hair", TEXT, "手機版分隔線旁的文字"],
  ["--mute", "--paper", TEXT, "次要文字、標籤、「—」"],
  ["--mute", "--paper2", TEXT, "AI 摘要帶的標籤"],
  ["--accent", "--paper", TEXT, "平均分數、≥4.3 的分數、A 以上"],
  ["--button-text", "--button-bg", TEXT, "主要按鈕"],
  ["--focus-ring", "--paper", NON_TEXT, "焦點外框"],
  ["--focus-ring", "--paper2", NON_TEXT, "焦點外框（AI 摘要帶）"],
  ["--control-border", "--paper", NON_TEXT, "輸入框、選單與次要按鈕外框"],
  ["--control-border", "--paper2", NON_TEXT, "次要按鈕 hover 時的外框"],
  ["--flag-border", "--paper", NON_TEXT, "狀態標示外框"],
  // 3.0.18 UX-1：整列連結滑過與按下的淡底色、UX-4 SSE 新增項目的標示底色
  ["--ink", "--tint", TEXT, "整列連結滑過時的文字"],
  ["--mute", "--tint", TEXT, "整列連結滑過時的次要文字"],
  ["--accent", "--tint", TEXT, "搜尋結果滑過時的平均分數"],
  ["--ink", "--tint-strong", TEXT, "整列連結按下時、SSE 新增項目的文字"],
  ["--mute", "--tint-strong", TEXT, "整列連結按下時、SSE 新增項目的次要文字"],
  ["--accent", "--tint-strong", TEXT, "整列連結按下時、SSE 新增項目的分數"],
  ["--focus-ring", "--tint-strong", NON_TEXT, "焦點外框（淡底色上）"],
  ["--control-border", "--tint", NON_TEXT, "按讚、收藏按鈕滑過時的外框"],
  // 3.0.19 P8-4：後臺 X01 落差圖，正值的條用 accent、負值用 mute（圖形 3:1）。
  // 正負兩種條不靠顏色區分：分在中線兩側，數字另有正負號（UI-4）
  ["--accent", "--paper", NON_TEXT, "X01 落差圖的正值條"],
  ["--mute", "--paper", NON_TEXT, "X01 落差圖的負值條"],
];

describe("對比度（UI-1）", () => {
  for (const [fg, bg, min, usage] of pairs) {
    test(`${fg} 對 ${bg} ≥ ${min}:1（${usage}）`, () => {
      const ratio = contrast(color(fg), color(bg));
      assert.ok(ratio >= min, `${fg} 對 ${bg} 只有 ${ratio.toFixed(2)}:1`);
    });
  }

  // accent 對 paper2 只有 4.45:1，因此 AI 摘要帶上的「展開」按鈕用 ink；這裡記下來避免日後誤用
  test("--accent 對 --paper2 不足 4.5:1，不得當作摘要帶上的文字色", () => {
    assert.ok(contrast(color("--accent"), color("--paper2")) < TEXT);
  });
});
