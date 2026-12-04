// 成績比例與分數的取整。這個檔案不 import 其他模組，前端測試直接載入。

/**
 * 比例在畫面上顯示到小數一位（decimal(5,2) 先四捨五入到一位）。
 * 「A 以上」「及格」也以各格的顯示值計算，讓畫面上的數字彼此一致。
 */
export function roundPct(pct: number): number {
  // 先以 12 位有效數字消去二進位誤差（17.55 * 10 = 175.49999…），再四捨五入
  return Math.round(Number((pct * 10).toPrecision(12))) / 10;
}

/** A 以上 = A+、A、A- 合計；任一項沒有提供時為 null（3.0.16） */
export function aOrAbove(aPlus: number | null, a: number | null, aMinus: number | null): number | null {
  if (aPlus === null || a === null || aMinus === null) return null;
  return roundPct(roundPct(aPlus) + roundPct(a) + roundPct(aMinus));
}

/** 及格 = 100% 減去 F；F 沒有提供時為 null（3.0.16） */
export function passRate(f: number | null): number | null {
  return f === null ? null : roundPct(100 - roundPct(f));
}

/** 四項分數中 ≥4.3 的項目用強調色；以顯示值（一位小數）判斷（3.0.16） */
export const HIGH_SCORE = 4.3;

export function isHighScore(score: number | null): boolean {
  return score !== null && roundPct(score) >= HIGH_SCORE;
}

/** 分數旁的點數：分數四捨五入，0～5（點只是裝飾） */
export function dotCount(score: number | null): number {
  if (score === null) return 0;
  return Math.min(5, Math.max(0, Math.round(roundPct(score))));
}
