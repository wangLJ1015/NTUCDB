// 測試全部結束後請端對端測試後端刪除專用的 schema 與 MongoDB 資料庫並停止
// （Windows 上 Playwright 會強制終止 webServer，行程來不及自己清理；見 scripts/e2e_server.py）。
import { BACKEND_URL } from "./env.ts";

export default async function globalTeardown(): Promise<void> {
  try {
    await fetch(`${BACKEND_URL}/__e2e__/shutdown`, { method: "POST" });
  } catch {
    // 後端已經停止時不影響測試結果；留下的 schema 由下次啟動時清除
  }
}
