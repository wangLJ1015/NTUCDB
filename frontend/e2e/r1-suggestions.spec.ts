// P8-r1 建議 5～10 的回歸測試（wangLJ1015 裁決照建議處理）。
import { apiAs, blockServerEvents, expect, gotoReady, login, slowApi, test } from "./helpers";

test("課程頁的評價列表按讚時立即更新（樂觀更新），不必等伺服器回應", async ({ page }) => {
  await login(page, "mingyu");
  await gotoReady(page, "/courses/IM3009");
  const review = page.locator(".review", { hasText: "每週的 SQL 作業很練功" });
  const like = review.getByRole("button", { name: /^讚/ });
  await expect(like).toHaveAttribute("aria-pressed", "false");
  await expect(like).toContainText("24");
  // 伺服器回應延遲 3 秒：按下後畫面要先更新
  await slowApi(page, 3000);
  await like.click();
  await expect(review.getByRole("button", { name: /^已讚/ })).toHaveAttribute("aria-pressed", "true", { timeout: 1000 });
  await expect(review.getByRole("button", { name: /^已讚/ })).toContainText("25", { timeout: 1000 });
  await review.getByRole("button", { name: "收藏" }).click();
  await expect(review.getByRole("button", { name: "已收藏" })).toBeVisible({ timeout: 1000 });
});

test("修改留言時畫面上只有一個主要動作", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/remarks/9001");
  await expect(page.getByRole("button", { name: "送出留言" })).toBeVisible();
  await page.getByRole("button", { name: "修改留言" }).click();
  await expect(page.getByRole("button", { name: "儲存留言" })).toBeVisible();
  await expect(page.getByRole("button", { name: "送出留言" })).toHaveCount(0);
  await expect(page.locator(".remark-page .button-primary:visible")).toHaveCount(1);
  await page.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("button", { name: "送出留言" })).toBeVisible();
});

test("管理紀錄：按上一頁時輸入框跟著網址還原", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/logs");
  await page.getByLabel("課號").fill("IM3009");
  await page.getByRole("button", { name: "套用篩選" }).click();
  await expect(page).toHaveURL(/course_code=IM3009/);
  await page.goBack();
  await expect(page).not.toHaveURL(/course_code=/);
  await expect(page.getByLabel("課號")).toHaveValue("");
});

test("分析與整併：按上一頁時輸入框跟著網址還原", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X01");
  await page.getByLabel("至少幾篇已公開評價").fill("7");
  await page.getByRole("button", { name: "執行分析" }).click();
  await expect(page).toHaveURL(/min_remarks=7/);
  await page.goBack();
  await expect(page.getByLabel("至少幾篇已公開評價")).toHaveValue("3");

  await page.goto("/admin/merge?from=CSIE3010&into=IM3009");
  await page.getByLabel("舊課號（來源）").fill("EE2001");
  await page.getByRole("button", { name: "預覽影響範圍" }).click();
  await expect(page).toHaveURL(/from=EE2001/);
  await page.goBack();
  await expect(page.getByLabel("舊課號（來源）")).toHaveValue("CSIE3010");
});

test("CPU 變慢時按上一頁，輸入框仍跟著網址還原（網址更新與畫面同步渲染）", async ({ page }) => {
  // 路由預設以 transition 更新畫面；送出後還沒渲染就按上一頁時，以網址參數為 key 的輸入框不會重建。
  // 以 CPU 節流重現 CI 較慢的環境（Chromium 的 DevTools Protocol）
  await login(page, "admin_mei");
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });

  await page.goto("/admin/merge?from=CSIE3010&into=IM3009");
  await page.getByLabel("舊課號（來源）").fill("EE2001");
  await page.getByRole("button", { name: "預覽影響範圍" }).click();
  await expect(page).toHaveURL(/from=EE2001/);
  await page.goBack();
  await expect(page.getByLabel("舊課號（來源）")).toHaveValue("CSIE3010");

  await page.goto("/admin/logs");
  await page.getByLabel("課號").fill("IM3009");
  await page.getByRole("button", { name: "套用篩選" }).click();
  await expect(page).toHaveURL(/course_code=IM3009/);
  await page.goBack();
  await expect(page.getByLabel("課號")).toHaveValue("");

  await page.goto("/admin/analytics?q=X01");
  await page.getByLabel("至少幾篇已公開評價").fill("7");
  await page.getByRole("button", { name: "執行分析" }).click();
  await expect(page).toHaveURL(/min_remarks=7/);
  await page.goBack();
  await expect(page.getByLabel("至少幾篇已公開評價")).toHaveValue("3");
});

test("一般使用者的操作遇到 409 時提示並自動重新讀取", async ({ page }) => {
  // 擋掉同步事件，畫面不會先收到別處撤回的更新
  await blockServerEvents(page);
  await login(page, "alice");
  await page.goto("/me");
  const withdraw = page.locator(".activity", { hasText: "今年改成每兩週一次作業" }).getByRole("button", { name: "撤回評價" });
  await expect(withdraw).toBeVisible();
  // 先在別處撤回（同一個帳號在另一個瀏覽器）
  const other = await apiAs("alice");
  const me = (await (await other.get("/api/me/activity?type=remark")).json()) as { items: { item_id: number; excerpt: string }[] };
  const item = me.items.find((i) => i.excerpt.startsWith("今年改成"))!;
  expect((await other.delete(`/api/remarks/${item.item_id}`)).ok()).toBe(true);
  await other.dispose();
  await withdraw.click();
  await page.getByRole("dialog").getByRole("button", { name: "撤回評價" }).click();
  // 提示放在全站的提示訊息（對話框會因重新讀取而關閉）
  await expect(page.locator(".notice", { hasText: "狀態已改變（可能已被其他人處理）" })).toBeVisible();
  // 自動重新讀取後，列表顯示已刪除且不再有撤回按鈕
  await expect(page.locator(".activity", { hasText: "今年改成每兩週一次作業" }).getByText("已刪除", { exact: true })).toBeVisible();
  await expect(withdraw).toHaveCount(0);
});

test.describe("單欄時的焦點順序與畫面順序一致", () => {
  test.use({ viewport: { width: 375, height: 812 } });

  test("課程頁：成績 → 班次 → 篩選 → 評語 → 站外文章", async ({ page }) => {
    await page.goto("/courses/IM3009");
    await expect(page.getByRole("heading", { name: /站外文章/ })).toBeVisible();
    const order = await page.evaluate(() =>
      ["grades-title", "offerings-title", "kind-label", "reviews-title", "articles-title"].map((id) => {
        const el = document.getElementById(id)!;
        return { id, top: el.getBoundingClientRect().top };
      }),
    );
    const domOrder = await page.evaluate(() => {
      const ids = ["grades-title", "offerings-title", "kind-label", "reviews-title", "articles-title"];
      const all = [...document.querySelectorAll("[id]")].map((e) => e.id).filter((id) => ids.includes(id));
      return all;
    });
    expect(domOrder).toEqual(["grades-title", "offerings-title", "kind-label", "reviews-title", "articles-title"]);
    const tops = order.map((o) => o.top);
    expect([...tops].sort((a, b) => a - b)).toEqual(tops);
  });
});
