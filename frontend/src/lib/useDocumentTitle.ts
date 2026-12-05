import { useEffect } from "react";

/** 每頁設定瀏覽器分頁標題，方便辨識與報讀 */
export function useDocumentTitle(title: string | null): void {
  useEffect(() => {
    document.title = title ? `${title}｜NTUCDB 課程評價` : "NTUCDB 課程評價";
  }, [title]);
}
