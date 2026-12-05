// 日期一律以台北時間（Asia/Taipei）界定與顯示（藍圖 3.0.14 UI-12；query_catalog 的期間參數也以台北時間界定）。
// 這個模組不依賴其他模組，讓 node 的單元測試可以直接載入；元件經由 lib/format.ts 使用。

const TIME_ZONE = "Asia/Taipei";
const DAY_MS = 86_400_000;

const dateFormat = new Intl.DateTimeFormat("zh-TW", {
  year: "numeric",
  month: "numeric",
  day: "numeric",
  timeZone: TIME_ZONE,
});

/** 年月日，依台北時間：後端以 UTC 回傳的時間（例如台北週一 00:00 = 前一天 16:00Z）仍顯示台北的日期 */
export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

const partsFormat = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: TIME_ZONE,
});

/**
 * 日期輸入框（<input type="date">）用的值：台北時間的日期加上 offsetDays 天。
 * 不用 toISOString()：那是 UTC 日期，台北 00:00～08:00 時會早一天。台北沒有日光節約時間，一天固定 24 小時。
 */
export function taipeiDateInput(now: Date, offsetDays = 0): string {
  const parts = partsFormat.formatToParts(new Date(now.getTime() + offsetDays * DAY_MS));
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}
