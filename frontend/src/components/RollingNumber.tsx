// 讚數的滾動數字（藍圖 3.0.18 UX-2）：只滾動有變的位數，數字變大時往上、變小時往下。
// 每一位是一格：留在畫面上的字元在一般流中撐出寬度，離開的字元疊在同一格上淡出；
// 進場用 @starting-style 的 transition，所以再次改變時會從目前的位置反轉，不必等動畫結束。
// 動畫中的數字 aria-hidden，完整數字另外提供給螢幕閱讀器。
import { useState } from "react";

import { formatInt } from "../lib/format";

type Dir = "up" | "down";
interface Glyph {
  id: number;
  ch: string;
  /** 已離開：往哪個方向滑出 */
  out: Dir | null;
  /** 數字改變後新加入的字元從哪個方向進場；第一次顯示的字元沒有進場動畫 */
  from: Dir | null;
}
/** 由右往左的每一格 */
type Cells = Glyph[][];

let nextId = 1;

function initial(text: string): Cells {
  return [...text].reverse().map((ch) => [{ id: nextId++, ch, out: null, from: null }]);
}

function advance(cells: Cells, text: string, dir: Dir): Cells {
  const chars = [...text].reverse();
  const length = Math.max(chars.length, cells.length);
  const next: Cells = [];
  for (let i = 0; i < length; i++) {
    const cell = cells[i] ?? [];
    const target = chars[i];
    const current = cell.find((g) => g.out === null);
    if (current && current.ch === target) {
      next.push(cell);
      continue;
    }
    let glyphs = cell.map((g) => (g === current ? { ...g, out: dir } : g));
    if (target !== undefined) {
      // 同一個字元還在離開途中時直接把它叫回來，動畫從目前的位置反轉
      const leaving = glyphs.find((g) => g.out !== null && g.ch === target);
      glyphs = leaving
        ? glyphs.map((g) => (g === leaving ? { ...g, out: null } : g))
        : [...glyphs, { id: nextId++, ch: target, out: null, from: dir }];
    }
    next.push(glyphs);
  }
  return next;
}

export function RollingNumber({ value }: { value: number }) {
  const text = formatInt(value);
  const [state, setState] = useState(() => ({ value, cells: initial(text) }));
  // 值改變時在渲染中更新狀態（React 建議的「依 props 調整 state」寫法）
  if (state.value !== value) {
    setState({ value, cells: advance(state.cells, text, value > state.value ? "up" : "down") });
  }

  const remove = (cellIndex: number, id: number) =>
    setState((s) => ({
      ...s,
      cells: s.cells
        .map((cell, i) => (i === cellIndex ? cell.filter((g) => g.id !== id || g.out === null) : cell))
        // 最左邊（陣列尾端）已經空掉的格子移除
        .filter((cell, i, all) => cell.length > 0 || all.slice(i + 1).some((c) => c.length > 0)),
    }));

  return (
    <span className="rolling">
      <span className="rolling__digits" aria-hidden="true">
        {state.cells
          .map((cell, i) => (
            <span key={i} className="rolling__cell">
              {cell.map((g) => (
                <span
                  key={g.id}
                  className={g.out ? "rolling__glyph rolling__glyph--out" : "rolling__glyph"}
                  data-out={g.out ?? undefined}
                  data-from={g.from ?? undefined}
                  onTransitionEnd={(e) => {
                    if (e.propertyName === "opacity" && g.out) remove(i, g.id);
                  }}
                >
                  {g.ch}
                </span>
              ))}
            </span>
          ))
          .reverse()}
      </span>
      <span className="visually-hidden">{text}</span>
    </span>
  );
}

/** 兩個圖示疊在同一格，以縮放與模糊交替（UX-2）；裝飾用，aria-hidden */
export function IconSwap({ on, onIcon, offIcon }: { on: boolean; onIcon: string; offIcon: string }) {
  return (
    <span className="icon-swap" aria-hidden="true">
      <span className="icon-swap__icon" data-shown={!on}>
        {offIcon}
      </span>
      <span className="icon-swap__icon" data-shown={on}>
        {onIcon}
      </span>
    </span>
  );
}

/** 兩段文字疊在同一格，寬度取較寬者，切換時旁邊的元素不移動 */
export function SwapLabel({ on, onText, offText }: { on: boolean; onText: string; offText: string }) {
  return (
    <span className="swap-label">
      <span className="swap-label__text" data-shown={!on}>
        {offText}
      </span>
      <span className="swap-label__text" data-shown={on}>
        {onText}
      </span>
    </span>
  );
}
