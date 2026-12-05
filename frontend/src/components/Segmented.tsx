// 分段切換（評價來源、找班次的方式）：原生單選鈕，選取底線以 transform 滑到新選項（藍圖 3.0.18 UX-3）。
// 第一次定位與鍵盤操作不播動畫（UI-10：頁面載入不播進場動畫、鍵盤操作不加動畫）。
import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";

interface SegmentedProps {
  name: string;
  labelledBy: string;
  options: readonly (readonly [value: string, label: string])[];
  value: string;
  onChange: (value: string) => void;
}

export function Segmented({ name, labelledBy, options, value, onChange }: SegmentedProps) {
  const group = useRef<HTMLDivElement>(null);
  const input = useRef<"pointer" | "keyboard">("pointer");
  const [bar, setBar] = useState<{ x: number; y: number; w: number; animate: boolean } | null>(null);

  useLayoutEffect(() => {
    const root = group.current;
    if (!root) return;
    let first = true;
    const place = () => {
      const checked = root.querySelector<HTMLElement>(".segmented__option:has(input:checked)");
      if (!checked) return setBar(null);
      setBar({
        x: checked.offsetLeft,
        y: checked.offsetTop + checked.offsetHeight,
        w: checked.offsetWidth,
        animate: !first && input.current === "pointer",
      });
      first = false;
    };
    place();
    // 寬度改變時（換行、轉向）重新定位，不播動畫
    const observer = new ResizeObserver(() => {
      first = true;
      place();
    });
    observer.observe(root);
    return () => observer.disconnect();
  }, []);

  // 選項改變後重新定位
  useLayoutEffect(() => {
    const root = group.current;
    const checked = root?.querySelector<HTMLElement>(".segmented__option:has(input:checked)");
    if (!checked) return;
    setBar((prev) => ({
      x: checked.offsetLeft,
      y: checked.offsetTop + checked.offsetHeight,
      w: checked.offsetWidth,
      animate: prev !== null && input.current === "pointer",
    }));
  }, [value]);

  const style =
    bar &&
    ({
      "--seg-x": `${bar.x}px`,
      "--seg-y": `${bar.y}px`,
      "--seg-w": bar.w,
    } as CSSProperties);

  return (
    <div
      ref={group}
      className="segmented"
      role="radiogroup"
      aria-labelledby={labelledBy}
    >
      {options.map(([v, label]) => (
        <label key={v} className="segmented__option" onPointerDown={() => (input.current = "pointer")}>
          <input type="radio" name={name} checked={value === v} onChange={() => onChange(v)} onKeyDown={() => (input.current = "keyboard")} />
          <span>{label}</span>
        </label>
      ))}
      {bar && <span className={bar.animate ? "segmented__bar segmented__bar--animate" : "segmented__bar"} style={style ?? undefined} aria-hidden="true" />}
    </div>
  );
}
