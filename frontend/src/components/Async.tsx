// 讀取區塊的共用外框（藍圖 3.0.14 UI-8、pages.md 4.1、4.2）：
// - 讀取超過 300ms 才顯示「讀取中」，超過 1 秒改用和結果同尺寸的骨架；骨架從一開始就佔位，載入後版面不跳動。
// - 501 以區塊為單位顯示 QueryPending；404 顯示找不到；其他錯誤顯示在區塊內並可重試。
// - 換篩選、排序或分頁時保留上一份結果（keepPreviousData），讀取超過 300ms 才把舊結果淡化，
//   新結果淡入取代；讀取提示與骨架只用在區塊第一次載入（藍圖 3.0.18 UX-3）。
import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { errorText, isApiError } from "../api/errors";
import { QueryPending } from "./ledger";

/** 掛上後經過的階段：300ms 內 wait、300ms～1 秒 text、之後 skeleton。讀取結束時元件卸載，階段自然歸零 */
export function useDelayedPhase(): "wait" | "text" | "skeleton" {
  const [phase, setPhase] = useState<"wait" | "text" | "skeleton">("wait");
  useEffect(() => {
    const t1 = window.setTimeout(() => setPhase("text"), 300);
    const t2 = window.setTimeout(() => setPhase("skeleton"), 1000);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, []);
  return phase;
}

/** 骨架：幾條灰色長條，高度與結果相近 */
export function Skeleton({ lines = 3, height }: { lines?: number; height?: string }) {
  return (
    <div className="skeleton" style={height ? { minHeight: height } : undefined} aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="skeleton__line" />
      ))}
    </div>
  );
}

export function Loading({ skeleton }: { skeleton: ReactNode }) {
  const phase = useDelayedPhase();
  return (
    <div className={`loading loading--${phase}`} aria-busy="true">
      {phase === "text" && (
        <p className="loading__text caption" role="status">
          讀取中…
        </p>
      )}
      {phase === "skeleton" && <span className="visually-hidden" role="status">讀取中</span>}
      <div className="loading__skeleton">{skeleton}</div>
    </div>
  );
}

/** pendingName：501 時以這個名稱說明等待的查詢，不顯示查詢代號（後臺分析頁，3.0.19 P8-5） */
export function BlockError({ error, onRetry, pendingName }: { error: unknown; onRetry?: () => void; pendingName?: string }) {
  if (isApiError(error) && error.status === 501) return <QueryPending queryId={error.queryId ?? "?"} name={pendingName} />;
  return (
    <div className="block-error" role="alert">
      <p>{errorText(error)}</p>
      {onRetry && (!isApiError(error) || error.status >= 500) && (
        <button type="button" className="button-text" onClick={onRetry}>
          重試
        </button>
      )}
    </div>
  );
}

interface AsyncProps<T> {
  query: UseQueryResult<T>;
  skeleton?: ReactNode;
  /** 501 時顯示的查詢名稱（不顯示代號） */
  pendingName?: string;
  children: (data: T) => ReactNode;
}

export function Async<T>({ query, skeleton = <Skeleton />, pendingName, children }: AsyncProps<T>) {
  if (query.isPending) return <Loading skeleton={skeleton} />;
  if (query.isError) return <BlockError error={query.error} onRetry={() => void query.refetch()} pendingName={pendingName} />;
  return <Refresh stale={query.isPlaceholderData}>{children(query.data)}</Refresh>;
}

/**
 * 顯示中的是上一份結果（stale）時，經過 --delay-busy 後淡化；新結果到達時從淡化的狀態淡入。
 * 300ms 內就讀到的結果直接替換，不閃爍。
 */
export function Refresh({ stale, children }: { stale: boolean; children: ReactNode }) {
  return (
    <div className={stale ? "refresh refresh--stale" : "refresh"} aria-busy={stale || undefined}>
      {children}
    </div>
  );
}
