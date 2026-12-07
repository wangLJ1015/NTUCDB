// 後臺佇列在 SSE 同步後重新讀取時，比對前後兩份列表（藍圖 P10；3.0.14 UI-10、UI-12）。
// 純函式，放在獨立的檔案讓前端測試直接匯入。

export interface ListSnapshot {
  /** 狀態、篩選與分頁；不同時表示換了一份列表，不比對 */
  scope: string;
  ids: number[];
  /** 這一頁之後還有項目 */
  hasMore: boolean;
}

export interface ListDiff {
  added: number[];
  removed: number[];
}

/**
 * 同一份列表重新讀取後多出與少掉的項目。自己剛處理的項目（handled）不算。
 * 上一份列表還有下一頁時，多出來的項目可能只是後面的項目往前遞補，不算新增。
 */
export function listChanges(prev: ListSnapshot | null, next: ListSnapshot, handled: (id: number) => boolean): ListDiff {
  if (prev === null || prev.scope !== next.scope) return { added: [], removed: [] };
  const before = new Set(prev.ids);
  const after = new Set(next.ids);
  const removed = prev.ids.filter((id) => !after.has(id) && !handled(id));
  const added = prev.hasMore ? [] : next.ids.filter((id) => !before.has(id) && !handled(id));
  return { added, removed };
}
