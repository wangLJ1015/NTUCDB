// 帳冊風格的共用元件：點線引導、印章、狀態標示、查詢未完成提示。
// 樣式在 components.css，只用 design/tokens.css 的變數。
import type { ReactNode } from "react";

import type { ScoreAverages } from "../api/types";
import { formatScore } from "../lib/format";

/** 「標籤……值」的點線引導列表 */
export function Leaders({ children, className }: { children: ReactNode; className?: string }) {
  return <dl className={className ? `leaders ${className}` : "leaders"}>{children}</dl>;
}

export function Leader({ label, children, emphasis }: { label: ReactNode; children: ReactNode; emphasis?: boolean }) {
  return (
    <div className={emphasis ? "leader leader--emphasis" : "leader"}>
      <dt>{label}</dt>
      <span className="leader__dots" aria-hidden="true" />
      <dd>{children}</dd>
    </div>
  );
}

const SCORE_LABELS = [
  ["quality", "品質"],
  ["coolness", "涼度"],
  ["sweetness", "甜度"],
  ["substance", "扎實度"],
] as const;

/** 四項分數；最高的一項用強調色，並以文字「最高」標示（UI-4：不只靠顏色） */
export function ScoreLeaders({ avg, className }: { avg: ScoreAverages; className?: string }) {
  const values = SCORE_LABELS.map(([key]) => avg[key]).filter((v): v is number => v !== null);
  const top = values.length > 0 ? Math.max(...values) : null;
  return (
    <Leaders className={className}>
      {SCORE_LABELS.map(([key, label]) => {
        const value = avg[key];
        const isTop = top !== null && value === top;
        return (
          <Leader key={key} label={label} emphasis={isTop}>
            <span className="score num">{formatScore(value)}</span>
            {isTop && <span className="score__tag">最高</span>}
          </Leader>
        );
      })}
    </Leaders>
  );
}

/** 圓形雙框的平均分數印章 */
export function Seal({ value, size = "page" }: { value: number | null; size?: "page" | "row" }) {
  return (
    <div className={`seal seal--${size}`}>
      <span className="seal__label">平均</span>
      <span className="seal__value num">{formatScore(value)}</span>
    </div>
  );
}

/** 狀態標示：一律是文字，必要時加符號（UI-4） */
export function Flag({ children, tone = "accent" }: { children: ReactNode; tone?: "accent" | "mute" }) {
  return <span className={`flag flag--${tone}`}>{children}</span>;
}

/** 查詢未完成（501）時以區塊為單位顯示（pages.md 4.1） */
export function QueryPending({ queryId }: { queryId: string }) {
  return (
    <div className="query-pending" role="status">
      <p>
        此區塊等待查詢 <span className="mono">{queryId}</span> 完成
      </p>
      <p className="caption">負責的組員完成查詢後就會顯示；同一頁的其他區塊不受影響。</p>
    </div>
  );
}
