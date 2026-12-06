// 讚數的滾動數字（藍圖 3.0.18 UX-2）：只滾動有變的位數，數字變大時往上、變小時往下。
// 每一位是一格：留在畫面上的字元在一般流中撐出寬度，離開的字元疊在同一格上淡出；
// 進場用 @starting-style 的 transition，所以再次改變時會從目前的位置反轉，不必等動畫結束。
// 動畫中的數字 aria-hidden，完整數字另外提供給螢幕閱讀器。
import { useEffect, useRef, useState } from "react";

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

/** 移除已離開的字元（叫回來的字元 out 為 null，不受影響） */
function dropLeaving(cells: Cells, ids: ReadonlySet<number>): Cells {
  return (
    cells
      .map((cell) => cell.filter((g) => !ids.has(g.id) || g.out === null))
      // 最左邊（陣列尾端）已經空掉的格子移除
      .filter((cell, i, all) => cell.length > 0 || all.slice(i + 1).some((c) => c.length > 0))
  );
}

export function RollingNumber({ value }: { value: number }) {
  const text = formatInt(value);
  const [state, setState] = useState(() => ({ value, cells: initial(text) }));
  // 值改變時在渲染中更新狀態（React 建議的「依 props 調整 state」寫法）
  if (state.value !== value) {
    setState({ value, cells: advance(state.cells, text, value > state.value ? "up" : "down") });
  }

  const settle = (el: HTMLElement, property: string, g: Glyph) => {
    if (!g.out) return;
    const done =
      typeof el.getAnimations === "function" ? el.getAnimations().length === 0 : property === "opacity";
    if (done) setState((s) => ({ ...s, cells: dropLeaving(s.cells, new Set([g.id])) }));
  };

  // 離開的字元在所有 transition 都結束後移除。字元還沒畫出來，或進場的透明度還是 0 就被標成離開時，
  // 透明度沒有變化，不會有透明度的 transition（位移的 transition 可能還在進行），只等透明度的
  // transitionend 會讓字元一直疊在格子裡（接上真實後端後，連續收到同步事件時出現，P9）。
  // 所以每次更新後、以及任一個 transition 結束或取消時，都檢查離開的字元是否還有進行中的動畫。
  const root = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const leaving = [...(root.current?.querySelectorAll<HTMLElement>(".rolling__glyph--out") ?? [])];
    const idle = leaving.filter((el) => typeof el.getAnimations === "function" && el.getAnimations().length === 0);
    if (idle.length === 0) return;
    const ids = new Set(idle.map((el) => Number(el.dataset.id)));
    setState((s) => ({ ...s, cells: dropLeaving(s.cells, ids) }));
  }, [state.cells]);

  return (
    <span className="rolling" ref={root}>
      <span className="rolling__digits" aria-hidden="true">
        {state.cells
          .map((cell, i) => (
            <span key={i} className="rolling__cell">
              {cell.map((g) => (
                <span
                  key={g.id}
                  className={g.out ? "rolling__glyph rolling__glyph--out" : "rolling__glyph"}
                  data-id={g.id}
                  data-out={g.out ?? undefined}
                  data-from={g.from ?? undefined}
                  onTransitionEnd={(e) => settle(e.currentTarget, e.propertyName, g)}
                  onTransitionCancel={(e) => settle(e.currentTarget, e.propertyName, g)}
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
