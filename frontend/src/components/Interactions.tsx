// 按讚與收藏（API-19～22）：樂觀更新，失敗時回復原狀（藍圖 3.0.14 UI-14、3.0.18 UX-2）。
// 訪客看到按鈕，點擊後導向登入頁（pages.md 第 3 節）。
import { useMutation, useQueryClient, type InfiniteData, type QueryKey } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api/endpoints";
import { errorText } from "../api/errors";
import type { Page, RemarkItem } from "../api/types";
import { useLoginPathHere, useViewer } from "../app/auth";
import { IconSwap, RollingNumber, SwapLabel } from "./RollingNumber";

type Patch = Partial<Pick<RemarkItem, "liked_by_me" | "like_count" | "bookmarked_by_me">>;

/** 一頁列表中有這篇評價時回傳更新後的頁，否則回傳 null */
function patchPage(page: Page<RemarkItem>, remarkId: number, patch: Patch): Page<RemarkItem> | null {
  if (!Array.isArray(page.items) || !page.items.some((r) => r && r.remark_id === remarkId && "liked_by_me" in r)) return null;
  return { ...page, items: page.items.map((r) => (r.remark_id === remarkId ? { ...r, ...patch } : r)) };
}

/**
 * 在快取中找出這篇評價並套用變更。三種形狀都會更新：
 * 一般分頁列表（Page）、課程頁 useInfiniteQuery 的列表（{pages, pageParams}，P8-r1 建議 5）、單篇評價。
 */
function patchCaches(client: ReturnType<typeof useQueryClient>, remarkId: number, patch: Patch) {
  client.setQueriesData<unknown>({ predicate: () => true }, (data: unknown) => {
    if (!data || typeof data !== "object") return data;
    const infinite = data as InfiniteData<Page<RemarkItem>>;
    if (Array.isArray(infinite.pages)) {
      let changed = false;
      const pages = infinite.pages.map((p) => {
        const next = patchPage(p, remarkId, patch);
        if (next) changed = true;
        return next ?? p;
      });
      return changed ? { ...infinite, pages } : data;
    }
    const page = patchPage(data as Page<RemarkItem>, remarkId, patch);
    if (page) return page;
    const one = data as RemarkItem;
    if (one.remark_id === remarkId && "liked_by_me" in one) return { ...one, ...patch };
    return data;
  });
}

/** 快取中含有這篇評價的查詢 */
function queriesWith(client: ReturnType<typeof useQueryClient>, remarkId: number) {
  return client.getQueryCache().findAll({
    predicate: (q) => {
      const data = q.state.data as unknown;
      if (!data || typeof data !== "object") return false;
      const infinite = data as InfiniteData<Page<RemarkItem>>;
      if (Array.isArray(infinite.pages)) return infinite.pages.some((p) => patchPage(p, remarkId, {}) !== null);
      if (patchPage(data as Page<RemarkItem>, remarkId, {})) return true;
      const one = data as RemarkItem;
      return one.remark_id === remarkId && "liked_by_me" in one;
    },
  });
}

function useToggle(kind: "like" | "bookmark", remark: RemarkItem, invalidate: QueryKey[], onFail: (text: string) => void) {
  const client = useQueryClient();
  return useMutation({
    // 同一篇評價的同一種動作依序送出：按鈕不鎖住，再按一次會立即反轉（3.0.18 共通限制），請求仍照順序到達
    scope: { id: `${kind}-${remark.remark_id}` },
    mutationFn: async (on: boolean) => {
      if (kind === "like") return on ? api.like(remark.remark_id) : api.unlike(remark.remark_id);
      return on ? api.bookmark(remark.remark_id) : api.unbookmark(remark.remark_id);
    },
    onMutate: async (on: boolean) => {
      // 先取消同一筆資料進行中的讀取，避免較舊的回應蓋掉樂觀更新（P8-r2 建議 2、3.0.18 UX-2）
      const fetching = queriesWith(client, remark.remark_id).filter((q) => q.state.fetchStatus === "fetching");
      await Promise.all(fetching.map((q) => client.cancelQueries({ queryKey: q.queryKey, exact: true })));
      const before: Patch =
        kind === "like" ? { liked_by_me: remark.liked_by_me, like_count: remark.like_count } : { bookmarked_by_me: remark.bookmarked_by_me };
      const after: Patch =
        kind === "like"
          ? { liked_by_me: on, like_count: Math.max(0, remark.like_count + (on === remark.liked_by_me ? 0 : on ? 1 : -1)) }
          : { bookmarked_by_me: on };
      patchCaches(client, remark.remark_id, after);
      return { before, cancelled: fetching.map((q) => q.queryKey) };
    },
    onError: (error, _on, context) => {
      // 數字與圖示回復原狀，訊息顯示在按鈕旁（UX-2）
      if (context) patchCaches(client, remark.remark_id, context.before);
      onFail(`${kind === "like" ? "按讚" : "收藏"}失敗：${errorText(error)}`);
    },
    onSuccess: () => {
      invalidate.forEach((queryKey) => void client.invalidateQueries({ queryKey }));
    },
    onSettled: (_d, _e, _on, context) => {
      // 被取消的讀取補讀一次
      context?.cancelled.forEach((queryKey) => void client.invalidateQueries({ queryKey, exact: true }));
    },
  });
}

/**
 * 按讚與收藏（3.0.18 UX-2）：結果直接顯示在按鈕上（「讚」與「已讚」、「收藏」與「已收藏」，搭配 aria-pressed），
 * 讚數改變時以滾動數字呈現，圖示在同一格交替。失敗時回復原狀並在按鈕旁說明。
 */
export function InteractionButtons({ remark, invalidate = [] }: { remark: RemarkItem; invalidate?: QueryKey[] }) {
  const viewer = useViewer();
  const navigate = useNavigate();
  const login = useLoginPathHere();
  const [failure, setFailure] = useState<string | null>(null);
  const like = useToggle("like", remark, invalidate, setFailure);
  const bookmark = useToggle("bookmark", remark, invalidate, setFailure);
  const guard = (fn: () => void) => () => {
    if (!viewer.user) return navigate(login);
    setFailure(null);
    fn();
  };

  return (
    <span className="interactions">
      <button
        type="button"
        className="chip-button"
        aria-pressed={remark.liked_by_me}
        onClick={guard(() => like.mutate(!remark.liked_by_me))}
      >
        <IconSwap on={remark.liked_by_me} onIcon="♥" offIcon="♡" />
        <SwapLabel on={remark.liked_by_me} onText="已讚" offText="讚" />
        <RollingNumber value={remark.like_count} />
      </button>
      <button
        type="button"
        className="chip-button"
        aria-pressed={remark.bookmarked_by_me}
        onClick={guard(() => bookmark.mutate(!remark.bookmarked_by_me))}
      >
        <IconSwap on={remark.bookmarked_by_me} onIcon="★" offIcon="☆" />
        <SwapLabel on={remark.bookmarked_by_me} onText="已收藏" offText="收藏" />
      </button>
      {failure && (
        <span className="interactions__error field__error" role="alert">
          {failure}
        </span>
      )}
    </span>
  );
}
