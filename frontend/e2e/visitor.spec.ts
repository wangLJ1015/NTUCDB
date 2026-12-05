// 訪客的主要流程：首頁 → 搜尋 → 課程頁 → 單篇評價；需要登入的動作導向登入頁（pages.md 第 3 節）。
import { expect, test } from "@playwright/test";

test("首頁有搜尋框與系所目錄，系所連到該系所的搜尋結果", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "NTUCDB 課程評價" })).toBeVisible();
  await page.getByRole("link", { name: /資訊管理學系/ }).first().click();
  await expect(page).toHaveURL(/\/search\?dept=7050/);
  await expect(page.getByRole("link", { name: "資料庫管理" })).toBeVisible();
});

test("搜尋課程：結果、舊課名命中與零結果", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("課名、課號或舊課名").fill("資料庫");
  await page.getByRole("button", { name: "搜尋課程" }).click();
  await expect(page).toHaveURL(/\/search\?q=/);
  await expect(page.getByRole("link", { name: "資料庫管理" })).toBeVisible();
  await expect(page.getByRole("link", { name: "資料庫系統概論" })).toBeVisible();

  // 舊課名（併入前的課名）命中時標示「原課名：…」
  await page.goto("/search?q=資料探勘");
  await expect(page.getByText("原課名：資料庫與資料探勘")).toBeVisible();

  // 零結果：說明並提供下一步
  await page.goto("/search?q=不存在的課程名稱");
  await expect(page.getByText("找不到符合「不存在的課程名稱」的課程。")).toBeVisible();
  await expect(page.getByRole("link", { name: "瀏覽全部課程" })).toBeVisible();
});

test("搜尋的篩選與排序放在網址，重新整理後不變", async ({ page }) => {
  await page.goto("/search");
  await page.getByRole("combobox", { name: "平均分數至少" }).selectOption("4");
  await expect(page).toHaveURL(/min_avg=4/);
  await page.reload();
  await expect(page.getByRole("combobox", { name: "平均分數至少" })).toHaveValue("4");
});

test("課程頁：分數、AI 摘要、成績、班次、評價與各種狀態", async ({ page }) => {
  await page.goto("/courses/IM3009");
  await expect(page.getByRole("heading", { level: 1, name: "資料庫管理" })).toBeVisible();
  await expect(page.getByText(/站內評價 \d+ 篇、站外評價 \d+ 篇/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /AI 摘要/ })).toBeVisible();
  await expect(page.getByText("併入本課的舊課程：")).toBeVisible();
  await expect(page.getByRole("heading", { name: /歷年成績分布/ })).toBeVisible();
  await expect(page.getByRole("table", { name: "歷年成績分布，單位為百分比" })).toBeVisible();
  // 已停開的班次、AI 生成的站外評價、原文連結失效（UI-4：以文字呈現）
  await expect(page.locator(".offering-row").getByText("已停開")).toBeVisible();
  await expect(page.getByText("此評價由 AI 生成").first()).toBeVisible();
  await expect(page.getByText("原文連結失效")).toBeVisible();
  await expect(page.locator(".review__author", { hasText: "匿名" }).first()).toBeVisible();
  await expect(page.locator(".review__author", { hasText: "已刪除的使用者" })).toBeVisible();
});

test("課程頁的站內／站外切換與班次篩選放在網址", async ({ page }) => {
  await page.goto("/courses/IM3009");
  // 選取狀態由網址決定，換頁後才會更新，所以用 click 再等結果
  await page.getByRole("radio", { name: "站外文章" }).click();
  await expect(page.getByRole("radio", { name: "站外文章" })).toBeChecked();
  await expect(page).toHaveURL(/kind=external/);
  await expect(page.getByRole("heading", { name: /評語/ })).toHaveCount(0);
  await page.getByRole("radio", { name: "全部" }).click();
  await expect(page.getByRole("radio", { name: "全部" })).toBeChecked();
  await page.getByRole("combobox", { name: "班次" }).selectOption({ label: "111-1 林柏宏" });
  await expect(page).toHaveURL(/offering=/);
  await expect(page.locator(".reviews .review")).toHaveCount(1);
});

test("已併入他課的舊課號導向新課程並說明", async ({ page }) => {
  await page.goto("/courses/IM5011");
  await expect(page).toHaveURL(/\/courses\/IM3009$/);
  await expect(page.getByText("此課程已併入 IM3009 資料庫管理")).toBeVisible();
  await expect(page.getByText("（原本開啟的是 IM5011 資料庫系統）")).toBeVisible();
});

test("近期未開課與尚未產生摘要", async ({ page }) => {
  await page.goto("/courses/FL2045");
  await expect(page.getByText("近期未開課")).toBeVisible();
  await expect(page.getByText("尚未產生摘要")).toBeVisible();
});

test("找不到的課程與網址顯示 404 頁面", async ({ page }) => {
  await page.goto("/courses/NOPE999");
  await expect(page.getByRole("heading", { name: "找不到頁面" })).toBeVisible();
  await page.goto("/no/such/page");
  await expect(page.getByRole("heading", { name: "找不到頁面" })).toBeVisible();
});

test("訪客按讚導向登入頁，登入後回到原頁", async ({ page }) => {
  await page.goto("/courses/IM3009");
  await page.getByRole("button", { name: /^按讚/ }).first().click();
  await expect(page).toHaveURL(/\/login\?next=%2Fcourses%2FIM3009/);
  await page.getByLabel("帳號或信箱").fill("alice");
  const { MOCK_PASSWORD } = await import("../src/mock/seed");
  await page.getByLabel("密碼").fill(MOCK_PASSWORD);
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page).toHaveURL(/\/courses\/IM3009$/);
});

test("需要登入的頁面導向登入頁；後臺導向登入頁", async ({ page }) => {
  for (const path of ["/me", "/remarks/new", "/grades/new", "/me/settings", "/admin/remarks"]) {
    await page.goto(path);
    await expect(page).toHaveURL(new RegExp(`/login\\?next=${encodeURIComponent(path).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
  }
});

test("單篇評價：全文、分數與留言", async ({ page }) => {
  await page.goto("/remarks/9001");
  await expect(page.getByRole("heading", { level: 1, name: "站內評價" })).toBeVisible();
  await expect(page.getByText("每週的 SQL 作業很練功")).toBeVisible();
  await expect(page.getByText("同意，助教真的很用心。")).toBeVisible();
  // 訪客看不到被隱藏的留言
  await expect(page.getByText("（被隱藏的廣告留言）")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "登入後留言" })).toBeVisible();
});
