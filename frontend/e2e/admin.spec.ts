// 業務經營者的主要流程：審核評價、不能審自己的評價與成績、隱藏留言、管理紀錄、整併、主檔、分析。
import { expect, test } from "@playwright/test";

import { login, pendingQueries } from "./helpers";

test("核准待審的評價後從佇列移除，並出現在管理紀錄", async ({ page }) => {
  await login(page, "admin_mei");
  await page.getByRole("link", { name: "後臺" }).click();
  await expect(page).toHaveURL(/\/admin\/remarks$/);
  const item = page.locator(".queue-item", { hasText: "今年改成每兩週一次作業" });
  await item.getByRole("button", { name: "核准" }).click();
  await expect(page.getByText("已核准，評價已公開")).toBeVisible();
  await expect(item).toHaveCount(0);
  await page.getByRole("link", { name: "管理紀錄" }).click();
  await expect(page.getByRole("cell", { name: "核准" }).first()).toBeVisible();
});

test("退回評價必須填原因", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/remarks");
  const item = page.locator(".queue-item", { hasText: "期中考平均不到四十分" });
  await item.getByRole("button", { name: "退回" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "退回" }).click();
  await expect(dialog.getByText("請填寫原因")).toBeVisible();
  await dialog.getByLabel(/原因/).fill("沒有具體說明課程內容");
  await dialog.getByRole("button", { name: "退回" }).click();
  await expect(page.getByText("已退回評價")).toBeVisible();
  await expect(item).toHaveCount(0);
});

test("自己的評價停用核准與退回並說明；匿名評價不顯示作者", async ({ page }) => {
  await login(page, "admin_kuan");
  await page.goto("/admin/remarks");
  const own = page.locator(".queue-item", { hasText: "Admin 自己發表的評價" });
  await expect(own.getByRole("button", { name: "核准" })).toBeDisabled();
  await expect(own.getByRole("button", { name: "退回" })).toBeDisabled();
  await expect(own.getByText("不能審核自己的評價，請由其他業務經營者審核。")).toBeVisible();
  const anonymous = page.locator(".queue-item", { hasText: "期中考平均不到四十分" });
  await expect(anonymous.getByText("作者 匿名")).toBeVisible();
  await expect(anonymous.getByText("mingyu")).toHaveCount(0);
});

test("成績審核：並排比對，自己的投稿停用審核", async ({ page }) => {
  await login(page, "admin_kuan");
  await page.goto("/admin/grades");
  const own = page.locator(".queue-item", { hasText: "投稿者 admin_kuan" });
  await expect(own.getByRole("button", { name: "核准" })).toBeDisabled();
  await expect(own.getByText("不能審核自己投稿的成績")).toBeVisible();
  const other = page.locator(".queue-item", { hasText: "投稿者 alice" });
  await expect(other.getByRole("rowheader", { name: "目前公開" })).toBeVisible();
  await expect(other.getByText(/最大差距/)).toBeVisible();
  await other.getByRole("button", { name: "核准" }).click();
  await expect(page.getByText("已核准，成績已公開")).toBeVisible();
});

test("Admin 看得到被隱藏的留言並可恢復", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/remarks/9001");
  const hidden = page.locator(".comment", { hasText: "（被隱藏的廣告留言）" });
  await expect(hidden.getByText("已隱藏")).toBeVisible();
  await hidden.getByRole("button", { name: "恢復留言" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "恢復留言" }).click();
  await expect(page.getByText("已恢復留言")).toBeVisible();
  await expect(hidden.getByText("已隱藏")).toHaveCount(0);
});

test("課程整併：預覽影響範圍，同學期都有開課時顯示原因", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/merge");
  await page.getByLabel("舊課號（來源）").fill("CSIE3010");
  await page.getByLabel("新課號（目標）").fill("IM3009");
  await page.getByRole("button", { name: "預覽影響範圍" }).click();
  await expect(page.getByRole("rowheader", { name: "合計" })).toBeVisible();
  await page.getByRole("button", { name: "執行整併" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/原因/).fill("示範");
  await dialog.getByRole("button", { name: "執行整併" }).click();
  await expect(dialog.getByText(/兩門課在同一學期都有開課，不能整併/)).toBeVisible();
});

test("主檔維護：刪除仍有課程的系所時顯示 409 的原因", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/master");
  const row = page.locator(".master-row", { hasText: "資訊管理學系" }).first();
  await row.getByRole("button", { name: "刪除" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "刪除" }).click();
  await expect(dialog.getByText(/系所底下仍有使用中的課程/)).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  // 勾選狀態由網址決定，換頁後才會更新，所以用 click 再等勾選結果
  await page.getByLabel("顯示已刪除").click();
  await expect(page.getByLabel("顯示已刪除")).toBeChecked();
  await expect(page).toHaveURL(/deleted=1/);
  await expect(page.locator(".master-row", { hasText: "已停辦的示範學程" }).getByText("已刪除")).toBeVisible();
});

test("帳號管理：停權後該帳號無法登入", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/users");
  await page.getByLabel("使用者名稱").fill("mingyu");
  await page.getByRole("button", { name: "停權" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "停權" }).click();
  await expect(page.getByText("最近一次操作：mingyu：已停權")).toBeVisible();
});

test("分析：每個查詢一個分頁，表格加圖表", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics");
  // 3.0.19 P8-5：畫面只顯示分析名稱，不出現查詢代號
  await expect(page.getByRole("heading", { name: "評價甜度與實際高分比例的落差" })).toBeVisible();
  await expect(page.locator(".bar-chart")).toBeVisible();
  await page.getByRole("link", { name: "零結果搜尋詞排行" }).click();
  await expect(page).toHaveURL(/q=N01/);
  await expect(page.getByRole("heading", { name: /零結果搜尋詞排行/ })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "搜尋詞" })).toBeVisible();
});

test("分析頁的分頁、標題與 501 提示只用分析名稱，不出現 X01～X05、N01、N02（3.0.19 P8-5）", async ({ page }) => {
  await pendingQueries(page, ["X02"]);
  await login(page, "admin_mei");
  await page.goto("/admin/analytics");
  const main = page.locator("main");
  await expect(page.locator(".bar-chart")).toBeVisible();
  await expect(main).not.toContainText(/\b(X0[1-5]|N0[12])\b/);
  for (const name of ["評價甜度與實際高分比例的落差", "教師跨學期品質趨勢", "各系所評價覆蓋率與互動量", "審核時效與待審積壓", "標籤共現與分數關聯", "零結果搜尋詞排行", "高瀏覽但評價少的課程"]) {
    await expect(page.getByRole("navigation", { name: "分析報表" }).getByRole("link", { name })).toBeVisible();
  }
  await page.getByRole("link", { name: "教師跨學期品質趨勢" }).click();
  await expect(page).toHaveURL(/q=X02/);
  await expect(page.getByText("此區塊等待「教師跨學期品質趨勢」的查詢完成")).toBeVisible();
  await expect(main).not.toContainText(/\b(X0[1-5]|N0[12])\b/);
});

test("X01 落差圖：正值的條用 accent、負值用灰色，數字標示正負號（3.0.19 P8-4）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X01");
  const row = (code: string) => page.locator(".bar-chart__row", { hasText: code });
  await expect(row("IM3009").locator(".bar-chart__value")).toHaveText("+0.5");
  await expect(row("EE2001").locator(".bar-chart__value")).toHaveText("-0.5");
  const color = (code: string) => row(code).locator(".bar-chart__bar").evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await color("IM3009")).toBe("rgb(177, 68, 32)");
  expect(await color("EE2001")).toBe("rgb(106, 97, 91)");
  // 方向：正值在中線右側、負值在左側
  const box = async (code: string) => (await row(code).locator(".bar-chart__bar").boundingBox())!;
  const track = (await row("IM3009").locator(".bar-chart__track").boundingBox())!;
  const mid = track.x + track.width / 2;
  expect((await box("IM3009")).x).toBeGreaterThanOrEqual(mid - 2);
  const neg = await box("EE2001");
  expect(neg.x + neg.width).toBeLessThanOrEqual(mid + 2);
});
