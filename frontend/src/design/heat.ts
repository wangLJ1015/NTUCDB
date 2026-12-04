// 成績熱度分階（藍圖 3.0.15）。這個檔案不 import 其他模組，前端測試直接載入。

export type HeatLevel = 0 | 1 | 2 | 3 | 4 | 5;

/**
 * 比例在畫面上顯示到小數一位（decimal(5,2) 先四捨五入到一位）。
 * 分階也用這個值判斷，讓同一個顯示數字一定是同一階（例如 21.96 顯示為 22，屬第 5 階）。
 */
export function roundPct(pct: number): number {
  // 先以 12 位有效數字消去二進位誤差（17.55 * 10 = 175.49999…），再四捨五入
  return Math.round(Number((pct * 10).toPrecision(12))) / 10;
}

/**
 * 比例（%）對應的熱度階：≥22 第 5 階、18–21 第 4 階、14–17 第 3 階、
 * 10–13 第 2 階、5–9 第 1 階、<5 或沒有資料不上色（0）。
 * 以顯示值（roundPct）的下限判斷，例如 21.5 屬第 4 階。
 */
export function heatLevel(pct: number | null): HeatLevel {
  if (pct === null || Number.isNaN(pct)) return 0;
  const shown = roundPct(pct);
  if (shown >= 22) return 5;
  if (shown >= 18) return 4;
  if (shown >= 14) return 3;
  if (shown >= 10) return 2;
  if (shown >= 5) return 1;
  return 0;
}
