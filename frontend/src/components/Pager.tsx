// 分頁：offset 放在網址的查詢參數（UI-11），用 <Link> 換頁，可以分享、上一頁能回到前一頁。
import { Link, useLocation, useSearchParams } from "react-router-dom";

import { formatInt } from "../lib/format";

export function useOffset(param = "offset"): number {
  const [params] = useSearchParams();
  return Math.max(0, Number(params.get(param) ?? 0) || 0);
}

export function Pager({ offset, limit, hasMore, param = "offset" }: { offset: number; limit: number; hasMore: boolean; param?: string }) {
  const [params] = useSearchParams();
  const location = useLocation();
  if (offset === 0 && !hasMore) return null;
  const to = (next: number) => {
    const p = new URLSearchParams(params);
    if (next <= 0) p.delete(param);
    else p.set(param, String(next));
    const qs = p.toString();
    return `${location.pathname}${qs ? `?${qs}` : ""}`;
  };
  const pageNo = Math.floor(offset / limit) + 1;
  return (
    <nav className="pager" aria-label="分頁">
      {offset > 0 ? (
        <Link className="button-secondary" to={to(offset - limit)}>
          上一頁
        </Link>
      ) : (
        <span />
      )}
      <span className="caption num">第 {formatInt(pageNo)} 頁</span>
      {hasMore ? (
        <Link className="button-secondary" to={to(offset + limit)}>
          下一頁
        </Link>
      ) : (
        <span />
      )}
    </nav>
  );
}

/**
 * 更新網址的查詢參數：空字串刪除該參數，並把分頁歸零。
 * 篩選、排序、切換評價來源等只改查詢參數的變更保留目前的捲動位置（preventScrollReset），
 * 不捲回頁面頂端；換頁（Pager 的連結）與換到其他路徑時仍從頂端開始。
 *
 * 更新以 flushSync 立即渲染，不用路由預設的 startTransition：各頁的輸入框以網址參數當 key，
 * 參數改變時重新建立、跟著網址還原（UI-11）。若送出後的畫面還在 transition 中就按上一頁，
 * React 會跳過中間那次渲染，key 前後相同，輸入框不會重建而留著送出的值。
 * flushSync 讓新增的歷史紀錄與畫面在同一個工作內一起更新，按上一頁時 key 一定會改變。
 */
export function useUrlParams() {
  const [params, setSearchParams] = useSearchParams();
  const setParams: typeof setSearchParams = (next, options) => setSearchParams(next, { preventScrollReset: true, flushSync: true, ...options });
  // 以瀏覽器目前的網址為準計算：連續兩次變更（例如先切換來源再選班次）時，
  // 第二次不會用到還沒重新渲染的舊參數而把第一次的變更蓋掉
  const update = (changes: Record<string, string | null>, opts: { keepOffset?: boolean } = {}) => {
    setParams(() => {
      const next = new URLSearchParams(window.location.search);
      for (const [k, v] of Object.entries(changes)) {
        if (v === null || v === "") next.delete(k);
        else next.set(k, v);
      }
      if (!opts.keepOffset) next.delete("offset");
      return next;
    });
  };
  return [params, update, setParams] as const;
}
