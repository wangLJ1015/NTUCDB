// 長文收合（UI-13）：超過指定行數時以 line-clamp 收合，並提供「展開」按鈕。
// 行數可依寬度不同：mobileLines 用在手機寬度，desktopLines 用在 900px 以上（0 表示不收合）。
// 展開與收合以 grid-template-rows 從收合高度到 1fr（藍圖 3.0.18 UX-3）：
// 展開時先拿掉 line-clamp 再長高；收合時先縮回收合高度，動畫結束後才加回 line-clamp（省略號）。
import { useId, useLayoutEffect, useRef, useState, type CSSProperties, type ElementType, type ReactNode } from "react";

interface ClampTextProps {
  children: ReactNode;
  mobileLines: number;
  desktopLines: number;
  as?: ElementType;
  className?: string;
  /** 按鈕文字，例如「展開」或「展開全文」 */
  moreLabel?: string;
}

/** 減少動態時沒有展開動畫，也不會觸發 transitionend */
function reducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function ClampText({ children, mobileLines, desktopLines, as: Tag = "p", className, moreLabel = "展開" }: ClampTextProps) {
  const id = useId();
  const ref = useRef<HTMLElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  /** 套用 line-clamp：收合且動畫已結束 */
  const [clamped, setClamped] = useState(true);
  /**
   * 只有使用者按下展開或收合時才加上 transition（P8-r3 建議 2）：掛上時第一次量測、
   * 寬度改變後重新量測都直接套用，不會從 0 長到收合高度（UI-10 頁面載入不播進場動畫）
   */
  const [animating, setAnimating] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  const [collapsedHeight, setCollapsedHeight] = useState<number | null>(null);

  // 只在套用 line-clamp 時量測，寬度改變（轉向、縮放）時重新判斷。
  // 收合高度由行數乘行高算出，不讀元素目前的高度：元素的高度受 grid 列高限制，讀它會循環（列高 0 → 量到 0）
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !clamped) return;
    const measure = () => {
      const cs = getComputedStyle(el);
      const lines = Number(cs.getPropertyValue("-webkit-line-clamp"));
      const lineHeight = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.5;
      const padding = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
      const full = el.scrollHeight;
      const clampedHeight = lines > 0 ? Math.min(full, Math.ceil(lines * lineHeight + padding)) : full;
      setOverflowing(full > clampedHeight + 1);
      // 收合高度含上下邊界，讓 grid 的列高與收合時的版面一致
      setCollapsedHeight(clampedHeight + parseFloat(cs.marginTop) + parseFloat(cs.marginBottom));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [clamped, children]);

  const toggle = () => {
    const animate = !reducedMotion();
    setAnimating(animate);
    if (!expanded) {
      setClamped(false);
      setExpanded(true);
      return;
    }
    setExpanded(false);
    if (!animate) setClamped(true);
  };

  const style = {
    "--clamp-mobile": mobileLines > 0 ? mobileLines : "none",
    "--clamp-desktop": desktopLines > 0 ? desktopLines : "none",
    ...(collapsedHeight !== null ? { "--collapsed-height": `${collapsedHeight}px` } : {}),
  } as CSSProperties;

  return (
    <>
      <div
        ref={wrapper}
        className={`clamp${collapsedHeight !== null ? " clamp--measured" : ""}${expanded ? " clamp--open" : ""}${animating ? " clamp--animate" : ""}`}
        style={style}
        onTransitionEnd={(e) => {
          if (e.target !== wrapper.current || e.propertyName !== "grid-template-rows") return;
          setAnimating(false);
          if (!expanded) setClamped(true);
        }}
      >
        <Tag id={id} ref={ref} className={`clamp__text${clamped ? " clamp__text--clamped" : ""}${className ? ` ${className}` : ""}`}>
          {children}
        </Tag>
      </div>
      {(overflowing || expanded) && (
        <button type="button" className="button-text clamp__toggle" aria-expanded={expanded} aria-controls={id} onClick={toggle}>
          {expanded ? "收合" : moreLabel}
        </button>
      )}
    </>
  );
}

/**
 * 展開與收合的區塊（UX-3）：grid-template-rows 從 0fr 到 1fr。收合時內容設為 inert，
 * 不能取得焦點、也不會被螢幕閱讀器讀到。
 */
export function Expand({ open, id, children, className }: { open: boolean; id?: string; children: ReactNode; className?: string }) {
  return (
    <div id={id} className={`expand${open ? " expand--open" : ""}${className ? ` ${className}` : ""}`} inert={!open}>
      <div className="expand__inner">{children}</div>
    </div>
  );
}
