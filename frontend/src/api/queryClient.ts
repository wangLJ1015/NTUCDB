// QueryClient 的共用設定（藍圖 3.0.14 UI-14、pages.md 4.2）：
// 4xx 與 501 不重試，只有網路錯誤與 5xx 重試；全站性的錯誤（停權、未登入、A02、500/503）
// 由 apiFetch 統一通知這裡處理，所以後臺操作與對話框直接呼叫 API 時也一樣適用（P8-r1 問題 3）。
import { QueryCache, QueryClient } from "@tanstack/react-query";

import { status } from "../app/status";
import { ApiError, setGlobalErrorHandler } from "./client";
import { errorText } from "./errors";
import { keys } from "./keys";

export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 3) return false;
  if (error instanceof ApiError) return error.status >= 500 && error.status !== 501;
  return true; // 網路錯誤
}

export function createQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onSuccess: () => status.setServerDown(false) }),
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: 30_000, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });

  setGlobalErrorHandler((error) => {
    if (error.status === 403 && error.code === "account_suspended") {
      client.setQueryData(keys.me, { user: null });
      status.setSuspended(true);
    } else if (error.status === 401 && error.code === "unauthenticated") {
      client.setQueryData(keys.me, { user: null });
      status.requireLogin();
    } else if (error.status === 501 && error.queryId === "A02") {
      status.setA02Pending(true);
    } else if (error.status === 409 && error.code === "state_conflict") {
      // pages.md 4.2：狀態已改變時自動重新讀取，一般使用者與後臺的操作都適用（P8-r1 建議 8）。
      // stale_version 不在這裡處理：修改表單要保留填寫中的內容，由「重新載入」按鈕處理。
      // 對話框可能因重新讀取而關閉，所以提示放在全站的提示訊息
      status.notify(errorText(error), "error");
      void client.invalidateQueries();
    } else if (error.status === 500 || error.status === 503) {
      status.setServerDown(true);
    }
  });

  return client;
}
