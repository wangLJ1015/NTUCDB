// 後臺佇列的同步更新（藍圖 P10、pages.md 第 5 節）：另一位業務經營者處理了項目、或有新的投稿時，
// 佇列經 SSE 重新讀取。新出現的項目以淡底色標示（與 3.0.18 UX-4 相同的 .fresh），內容由 aria-live 播報；
// 不見的項目以提示訊息說明（提示訊息在 aria-live 區域，UI-12），不只是悄悄消失。
// 自己按下的審核等動作由 markHandled 先登記，提示已由該動作發出，這裡不再重複。
import { useEffect, useState } from "react";

import { status } from "../app/status";
import { listChanges, type ListSnapshot } from "./listChanges";

const handled = new Set<string>();

/** 自己正在處理的項目（送出前登記），重新讀取後不見時不再提示 */
export function markHandled(kind: string, id: number): void {
  handled.add(`${kind}:${id}`);
}

/** 送出失敗、項目仍在原處時取消登記 */
export function unmarkHandled(kind: string, id: number): void {
  handled.delete(`${kind}:${id}`);
}

interface Track {
  snap: ListSnapshot | null;
  fresh: ReadonlySet<number>;
  added: number[];
  removed: number[];
  serial: number;
}

const same = (a: ListSnapshot, b: ListSnapshot) => a.scope === b.scope && a.hasMore === b.hasMore && a.ids.join(",") === b.ids.join(",");

/**
 * list 為 null 表示還在讀取，或畫面上暫時保留的是上一份列表（keepPreviousData），這時不比對。
 * 回傳同步後新出現的項目，呼叫端加上 .fresh。
 */
export function useListChanges(
  kind: string,
  scope: string,
  list: { ids: number[]; hasMore: boolean } | null,
  text: { added: (ids: number[]) => string; removed: (count: number) => string },
): ReadonlySet<number> {
  const [track, setTrack] = useState<Track>(() => ({ snap: list && { scope, ...list }, fresh: new Set(), added: [], removed: [], serial: 0 }));
  const next = list && { scope, ...list };
  if (next && (track.snap === null || !same(track.snap, next))) {
    const diff = listChanges(track.snap, next, (id) => handled.has(`${kind}:${id}`));
    const kept = track.snap?.scope === next.scope ? track.fresh : new Set<number>();
    setTrack({ snap: next, fresh: new Set([...kept, ...diff.added]), ...diff, serial: track.serial + 1 });
  }

  const addedText = track.added.length > 0 ? text.added(track.added) : "";
  const removedText = track.removed.length > 0 ? text.removed(track.removed.length) : "";
  useEffect(() => {
    if (addedText) status.announce(addedText);
    if (removedText) status.notify(removedText);
  }, [track.serial, addedText, removedText]);

  return track.fresh;
}
