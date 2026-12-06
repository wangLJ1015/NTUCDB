// 端對端測試的資料：把 src/mock/seed.ts 的種子資料轉成 JSON，交給 scripts/e2e_server.py
// 寫入真的 PostgreSQL（藍圖 P9：Playwright 改跑真實後端）。開發時的模擬後端與端對端測試用同一份資料。
// 用法（在 frontend/ 執行）：node e2e/support/export-seed.ts <輸出路徑>
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";

import { MOCK_CURRENT, MOCK_PASSWORD, createSeed } from "../../src/mock/seed.ts";

const output = process.argv[2];
if (!output) {
  console.error("用法：node e2e/support/export-seed.ts <輸出路徑>");
  process.exit(2);
}

const db = createSeed();
const data = {
  current: MOCK_CURRENT,
  password: MOCK_PASSWORD,
  users: db.users,
  departments: db.departments,
  instructors: db.instructors,
  courses: db.courses,
  offerings: db.offerings,
  remarks: db.remarks.map(({ likes, bookmarks, ...rest }) => ({
    ...rest,
    likes: [...likes],
    bookmarks: [...bookmarks.entries()].map(([user_id, created_at]) => ({ user_id, created_at })),
  })),
  comments: db.comments,
  grades: db.grades,
  articles: db.articles,
  logs: db.logs,
};
mkdirSync(dirname(output), { recursive: true });
writeFileSync(output, JSON.stringify(data, null, 1), "utf-8");
console.log(`已寫出端對端測試資料：${output}`);
