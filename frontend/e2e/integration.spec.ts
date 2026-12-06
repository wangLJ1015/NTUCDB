// 藍圖 P9：前後端接上真實查詢後的整合。501 與其他錯誤的重試行為依 3.0.14 UI-14
// （4xx 與 501 不重試，只有網路錯誤與 5xx 重試）；N01、N02 經由 AL-23 執行組員的 MongoDB 查詢檔。
import type { Page } from "@playwright/test";

import { expect, login, pendingQueries, test } from "./helpers";

/** 記錄前端對某個 API 路徑送出的請求（含查詢字串） */
function recordRequests(page: Page, path: RegExp): string[] {
  const urls: string[] = [];
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (path.test(url.pathname)) urls.push(url.pathname + url.search);
  });
  return urls;
}

test("查詢回 501 時不重試，只顯示 QueryPending（UI-14）", async ({ page }) => {
  await pendingQueries(page, ["U04"]);
  const remarks = recordRequests(page, /^\/api\/courses\/IM3009\/remarks$/);
  await page.goto("/courses/IM3009");
  await expect(page.locator(".query-pending", { hasText: "U04" }).first()).toBeVisible();
  // 其他區塊讀完（成績表出現）之後，評價列表與站外文章各自只請求一次，沒有重試
  await expect(page.getByRole("table", { name: "歷年成績分布，單位為百分比" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /站外文章/ })).toBeVisible();
  expect(remarks.length).toBeGreaterThan(0);
  expect(new Set(remarks).size).toBe(remarks.length);
});

test("真實後端回 404 時不重試（UI-14）", async ({ page }) => {
  const course = recordRequests(page, /^\/api\/courses\/NOPE999$/);
  await page.goto("/courses/NOPE999");
  await expect(page.getByRole("heading", { name: "找不到頁面" })).toBeVisible();
  expect(course).toHaveLength(1);
});

test("5xx 會重試，重試成功後照常顯示（UI-14）", async ({ page }) => {
  let failures = 0;
  // 成績的第一次請求回 503，之後交給真的後端
  await page.route(
    (url) => url.pathname === "/api/courses/IM3009/grades",
    async (route) => {
      if (failures === 0) {
        failures += 1;
        return route.fulfill({
          status: 503,
          contentType: "application/json",
          json: { error: { code: "service_unavailable", message: "資料庫連不上", query_id: null, details: [] } },
        });
      }
      return route.fallback();
    },
  );
  const grades = recordRequests(page, /^\/api\/courses\/IM3009\/grades$/);
  await page.goto("/courses/IM3009");
  await expect(page.getByRole("table", { name: "歷年成績分布，單位為百分比" })).toBeVisible();
  expect(failures).toBe(1);
  expect(grades.length).toBeGreaterThanOrEqual(2);
});

test("分析：零結果搜尋詞排行讀取 MongoDB 的搜尋紀錄（N01，AL-23）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=N01");
  await expect(page.getByRole("heading", { name: /零結果搜尋詞排行/ })).toBeVisible();
  const table = page.getByRole("table").first();
  // scripts/e2e_server.py 寫入的搜尋事件：最近一次仍查不到的詞才列出，有結果的「資料庫」不列
  await expect(table.getByRole("cell", { name: "機器學習導論" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "通識 a8" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "資料庫", exact: true })).toHaveCount(0);
});

test("分析：高瀏覽但評價少的課程結合 MongoDB 與 PostgreSQL（N02，AL-23）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=N02");
  await expect(page.getByRole("heading", { name: /高瀏覽但評價少的課程/ })).toBeVisible();
  const table = page.getByRole("table").first();
  // 瀏覽最多、沒有評價的 FIN3001 排第一；課名與系所來自關聯式資料庫
  const first = table.locator("tbody tr").first();
  await expect(first).toContainText("FIN3001");
  await expect(first).toContainText("財務管理");
  await expect(first).toContainText("財務金融學系");
});
