// 樣式與程式碼的機械檢查：樣式只用 token（UI-6、UI-7），以及 UI-2、UI-3、UI-13 列出的反模式。
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, test } from "node:test";

import { readRootTokens, SRC, TOKENS_CSS } from "./tokens.ts";

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)],
  );
}

const files = walk(SRC);
const css = files.filter((f) => f.endsWith(".css") && f !== TOKENS_CSS);
const tsx = files.filter((f) => /\.(tsx?|css)$/.test(f));
const read = (f: string) => readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const rel = (f: string) => relative(SRC, f);

/** 列出符合 pattern 的行，格式「檔名:行號 內容」 */
function findAll(fileList: string[], pattern: RegExp): string[] {
  const hits: string[] = [];
  for (const f of fileList) {
    read(f)
      .split("\n")
      .forEach((line, i) => {
        if (pattern.test(line)) hits.push(`${rel(f)}:${i + 1} ${line.trim()}`);
      });
  }
  return hits;
}

describe("樣式只用設計 token", () => {
  test("字級最多五級（UI-7）", () => {
    const sizes = [...readRootTokens().keys()].filter((k) => k.startsWith("--fs-"));
    assert.ok(sizes.length <= 5, `字級 token 有 ${sizes.length} 個：${sizes.join("、")}`);
  });

  test("字級的值與藍圖 3.0.16 一致", () => {
    const root = readRootTokens();
    const mobile = Object.fromEntries([...root].filter(([k]) => k.startsWith("--fs-")));
    assert.deepEqual(mobile, {
      "--fs-caption": "12px",
      "--fs-body": "15px",
      "--fs-heading": "18px",
      "--fs-figure": "22px",
      "--fs-display": "32px",
    });
    // 桌面寬度只覆寫分數與課名兩級
    const desktop = /@media \(min-width: 900px\)\s*\{\s*:root\s*\{([^}]*)\}/.exec(readFileSync(TOKENS_CSS, "utf8"));
    assert.ok(desktop, "tokens.css 找不到 900px 的覆寫");
    const overrides = Object.fromEntries(
      [...desktop[1].matchAll(/(--fs-[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]),
    );
    assert.deepEqual(overrides, { "--fs-figure": "28px", "--fs-display": "56px" });
  });

  test("tokens.css 以外的 font-size 都用 var(--fs-*)", () => {
    assert.deepEqual(findAll(css, /font-size\s*:(?!\s*var\(--fs-[\w-]+\)\s*;)/), []);
  });

  test("tokens.css 以外的 font-family 都用 var(--font-*)", () => {
    assert.deepEqual(findAll(css, /font-family\s*:(?!\s*var\(--font-[\w-]+\)\s*;)/), []);
  });

  test("tokens.css 以外沒有寫死的顏色", () => {
    assert.deepEqual(findAll(css, /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(|\boklch\(/i), []);
  });

  test("元件中沒有寫死顏色的 inline style", () => {
    const components = files.filter((f) => f.endsWith(".tsx"));
    assert.deepEqual(findAll(components, /#[0-9a-f]{6}\b/i), []);
  });

  // 數字直接接 var()（例如 2var(--x)）不是合法的 CSS，瀏覽器會整條忽略（P8-r1 問題 4）
  test("沒有數字直接接 var() 的無效寫法", () => {
    assert.deepEqual(findAll(css, /\dvar\(/), []);
  });
});

describe("反模式（UI-2、UI-3、UI-13）", () => {
  test("不用 transition: all", () => {
    assert.deepEqual(findAll(tsx, /transition\s*:\s*all\b/), []);
  });

  test("不用 outline: none 或 outline: 0", () => {
    assert.deepEqual(findAll(tsx, /outline\s*:\s*(none|0)\b/), []);
  });

  test("不停用縮放", () => {
    const html = readFileSync(join(SRC, "..", "index.html"), "utf8");
    assert.doesNotMatch(html, /maximum-scale|user-scalable/);
  });

  test("html 的 lang 是 zh-Hant-TW", () => {
    const html = readFileSync(join(SRC, "..", "index.html"), "utf8");
    assert.match(html, /<html lang="zh-Hant-TW">/);
  });

  test("沒有帶點擊事件的 div 或 span", () => {
    assert.deepEqual(findAll(tsx, /<(div|span)\b[^>]*\bonClick=/), []);
  });

  test("沒有 autoFocus", () => {
    assert.deepEqual(findAll(tsx, /\bautoFocus\b/), []);
  });

  test("hover 樣式都在 (hover: hover) and (pointer: fine) 內", () => {
    const problems: string[] = [];
    for (const f of css) {
      const text = read(f);
      const re = /:hover/g;
      let m: RegExpExecArray | null;
      while ((m = re.exec(text))) {
        const before = text.slice(0, m.index);
        const media = before.lastIndexOf("@media (hover: hover) and (pointer: fine)");
        // 往回找最近的 @media；它的區塊必須包住這個 :hover
        const opened = before.slice(media).split("{").length - before.slice(media).split("}").length;
        if (media < 0 || opened < 1) problems.push(`${rel(f)} 第 ${before.split("\n").length} 行`);
      }
    }
    assert.deepEqual(problems, []);
  });
});
