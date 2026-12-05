// 帳冊風格的共用元件：平均與四項分數、狀態標示、查詢未完成提示。
// 樣式在 components.css，只用 design/tokens.css 的變數。
import type { ReactNode } from "react";

import type { ScoreAverages } from "../api/types";
import { formatScore } from "../lib/format";
import { dotCount, isHighScore } from "../lib/pct";

const SCORE_LABELS = [
  ["quality", "品質"],
  ["coolness", "涼度"],
  ["sweetness", "甜度"],
  ["substance", "扎實度"],
] as const;

/** 五顆點，點數為分數四捨五入；只是裝飾（aria-hidden），分數本身另以數字呈現 */
function Dots({ score }: { score: number | null }) {
  const on = dotCount(score);
  return (
    <span className="dots" aria-hidden="true">
      {[0, 1, 2, 3, 4].map((i) => (
        <i key={i} className={i < on ? "dots__dot dots__dot--on" : "dots__dot"} />
      ))}
    </span>
  );
}

/**
 * 平均分數與四項分數（3.0.16）：「平均」小字加分數大字；四項分數各有標籤、數字與五顆點，
 * ≥4.3 的項目用強調色。size 決定數字的字級：page 用在課程頁、row 用在搜尋結果。
 */
export function ScoreBoard({ avg, size }: { avg: ScoreAverages; size: "page" | "row" }) {
  if (avg.avg_score === null) {
    return (
      <div className={`scoreboard scoreboard--${size} scoreboard--empty`}>
        <p className="avg-figure">
          <span className="avg-figure__value num">—</span>
          <span className="avg-figure__label">尚無評價</span>
        </p>
      </div>
    );
  }
  return (
    <div className={`scoreboard scoreboard--${size}`}>
      <p className="avg-figure">
        <span className="avg-figure__label">平均</span>
        <span className="avg-figure__value num">{formatScore(avg.avg_score)}</span>
      </p>
      <dl className="four-scores">
        {SCORE_LABELS.map(([key, label]) => {
          const value = avg[key];
          return (
            <div key={key} className={isHighScore(value) ? "four-scores__item four-scores__item--high" : "four-scores__item"}>
              <dt>{label}</dt>
              <dd>
                <span className="four-scores__value num">{formatScore(value)}</span>
                <Dots score={value} />
              </dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

/** 狀態標示：一律是文字（UI-4）；外框表示這是標示，不用強調色（accent 只留給分數，3.0.16） */
export function Flag({ children }: { children: ReactNode }) {
  return <span className="flag">{children}</span>;
}

/** 查詢未完成（501）時以區塊為單位顯示（pages.md 4.1） */
/** name：以名稱說明等待的查詢（後臺分析頁不顯示代號，3.0.19 P8-5）；沒有時顯示查詢代號 */
export function QueryPending({ queryId, name }: { queryId: string; name?: string }) {
  return (
    <div className="query-pending" role="status">
      <p>
        {name ? (
          <>此區塊等待「{name}」的查詢完成</>
        ) : (
          <>
            此區塊等待查詢 <span className="mono">{queryId}</span> 完成
          </>
        )}
      </p>
      <p className="caption">負責的組員完成查詢後就會顯示；同一頁的其他區塊不受影響。</p>
    </div>
  );
}
