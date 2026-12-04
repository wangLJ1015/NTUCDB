// 讀取 src/design/tokens.css 的 :root 變數並解析別名，供測試使用。
import { readFileSync } from "node:fs";
import { join } from "node:path";

export const SRC = join(import.meta.dirname, "..", "src");
export const TOKENS_CSS = join(SRC, "design", "tokens.css");

/** 只讀第一個 :root 區塊（不含 @media 內的覆寫） */
export function readRootTokens(css = readFileSync(TOKENS_CSS, "utf8")): Map<string, string> {
  const noComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const match = /^:root\s*\{([\s\S]*?)\n\}/m.exec(noComments);
  if (!match) throw new Error("tokens.css 找不到 :root 區塊");
  const tokens = new Map<string, string>();
  for (const decl of match[1].split(";")) {
    const m = /^\s*(--[\w-]+)\s*:\s*([\s\S]+?)\s*$/.exec(decl);
    if (m) tokens.set(m[1], m[2]);
  }
  return tokens;
}

/** 把 var(--x) 別名解析成最終值 */
export function resolve(tokens: Map<string, string>, name: string): string {
  let value = tokens.get(name);
  for (let depth = 0; value !== undefined && depth < 10; depth++) {
    const alias = /^var\((--[\w-]+)\)$/.exec(value);
    if (!alias) return value;
    value = tokens.get(alias[1]);
  }
  throw new Error(`token ${name} 無法解析`);
}

function channel(v: number): number {
  const s = v / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

export function luminance(hex: string): number {
  const m = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!m) throw new Error(`不是六位數色碼：${hex}`);
  const n = parseInt(m[1], 16);
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

/** WCAG 2 對比度 */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
