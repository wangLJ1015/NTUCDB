// 按讚與收藏（API-19～22）：樂觀更新，失敗時回復原狀（藍圖 3.0.14 UI-14）。
// 訪客看到按鈕，點擊後導向登入頁（pages.md 第 3 節）。
import { useMutation, useQueryClient, type InfiniteData, type QueryKey } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { api } from "../api/endpoints";
import { errorText } from "../api/errors";
import type { Page, RemarkItem } from "../api/types";
import { useLoginPathHere, useViewer } from "../app/auth";
import { status } from "../app/status";
import { formatInt } from "../lib/format";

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

function useToggle(kind: "like" | "bookmark", remark: RemarkItem, invalidate: QueryKey[]) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (on: boolean) => {
      if (kind === "like") return on ? api.like(remark.remark_id) : api.unlike(remark.remark_id);
      return on ? api.bookmark(remark.remark_id) : api.unbookmark(remark.remark_id);
    },
    onMutate: (on: boolean) => {
      const before: Patch =
        kind === "like" ? { liked_by_me: remark.liked_by_me, like_count: remark.like_count } : { bookmarked_by_me: remark.bookmarked_by_me };
      const after: Patch =
        kind === "like"
          ? { liked_by_me: on, like_count: Math.max(0, remark.like_count + (on === remark.liked_by_me ? 0 : on ? 1 : -1)) }
          : { bookmarked_by_me: on };
      patchCaches(client, remark.remark_id, after);
      return { before };
    },
    onError: (error, _on, context) => {
      if (context) patchCaches(client, remark.remark_id, context.before);
      status.notify(`${kind === "like" ? "按讚" : "收藏"}失敗：${errorText(error)}`, "error");
    },
    onSuccess: (_d, on) => {
      if (kind === "bookmark") status.notify(on ? "已加入收藏" : "已取消收藏");
      invalidate.forEach((queryKey) => void client.invalidateQueries({ queryKey }));
    },
  });
}

export function InteractionButtons({ remark, invalidate = [] }: { remark: RemarkItem; invalidate?: QueryKey[] }) {
  const viewer = useViewer();
  const navigate = useNavigate();
  const login = useLoginPathHere();
  const like = useToggle("like", remark, invalidate);
  const bookmark = useToggle("bookmark", remark, invalidate);
  const guard = (fn: () => void) => () => (viewer.user ? fn() : navigate(login));

  return (
    <span className="interactions">
      <button
        type="button"
        className="chip-button"
        aria-pressed={remark.liked_by_me}
        disabled={like.isPending}
        onClick={guard(() => like.mutate(!remark.liked_by_me))}
      >
        <span aria-hidden="true">{remark.liked_by_me ? "♥" : "♡"}</span>
        {remark.liked_by_me ? "已按讚" : "按讚"}
        <span className="num">{formatInt(remark.like_count)}</span>
      </button>
      <button
        type="button"
        className="chip-button"
        aria-pressed={remark.bookmarked_by_me}
        disabled={bookmark.isPending}
        onClick={guard(() => bookmark.mutate(!remark.bookmarked_by_me))}
      >
        <span aria-hidden="true">{remark.bookmarked_by_me ? "★" : "☆"}</span>
        {remark.bookmarked_by_me ? "已收藏" : "收藏"}
      </button>
    </span>
  );
}
