// 成績比例與分數的取整。這個檔案不 import 其他模組，前端測試直接載入。
// 畫面上顯示的數字、4.3 的門檻、點數都用這裡的同一種取整方式（藍圖 3.0.16 12/4 補記）。

/** 先以 12 位有效數字消去二進位誤差（例如 1.45 * 10 = 14.499999…），再四捨五入到整數 */
function roundHalfUp(value: number): number {
  return Math.round(Number(value.toPrecision(12)));
}

/**
 * 成績比例在畫面上只顯示到整數（decimal(5,2) 四捨五入）。
 * 「A 以上」「及格」以各格顯示的整數計算，畫面上的數字可以直接加總核對。
 */
export function roundPct(pct: number): number {
  return roundHalfUp(pct);
}

/** A 以上 = A+、A、A- 顯示值的合計；任一項沒有提供時為 null（3.0.16） */
export function aOrAbove(aPlus: number | null, a: number | null, aMinus: number | null): number | null {
  if (aPlus === null || a === null || aMinus === null) return null;
  return roundPct(aPlus) + roundPct(a) + roundPct(aMinus);
}

/** 及格 = 100% 減去 F 的顯示值；F 沒有提供時為 null（3.0.16） */
export function passRate(f: number | null): number | null {
  return f === null ? null : 100 - roundPct(f);
}

/** 四項分數與平均的顯示值：四捨五入到一位小數 */
export function roundScore(score: number): number {
  return roundHalfUp(score * 10) / 10;
}

/** 四項分數中 ≥4.3 的項目用強調色；以顯示值判斷（3.0.16 12/4 補記） */
export const HIGH_SCORE = 4.3;

export function isHighScore(score: number | null): boolean {
  return score !== null && roundScore(score) >= HIGH_SCORE;
}

/** 分數旁的點數：顯示值四捨五入到整數，0～5（點只是裝飾） */
export function dotCount(score: number | null): number {
  if (score === null) return 0;
  return Math.min(5, Math.max(0, roundHalfUp(roundScore(score))));
}
