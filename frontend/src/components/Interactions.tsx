// 按讚與收藏（API-19～22）：樂觀更新，失敗時回復原狀（藍圖 3.0.14 UI-14、3.0.18 UX-2）。
// 訪客看到按鈕，點擊後導向登入頁（pages.md 第 3 節）。
import { useMutation, useQueryClient, type InfiniteData, type QueryKey } from "@tanstack/react-query";
import { useRef, useState } from "react";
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

type Kind = "like" | "bookmark";
interface Toggle {
  on: boolean;
  before: Patch;
  after: Patch;
}

/**
 * 按讚與收藏的狀態。同一篇評價的同一種動作依序送出（scope），按鈕不鎖住，再按一次會立即反轉（3.0.18 共通限制）。
 * 還有請求沒完成時，按鈕顯示使用者最後的意圖（view），不受中途重新讀取的影響；
 * 全部完成後才重新讀取一次，所以連按時讚數不會先滾回中間狀態再滾回來（P8-r3 建議 4）。
 */
function useInteractions(remark: RemarkItem, invalidate: QueryKey[], onFail: (text: string) => void) {
  const client = useQueryClient();
  const [view, setView] = useState<Patch | null>(null);
  const latest = useRef<Patch | null>(null);
  const pending = useRef(0);
  const cancelled = useRef<QueryKey[]>([]);
  const failed = useRef(false);

  const show = (patch: Patch | null) => {
    latest.current = patch;
    setView(patch);
  };

  const useToggle = (kind: Kind) =>
    useMutation({
      scope: { id: `${kind}-${remark.remark_id}` },
      mutationFn: async ({ on }: Toggle) => {
        if (kind === "like") return on ? api.like(remark.remark_id) : api.unlike(remark.remark_id);
        return on ? api.bookmark(remark.remark_id) : api.unbookmark(remark.remark_id);
      },
      onMutate: async ({ after }: Toggle) => {
        pending.current += 1;
        show({ ...latest.current, ...after });
        // 先取消同一筆資料進行中的讀取，避免較舊的回應蓋掉樂觀更新（P8-r2 建議 2、3.0.18 UX-2）
        const fetching = queriesWith(client, remark.remark_id).filter((q) => q.state.fetchStatus === "fetching");
        cancelled.current.push(...fetching.map((q) => q.queryKey));
        await Promise.all(fetching.map((q) => client.cancelQueries({ queryKey: q.queryKey, exact: true })));
        patchCaches(client, remark.remark_id, after);
      },
      onError: (error, { before }) => {
        // 數字與圖示回復原狀，訊息顯示在按鈕旁（UX-2）
        failed.current = true;
        show({ ...latest.current, ...before });
        patchCaches(client, remark.remark_id, before);
        onFail(`${kind === "like" ? "按讚" : "收藏"}失敗：${errorText(error)}`);
      },
      onSettled: () => {
        pending.current -= 1;
        if (pending.current > 0) return;
        // 最後一個請求完成：快取改成最後的狀態，再重新讀取一次確認
        const final = latest.current;
        if (final) patchCaches(client, remark.remark_id, final);
        show(null);
        const keys = [...queriesWith(client, remark.remark_id).map((q) => q.queryKey), ...cancelled.current];
        cancelled.current = [];
        // 有請求失敗時快取已回復原狀，不再重新讀取，讓按鈕旁的錯誤訊息留在畫面上
        if (failed.current) {
          failed.current = false;
          return;
        }
        keys.forEach((queryKey) => void client.invalidateQueries({ queryKey, exact: true }));
        invalidate.forEach((queryKey) => void client.invalidateQueries({ queryKey }));
      },
    });

  const like = useToggle("like");
  const bookmark = useToggle("bookmark");
  const shown = { ...remark, ...view };

  return {
    shown,
    toggleLike: () => {
      const on = !shown.liked_by_me;
      const before = { liked_by_me: shown.liked_by_me, like_count: shown.like_count };
      like.mutate({ on, before, after: { liked_by_me: on, like_count: Math.max(0, shown.like_count + (on ? 1 : -1)) } });
    },
    toggleBookmark: () => {
      const on = !shown.bookmarked_by_me;
      bookmark.mutate({ on, before: { bookmarked_by_me: shown.bookmarked_by_me }, after: { bookmarked_by_me: on } });
    },
  };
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
  const { shown, toggleLike, toggleBookmark } = useInteractions(remark, invalidate, setFailure);
  const guard = (fn: () => void) => () => {
    // 還不知道是否登入（API-04 尚未回應）時不動作：否則已登入的使用者會被導向登入頁再被送回來，
    // 這次點擊也就消失了（接上真實後端後才出現，P9）
    if (viewer.loading) return;
    if (!viewer.user) return navigate(login);
    setFailure(null);
    fn();
  };

  return (
    <span className="interactions">
      <button
        type="button"
        className="chip-button"
        aria-pressed={shown.liked_by_me}
        onClick={guard(toggleLike)}
      >
        <IconSwap on={shown.liked_by_me} onIcon="♥" offIcon="♡" />
        <SwapLabel on={shown.liked_by_me} onText="已讚" offText="讚" />
        <RollingNumber value={shown.like_count} />
      </button>
      <button
        type="button"
        className="chip-button"
        aria-pressed={shown.bookmarked_by_me}
        onClick={guard(toggleBookmark)}
      >
        <IconSwap on={shown.bookmarked_by_me} onIcon="★" offIcon="☆" />
        <SwapLabel on={shown.bookmarked_by_me} onText="已收藏" offText="收藏" />
      </button>
      {failure && (
        <span className="interactions__error field__error" role="alert">
          {failure}
        </span>
      )}
    </span>
  );
}
