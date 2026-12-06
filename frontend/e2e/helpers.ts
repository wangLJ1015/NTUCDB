// 端對端測試的共用步驟。前端連到真的後端（scripts/e2e_server.py）；帳號與密碼是端對端測試資料庫
// 中的測試值，與開發時的模擬後端相同（src/mock/seed.ts）。
import { test as base, expect, request, type APIRequestContext, type Page, type Request, type Route } from "@playwright/test";

import { MOCK_PASSWORD } from "../src/mock/seed";
import { BACKEND_URL, FRONTEND_URL } from "./support/env.ts";

export { expect };
export const PASSWORD = MOCK_PASSWORD;

/** 每個測試開始前把資料庫重設成種子資料，測試之間互不影響 */
export const test = base.extend<{ freshData: void }>({
  freshData: [
    // oxlint-disable-next-line no-empty-pattern -- Playwright 的 fixture 第一個參數必須是解構
    async ({}, use) => {
      const ctx = await request.newContext();
      const res = await ctx.post(`${BACKEND_URL}/__e2e__/reset`, { timeout: 60_000 });
      expect(res.ok(), `重設端對端測試資料失敗：${res.status()}`).toBe(true);
      await ctx.dispose();
      await use();
    },
    { auto: true },
  ],
});

export async function login(page: Page, username: string): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("帳號或信箱").fill(username);
  await page.getByLabel("密碼").fill(PASSWORD);
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page.getByText(`目前登入：${username}`)).toBeVisible();
}

/**
 * 開啟頁面並等到頁首顯示登入狀態（API-04 已回應）。按讚、收藏在登入狀態確定前不動作，
 * 所以開啟頁面後馬上要按的測試先等這一步。
 */
export async function gotoReady(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await expect(page.locator(".site-header__who").or(page.getByRole("link", { name: "登入", exact: true }))).toBeVisible();
}

const isApi = (url: URL) => url.pathname.startsWith("/api/");

/** 這個請求用到的查詢代號（只列端對端測試會用到的，見 api_spec.md 各端點的「查詢」） */
function queryOf(req: Request): string | null {
  const { pathname } = new URL(req.url());
  if (req.method() === "POST" && pathname === "/api/auth/login") return "A01";
  if (req.method() !== "GET") return null;
  if (pathname === "/api/courses") return "U01";
  if (/^\/api\/courses\/[^/]+\/remarks$/.test(pathname)) return "U04";
  if (pathname === "/api/admin/logs") return "B04";
  return pathname.match(/^\/api\/admin\/analytics\/(\w+)$/)?.[1] ?? null;
}

/** 指定的查詢回 501（api_spec.md 1.3），模擬組員的查詢檔仍是空白時的回應 */
export async function pendingQueries(page: Page, ids: string[]): Promise<void> {
  await page.route(isApi, async (route: Route) => {
    const id = queryOf(route.request());
    if (id === null || !ids.includes(id)) return route.fallback();
    return route.fulfill({
      status: 501,
      contentType: "application/json",
      json: { error: { code: "query_not_implemented", message: `查詢 ${id} 尚未完成`, query_id: id, details: [] } },
    });
  });
}

/** 讓後端的回應延遲（同步事件的連線除外），用來檢查送出中、讀取中與樂觀更新的畫面 */
export async function slowApi(page: Page, ms: number): Promise<void> {
  await page.route(
    (url) => isApi(url) && url.pathname !== "/api/events",
    async (route) => {
      await new Promise((resolve) => setTimeout(resolve, ms));
      await route.fallback();
    },
  );
}

/** 擋掉同步事件（API-61）的連線，模擬 SSE 斷線；要在開啟頁面之前呼叫 */
export async function blockServerEvents(page: Page): Promise<void> {
  await page.route((url) => url.pathname === "/api/events", (route) => route.abort());
}

/** 以另一位使用者的身分登入後端的 API client（模擬別人在另一個瀏覽器的操作）；用完要 dispose */
export async function apiAs(username: string): Promise<APIRequestContext> {
  const ctx = await request.newContext({ baseURL: BACKEND_URL, extraHTTPHeaders: { Origin: FRONTEND_URL } });
  const login = await ctx.post("/api/auth/login", { data: { login: username, password: PASSWORD } });
  expect(login.ok(), `${username} 登入失敗：${login.status()}`).toBe(true);
  return ctx;
}

/** 以另一位使用者的身分呼叫一次 API（路徑不含 /api），回傳 HTTP 狀態碼 */
export async function asUser(username: string, method: string, path: string, body?: unknown): Promise<number> {
  const ctx = await apiAs(username);
  try {
    return (await ctx.fetch(`/api${path}`, { method, data: body })).status();
  } finally {
    await ctx.dispose();
  }
}

/** 讓目前分頁的登入失效（刪除登入 cookie），模擬 cookie 過期 */
export async function expireSession(page: Page): Promise<void> {
  await page.context().clearCookies({ name: "ntucdb_session" });
}

/** UI-2：頁面沒有水平捲動 */
export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}
