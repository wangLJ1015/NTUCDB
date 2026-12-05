// 目前學期：與後端共用 .env 的 CURRENT_ACADEMIC_YEAR、CURRENT_TERM（api_spec 1.1）。
// 模擬資料模式用模擬資料的學期；兩者都沒有時依日期推算（8 月到隔年 1 月為上學期）。
import { USE_MOCK } from "../api/client";
import type { AcademicTerm, Term } from "../api/types";

const MOCK_TERM: AcademicTerm = { academic_year: 114, term: 1 };

export function currentTerm(today = new Date()): AcademicTerm {
  if (USE_MOCK) return MOCK_TERM;
  const year = Number(import.meta.env.CURRENT_ACADEMIC_YEAR);
  const term = Number(import.meta.env.CURRENT_TERM);
  if (year > 0 && (term === 1 || term === 2 || term === 3)) return { academic_year: year, term };
  const month = today.getMonth() + 1;
  const roc = today.getFullYear() - 1911;
  if (month >= 8) return { academic_year: roc, term: 1 };
  if (month === 1) return { academic_year: roc - 1, term: 1 };
  return { academic_year: roc - 1, term: 2 as Term };
}

/** 從目前學期往前的幾個學期（選單用），新到舊，不含暑期 */
export function recentTerms(count = 8): AcademicTerm[] {
  const result: AcademicTerm[] = [];
  let t = currentTerm();
  if (t.term === 3) t = { academic_year: t.academic_year, term: 2 };
  for (let i = 0; i < count; i++) {
    result.push(t);
    t = t.term === 1 ? { academic_year: t.academic_year - 1, term: 2 } : { academic_year: t.academic_year, term: 1 };
  }
  return result;
}

export function sameTerm(a: AcademicTerm, b: AcademicTerm): boolean {
  return a.academic_year === b.academic_year && a.term === b.term;
}
