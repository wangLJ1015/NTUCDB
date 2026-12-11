# 公開網站的部署與 `public` branch

> 藍圖 3.0.40，Issue #146。課程沒有要求公開部署；12/16 現場展示仍照 [`concurrency_demo.md`](../report/concurrency_demo.md) 用本機的後端，兩個前端連同一個後端，公開網址只作輔助。
> 本文件是 wangLJ1015 的操作步驟：建立不含合成資料的 Neon `public` branch、設定 Vercel 與 Render、上線後的驗證。連線字串、密碼與 `JWT_SECRET` 只放在不進版控的 `.env.public` 與平台後台（H-05），不要貼進 Issue、PR 或本文件。

## 1 架構

```
瀏覽器 ──► https://<專案>.vercel.app（Vercel Hobby）
            ├─ 靜態檔：frontend 的 vite build 結果
            └─ /api/*  ──external rewrite──►  https://ntucdb-api.onrender.com/api/*
                                                （Render 免費 Web Service，單一 instance、單一行程）
                                                 ├─ Neon：public branch（pooled 端點、ntucdb_api 角色）
                                                 └─ MongoDB Atlas：資料庫 ntucdb_public
```

- 瀏覽器只看到 Vercel 一個網域，前端照舊以相對路徑 `/api` 呼叫後端，cookie 與 `Origin` 檢查不用改（Issue #146 的 F3～F5）。設定在 [`frontend/vercel.json`](../../frontend/vercel.json)：`/api/*` 轉到 Render，其餘路徑回 `index.html`（React Router 重新整理不會 404）。
- 後端只跑一個 instance、一個行程，不加 `--workers`：SSE 的事件在後端行程內廣播（F1、D-08）。
- 公開網站的資料庫不含任何合成資料：PostgreSQL 用從 production 另開的 `public` branch，以 [`scripts/public_branch.py`](../../scripts/public_branch.py) 整理（第 3 節）；MongoDB 用新的資料庫 `ntucdb_public`，只記錄公開網站的真實事件。production、繳交的 `backups/` 與報告中的數字都不動。

## 2 準備 `public` branch 與 `.env.public`

1. 在 Neon 主控台從 `main`（production）另開一個 branch，命名為 `public`。branch 會繼承 `main` 的角色，包括只有 DML 權限的 API 角色 `ntucdb_api`（藍圖 3.0.12 P5-5）。
2. 在專案根目錄建立 `.env.public`（`.gitignore` 已排除 `.env.*`），格式同 [`.env.example`](../../.env.example)，只填這幾項：

   | 變數 | 值 |
   |---|---|
   | `DATABASE_URL` | `public` branch 的 **pooled** 端點、`ntucdb_api` 角色（Render 也用這一條） |
   | `DATABASE_URL_DIRECT` | `public` branch 的 **direct** 端點、owner 角色（整理腳本、`set_password.py` 用） |
   | `MONGODB_URI` | 和 production 相同的 Atlas 叢集 |
   | `MONGODB_DB` | `ntucdb_public` |

   不要填 `TEST_DATABASE_URL*`、`GEMINI_API_KEY`。整理腳本會確認 `.env.public` 的 `DATABASE_URL_DIRECT` 和 `.env`、`.env.prod`、`.env.perf` 中的任何資料庫、`.env.public` 自己的 test 資料庫，以及 shell 環境變數中的資料庫都不同，相同就拒絕執行。

## 3 整理 `public` branch

在上線前（Render 還沒連到 `public` branch 時）執行一次。腳本在**同一個交易**中做完以下全部步驟，再做驗收；任何一步失敗或驗收不通過就整個回滾，資料庫維持原狀。

1. 記下全部成績的（班次, 十個比例）多重集合（目前 2,795 份）。
2. 刪除合成資料：`syn_` 使用者，以及他們的站內評價（`remark`、`internal_review`、`remark_tag`）、按讚、收藏、留言、`moderation_log`、`comment_moderation_log`。站外評價（PTT 文章＋ AI 判讀）是真實資料，保留。這是 H-06 的例外，只限 `public` branch（3.0.40 擴大 3.0.7 P4-18）。
3. 依 `REMARK_LIKE` 重算 `like_count`。
4. AI 摘要依 [`transactions.md`](../spec/transactions.md) 第 5 節的失效方式清空：`ai_summary` 設為空值、`ai_summary_updated_at` 設為執行時間。
5. 刪除全部成績，以 `data/grades/` 的三份 Dcard 表單統計重新匯入（`etl.py grades --no-synthetic` 的模式）：投稿者一律是 `system`，`submitted_at` 用表單時間（沒有時間的用原本的固定時間）；每個班次依送出時間的第一份直接公開，其餘留在 Pending，沒有審核者、審核時間與退回。課程網的查詢只讀快取，不連網。
6. 驗收：① 重新匯入的（班次, 十個比例）多重集合和刪除前完全相同；② `etl.py report` 的檢查全部為 0；③ 合成資料相關的表與 `syn_` 使用者都是 0 筆，帳號只剩 `system`、`admin1`、`admin2`。另外確認主檔與站外文章、站外評價的筆數不變，每個有成績的班次恰好一份 Published。④ 由「同一個交易、不通過就回滾」保證。

### 3.1 資料檔

腳本要讀兩份不進版控的資料（[`data/README.md`](../../data/README.md)）：

| 資料 | 預設位置 | 說明 |
|---|---|---|
| 成績表單統計 | `data/grades/*.csv` | 三份 CSV（106–110、111、112–113 學年） |
| 課程網的查詢快取 | `data/cache/nol/` | 成績對應班次時查教師與課名的結果頁 |

12/11 實測：主 checkout 的 `data/cache/nol/` 只有部分頁面，3,562 列中有 3,346 列查不到快取；P4 成績匯入用的 worktree `.claude/worktrees/p4-grades-f0a753/data/cache/nol/`（約 190 MB）是完整的，用它離線對應的結果是 2,795 份不重複的成績，和 production 相同。兩邊的三份 CSV 內容相同。所以執行時以 `--nol-cache-dir` 指定那份快取（或先把它複製到主 checkout 的 `data/cache/nol/`）。快取缺頁時腳本會失敗並回滾，不會改為連網。

### 3.2 執行

在主 checkout 的專案根目錄：

```bash
# 1. 試跑：整理並驗收後整個回滾，不改變資料庫；最後一行印出提交用的確認參數
uv run --project backend python scripts/public_branch.py --env-file .env.public --dry-run \
    --nol-cache-dir .claude/worktrees/p4-grades-f0a753/data/cache/nol

# 2. 提交：--confirm 的值是 public branch 的端點 ID（direct 主機名稱的第一段，例如 ep-xxx-123456）
uv run --project backend python scripts/public_branch.py --env-file .env.public \
    --nol-cache-dir .claude/worktrees/p4-grades-f0a753/data/cache/nol --confirm <端點 ID>
```

- 結束代碼：0 通過（試跑已回滾，或已提交）；1 驗收不通過或快取缺頁（已回滾）；2 設定或參數錯誤（沒有連線）；3 連線錯誤（已回滾，確認連線後重跑即可）。
- 結果印在畫面上，也寫到 `data/etl/public_branch_env-public.json`（不進版控）。`passed` 為 `true`、`failures` 為空才算通過；`acceptance` 有各項驗收的數字：`grades_same_multiset` 的 `before`、`after` 都是 2,795 且 `missing`、`extra` 為 0，`report_checks` 全部為 0，`synthetic_rows` 全部為 0，`users` 為 `admin1`、`admin2`、`system`。
- 提交後腳本會對整理過的表執行 `ANALYZE`。
- 驗收不通過時不要改腳本或放寬條件，把 `failures` 的內容回報到 Issue #146。例如 production 上有不是合成資料的站內評價或帳號時，腳本不會刪除它們，驗收 ③ 會不通過。
- 這個腳本只用於上線前的一次整理。上線後有真實使用者註冊時，驗收 ③（帳號只剩三個）一定不通過，腳本會回滾，不會刪掉真實資料。

### 3.3 MongoDB 與 Admin 密碼

```bash
# ntucdb_public 的集合、validator 與索引（不寫入任何文件；--stats 應顯示 0 筆）
uv run --project backend python scripts/mongo_setup.py --env-file .env.public --stats

# 兩位 Admin 的強密碼（getpass 讀入，不留在 shell 紀錄）
uv run --project backend python scripts/set_password.py admin1 --env-file .env.public
uv run --project backend python scripts/set_password.py admin2 --env-file .env.public
```

不要對 `ntucdb_public` 執行 `scripts/gen_behavior.py`（會寫入合成的行為資料）。

## 4 Render（後端）

New → Web Service，連到 GitHub repo，方案選 Free。

| 項目 | 值 |
|---|---|
| Name | `ntucdb-api`（網址 `https://ntucdb-api.onrender.com`；名稱被占用時見下方說明） |
| Branch | `main` |
| Root Directory | 留空（專案根目錄） |
| Runtime | Python 3 |
| Build Command | `pip install uv && uv sync --project backend --frozen --no-dev` |
| Start Command | `uv run --project backend --frozen --no-dev uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`（**不加 `--workers`**） |
| Health Check Path | `/docs`（`/api/health` 會連資料庫，見第 6 節） |
| Instance | 1 個，不開自動擴展 |

環境變數（Environment，只填在 Render 後台）：

| 變數 | 值 |
|---|---|
| `PYTHON_VERSION` | `3.12.10`（`backend/pyproject.toml` 要求 3.12） |
| `APP_ENV` | `production`（登入 cookie 加 `Secure`，必須設定 `JWT_SECRET`） |
| `DATABASE_URL` | `public` branch 的 pooled 端點、`ntucdb_api` 角色 |
| `MONGODB_URI` | Atlas 連線字串 |
| `MONGODB_DB` | `ntucdb_public` |
| `JWT_SECRET` | 新產生的 32 個字元以上的隨機字串（不要沿用本機或 production 的） |
| `FRONTEND_ORIGINS` | Vercel 的正式網址，例如 `https://<專案>.vercel.app`（不加結尾的 `/`） |
| `AI_JOBS_ENABLED` | `false` |

不設 `GEMINI_API_KEY`、`NTUCDB_ENV_FILE`、`DATABASE_URL_DIRECT` 與 `TEST_*`。`CURRENT_ACADEMIC_YEAR`、`CURRENT_TERM` 的預設值是 115、1，和 `.env.example` 相同，不用另外設定。

Atlas 的 Network Access 要允許 Render 連線：Render 免費方案的出口 IP 不固定時（V8），只能開放 `0.0.0.0/0`，安全性靠帳號密碼。Neon 免費方案沒有 IP 白名單。

**Render 網址不是 `ntucdb-api.onrender.com` 時**：Render 會在名稱後面加上隨機字尾。開一個 PR（`Refs #146`）把 [`frontend/vercel.json`](../../frontend/vercel.json) 中 `destination` 的主機名稱改成實際的網址。

## 5 Vercel（前端）

New Project，匯入 GitHub repo，方案 Hobby。

| 項目 | 值 |
|---|---|
| Root Directory | `frontend`（`frontend/vercel.json` 已指定 Vite、`npm run build`、輸出目錄 `dist`） |
| Production Branch | `main` |
| 環境變數 | `VITE_API_MODE=real`、`CURRENT_ACADEMIC_YEAR=115`、`CURRENT_TERM=1` |

部署完成後，把 Vercel 的正式網址填回 Render 的 `FRONTEND_ORIGINS`，再重新部署後端。Vercel 的 preview 部署網址不在 `FRONTEND_ORIGINS` 中，寫入請求會回 403，只能瀏覽，這是預期的。

## 6 保持喚醒

Render 免費方案 15 分鐘沒有對外流量就休眠，喚醒約 1 分鐘。用 [cron-job.org](https://cron-job.org) 每 10 分鐘以 `GET` 打一次 `https://ntucdb-api.onrender.com/docs`。

- **不要打 `/api/health`**：它會 ping PostgreSQL 與 MongoDB，讓 Neon 一直醒著；運算約需 186 CU-hours／月，超過免費方案的 100 CU-hours，而這份額度由整個 Neon 專案的所有 branch 共用（開發、`test`、關卡），用完網站和測試會一起停擺（F8）。
- repo 不新增排程 workflow。
- `AI_JOBS_ENABLED=false`，摘要批次不會每小時叫醒 Neon、也不用 Gemini 額度。之後要重新生成摘要時，由 wangLJ1015 決定何時對 `public` branch 執行。

## 7 上線後的驗證

| 編號 | 驗證 | 做法 |
|---|---|---|
| V1 | SSE 經過 Vercel 的 rewrite 能持續串流、多久被切斷 | 開兩個瀏覽器分頁，一邊按讚，另一邊在數秒內更新；開著頁面數分鐘後再試一次（被切斷時前端會自動重連並重新讀取，F6、F7） |
| V2 | Vercel 原樣轉送 `Origin` 與 `Set-Cookie` | 註冊、登入、發表評價、按讚都沒有 403，重新整理後仍是登入狀態 |
| V3 | Render 從休眠喚醒的時間在 Vercel 的 120 秒上限內 | 暫停 cron-job.org 20 分鐘後開網站，第一個 API 請求成功（不是 504） |
| V4 | 連線池保留一條閒置連線時，Neon 能照常暫停 | 上線後一兩天觀察 Neon 主控台的 `public` branch 是否會進入 Idle，以及 CU-hours 的增加量 |

另外確認：課程頁沒有合成的站內評價、AI 摘要顯示「尚未產生摘要」、成績分布照常顯示；後臺的成績審核佇列有待審的成績（非第一份），投稿者是 `system`。

## 8 已知限制

- **登入限流**：登入失敗的限流以（帳號, IP）計算（`backend/app/api/accounts.py` 的 `client_ip`）。在 Render 的代理後面，所有請求的 IP 看起來相同，限流等於只依帳號計算：任何人連續輸錯 Admin 的密碼，就能讓 Admin 15 分鐘無法登入。公開網站只作輔助，接受這個限制，不改程式（3.0.40）。
- 公開網站任何人都能註冊與寫入，寫入的是 `public` branch，不影響 production。
- 線上的回應時間包含 Vercel 代理、Render 冷啟動與跨區網路，不能當效能數據（效能數據見 [`performance.md`](../report/performance.md)）。
- 同步在單一後端行程內廣播：一個前端連公開網站、另一個連本機後端時，即使共用資料庫也不會同步。現場展示一律兩個前端連同一個本機後端。
- 免費方案（Render、Vercel、Neon、Atlas）的條款或額度可能改變（V9）。
- README 等 J30（#32）結束後才補公開網址，避免干擾照 README 安裝的測試（3.0.40）。
