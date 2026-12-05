// QueryClient 的共用設定（藍圖 3.0.14 UI-14、pages.md 4.2）：
// 4xx 與 501 不重試，只有網路錯誤與 5xx 重試；全站性的錯誤（停權、未登入、A02、500/503）集中處理。
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { status } from "../app/status";
import { ApiError } from "./client";
import { keys } from "./keys";

export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= 3) return false;
  if (error instanceof ApiError) return error.status >= 500 && error.status !== 501;
  return true; // 網路錯誤
}

export function createQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: (e) => handleGlobal(e), onSuccess: () => status.setServerDown(false) }),
    mutationCache: new MutationCache({ onError: (e) => handleGlobal(e) }),
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: 30_000, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });

  function handleGlobal(error: unknown) {
    if (!(error instanceof ApiError)) return;
    if (error.status === 403 && error.code === "account_suspended") {
      client.setQueryData(keys.me, { user: null });
      status.setSuspended(true);
    } else if (error.status === 401 && error.code === "unauthenticated") {
      client.setQueryData(keys.me, { user: null });
      status.requireLogin();
    } else if (error.status === 501 && error.queryId === "A02") {
      status.setA02Pending(true);
    } else if (error.status === 500 || error.status === 503) {
      status.setServerDown(true);
    }
  }

  return client;
}
