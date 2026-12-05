// 錯誤的顯示文字，依 docs/spec/pages.md 4.2。元件以 errorText 取得訊息，欄位錯誤以 fieldErrors 取得。
import { ApiError } from "./client";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "帳號或密碼錯誤",
  account_suspended: "帳號已停權",
  forbidden: "沒有權限進行這個操作",
  self_review: "不能審核自己的評價或投稿的成績",
  not_found: "找不到這筆資料，可能已被刪除或尚未公開",
  stale_version: "內容已被修改，請重新載入後再試",
  state_conflict: "狀態已改變（可能已被其他人處理）",
  duplicate: "已被使用或已存在",
  merge_cycle: "整併會形成循環，請確認目標課程",
  term_conflict: "兩門課在同一學期都有開課，不能整併",
  name_conflict: "這門課在該學期已有課名",
  concurrent_conflict: "系統忙碌，請再試一次",
  validation_error: "有欄位需要修正",
  too_many_attempts: "登入失敗次數過多，請稍後再試",
  unauthenticated: "請先登入",
};

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

export function isPending501(error: unknown): error is ApiError {
  return isApiError(error) && error.status === 501;
}

/** 整段訊息；欄位錯誤另以 fieldErrors 顯示在欄位旁 */
export function errorText(error: unknown): string {
  if (!isApiError(error)) return "無法連線到伺服器，請確認網路後再試";
  if (error.status === 501) return `此功能等待查詢 ${error.queryId ?? ""} 完成`;
  if (error.status >= 500) return "系統暫時無法使用";
  if (error.code === "term_conflict" && error.details.length > 0) {
    return `${MESSAGES.term_conflict}：${error.details.map((d) => d.message).join("、")}`;
  }
  if (error.code === "name_conflict" && error.message) return `${MESSAGES.name_conflict}：${error.message}`;
  // 主檔維護等操作的 409 要說明不符合的前提（BR-49），後端的訊息附在通用說明後面
  if (error.code === "state_conflict" && error.message && !error.message.startsWith("狀態已改變")) {
    return `${MESSAGES.state_conflict}：${error.message}`;
  }
  return MESSAGES[error.code] ?? error.message ?? "發生錯誤";
}

/** 422 的 details 與 409 duplicate 的欄位，轉成「欄位 → 訊息」 */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!isApiError(error)) return {};
  const result: Record<string, string> = {};
  for (const d of error.details) {
    if (!d.field) continue;
    result[d.field] = error.code === "duplicate" ? d.message || "已被使用" : d.message;
  }
  return result;
}
