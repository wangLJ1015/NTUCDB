// UI-1：逐一計算設計 token 中前景與背景的配對（藍圖 3.0.14），並確認 token 的值與 3.0.15 一致。
import assert from "node:assert/strict";
import { describe, test } from "node:test";

import { contrast, readRootTokens, resolve } from "./tokens.ts";

const tokens = readRootTokens();
const color = (name: string) => resolve(tokens, name).toLowerCase();

describe("token 的值與藍圖 3.0.15 一致", () => {
  const expected: Record<string, string> = {
    "--paper": "#f8f3eb",
    "--paper2": "#ede3d5",
    "--ink": "#251e18",
    "--mute": "#6a615b",
    "--accent": "#b14420",
    "--hair": "#ece5da",
    "--heat-1": "#f1d2c8",
    "--heat-2": "#e5b3a4",
    "--heat-3": "#d6927c",
    "--heat-4": "#c66f55",
    "--heat-5": "#b14420",
    // 第 1～4 階用 ink 文字，第 5 階用 paper 文字
    "--heat-text-1": "#251e18",
    "--heat-text-2": "#251e18",
    "--heat-text-3": "#251e18",
    "--heat-text-4": "#251e18",
    "--heat-text-5": "#f8f3eb",
  };
  for (const [name, value] of Object.entries(expected)) {
    test(name, () => assert.equal(color(name), value));
  }

  test("--line 是 ink 與 paper 以 OKLCH 混合 18%", () => {
    assert.equal(tokens.get("--line"), "color-mix(in oklch, var(--ink) 18%, var(--paper))");
  });
});

/** [前景, 背景, 最低對比, 用途] */
const TEXT = 4.5;
const NON_TEXT = 3;
const pairs: [string, string, number, string][] = [
  ["--ink", "--paper", TEXT, "內文"],
  ["--ink", "--paper2", TEXT, "AI 摘要內文、「展開」按鈕"],
  ["--ink", "--hair", TEXT, "分段切換文字"],
  ["--mute", "--paper", TEXT, "次要文字、標籤"],
  ["--mute", "--paper2", TEXT, "AI 摘要帶的標籤"],
  ["--mute", "--hair", TEXT, "熱度空白格、分段切換未選取"],
  ["--accent", "--paper", TEXT, "最高分項、狀態標示、印章"],
  ["--button-text", "--button-bg", TEXT, "主要按鈕"],
  ["--heat-text-1", "--heat-1", TEXT, "熱度第 1 階"],
  ["--heat-text-2", "--heat-2", TEXT, "熱度第 2 階"],
  ["--heat-text-3", "--heat-3", TEXT, "熱度第 3 階"],
  ["--heat-text-4", "--heat-4", TEXT, "熱度第 4 階"],
  ["--heat-text-5", "--heat-5", TEXT, "熱度第 5 階"],
  ["--focus-ring", "--paper", NON_TEXT, "焦點外框"],
  ["--focus-ring", "--paper2", NON_TEXT, "焦點外框（AI 摘要帶）"],
  ["--focus-ring", "--hair", NON_TEXT, "焦點外框（分段切換）"],
  ["--control-border", "--paper", NON_TEXT, "輸入框與選單外框"],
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
