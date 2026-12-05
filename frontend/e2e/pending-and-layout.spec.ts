// 查詢未完成（501）時以區塊為單位顯示 QueryPending，其他區塊照常（pages.md 4.1）；
// 375px 寬度主要頁面沒有水平捲動（藍圖 P8 關卡、3.0.14 UI-2）。
import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, login, pendingQueries } from "./helpers";

test("評價查詢 U04 未完成時，只有評價區塊顯示等待提示，其他區塊仍可操作", async ({ page }) => {
  await pendingQueries(page, ["U04"]);
  await page.goto("/courses/IM3009");
  await expect(page.getByText("此區塊等待查詢").first()).toBeVisible();
  await expect(page.locator(".query-pending", { hasText: "U04" }).first()).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "資料庫管理" })).toBeVisible();
  await expect(page.getByRole("table", { name: "歷年成績分布，單位為百分比" })).toBeVisible();
  // 寫入按鈕不因讀取區塊 501 而停用
  await expect(page.getByRole("link", { name: "發表評價" }).first()).toBeEnabled();
  await page.getByRole("button", { name: "只看這班的評價" }).first().click();
  await expect(page).toHaveURL(/offering=/);
});

test("整頁只依賴一個查詢時內容區顯示 QueryPending，頁首與導覽照常", async ({ page }) => {
  await pendingQueries(page, ["B04"]);
  await login(page, "admin_mei");
  await page.goto("/admin/logs");
  await expect(page.locator(".query-pending", { hasText: "B04" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "後臺" })).toBeVisible();
});

test("登入查詢 A01 未完成時登入頁顯示等待提示", async ({ page }) => {
  await pendingQueries(page, ["A01"]);
  await page.goto("/login");
  await page.getByLabel("帳號或信箱").fill("alice");
  await page.getByLabel("密碼").fill("anything-123");
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page.getByText("登入功能等待 A01 完成")).toBeVisible();
});

test("搜尋查詢 U01 未完成時結果區塊顯示等待提示，系所選單照常", async ({ page }) => {
  await pendingQueries(page, ["U01"]);
  await page.goto("/search?q=資料庫");
  await expect(page.locator(".query-pending", { hasText: "U01" })).toBeVisible();
});

test.describe("375px 寬度沒有水平捲動", () => {
  test.use({ viewport: { width: 375, height: 812 } });

  const PUBLIC_PAGES = ["/", "/search?q=資料庫", "/courses/IM3009", "/courses/IPCS50120", "/remarks/9005", "/login", "/register", "/no/such/page"];
  for (const path of PUBLIC_PAGES) {
    test(`訪客：${path}`, async ({ page }) => {
      await page.goto(path);
      await expect(page.locator("main")).not.toBeEmpty();
      await expect(page.locator(".loading")).toHaveCount(0);
      await expectNoHorizontalScroll(page);
    });
  }

  const MEMBER_PAGES = ["/me", "/remarks/new?course=IM3009", "/grades/new", "/me/settings"];
  for (const path of MEMBER_PAGES) {
    test(`註冊使用者：${path}`, async ({ page }) => {
      await login(page, "a_very_long_username_for_layout_test");
      await page.goto(path);
      await expect(page.locator(".loading")).toHaveCount(0);
      await expectNoHorizontalScroll(page);
    });
  }

  const ADMIN_PAGES = ["/admin/remarks", "/admin/articles", "/admin/grades", "/admin/logs", "/admin/merge?from=CSIE3010&into=IM3009", "/admin/master", "/admin/users", "/admin/analytics"];
  for (const path of ADMIN_PAGES) {
    test(`Admin：${path}`, async ({ page }) => {
      await login(page, "admin_mei");
      await page.goto(path);
      await expect(page.locator(".loading")).toHaveCount(0);
      await expectNoHorizontalScroll(page);
    });
  }
});
