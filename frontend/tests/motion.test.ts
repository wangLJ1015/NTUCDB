// 動態的機械檢查（藍圖 3.0.18 UX-1～UX-4 與共通限制）：
// transition、animation 的時長與曲線都來自 tokens.css 的 token，沒有 ease-in；按下的縮放不小於 0.95；
// 減少動態時沒有位移、縮放與晃動；彈出視窗不用 @keyframes。
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, test } from "node:test";

import { readRootTokens, SRC, TOKENS_CSS } from "./tokens.ts";

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
}

const files = walk(SRC);
// P7 的預覽頁（pages/preview）沿用 P7 的樣式，不在 P8 的頁面中使用
const css = files.filter((f) => f.endsWith(".css") && f !== TOKENS_CSS);
const code = files.filter((f) => /\.tsx?$/.test(f));
const strip = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "");
const read = (f: string) => strip(readFileSync(f, "utf8"));
const rel = (f: string) => relative(SRC, f);

/** 所有 transition、animation 宣告：[檔案, 屬性, 值] */
function motionDeclarations(): [string, string, string][] {
  const out: [string, string, string][] = [];
  for (const f of css) {
    for (const m of read(f).matchAll(/(?<![\w-])((?:transition|animation)(?:-[a-z-]+)?)\s*:\s*([^;{}]+);/g)) {
      out.push([rel(f), m[1], m[2].replace(/\s+/g, " ").trim()]);
    }
  }
  return out;
}

describe("動態的 token（UX-1）", () => {
  const tokens = readRootTokens();

  test("時長與曲線的值與藍圖 3.0.18 一致", () => {
    const expected: Record<string, string> = {
      "--dur-hover": "150ms",
      "--dur-press": "120ms",
      "--dur-menu": "200ms",
      "--dur-overlay": "240ms",
      "--dur-move": "250ms",
      "--dur-digit": "340ms",
      "--dur-shake": "360ms",
      "--ease-enter": "cubic-bezier(0.32, 0.72, 0, 1)",
      "--ease-move": "cubic-bezier(0.77, 0, 0.175, 1)",
      "--ease-color": "ease",
    };
    for (const [name, value] of Object.entries(expected)) assert.equal(tokens.get(name), value, name);
  });

  test("彈出視窗退場比進場短 20%～30%", () => {
    const enter = parseFloat(tokens.get("--dur-overlay")!);
    const exit = parseFloat(tokens.get("--dur-overlay-exit")!);
    assert.ok(exit >= enter * 0.7 && exit <= enter * 0.8, `進場 ${enter}ms、退場 ${exit}ms`);
  });

  test("新結果淡入 150～200ms，減少動態時的數字淡入淡出 150ms", () => {
    assert.equal(tokens.get("--dur-fade"), "150ms");
  });

  test("按下的縮放介於 0.95 與 1 之間", () => {
    const scale = Number(tokens.get("--press-scale"));
    assert.ok(scale >= 0.95 && scale < 1, `--press-scale 是 ${scale}`);
  });

  test("曲線 token 只用 cubic-bezier 或 ease", () => {
    for (const [name, value] of tokens) {
      if (name.startsWith("--ease-")) assert.match(value, /^(cubic-bezier\([\d.,\s]+\)|ease)$/, name);
    }
  });
});

describe("transition 與 animation 只用 token（UX-1）", () => {
  const decls = motionDeclarations();

  test("找得到宣告（避免檢查落空）", () => {
    assert.ok(decls.length > 10, `只找到 ${decls.length} 個`);
  });

  test("時長、延遲與曲線都來自 var(--dur-*)、var(--delay-*)、var(--ease-*)", () => {
    const problems = decls.filter(([, , value]) => {
      const rest = value
        .replace(/var\(--(dur|delay|ease)-[\w-]+\)/g, "")
        // 屬性名稱、@keyframes 名稱與關鍵字
        .replace(/\b(none|allow-discrete|normal|all)\b/g, "")
        .replace(/[a-z][\w-]*/gi, "")
        .replace(/[\s,]/g, "");
      return rest !== "" || /\b(ease|linear|cubic-bezier|steps)\b/.test(value.replace(/var\([^)]*\)/g, ""));
    });
    assert.deepEqual(problems, []);
  });

  test("沒有 transition: all", () => {
    assert.deepEqual(
      decls.filter(([, prop, value]) => prop === "transition" && /^all\b|,\s*all\b/.test(value)),
      [],
    );
  });

  test("程式與樣式中沒有 ease-in、ease-out、ease-in-out 關鍵字", () => {
    const hits = [...css, ...code, TOKENS_CSS].filter((f) => /\bease-(in|out|in-out)\b/.test(read(f))).map(rel);
    assert.deepEqual(hits, []);
  });

  test("元件中沒有寫死時長的動畫（style 或 Web Animations）", () => {
    const hits = code.filter((f) => /\.animate\(|transition\s*:\s*["'`][^"'`]*\d+m?s|animation\s*:\s*["'`][^"'`]*\d+m?s/.test(read(f))).map(rel);
    assert.deepEqual(hits, []);
  });

  test("彈出視窗不用 @keyframes（用可以中途反轉的 transition，UX-3）", () => {
    const dialogAnimations = decls.filter(([, prop, value]) => prop.startsWith("animation") && /dialog/.test(value));
    assert.deepEqual(dialogAnimations, []);
    const pages = read(join(SRC, "styles", "pages.css"));
    assert.doesNotMatch(pages, /\.dialog[^{]*\{[^}]*animation/);
    assert.match(pages, /@starting-style\s*\{\s*\.dialog\[open\]/);
  });
});

describe("減少動態（3.0.18 共通限制）", () => {
  const reduced = css
    .map((f) => read(f))
    .flatMap((text) => {
      const blocks: string[] = [];
      let i = text.indexOf("@media (prefers-reduced-motion: reduce)");
      while (i >= 0) {
        let depth = 0;
        let j = text.indexOf("{", i);
        const start = j;
        for (; j < text.length; j++) {
          if (text[j] === "{") depth++;
          if (text[j] === "}" && --depth === 0) break;
        }
        blocks.push(text.slice(start, j));
        i = text.indexOf("@media (prefers-reduced-motion: reduce)", j);
      }
      return blocks;
    })
    .join("\n");

  // 每一種有位移、縮放或晃動的動態，都要在減少動態時取消
  const moving = [
    ".button-primary",
    ".chip-button",
    ".segmented__option",
    ".dialog",
    ".notice",
    ".rolling__glyph",
    ".icon-swap__icon",
    ".segmented__bar--animate",
    ".clamp",
    ".expand",
    ".shake",
  ];
  for (const selector of moving) {
    test(`${selector} 在 prefers-reduced-motion: reduce 時有對應的規則`, () => {
      assert.ok(reduced.includes(selector), `減少動態的區塊中沒有 ${selector}`);
    });
  }

  test("晃動在減少動態時取消", () => {
    assert.match(reduced, /\.shake\s*\{\s*animation:\s*none;/);
  });

  test("滾動的數字在減少動態時改為原地淡入淡出", () => {
    assert.match(reduced, /\.rolling__glyph,\s*\.icon-swap__icon\s*\{\s*transition:\s*opacity var\(--dur-fade\) var\(--ease-color\);/);
  });
});

describe("按下與滑過（UX-1）", () => {
  const base = read(join(SRC, "design", "base.css"));

  test("按鈕、標籤篩選與分段切換按下時縮放", () => {
    const active = /:is\(([^)]*)\):active[^{]*\{\s*transform:\s*scale\(var\(--press-scale\)\);/.exec(base);
    assert.ok(active, "base.css 找不到按下時的縮放");
    for (const cls of [".button-primary", ".button-secondary", ".button-text", ".chip-button", ".segmented__option", ".notice__close"]) {
      assert.ok(active[1].includes(cls), `${cls} 沒有按下的縮放`);
    }
  });

  test("整列連結不縮放，改用淡底色", () => {
    const layout = read(join(SRC, "styles", "layout.css"));
    for (const cls of [".result", ".article", ".dept-link"]) {
      assert.doesNotMatch(base, new RegExp(`\\${cls}\\b[^{]*:active[^{]*\\{[^}]*scale`));
    }
    assert.match(layout, /\.result:hover,[\s\S]*?background-color:\s*var\(--tint\)/);
    assert.match(layout, /\.dept-link:active,?[\s\S]*?background-color:\s*var\(--tint-strong\)/);
  });
});
