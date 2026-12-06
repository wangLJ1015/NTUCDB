// 端對端測試（藍圖 P8、P9 關卡）：前端連到真的後端（VITE_API_MODE=real），後端連到 Neon 的
// test branch 中的專用 schema 與 MongoDB 的專用測試資料庫（scripts/e2e_server.py），走完主要流程，
// 並在 375px 寬度確認主要頁面沒有水平捲動（UI-2）。資料與開發時的模擬後端相同（src/mock/seed.ts），
// 每個測試開始前重新寫入（e2e/helpers.ts），所以測試依序執行。
// 以會自動等待的斷言判斷結果，不用固定秒數的等待。
import { defineConfig, devices } from "@playwright/test";

import { BACKEND_PORT, BACKEND_URL, FRONTEND_PORT, FRONTEND_URL } from "./e2e/support/env.ts";

const SEED = "../.e2e/seed.json";

export default defineConfig({
  testDir: "./e2e",
  // 所有測試共用一個後端與資料庫，每個測試開始前重設資料，不能平行執行
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 60_000,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  globalTeardown: "./e2e/support/teardown.ts",
  use: {
    baseURL: FRONTEND_URL,
    locale: "zh-TW",
    timezoneId: "Asia/Taipei",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } }],
  webServer: [
    {
      // 種子資料轉成 JSON 後啟動後端；後端建立專用 schema、套用 migration 並寫入資料
      command:
        `node e2e/support/export-seed.ts ${SEED} && ` +
        `uv run --project ../backend python ../scripts/e2e_server.py --seed ${SEED} --port ${BACKEND_PORT} --frontend-origin ${FRONTEND_URL}`,
      url: `${BACKEND_URL}/api/health`,
      reuseExistingServer: false,
      timeout: 240_000,
      stdout: "pipe",
    },
    {
      command: `npm run dev -- --port ${FRONTEND_PORT} --strictPort`,
      url: FRONTEND_URL,
      reuseExistingServer: false,
      // 種子資料的目前學期是 114-1（與模擬後端相同），前端的預設學期也要一致
      env: { VITE_API_MODE: "real", VITE_API_PROXY_TARGET: BACKEND_URL, CURRENT_ACADEMIC_YEAR: "114", CURRENT_TERM: "1" },
      timeout: 60_000,
    },
  ],
});
