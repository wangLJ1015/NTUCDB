// 註冊使用者的主要流程：發表評價、按讚與收藏、留言、投稿成績、我的頁面、權限（pages.md 第 1、3 節）。
import { expect, test } from "@playwright/test";

import { login } from "./helpers";

test("發表站內評價：選班次、填分數與內文，送出後待審", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/courses/CSIE3010");
  await page.getByRole("link", { name: "發表評價" }).first().click();
  await expect(page).toHaveURL(/\/remarks\/new\?course=CSIE3010/);
  // 帶入課號後列出本學期的班次
  await page.getByRole("radio", { name: /CSIE3010 資料庫系統概論/ }).check();
  for (const label of ["品質", "涼度", "甜度", "扎實度"]) {
    await page.getByRole("group", { name: label }).getByRole("radio", { name: "4" }).check();
  }
  await expect(page.getByText("負擔程度：分數越高負擔越輕")).toBeVisible();
  await page.getByLabel("內文").fill("期中考前的複習課很有幫助。");
  await page.getByRole("button", { name: "發表評價" }).click();
  // 3.0.18 UX-4：以確認區塊說明結果與下一步，不直接跳頁
  await expect(page.getByRole("heading", { name: "已送出評價" })).toBeFocused();
  await expect(page.getByText(/已送出評價，審核通過後公開/)).toBeVisible();
  await page.getByRole("link", { name: "看這篇評價" }).click();
  await expect(page).toHaveURL(/\/remarks\/\d+$/);
  await expect(page.getByText("待審", { exact: true })).toBeVisible();
});

test("發表評價：沒選分數時欄位旁顯示錯誤，填寫的內容保留", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/remarks/new?course=IM3009");
  await page.getByLabel("內文").fill("還沒選分數");
  await page.getByRole("button", { name: "發表評價" }).click();
  await expect(page.getByText("請選擇品質的分數")).toBeVisible();
  await expect(page.getByText("請選擇班次")).toBeVisible();
  await expect(page.getByLabel("內文")).toHaveValue("還沒選分數");
});

test("按讚與收藏，收藏出現在我的頁面", async ({ page }) => {
  await login(page, "mingyu");
  await page.goto("/remarks/9001");
  // 3.0.18 UX-2：結果直接顯示在按鈕上（「讚」與「已讚」）
  const like = page.getByRole("button", { name: /^(已)?讚/ });
  await expect(like).toHaveAttribute("aria-pressed", "false");
  await like.click();
  await expect(page.getByRole("button", { name: /^已讚/ })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "收藏" }).click();
  await expect(page.getByRole("button", { name: "已收藏" })).toBeVisible();
  await page.getByRole("link", { name: "我的頁面" }).click();
  await page.getByRole("link", { name: "我的收藏" }).click();
  await expect(page.getByText("每週的 SQL 作業很練功")).toBeVisible();
});

test("留言、修改與刪除自己的留言", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/remarks/9002");
  await page.getByLabel("留言", { exact: true }).fill("謝謝分享！");
  await page.getByRole("button", { name: "送出留言" }).click();
  await expect(page.getByText("謝謝分享！")).toBeVisible();
  await page.getByRole("button", { name: "修改留言" }).click();
  await page.getByLabel("修改留言").fill("謝謝分享，很有幫助。");
  await page.getByRole("button", { name: "儲存留言" }).click();
  await expect(page.getByText("謝謝分享，很有幫助。")).toBeVisible();
  await page.getByRole("button", { name: "刪除留言" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "刪除留言" }).click();
  await expect(page.getByText("謝謝分享，很有幫助。")).toHaveCount(0);
});

test("作者修改已公開的評價前看到重新審核的提示", async ({ page }) => {
  await login(page, "mingyu");
  await page.goto("/remarks/9002");
  await page.getByRole("link", { name: "修改評價" }).click();
  await expect(page.getByText("修改後需重新審核，審核前不公開。")).toBeVisible();
  await page.getByLabel("內文").fill("修改後的內容：考試偏重正規化。");
  await page.getByRole("button", { name: "儲存修改" }).click();
  await expect(page.getByRole("heading", { name: "已儲存修改" })).toBeVisible();
  await page.getByRole("link", { name: "看這篇評價" }).click();
  await expect(page).toHaveURL(/\/remarks\/9002$/);
  await expect(page.getByText("待審", { exact: true })).toBeVisible();
});

test("不是作者不能修改別人的評價", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/remarks/9002/edit");
  await expect(page.getByRole("heading", { name: "只有作者可以修改這篇評價" })).toBeVisible();
});

test("投稿成績：比例加總超過 102% 不能送出；第一份直接公開", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/grades/new?course=FIN3001");
  await page.getByRole("radio", { name: /FIN3001 財務管理[\s\S]*第 01 班/ }).check();
  await page.getByLabel("A+", { exact: true }).fill("60");
  await page.getByLabel("A", { exact: true }).fill("50");
  await expect(page.getByText("超過 102% 不能送出")).toBeVisible();
  await expect(page.getByRole("button", { name: "投稿成績" })).toBeDisabled();
  await page.getByLabel("A", { exact: true }).fill("30");
  await expect(page.getByRole("button", { name: "投稿成績" })).toBeEnabled();
  await page.getByRole("button", { name: "投稿成績" }).click();
  await expect(page.getByText("這是這個班次的第一份成績資料，已直接公開。")).toBeVisible();
});

test("我的頁面列出評價與狀態；退回的評價說明可以修改", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/me");
  await expect(page.getByRole("heading", { name: "我的頁面" })).toBeVisible();
  await expect(page.locator(".activity .flag", { hasText: "退回" })).toBeVisible();
  await expect(page.getByText("被退回的評價可以修改後重新送審。")).toBeVisible();
  await page.getByRole("link", { name: "我的投稿" }).click();
  await expect(page).toHaveURL(/tab=grade/);
  await expect(page.locator(".activity .flag", { hasText: "待審" })).toBeVisible();
});

test("一般使用者開後臺看到 403 頁面，頁首沒有後臺入口", async ({ page }) => {
  await login(page, "alice");
  await expect(page.getByRole("link", { name: "後臺" })).toHaveCount(0);
  await page.goto("/admin/remarks");
  await expect(page.getByRole("heading", { name: "需要業務經營者權限" })).toBeVisible();
});

test("登入失敗顯示「帳號或密碼錯誤」；停權帳號顯示已停權", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("帳號或信箱").fill("alice");
  await page.getByLabel("密碼").fill("wrong-password");
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page.getByRole("alert").getByText("帳號或密碼錯誤")).toBeVisible();
  await page.getByLabel("帳號或信箱").fill("spam_bot");
  const { MOCK_PASSWORD } = await import("../src/mock/seed");
  await page.getByLabel("密碼").fill(MOCK_PASSWORD);
  await page.getByRole("button", { name: "登入", exact: true }).click();
  await expect(page.getByText("帳號已停權").first()).toBeVisible();
});

test("註冊新帳號後自動登入；重複的使用者名稱顯示在欄位旁", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("使用者名稱").fill("alice");
  await page.getByLabel("電子信箱").fill("someone@example.com");
  await page.getByLabel("密碼", { exact: true }).fill("long-enough-1");
  await page.getByLabel("再輸入一次密碼").fill("long-enough-1");
  await page.getByRole("button", { name: "建立帳號" }).click();
  await expect(page.getByText("這個 username 已被使用")).toBeVisible();
  await page.getByLabel("使用者名稱").fill("new_student");
  await page.getByRole("button", { name: "建立帳號" }).click();
  await expect(page.getByText("目前登入：new_student")).toBeVisible();
});
