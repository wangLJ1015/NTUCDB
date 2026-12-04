// 長文收合（UI-13）：超過指定行數時以 line-clamp 收合，並提供「展開」按鈕。
// 行數可依寬度不同：mobileLines 用在手機寬度，desktopLines 用在 900px 以上（0 表示不收合）。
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

export function ClampText({ children, mobileLines, desktopLines, as: Tag = "p", className, moreLabel = "展開" }: ClampTextProps) {
  const id = useId();
  const ref = useRef<HTMLElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [overflowing, setOverflowing] = useState(false);

  // 只在收合狀態量測，寬度改變（轉向、縮放）時重新判斷
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || expanded) return;
    const measure = () => setOverflowing(el.scrollHeight > el.clientHeight + 1);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [expanded, children]);

  const style = {
    "--clamp-mobile": mobileLines > 0 ? mobileLines : "none",
    "--clamp-desktop": desktopLines > 0 ? desktopLines : "none",
  } as CSSProperties;

  return (
    <>
      <Tag
        id={id}
        ref={ref}
        className={`clamp${expanded ? "" : " clamp--collapsed"}${className ? ` ${className}` : ""}`}
        style={style}
      >
        {children}
      </Tag>
      {(overflowing || expanded) && (
        <button type="button" className="button-text clamp__toggle" aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded((v) => !v)}>
          {expanded ? "收合" : moreLabel}
        </button>
      )}
    </>
  );
}
