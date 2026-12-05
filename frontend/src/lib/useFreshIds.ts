// SSE 同步新增的評價或留言（藍圖 3.0.18 UX-4）：同一份列表重新讀取後多出來的項目，
// 以淡底色標示約 1.5 秒（CSS 的 .fresh），內容同時由 aria-live 播報，所以不只靠顏色（UI-4）。
// 換篩選、載入更多（scope 改變）時重新記錄，不算新增；自己剛送出的項目也不算。
import { useEffect, useState } from "react";

import { status } from "../app/status";

const own = new Set<number>();

/** 自己剛送出的項目（例如留言），重新讀取後出現時不標示、不播報 */
export function markOwn(id: number): void {
  own.add(id);
}

interface Track {
  scope: string;
  key: string;
  seen: ReadonlySet<number>;
  fresh: ReadonlySet<number>;
  added: number[];
}

export function useFreshIds(scope: string, ids: number[], describe: (id: number) => string): ReadonlySet<number> {
  const key = ids.join(",");
  const [track, setTrack] = useState<Track>(() => ({ scope, key, seen: new Set(ids), fresh: new Set(), added: [] }));
  if (track.scope !== scope) {
    setTrack({ scope, key, seen: new Set(ids), fresh: track.fresh, added: [] });
  } else if (track.key !== key) {
    const added = ids.filter((id) => !track.seen.has(id) && !own.has(id));
    setTrack({ scope, key, seen: new Set([...track.seen, ...ids]), fresh: new Set([...track.fresh, ...added]), added });
  }

  const text = track.added.map(describe).join("；");
  useEffect(() => {
    if (text) status.announce(text);
  }, [text]);

  return track.fresh;
}
