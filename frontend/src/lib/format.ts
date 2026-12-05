// 數字與日期一律以 Intl 依 zh-TW 格式化（藍圖 3.0.14 UI-12），不在元件中寫死格式。
import type { AcademicTerm, Instructor } from "../api/types";
import { roundPct, roundScore } from "./pct";

const scoreFormat = new Intl.NumberFormat("zh-TW", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const integerFormat = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 0 });
const pctFormat = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 0 });
const monthDayFormat = new Intl.DateTimeFormat("zh-TW", {
  month: "numeric",
  day: "numeric",
  timeZone: "Asia/Taipei",
});
const dateFormat = new Intl.DateTimeFormat("zh-TW", {
  year: "numeric",
  month: "numeric",
  day: "numeric",
  timeZone: "Asia/Taipei",
});

/** 平均分數：一位小數（與 lib/pct.ts 的 roundScore 同一種取整）；沒有評價時顯示「—」 */
export function formatScore(value: number | null): string {
  return value === null ? "—" : scoreFormat.format(roundScore(value));
}

/** 整數（人數、篇數） */
export function formatInt(value: number): string {
  return integerFormat.format(value);
}

/** 成績比例：整數（與 lib/pct.ts 的 roundPct 同一種取整，3.0.16 12/4 補記） */
export function formatPct(value: number): string {
  return pctFormat.format(roundPct(value));
}

/** 摘要更新時間這類「月/日」 */
export function formatMonthDay(iso: string): string {
  return monthDayFormat.format(new Date(iso));
}

export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

/** 學年與學期，例如 113-1；暑期寫成 113-暑 */
export function formatTerm(t: AcademicTerm): string {
  return `${t.academic_year}-${t.term === 3 ? "暑" : t.term}`;
}

export function formatInstructors(list: Instructor[]): string {
  return list.length === 0 ? "教師未定" : list.map((i) => i.instructor_name).join("、");
}

const dateTimeFormat = new Intl.DateTimeFormat("zh-TW", {
  year: "numeric",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "Asia/Taipei",
});
const decimalFormat = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 2 });
const ratioFormat = new Intl.NumberFormat("zh-TW", { style: "percent", maximumFractionDigits: 1 });

export function formatDateTime(iso: string): string {
  return dateTimeFormat.format(new Date(iso));
}

/** 一般小數（分析報表、差距），最多兩位 */
export function formatDecimal(value: number): string {
  return decimalFormat.format(value);
}

/** 0～1 的比例顯示成百分比 */
export function formatRatio(value: number): string {
  return ratioFormat.format(value);
}

/** 班別：單班課程的 class_code 是 null，不顯示班別（P7-r3 建議 3） */
export function formatClass(classCode: string | null): string {
  return classCode ? `第 ${classCode} 班` : "";
}

/** 班次的一行說明，例如「113-1 第 01 班・陳怡安」；單班時省略班別 */
export function formatOffering(o: { academic_year: number; term: 1 | 2 | 3; class_code: string | null; instructors: Instructor[] }): string {
  return [formatTerm(o), formatClass(o.class_code), formatInstructors(o.instructors)].filter(Boolean).join(" ");
}

export const TERM_LABEL: Record<1 | 2 | 3, string> = { 1: "上學期", 2: "下學期", 3: "暑期" };
