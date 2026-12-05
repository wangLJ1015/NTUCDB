// 藍圖 3.0.18 UX-1～UX-4：互動與動態。共通限制的查核：按讚、展開與表單錯誤在一般模式與
// reducedMotion: 'reduce' 下各走一次，最後的結果相同；減少動態時沒有位移、縮放與晃動。
import { expect, test, type Page } from "@playwright/test";

import { login } from "./helpers";

/** 在同一個分頁中以另一位使用者的身分呼叫模擬後端，模擬「別人」的操作經由 SSE 同步過來 */
async function asUser(page: Page, userId: number, method: string, path: string, body: unknown = {}): Promise<number> {
  return page.evaluate(
    async ([uid, m, p, b]) => {
      // 由 Vite 提供的同一個模組，與頁面使用的模擬後端共用資料
      const url = "/src/mock/server.ts";
      const mock = (await import(/* @vite-ignore */ url)) as { handleMockRequest: (m: string, p: string, b: unknown) => Promise<{ status: number }> };
      const saved = window.sessionStorage.getItem("ntucdb_mock_session");
      window.sessionStorage.setItem("ntucdb_mock_session", String(uid));
      try {
        return (await mock.handleMockRequest(m, p, b)).status;
      } finally {
        // 回應後才廣播事件（setTimeout），所以事件觸發的重新讀取會用原本的登入身分
        if (saved === null) window.sessionStorage.removeItem("ntucdb_mock_session");
        else window.sessionStorage.setItem("ntucdb_mock_session", saved);
      }
    },
    [userId, method, path, body] as const,
  );
}

const MINGYU = 5;
const ADMIN_KUAN = 2;

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test.describe(`動態（reducedMotion: ${reducedMotion}）`, () => {
    test.use({ reducedMotion });

    test("按讚：結果顯示在按鈕上，讚數只換有變的位數；連按兩次會反轉，結果與伺服器一致", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/remarks/9002");
      const like = page.getByRole("button", { name: /^(已)?讚/ });
      await expect(like).toHaveAttribute("aria-pressed", "false");
      await expect(like.locator(".rolling .visually-hidden")).toHaveText("11");

      await like.click();
      await expect(like).toHaveAttribute("aria-pressed", "true");
      await expect(like).toHaveAccessibleName(/^已讚\s*12$/);
      // 動畫結束後只留下新的數字；個位數改變、十位數不動
      await expect(like.locator(".rolling__glyph:not(.rolling__glyph--out)")).toHaveText(["1", "2"]);
      await expect(like.locator(".rolling__glyph--out")).toHaveCount(0);

      // 不鎖住按鈕：馬上再按一次就反轉
      await like.click();
      await like.click();
      await like.click();
      await expect(like).toHaveAttribute("aria-pressed", "false");
      await expect(like.locator(".rolling .visually-hidden")).toHaveText("11");
      await expect(like.locator(".rolling__glyph--out")).toHaveCount(0);
      await page.reload();
      await expect(page.getByRole("button", { name: /^讚/ })).toHaveAttribute("aria-pressed", "false");
      await expect(page.getByRole("button", { name: /^讚/ }).locator(".rolling .visually-hidden")).toHaveText("11");

      // 收藏：「收藏」與「已收藏」
      await page.getByRole("button", { name: "收藏", exact: true }).click();
      await expect(page.getByRole("button", { name: "已收藏", exact: true })).toHaveAttribute("aria-pressed", "true");
    });

    test("按讚失敗時數字與圖示回復原狀，訊息顯示在按鈕旁", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/remarks/9002");
      const like = page.getByRole("button", { name: /^讚/ });
      await expect(like).toBeVisible();
      // 不發事件，讓畫面停在已公開的狀態，再由業務經營者隱藏這篇評價
      await page.evaluate(() => window.localStorage.setItem("ntucdb_mock_events", "off"));
      expect(await asUser(page, ADMIN_KUAN, "POST", "/admin/remarks/9002/hide", { reason: "測試" })).toBe(200);
      await like.click();
      await expect(page.locator(".interactions").getByRole("alert")).toContainText("按讚失敗");
      await expect(like).toHaveAttribute("aria-pressed", "false");
      await expect(like.locator(".rolling .visually-hidden")).toHaveText("11");
    });

    test("長評語展開與收合：以 grid-template-rows 長高，收合後恢復省略", async ({ page }) => {
      await page.goto("/courses/IPCS50120");
      const review = page.locator(".review", { hasText: "這門課是三位老師合開" });
      const toggle = review.getByRole("button", { name: "展開全文" });
      await expect(toggle).toBeVisible();
      const clamp = review.locator(".clamp");
      const text = clamp.locator(".clamp__text");
      const collapsed = (await clamp.boundingBox())!.height;
      await expect(text).toHaveClass(/clamp__text--clamped/);

      await toggle.click();
      await expect(review.getByRole("button", { name: "收合" })).toHaveAttribute("aria-expanded", "true");
      await expect(text).not.toHaveClass(/clamp__text--clamped/);
      await expect.poll(async () => (await clamp.boundingBox())!.height).toBeGreaterThan(collapsed + 20);
      await expect.poll(() => text.evaluate((el) => el.scrollHeight - el.clientHeight)).toBeLessThanOrEqual(1);

      await review.getByRole("button", { name: "收合" }).click();
      await expect(review.getByRole("button", { name: "展開全文" })).toHaveAttribute("aria-expanded", "false");
      await expect(text).toHaveClass(/clamp__text--clamped/);
      await expect.poll(async () => Math.round((await clamp.boundingBox())!.height)).toBe(Math.round(collapsed));
    });

    test("手機版的篩選與排序面板：收合時不能取得焦點，展開後可以操作", async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 800 });
      await page.goto("/search");
      const toggle = page.getByRole("button", { name: /篩選與排序/ });
      await expect(toggle).toHaveAttribute("aria-expanded", "false");
      const panel = page.locator("#filters-mobile");
      await expect(panel.getByRole("combobox", { name: "系所" })).toBeHidden();
      await toggle.click();
      await expect(toggle).toHaveAttribute("aria-expanded", "true");
      await panel.getByRole("combobox", { name: "平均分數至少" }).selectOption("4");
      await expect(page).toHaveURL(/min_avg=4/);
      await toggle.click();
      await expect(panel.getByRole("combobox", { name: "系所" })).toBeHidden();
    });

    test("表單驗證失敗：第一個出錯的欄位取得焦點，減少動態時不晃動", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/remarks/new");
      // 記錄被加上 shake 的元素與當時的 animation-name（動畫只有 360ms，事後查不到）
      await page.evaluate(() => {
        const w = window as unknown as { __shakes: { cls: string; animation: string }[] };
        w.__shakes = [];
        new MutationObserver((records) => {
          for (const r of records) {
            const el = r.target as HTMLElement;
            if (el.classList.contains("shake")) w.__shakes.push({ cls: el.className, animation: getComputedStyle(el).animationName });
          }
        }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["class"] });
      });
      await page.getByRole("button", { name: "發表評價" }).click();
      await expect(page.getByText("請選擇班次")).toBeVisible();
      await expect(page.getByText("請選擇品質的分數")).toBeVisible();
      // 第一個出錯的是班次：焦點移到找班次的輸入框
      const keyword = page.getByRole("textbox", { name: "課名或課號" });
      await expect(keyword).toBeFocused();
      const shakes = await page.evaluate(() => (window as unknown as { __shakes: { cls: string; animation: string }[] }).__shakes);
      expect(shakes.length).toBeGreaterThan(0);
      expect(shakes[0].cls).toMatch(/\bpicker\b/);
      expect(shakes[0].animation).toBe(reducedMotion === "reduce" ? "none" : "shake");

      // 選好班次後再送出：焦點移到第一個沒選的分數
      await keyword.fill("IM3009");
      await page.getByRole("radio", { name: /IM3009 資料庫管理/ }).first().check();
      await page.getByRole("button", { name: "發表評價" }).click();
      await expect(page.getByRole("group", { name: "品質" }).getByRole("radio", { name: "1" })).toBeFocused();
    });

    test("伺服器回 422 時：出錯的欄位取得焦點並晃動（P8-r3 建議 3）", async ({ page }) => {
      // 登入時密碼錯誤依 api_spec 回 401 invalid_credentials，不是 422；這裡用修改密碼時「目前的密碼」錯誤（API-05 回 422）
      await login(page, "alice");
      await page.goto("/me/settings");
      await page.evaluate(() => {
        const w = window as unknown as { __shakes: { cls: string; animation: string }[] };
        w.__shakes = [];
        new MutationObserver((records) => {
          for (const r of records) {
            const el = r.target as HTMLElement;
            if (el.classList.contains("shake")) w.__shakes.push({ cls: el.className, animation: getComputedStyle(el).animationName });
          }
        }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["class"] });
      });
      await page.getByLabel("目前的密碼").fill("wrong-password");
      await page.getByLabel("新密碼", { exact: true }).fill("another-password");
      await page.getByLabel("再輸入一次新密碼").fill("another-password");
      await page.getByRole("button", { name: "修改密碼" }).click();
      await expect(page.getByText("目前的密碼不正確")).toBeVisible();
      await expect(page.getByLabel("目前的密碼")).toBeFocused();
      await expect(page.getByLabel("目前的密碼")).toHaveAttribute("aria-invalid", "true");
      const shakes = await page.evaluate(() => (window as unknown as { __shakes: { cls: string; animation: string }[] }).__shakes);
      // 重新播放晃動時會先移除再加上 class，同一次送出可能記到兩筆；都是同一個欄位
      expect(shakes.length).toBeGreaterThan(0);
      for (const sh of shakes) expect(sh.cls.split(" ")).toContain("field");
      expect(shakes[0].animation).toBe(reducedMotion === "reduce" ? "none" : "shake");
    });

    test("載入時評語與 AI 摘要直接以收合高度出現，不會從 0 長出來（P8-r3 建議 2）", async ({ page }) => {
      // 每個 .clamp 一出現就逐格記錄高度，持續 400ms；結束時標記 done
      await page.addInitScript(() => {
        const w = window as unknown as { __clamps: { samples: number[]; done: boolean }[] };
        w.__clamps = [];
        const watch = (el: HTMLElement) => {
          const entry = { samples: [] as number[], done: false };
          w.__clamps.push(entry);
          const start = performance.now();
          const tick = () => {
            entry.samples.push(el.getBoundingClientRect().height);
            if (performance.now() - start < 400) requestAnimationFrame(tick);
            else entry.done = true;
          };
          requestAnimationFrame(tick);
        };
        new MutationObserver((records) => {
          for (const r of records)
            r.addedNodes.forEach((n) => {
              if (!(n instanceof HTMLElement)) return;
              if (n.matches(".clamp")) watch(n);
              n.querySelectorAll<HTMLElement>(".clamp").forEach(watch);
            });
        }).observe(document, { subtree: true, childList: true });
      });
      await page.goto("/courses/IPCS50120");
      await expect(page.locator(".review").first()).toBeVisible();
      type Clamp = { samples: number[]; done: boolean };
      const clamps = () => page.evaluate(() => (window as unknown as { __clamps: Clamp[] }).__clamps);
      // AI 摘要與兩篇評語都取樣完畢（以會自動等待的斷言判斷，不用固定秒數，P8-r4 建議 3）
      await expect.poll(async () => (await clamps()).filter((c) => c.done).length).toBeGreaterThanOrEqual(3);
      await expect.poll(async () => (await clamps()).every((c) => c.done)).toBe(true);
      for (const { samples } of await clamps()) {
        // 機器忙時 400ms 內的畫格可能不多，至少要有兩格才能比較
        expect(samples.length).toBeGreaterThanOrEqual(2);
        expect(samples[0]).toBeGreaterThan(0);
        const last = samples[samples.length - 1];
        for (const h of samples) expect(Math.abs(h - last)).toBeLessThanOrEqual(1);
      }
    });

    test("按讚前後「讚」按鈕寬度與「收藏」按鈕位置不變，9 變 10 也一樣（P8-r4 建議 2）", async ({ page }) => {
      await login(page, "mingyu");
      await page.goto("/remarks/9004");
      const like = page.getByRole("button", { name: /^(已)?讚/ });
      const bookmark = page.getByRole("button", { name: /收藏$/ });
      const count = like.locator(".rolling .visually-hidden");
      await expect(count).toHaveText("5");
      // 其他四位使用者按讚，經由同步事件更新成 9
      for (const uid of [2, 3, 4, 8]) expect(await asUser(page, uid, "PUT", "/remarks/9004/like")).toBe(200);
      await expect(count).toHaveText("9");
      await expect(like.locator(".rolling__glyph--out")).toHaveCount(0);

      const measure = async () => {
        const l = (await like.boundingBox())!;
        const b = (await bookmark.boundingBox())!;
        return { likeWidth: l.width, likeHeight: l.height, bookmarkX: b.x, bookmarkY: b.y, bookmarkWidth: b.width };
      };
      const before = await measure();
      await like.click();
      await expect(count).toHaveText("10");
      await expect(like).toHaveAttribute("aria-pressed", "true");
      // 動畫途中與結束後都量一次
      expect(await measure()).toEqual(before);
      await expect(like.locator(".rolling__glyph--out")).toHaveCount(0);
      expect(await measure()).toEqual(before);

      await bookmark.click();
      await expect(page.getByRole("button", { name: "已收藏", exact: true })).toHaveAttribute("aria-pressed", "true");
      expect(await measure()).toEqual(before);
    });

    test("刪除帳號的密碼錯誤（422）：密碼欄位取得焦點並晃動（P8-r4 問題 1）", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/me/settings");
      await page.getByRole("button", { name: "刪除帳號", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await page.evaluate(() => {
        const w = window as unknown as { __shakes: { cls: string; animation: string }[] };
        w.__shakes = [];
        new MutationObserver((records) => {
          for (const r of records) {
            const el = r.target as HTMLElement;
            if (el.classList.contains("shake")) w.__shakes.push({ cls: el.className, animation: getComputedStyle(el).animationName });
          }
        }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["class"] });
      });
      await dialog.getByLabel("密碼").fill("wrong-password");
      await dialog.getByRole("button", { name: "永久刪除帳號" }).click();
      await expect(dialog.getByLabel("密碼")).toHaveAttribute("aria-invalid", "true");
      await expect(dialog.getByLabel("密碼")).toBeFocused();
      const shakes = await page.evaluate(() => (window as unknown as { __shakes: { cls: string; animation: string }[] }).__shakes);
      expect(shakes.length).toBeGreaterThan(0);
      for (const sh of shakes) expect(sh.cls.split(" ")).toContain("field");
      expect(shakes[0].animation).toBe(reducedMotion === "reduce" ? "none" : "shake");
      // 帳號沒有被刪除
      await expect(page.getByText("目前登入：alice")).toBeVisible();
    });

    test("彈出視窗：開啟後可操作，取消後關閉", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/me/settings");
      await page.getByRole("button", { name: "刪除帳號", exact: true }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      await expect.poll(() => dialog.evaluate((el) => getComputedStyle(el).opacity)).toBe("1");
      await dialog.getByRole("button", { name: "取消" }).click();
      await expect(dialog).toBeHidden();
    });

    test("SSE 同步新增的留言以淡底色標示並由 aria-live 播報；自己的留言不標示", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/remarks/9002");
      await expect(page.getByText("考古題在系學會借得到。")).toBeVisible();
      expect(await asUser(page, MINGYU, "POST", "/remarks/9002/comments", { content: "別人剛留的言" })).toBe(201);
      const fresh = page.locator(".comment", { hasText: "別人剛留的言" });
      await expect(fresh).toHaveClass(/\bfresh\b/);
      await expect(page.locator("[aria-live=polite].visually-hidden")).toContainText("新留言：別人剛留的言");

      await page.getByLabel("留言", { exact: true }).fill("我自己的留言");
      await page.getByRole("button", { name: "送出留言" }).click();
      const mine = page.locator(".comment", { hasText: "我自己的留言" });
      await expect(mine).toBeVisible();
      await expect(mine).not.toHaveClass(/\bfresh\b/);
    });

    test("送出成功的確認區塊放在 aria-live 區域並說明下一步", async ({ page }) => {
      await login(page, "alice");
      await page.goto("/grades/new?course=CSIE3010");
      await page.getByRole("radio", { name: /CSIE3010 資料庫系統概論/ }).check();
      await page.getByLabel("A+").fill("20");
      await page.getByRole("button", { name: "投稿成績" }).click();
      const heading = page.getByRole("heading", { name: /已收到成績投稿/ });
      await expect(heading).toBeFocused();
      await expect(page.locator("[aria-live=polite]").filter({ has: heading })).toHaveCount(1);
      await expect(page.getByRole("link", { name: "回到課程頁" })).toBeVisible();
    });
  });
}

test("分段切換的選取底線以 transform 移到新選項；鍵盤操作不播動畫", async ({ page }) => {
  await page.goto("/courses/IM3009");
  const group = page.getByRole("radiogroup", { name: "評價來源" });
  const bar = group.locator(".segmented__bar");
  const barX = () => bar.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).m41);
  const optionX = (name: string) => group.locator(".segmented__option", { hasText: name }).evaluate((el) => (el as HTMLElement).offsetLeft);
  await expect.poll(barX).toBe(await optionX("全部"));
  await expect(bar).not.toHaveClass(/segmented__bar--animate/);

  await group.getByRole("radio", { name: "站外文章" }).click();
  await expect(bar).toHaveClass(/segmented__bar--animate/);
  await expect.poll(barX).toBe(await optionX("站外文章"));

  await group.getByRole("radio", { name: "站外文章" }).press("ArrowLeft");
  await expect(group.getByRole("radio", { name: "站內評價" })).toBeChecked();
  await expect(bar).not.toHaveClass(/segmented__bar--animate/);
  await expect.poll(barX).toBe(await optionX("站內評價"));
});

test("整列連結滑過換淡底色，不縮放；按鈕按下時縮放", async ({ page }) => {
  await page.goto("/search?q=資料庫");
  const row = page.locator(".result").first();
  await row.hover();
  await expect.poll(() => row.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(243, 235, 223)");
  expect(await row.evaluate((el) => getComputedStyle(el).transform)).toBe("none");

  const button = page.getByRole("button", { name: "搜尋課程" });
  const box = (await button.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await expect.poll(() => button.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a)).toBeCloseTo(0.97, 2);
  await page.mouse.up();
});

test("換篩選時保留上一份結果，讀取超過 300ms 才淡化，不再顯示骨架", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("ntucdb_mock_delay", "900"));
  await page.goto("/search");
  await expect(page.locator(".results .result").first()).toBeVisible();
  const before = await page.locator(".results .result").count();
  await page.getByRole("combobox", { name: "平均分數至少" }).selectOption("4");
  await expect(page.locator(".refresh--stale")).toHaveCount(1);
  await expect(page.locator(".refresh--stale .result")).toHaveCount(before);
  await expect(page.locator(".loading")).toHaveCount(0);
  await expect(page.locator(".refresh--stale")).toHaveCount(0, { timeout: 5000 });
  await expect.poll(() => page.locator(".refresh").evaluate((el) => getComputedStyle(el).opacity)).toBe("1");
});

test("課程頁切換評價來源、班次、標籤或排序時保留捲動位置", async ({ page }) => {
  await page.goto("/courses/IM3009");
  const filters = page.locator(".remark-filters");
  await expect(page.locator(".reviews .review").first()).toBeVisible();
  // 捲到評價區塊
  await page.evaluate(() => document.getElementById("reviews-title")!.scrollIntoView({ block: "center" }));
  const y = await page.evaluate(() => window.scrollY);
  expect(y).toBeGreaterThan(100);
  const kept = async () => expect.poll(() => page.evaluate(() => window.scrollY)).toBe(y);

  await filters.getByRole("combobox", { name: "排序" }).selectOption("likes");
  await expect(page).toHaveURL(/sort=likes/);
  await kept();
  await filters.getByRole("radio", { name: "站內評價" }).click();
  await expect(page).toHaveURL(/kind=internal/);
  await kept();
  await filters.getByRole("combobox", { name: "班次" }).selectOption({ label: "111-1 林柏宏" });
  await expect(page).toHaveURL(/offering=/);
  await kept();
  await filters.getByRole("textbox", { name: "標籤" }).fill("考試難");
  await filters.getByRole("button", { name: "套用標籤" }).click();
  await expect(page).toHaveURL(/tag=/);
  await kept();
});

test("搜尋頁切換篩選與排序時保留捲動位置；換頁仍從頂端開始", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto("/search");
  await expect(page.locator(".results .result").first()).toBeVisible();
  const sort = page.getByRole("complementary", { name: "篩選與排序" }).getByRole("combobox", { name: "排序依據" });
  await sort.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const y = await page.evaluate(() => window.scrollY);
  expect(y).toBeGreaterThan(100);
  await sort.selectOption("course_code");
  await expect(page).toHaveURL(/sort=course_code/);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(y);
  await page.getByRole("complementary", { name: "篩選與排序" }).getByRole("combobox", { name: "平均分數至少" }).selectOption("3");
  await expect(page).toHaveURL(/min_avg=3/);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(y);
});
