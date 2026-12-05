// 目前使用者（API-04）。頁首、權限導向與依身分顯示的元素都由這裡取得。
// 隱藏按鈕只是介面提示，權限一律由 API 檢查（pages.md 開頭）。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";

import { api } from "../api/endpoints";
import { keys } from "../api/keys";
import type { CurrentUser } from "../api/types";
import { status } from "./status";

export interface Viewer {
  /** API-04 還沒回應 */
  loading: boolean;
  user: CurrentUser | null;
  isAdmin: boolean;
}

export function useViewer(): Viewer {
  const q = useQuery({ queryKey: keys.me, queryFn: api.me, staleTime: 60_000 });
  const user = q.data?.user ?? null;
  return { loading: q.isPending, user, isAdmin: user?.is_admin ?? false };
}

/** 導向登入頁並帶上原本的頁面，登入後回到原頁（pages.md 第 3 節） */
export function loginPath(next: string): string {
  return `/login?${new URLSearchParams({ next })}`;
}

export function useLoginPathHere(): string {
  const location = useLocation();
  return loginPath(`${location.pathname}${location.search}`);
}

/** 只接受站內路徑，避免 next 參數被用來導向外部網站 */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//")) return "/";
  return next;
}

export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSuccess: () => {
      client.setQueryData(keys.me, { user: null });
      client.removeQueries({ queryKey: keys.my.all });
      client.removeQueries({ queryKey: keys.admin.all });
      void client.invalidateQueries();
      status.notify("已登出");
    },
  });
}
