// 後臺操作的共用處理：成功時提示並重新讀取；409 state_conflict、stale_version 時提示並重新讀取這一頁的佇列（pages.md 4.2）。
// state_conflict 另由全站錯誤處理讓所有快取失效（api/queryClient.ts）。
// 審核、整併等可能回 409 的操作不做樂觀更新，以伺服器回應為準（UI-14）。
import { useQueryClient, type QueryKey } from "@tanstack/react-query";

import { errorText, isApiError } from "../../api/errors";
import { status } from "../../app/status";
import { markHandled, unmarkHandled } from "../../lib/useListChanges";

/** kind：佇列的種類（useListChanges），處理項目時登記為自己處理，同步後不見時不再另外提示 */
export function useAdminAction(invalidate: QueryKey[], kind?: string) {
  const client = useQueryClient();
  const refresh = () => invalidate.forEach((queryKey) => void client.invalidateQueries({ queryKey }));
  /**
   * inline：不在對話框內的按鈕，所有錯誤都以提示訊息顯示且不往外丟。
   * handles：這個動作會讓該項目離開目前的佇列（審核、隱藏、恢復、刪除）。SSE 可能比回應先到，所以送出前就登記。
   */
  return async <T>(run: () => Promise<T>, done: string, opts: { inline?: boolean; handles?: number } = {}): Promise<T | undefined> => {
    const own = kind !== undefined && opts.handles !== undefined ? ([kind, opts.handles] as const) : null;
    if (own) markHandled(...own);
    try {
      const result = await run();
      status.notify(done);
      refresh();
      return result;
    } catch (error) {
      const stateConflict = isApiError(error) && error.code === "state_conflict";
      const stale = isApiError(error) && error.code === "stale_version";
      // 409 state_conflict 時項目已被別人處理，提示由全站錯誤處理發出；其他錯誤時項目仍在原處
      if (own && !stateConflict) unmarkHandled(...own);
      if (stateConflict || stale) refresh();
      // state_conflict 的提示由全站錯誤處理發出（api/queryClient.ts），這裡不重複
      if (stale || (opts.inline && !stateConflict)) status.notify(errorText(error), "error");
      if (opts.inline) return undefined;
      throw error;
    }
  };
}

/** 標籤輸入：以逗號或頓號分隔，去除前後空白與重複（API-37） */
export function parseTags(text: string): string[] {
  return Array.from(new Set(text.split(/[,，、]/).map((t) => t.trim()).filter(Boolean)));
}
