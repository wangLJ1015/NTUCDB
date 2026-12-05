// P8-r1 問題 1～4 的回歸測試：文章恢復、送出中防重複、全站錯誤處理、桌面版搜尋頁的兩欄版面。
import { expect, test } from "@playwright/test";

import { login } from "./helpers";

test("已下架的文章可以恢復為連結正常，並說明隱藏的評價不會自動恢復", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/articles?view=all");
  const row = page.locator(".queue-item", { hasText: "資管系必修資料庫管理修課心得" });
  await row.getByRole("button", { name: "下架文章" }).click();
  const remove = page.getByRole("dialog");
  await remove.getByLabel(/原因/).fill("示範下架");
  await remove.getByRole("button", { name: "下架文章" }).click();
  await expect(row.getByText("已下架", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "恢復文章" }).click();
  const restore = page.getByRole("dialog");
  await expect(restore.getByText(/一併隱藏的站外評價不會自動恢復/)).toBeVisible();
  await restore.getByRole("button", { name: "恢復文章" }).click();
  await expect(row.getByText("連結正常", { exact: true })).toBeVisible();
  await expect(row.getByRole("button", { name: "標為連結失效" })).toBeVisible();
});

test("直接執行的動作送出中會停用並顯示狀態，避免重複送出", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/grades");
  await page.evaluate(() => window.localStorage.setItem("ntucdb_mock_delay", "800"));
  const item = page.locator(".queue-item", { hasText: "投稿者 alice" });
  await item.getByRole("button", { name: "核准" }).click();
  await expect(item.getByRole("button", { name: "核准中…" })).toBeDisabled();
  await expect(page.getByText("已核准，成績已公開")).toBeVisible();
});

test("後臺操作遇到 401 時導向登入頁，登入後回到原頁", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/remarks");
  await expect(page.locator(".queue-item").first()).toBeVisible();
  // 模擬登入已失效（cookie 過期）
  await page.evaluate(() => window.sessionStorage.removeItem("ntucdb_mock_session"));
  const item = page.locator(".queue-item", { hasText: "期中考平均不到四十分" });
  await item.getByRole("button", { name: "退回" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/原因/).fill("示範");
  await dialog.getByRole("button", { name: "退回" }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fremarks/);
});

test("對話框中的操作遇到 403 account_suspended 時清除登入狀態並顯示帳號已停權", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/remarks/9001");
  await expect(page.getByText("目前登入：alice")).toBeVisible();
  // 模擬帳號在操作期間被停權（模擬後端中 user_id 6 是停權的帳號）
  await page.evaluate(() => window.sessionStorage.setItem("ntucdb_mock_session", "6"));
  await page.getByRole("button", { name: "刪除留言" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "刪除留言" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "帳號已停權，已為你登出" })).toBeVisible();
  await expect(page.getByText(/目前登入：/)).toHaveCount(0);
  await expect(page.getByRole("link", { name: "登入" })).toBeVisible();
});

test("桌面版搜尋頁：篩選欄固定在結果左側", async ({ page }) => {
  await page.goto("/search?q=資料庫");
  const filters = await page.getByRole("complementary", { name: "篩選與排序" }).boundingBox();
  const results = await page.locator(".search-body__results").boundingBox();
  expect(filters && results).toBeTruthy();
  expect(filters!.x + filters!.width).toBeLessThanOrEqual(results!.x);
  expect(Math.abs(filters!.y - results!.y)).toBeLessThan(40);
  expect(filters!.width).toBeLessThanOrEqual(250);
});
