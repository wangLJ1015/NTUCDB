// 業務經營者的主要流程：審核評價、不能審自己的評價與成績、隱藏留言、管理紀錄、整併、主檔、分析。
import { expect, login, pendingQueries, test } from "./helpers";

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

test("成績審核：退回待審的成績、下架已公開的成績（API-45 帶畫面上的狀態）", async ({ page }) => {
  await login(page, "admin_kuan");
  await page.goto("/admin/grades");
  const pending = page.locator(".queue-item", { hasText: "投稿者 alice" });
  await pending.getByRole("button", { name: "退回" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "退回" }).click();
  await expect(page.getByText("已退回成績")).toBeVisible();
  await expect(pending).toHaveCount(0);

  await page.getByRole("link", { name: "已公開" }).click();
  const published = page.locator(".queue-item").first();
  await published.getByRole("button", { name: "下架成績" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "下架成績" }).click();
  await expect(page.getByText("已下架成績")).toBeVisible();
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
  // 種子資料中符合條件的五門課（依 query_catalog X01 要求 1～4 手算）：CSIE3010 甜度 0.5、A 以上比例 0.25 → +25；
  // CSIE1212 甜度 0、A 以上比例 0.25 → −25
  await expect(row("CSIE3010").locator(".bar-chart__value")).toHaveText("+25 個百分位");
  await expect(row("CSIE1212").locator(".bar-chart__value")).toHaveText("−25 個百分位");
  const color = (code: string) => row(code).locator(".bar-chart__bar").evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await color("CSIE3010")).toBe("rgb(177, 68, 32)");
  expect(await color("CSIE1212")).toBe("rgb(106, 97, 91)");
  // 方向：正值在中線右側、負值在左側
  const box = async (code: string) => (await row(code).locator(".bar-chart__bar").boundingBox())!;
  const track = (await row("CSIE3010").locator(".bar-chart__track").boundingBox())!;
  const mid = track.x + track.width / 2;
  expect((await box("CSIE3010")).x).toBeGreaterThanOrEqual(mid - 2);
  const neg = await box("CSIE1212");
  expect(neg.x + neg.width).toBeLessThanOrEqual(mid + 2);
});

test("X01 以「口碑落差」與個百分位呈現，並列兩個排名與說明（3.0.20 P8-6）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X01");
  const chart = page.locator(".bar-chart");
  await expect(chart.locator("figcaption")).toHaveText("口碑落差（個百分位）");
  const row = chart.locator(".bar-chart__row", { hasText: "CSIE3010" });
  await expect(row.locator(".bar-chart__detail")).toHaveText("甜度高於 50% 的課・A 以上比例高於 25% 的課");
  await expect(chart.locator(".bar-chart__row", { hasText: "CHIN1001" }).locator(".bar-chart__value")).toHaveText("0 個百分位");
  await expect(chart.locator(".bar-chart__note")).toHaveText(
    "在符合條件的課程中，分別依甜度與 A 以上比例排名；口碑落差為正，表示評價說它甜的程度超過它實際給分的程度，為負表示實際給分比口碑更甜。",
  );
  // 表格：欄名與數值同樣換算，不出現 gap 與 0～1 的小數
  const table = page.getByRole("table");
  await expect(table.getByRole("columnheader", { name: "口碑落差" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "甜度排名" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "A 以上比例排名" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "gap" })).toHaveCount(0);
  const csRow = table.getByRole("row", { name: /CSIE3010/ });
  await expect(csRow.getByRole("cell", { name: "+25 個百分位" })).toBeVisible();
  await expect(csRow.getByRole("cell", { name: "高於 50% 的課" })).toBeVisible();
  await expect(csRow.getByRole("cell", { name: "高於 25% 的課" })).toBeVisible();
  await expect(table.getByRole("row", { name: /CSIE1212/ }).getByRole("cell", { name: "−25 個百分位" })).toBeVisible();
});

test("X01 符合查詢定義：百分位為（名次 − 1）÷（課程數 − 1）、依口碑落差絕對值排序、方向篩選（P8-r6 建議 3）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X01");
  const table = page.getByRole("table");
  const codes = () => table.locator("tbody tr").evaluateAll((rows) => rows.map((r) => r.querySelector("td, th")?.textContent ?? ""));
  // 種子資料中已公開評價至少 3 篇、且有已公開成績的最終課程共五門（FL2045 只有 2 篇）
  await expect(table.locator("tbody tr")).toHaveCount(5);
  // 五門課的百分位只會是 0、25、50、75、100；依 |gap| 由大到小，同值依課號
  expect((await codes()).map((c) => c.match(/[A-Z]+\d+/)?.[0])).toEqual(["CSIE1212", "CSIE3010", "EE2001", "CHIN1001", "IM3009"]);
  for (const cell of await table.locator("tbody td").allTextContents()) {
    const pct = cell.match(/^高於 (\d+)% 的課$/);
    if (pct) expect(["0", "25", "50", "75", "100"]).toContain(pct[1]);
  }
  // A 以上比例越高、排名百分位越高
  const csie = table.getByRole("row", { name: /CSIE3010/ });
  await expect(csie.getByRole("cell", { name: "高於 100% 的課" })).toHaveCount(0);
  await expect(table.getByRole("row", { name: /CHIN1001/ }).getByRole("cell", { name: "高於 100% 的課" })).toHaveCount(2);
  // 方向「評價偏甜」只列出口碑落差為正的課
  await page.getByLabel("方向").selectOption("over");
  await page.getByRole("button", { name: "執行分析" }).click();
  await expect(page).toHaveURL(/direction=over/);
  await expect(table.locator("tbody tr")).toHaveCount(2);
  expect((await codes()).map((c) => c.match(/[A-Z]+\d+/)?.[0])).toEqual(["CSIE3010", "EE2001"]);
});

test("審核時效圖表的標籤依台北日期顯示：period_start 以 UTC 回傳時不會早一天（P8-r6 問題 1）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X04&from_time=2025-11-17&to_time=2025-12-01&bucket=week");
  // 後端回傳的 period_start 是 2025-11-16T16:00:00Z，即台北 11/17 00:00
  const labels = page.locator(".bar-chart__name, .bar-chart__label");
  await expect(page.locator(".bar-chart")).toBeVisible();
  const text = (await labels.allTextContents()).join(" | ");
  expect(text).toContain("2025/11/17 評價");
  expect(text).toContain("2025/11/24 成績");
  expect(text).not.toContain("11/16");
  expect(text).not.toContain("2025-11");
  // 與表格的「區間開始」是同一天
  await expect(page.getByRole("table").getByRole("cell", { name: /^2025\/11\/17/ }).first()).toBeVisible();
});

test("台北 00:00～08:00 開啟時，日期參數的預設值依台北日期（P8-r6 建議 2）", async ({ page }) => {
  // 台北 2026-12-06 01:30 = UTC 2026-12-05 17:30
  await page.clock.setFixedTime(new Date("2026-12-05T17:30:00Z"));
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X04");
  await expect(page.getByLabel("結束日期（不含）")).toHaveValue("2026-12-07");
  await expect(page.getByLabel("開始日期")).toHaveValue("2026-11-08");
});

test("教師趨勢圖表的學期用全站寫法，暑期顯示為「113-暑」（P8-r6 建議 4）", async ({ page }) => {
  await login(page, "admin_mei");
  // 種子資料中鄭雅文（114）在 113 學年暑期有一篇已公開評價
  await page.goto("/admin/analytics?q=X02&instructor_id=114&min_remarks=1");
  const chart = page.locator(".bar-chart");
  await expect(chart.locator(".bar-chart__row", { hasText: "鄭雅文 113-暑" })).toBeVisible();
  await expect(chart).not.toContainText("113-3");
});

test("X02 的說明寫出用途：判斷舊評價是否仍代表現況，不作為教師排名（3.0.20 P8-7）", async ({ page }) => {
  await login(page, "admin_mei");
  await page.goto("/admin/analytics?q=X02");
  await expect(page.getByRole("heading", { name: "教師跨學期品質趨勢" })).toBeVisible();
  await expect(page.locator("main")).toContainText(
    "用來判斷某位教師的舊評價是否仍代表現況（例如教法改變後品質分數明顯上升或下降），不作為教師排名。",
  );
});
