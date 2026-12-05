// 送出成功的確認區塊（藍圖 3.0.18 UX-4）：說明結果與下一步，不只是跳頁。
// 呼叫端把它放在一直存在的 aria-live 區域內（SubmitResult），出現時內容會被讀出；焦點移到標題。
import { useEffect, useRef, type ReactNode } from "react";

export function Confirmation({ title, children, actions }: { title: string; children: ReactNode; actions: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  return (
    <section className="confirmation" aria-labelledby="confirmation-title">
      <h2 id="confirmation-title" ref={heading} className="confirmation__title" tabIndex={-1}>
        {title}
      </h2>
      {children}
      <p className="row-actions">{actions}</p>
    </section>
  );
}

/** 一直存在的 aria-live 區域：送出成功後把確認區塊放進來 */
export function SubmitResult({ children }: { children: ReactNode }) {
  return <div aria-live="polite">{children}</div>;
}
