import { useQuery } from "@tanstack/react-query";

import { getHealth } from "../api/client";
import { keys } from "../api/keys";

// P1 的骨架頁面：確認前端能透過 /api 連到後端與兩個資料庫。正式頁面在 P8 實作。
export function HealthPage() {
  const { data, error, isPending, refetch, isFetching } = useQuery({
    queryKey: keys.health,
    queryFn: getHealth,
    retry: false,
  });

  return (
    <main>
      <h1>NTUCDB 課程評價網站</h1>
      <p>系統骨架已啟動。以下是後端健康檢查（GET /api/health）的結果：</p>
      {isPending ? (
        <p>檢查中…</p>
      ) : error ? (
        <p role="alert">後端或關聯式資料庫無法連線：{error.message}</p>
      ) : (
        <ul>
          <li>PostgreSQL：{data.postgres}</li>
          <li>MongoDB：{data.mongodb}</li>
        </ul>
      )}
      <button type="button" onClick={() => void refetch()} disabled={isFetching}>
        重新檢查
      </button>
    </main>
  );
}
