// 成績熱度分階（藍圖 3.0.15）。這個檔案不 import 其他模組，前端測試直接載入。

export type HeatLevel = 0 | 1 | 2 | 3 | 4 | 5;

/**
 * 比例（%）對應的熱度階：≥22 第 5 階、18–21 第 4 階、14–17 第 3 階、
 * 10–13 第 2 階、5–9 第 1 階、<5 或沒有資料不上色（0）。
 * 比例是 decimal(5,2)，以下限判斷，例如 21.5 屬第 4 階。
 */
export function heatLevel(pct: number | null): HeatLevel {
  if (pct === null || Number.isNaN(pct)) return 0;
  if (pct >= 22) return 5;
  if (pct >= 18) return 4;
  if (pct >= 14) return 3;
  if (pct >= 10) return 2;
  if (pct >= 5) return 1;
  return 0;
}
