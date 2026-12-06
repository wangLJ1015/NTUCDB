// 藍圖 P10：兩個前端同時連到同一個後端。每個測試開兩個獨立的 browser context（各自的 cookie，
// 模擬兩位使用者的兩個瀏覽器），驗證 SSE 同步（D-08，pages.md 第 5 節）與 T-01～T-05 的衝突處理
// （transactions.md 第 2 節）。以會自動等待的斷言判斷更新，不用固定秒數的等待。
import type { Browser, Page } from "@playwright/test";

import { apiAs, asUser, blockServerEvents, expect, gotoReady, login, test } from "./helpers";

/** 一個獨立的瀏覽器情境；username 為 null 時是訪客 */
async function openBrowser(browser: Browser, username: string | null): Promise<Page> {
  const context = await browser.newContext();
  const page = await context.newPage();
  if (username) await login(page, username);
  return page;
}

async function closeAll(...pages: Page[]): Promise<void> {
  await Promise.all(pages.map((p) => p.context().close()));
}

/** 該評價在畫面上的讚數（給螢幕閱讀器的完整數字） */
const likeCount = (scope: ReturnType<Page["locator"]>) => scope.getByRole("button", { name: /^(已)?讚/ }).locator(".rolling .visually-hidden");

/** alice 自己的待審評價（種子資料中「今年改成每兩週一次作業」那一篇）的代號 */
async function alicePendingRemark(): Promise<number> {
  const alice = await apiAs("alice");
  try {
    const me = (await (await alice.get("/api/me/activity?type=remark")).json()) as { items: { item_id: number; excerpt: string }[] };
    return me.items.find((i) => i.excerpt.startsWith("今年改成"))!.item_id;
  } finally {
    await alice.dispose();
  }
}

async function adminGet<T>(path: string): Promise<T> {
  const admin = await apiAs("admin_mei");
  try {
    const res = await admin.get(path);
    expect(res.ok()).toBe(true);
    return (await res.json()) as T;
  } finally {
    await admin.dispose();
  }
}

/** 這份評價的管理紀錄動作（新到舊） */
async function remarkLogs(remarkId: number): Promise<string[]> {
  const logs = await adminGet<{ items: { action: string }[] }>(`/api/admin/logs?target_type=remark&remark_id=${remarkId}`);
  return logs.items.map((l) => l.action);
}

test.describe("同步（SSE）", () => {
  test("同一課程頁：一邊按讚，另一邊的讚數跟著更新", async ({ browser }) => {
    const member = await openBrowser(browser, "mingyu");
    const visitor = await openBrowser(browser, null);
    try {
      await gotoReady(visitor, "/courses/IM3009");
      const entry = visitor.locator(".review", { hasText: "每週的 SQL 作業很練功" });
      await expect(likeCount(entry)).toHaveText("24");

      await gotoReady(member, "/remarks/9001");
      await member.getByRole("button", { name: /^讚/ }).click();
      await expect(member.getByRole("button", { name: /^已讚/ })).toHaveAccessibleName(/25$/);
      // 另一個瀏覽器沒有任何操作，由 remark.liked 事件讓評價列表重新讀取
      await expect(likeCount(entry)).toHaveText("25");
    } finally {
      await closeAll(member, visitor);
    }
  });

  test("SSE 斷線期間的更新：重新連上後重新讀取，回到和伺服器一致（3.0.25 P10-2）", async ({ browser }) => {
    const visitor = await openBrowser(browser, null);
    let requests = 0;
    let markReconnecting!: () => void;
    const reconnecting = new Promise<void>((resolve) => (markReconnecting = resolve));
    let endOutage!: () => void;
    const outage = new Promise<void>((resolve) => (endOutage = resolve));
    await visitor.route(
      (url) => url.pathname === "/api/events",
      async (route) => {
        requests += 1;
        // 第一次連線：連上後隨即中斷，瀏覽器在 100ms 後自動重連
        if (requests === 1) return route.fulfill({ status: 200, contentType: "text/event-stream", body: "retry: 100\n\n" });
        // 重連的請求先擋住，模擬網路中斷；這段期間後端廣播的事件都收不到
        if (requests === 2) {
          markReconnecting();
          await outage;
        }
        return route.fallback();
      },
    );
    try {
      await gotoReady(visitor, "/courses/IM3009");
      const entry = visitor.locator(".review", { hasText: "每週的 SQL 作業很練功" });
      await expect(likeCount(entry)).toHaveText("24");
      await reconnecting;

      // 斷線期間別人按讚，remark.liked 事件沒有送到這個畫面
      expect(await asUser("mingyu", "PUT", "/remarks/9001/like")).toBe(200);
      await expect(likeCount(entry)).toHaveText("24");

      // 網路恢復、重新連上後，同步事件涵蓋的查詢重新讀取
      endOutage();
      await expect(likeCount(entry)).toHaveText("25");
    } finally {
      endOutage();
      await closeAll(visitor);
    }
  });

  test("新的評價送出後，業務經營者的佇列同步出現並標示、播報", async ({ browser }) => {
    const author = await openBrowser(browser, "alice");
    const admin = await openBrowser(browser, "admin_mei");
    try {
      await admin.goto("/admin/remarks");
      await expect(admin.locator(".queue-item").first()).toBeVisible();

      await author.goto("/remarks/new?course=CSIE3010");
      await author.getByRole("radio", { name: /CSIE3010 資料庫系統概論/ }).check();
      for (const label of ["品質", "涼度", "甜度", "扎實度"]) {
        await author.getByRole("group", { name: label }).getByRole("radio", { name: "4" }).check();
      }
      await author.getByLabel("內文").fill("同步展示：剛送出的評價。");
      await author.getByRole("button", { name: "發表評價" }).click();
      await expect(author.getByRole("heading", { name: "已送出評價" })).toBeVisible();

      const fresh = admin.locator(".queue-item", { hasText: "同步展示：剛送出的評價。" });
      await expect(fresh).toBeVisible();
      await expect(fresh).toHaveClass(/\bfresh\b/);
      await expect(admin.locator("[aria-live=polite].visually-hidden")).toContainText("「待審」列表新增 1 份評價：CSIE3010 同步展示：剛送出的評價。");
      // 原本就在的項目不標示
      await expect(admin.locator(".queue-item", { hasText: "期中考平均不到四十分" })).not.toHaveClass(/\bfresh\b/);
    } finally {
      await closeAll(author, admin);
    }
  });

  test("兩位業務經營者開同一佇列：一邊核准，另一邊的項目移除並以提示說明", async ({ browser }) => {
    const first = await openBrowser(browser, "admin_mei");
    const second = await openBrowser(browser, "admin_kuan");
    try {
      await first.goto("/admin/remarks");
      await second.goto("/admin/remarks");
      const onSecond = second.locator(".queue-item", { hasText: "今年改成每兩週一次作業" });
      await expect(onSecond).toBeVisible();

      await first.locator(".queue-item", { hasText: "今年改成每兩週一次作業" }).getByRole("button", { name: "核准" }).click();
      await expect(first.getByText("已核准，評價已公開")).toBeVisible();

      await expect(onSecond).toHaveCount(0);
      await expect(second.locator(".notice", { hasText: "1 份評價已不在「待審」列表，可能已由其他業務經營者處理" })).toBeVisible();
      // 自己核准的一方只看到自己的結果，不另外提示「被其他人處理」
      await expect(first.locator(".notice", { hasText: "可能已由其他業務經營者處理" })).toHaveCount(0);
    } finally {
      await closeAll(first, second);
    }
  });

  test("整併時開著舊課程頁的瀏覽器導向新課程", async ({ browser }) => {
    const admin = await openBrowser(browser, "admin_mei");
    const visitor = await openBrowser(browser, null);
    try {
      await gotoReady(visitor, "/courses/EE2001");
      await expect(visitor.getByRole("heading", { level: 1 })).toContainText("電路學");

      await admin.goto("/admin/merge");
      await admin.getByLabel("舊課號（來源）").fill("EE2001");
      await admin.getByLabel("新課號（目標）").fill("FL2045");
      await admin.getByRole("button", { name: "預覽影響範圍" }).click();
      await admin.getByRole("button", { name: "執行整併" }).click();
      const dialog = admin.getByRole("dialog");
      await dialog.getByLabel(/原因/).fill("同步展示");
      await dialog.getByRole("button", { name: "執行整併" }).click();
      await expect(admin.getByText("已完成整併")).toBeVisible();

      // course.changed 讓課程資料重新讀取，回應帶 redirect_to 後導向新課程
      await expect(visitor).toHaveURL(/\/courses\/FL2045$/);
      await expect(visitor.getByText("（原本開啟的是 EE2001 電路學）")).toBeVisible();
    } finally {
      await closeAll(admin, visitor);
    }
  });
});

test.describe("併行衝突（T-01～T-05）", () => {
  test("T-01 兩人同時按讚同一篇評價：讚數各算一次，兩邊最後一致", async ({ browser }) => {
    const a = await openBrowser(browser, "mingyu");
    const b = await openBrowser(browser, "admin_kuan");
    try {
      await gotoReady(a, "/remarks/9001");
      await gotoReady(b, "/remarks/9001");
      await expect(likeCount(a.locator("main"))).toHaveText("24");
      await Promise.all([a.getByRole("button", { name: /^讚/ }).click(), b.getByRole("button", { name: /^讚/ }).click()]);
      // 各自先樂觀更新為 25，收到對方的 remark.liked 後重新讀取為 26
      for (const page of [a, b]) {
        await expect(page.getByRole("button", { name: /^已讚/ })).toHaveAttribute("aria-pressed", "true");
        await expect(likeCount(page.locator("main"))).toHaveText("26");
      }
      const res = await a.request.get("/api/remarks/9001");
      expect(((await res.json()) as { like_count: number }).like_count).toBe(26);
    } finally {
      await closeAll(a, b);
    }
  });

  test("T-02 兩位業務經營者審同一份評價：後送出者看到「狀態已改變」，佇列重新讀取", async ({ browser }) => {
    const first = await openBrowser(browser, "admin_mei");
    const second = await openBrowser(browser, "admin_kuan");
    try {
      // 擋掉後送出者的同步事件，重現「畫面還沒更新就按下」的情況
      await blockServerEvents(second);
      await first.goto("/admin/remarks");
      await second.goto("/admin/remarks");
      const item = (p: Page) => p.locator(".queue-item", { hasText: "今年改成每兩週一次作業" });
      await expect(item(second)).toBeVisible();

      await item(first).getByRole("button", { name: "退回" }).click();
      await first.getByRole("dialog").getByLabel(/原因/).fill("沒有具體說明課程內容");
      await first.getByRole("dialog").getByRole("button", { name: "退回" }).click();
      await expect(first.getByText("已退回評價")).toBeVisible();

      await item(second).getByRole("button", { name: "核准" }).click();
      await expect(second.locator(".notice", { hasText: "狀態已改變（可能已被其他人處理）" })).toBeVisible();
      await expect(item(second)).toHaveCount(0);
      // 退回的結果沒有被覆蓋：這份評價只有一筆管理紀錄，狀態維持退回
      expect(await remarkLogs(await alicePendingRemark())).toEqual(["Reject"]);
    } finally {
      await closeAll(first, second);
    }
  });

  test("T-02 兩位業務經營者同時按下核准：恰好一方成功", async ({ browser }) => {
    const first = await openBrowser(browser, "admin_mei");
    const second = await openBrowser(browser, "admin_kuan");
    try {
      // 兩邊都擋掉同步事件，讓兩個請求都在畫面更新前送出
      await blockServerEvents(first);
      await blockServerEvents(second);
      await first.goto("/admin/remarks");
      await second.goto("/admin/remarks");
      const approve = (p: Page) => p.locator(".queue-item", { hasText: "期中考平均不到四十分" }).getByRole("button", { name: "核准" });
      await expect(approve(first)).toBeVisible();
      await expect(approve(second)).toBeVisible();
      await Promise.all([approve(first).click(), approve(second).click()]);

      const outcome = async (p: Page) => {
        const ok = p.locator(".notice", { hasText: "已核准，評價已公開" });
        const conflict = p.locator(".notice", { hasText: "狀態已改變（可能已被其他人處理）" });
        await expect(ok.or(conflict)).toBeVisible();
        return (await ok.count()) > 0 ? "ok" : "conflict";
      };
      const results = [await outcome(first), await outcome(second)].sort();
      expect(results).toEqual(["conflict", "ok"]);
    } finally {
      await closeAll(first, second);
    }
  });

  test("T-03 兩人同時投稿同一班次的第一份成績：一份直接公開、一份待審", async ({ browser }) => {
    const a = await openBrowser(browser, "alice");
    const b = await openBrowser(browser, "mingyu");
    try {
      for (const [page, aPlus] of [
        [a, "60"],
        [b, "40"],
      ] as const) {
        await page.goto("/grades/new?course=FIN3001");
        await page.getByRole("radio", { name: /FIN3001 財務管理[\s\S]*第 01 班/ }).check();
        await page.getByLabel("A+", { exact: true }).fill(aPlus);
        await page.getByLabel("A", { exact: true }).fill("30");
      }
      await Promise.all([a.getByRole("button", { name: "投稿成績" }).click(), b.getByRole("button", { name: "投稿成績" }).click()]);
      const titles = await Promise.all(
        [a, b].map(async (page) => {
          const heading = page.getByRole("heading", { name: /已收到成績投稿/ });
          await expect(heading).toBeVisible();
          return heading.innerText();
        }),
      );
      expect(titles.sort()).toEqual(["已收到成績投稿，已直接公開", "已收到成績投稿，等待審核"]);
    } finally {
      await closeAll(a, b);
    }
  });

  test("T-04 作者修改時業務經營者以舊版本核准：提示內容已被修改，重新讀取後再核准", async ({ browser }) => {
    const author = await openBrowser(browser, "alice");
    const admin = await openBrowser(browser, "admin_mei");
    try {
      const remarkId = await alicePendingRemark();
      // 擋掉業務經營者的同步事件，畫面停在修改前的版本
      await blockServerEvents(admin);
      await admin.goto("/admin/remarks");
      const item = admin.locator(".queue-item").filter({ has: admin.getByText(/今年改成每兩週一次作業|作者修改後的內容/) });
      await expect(item).toContainText("今年改成每兩週一次作業");

      await author.goto(`/remarks/${remarkId}/edit`);
      await author.getByLabel("內文").fill("作者修改後的內容：期末考改成開書考。");
      await author.getByRole("button", { name: "儲存修改" }).click();
      await expect(author.getByRole("heading", { name: "已儲存修改" })).toBeVisible();

      await item.getByRole("button", { name: "核准" }).click();
      await expect(admin.locator(".notice", { hasText: "內容已被修改，請重新載入後再試" })).toBeVisible();
      // 佇列重新讀取，顯示作者修改後的內容；確認後再核准
      await expect(item).toContainText("作者修改後的內容：期末考改成開書考。");
      await item.getByRole("button", { name: "核准" }).click();
      await expect(admin.locator(".notice", { hasText: "已核准，評價已公開" })).toBeVisible();

      await author.goto(`/remarks/${remarkId}`);
      await expect(author.getByText("作者修改後的內容：期末考改成開書考。")).toBeVisible();
    } finally {
      await closeAll(author, admin);
    }
  });

  test("T-05 整併的同時在舊課程發表評價：評價沒有遺失，落在新課程", async ({ browser }) => {
    const admin = await openBrowser(browser, "admin_mei");
    const author = await openBrowser(browser, "alice");
    try {
      await author.goto("/remarks/new?course=EE2001");
      await author.getByRole("radio", { name: /EE2001 電路學/ }).check();
      for (const label of ["品質", "涼度", "甜度", "扎實度"]) {
        await author.getByRole("group", { name: label }).getByRole("radio", { name: "3" }).check();
      }
      await author.getByLabel("內文").fill("整併同時送出的評價。");

      // 整併前 EE2001 的所有評價（各種狀態）
      const before: number[] = [];
      for (const status of ["Pending", "Published", "Hidden", "Rejected", "Deleted"]) {
        const page = await adminGet<{ items: { remark_id: number }[] }>(`/api/admin/remarks?status=${status}&course_code=EE2001&limit=100`);
        before.push(...page.items.map((r) => r.remark_id));
      }
      expect(before.length).toBeGreaterThan(0);

      await admin.goto("/admin/merge");
      await admin.getByLabel("舊課號（來源）").fill("EE2001");
      await admin.getByLabel("新課號（目標）").fill("FL2045");
      await admin.getByRole("button", { name: "預覽影響範圍" }).click();
      await admin.getByRole("button", { name: "執行整併" }).click();
      const dialog = admin.getByRole("dialog");
      await dialog.getByLabel(/原因/).fill("併行展示");

      const mergeResponse = admin.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname === "/api/admin/courses/EE2001/merge");
      await Promise.all([dialog.getByRole("button", { name: "執行整併" }).click(), author.getByRole("button", { name: "發表評價" }).click()]);
      await expect(admin.getByText("已完成整併")).toBeVisible();
      await expect(author.getByRole("heading", { name: "已送出評價" })).toBeVisible();

      await author.getByRole("link", { name: "看這篇評價" }).click();
      await expect(author.getByText("整併同時送出的評價。")).toBeVisible();
      const remarkId = Number(new URL(author.url()).pathname.split("/").pop());
      const res = await author.request.get(`/api/remarks/${remarkId}`);
      expect(((await res.json()) as { course_code: string }).course_code).toBe("FL2045");
      // 與 scripts/concurrency_demo.py 相同的核對（3.0.25 P10-4）：整併前的每一份評價都有「移動」的管理紀錄，
      // 紀錄筆數等於整併回應的 logged_remark_count。新評價若先寫入也會被記到；若等整併提交後才寫入，直接落在新課程而不需要紀錄
      const { logged_remark_count: logged } = (await (await mergeResponse).json()) as { logged_remark_count: number };
      const logs = await adminGet<{ items: { remark: { remark_id: number } }[] }>("/api/admin/logs?target_type=remark&action=Move&course_code=FL2045&limit=100");
      const moved = logs.items.map((l) => l.remark.remark_id).filter((id) => before.includes(id) || id === remarkId);
      expect(moved.length).toBe(logged);
      expect(new Set(moved).size).toBe(moved.length);
      for (const id of before) expect(moved).toContain(id);
      expect([before.length, before.length + 1]).toContain(logged);
      expect(moved.includes(remarkId)).toBe(logged === before.length + 1);
    } finally {
      await closeAll(admin, author);
    }
  });
});
