// 端對端測試的共用步驟。帳號與密碼是模擬後端的測試值（src/mock/seed.ts）。
import { expect, type Page } from "@playwright/test";

import { MOCK_PASSWORD } from "../src/mock/seed";

export async function login(page: Page, username: string): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("帳號或信箱").fill(username);
  await page.getByLabel("密碼").fill(MOCK_PASSWORD);
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page.getByText(`目前登入：${username}`)).toBeVisible();
}

/** 指定的查詢回 501（模擬後端的開關，見 src/mock/server.ts） */
export async function pendingQueries(page: Page, ids: string[]): Promise<void> {
  await page.addInitScript((value) => window.localStorage.setItem("ntucdb_mock_pending", value), ids.join(","));
}

/** UI-2：頁面沒有水平捲動 */
export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}
