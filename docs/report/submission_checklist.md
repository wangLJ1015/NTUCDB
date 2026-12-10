# 繳交清單（系統面）

> 藍圖 P12（任務 J29）。逐條對照 `docs/course/DB115-1_project.pdf` 對系統的要求（藍圖第 2 節中屬於系統的項目），寫出在 repo 中的位置。書面報告與影片不在本清單內（D-09）。
> 繳交前的人工步驟（J30 乾淨環境安裝測試、J31 繳交確認）列在最後一節。

## 1 課程要求對照

| 課程要求 | 落實方式 | 位置 |
|---|---|---|
| 圖形介面（網站），前後端分離、透過 API 溝通 | React 前端經 REST API（JSON）呼叫 FastAPI 後端；前端開發伺服器把 `/api` 轉送到後端 | `frontend/`、`backend/app/api/`、`docs/spec/api_spec.md` |
| 同一個前端，依權限顯示不同功能 | 訪客、註冊使用者、Admin 看到的頁面與按鈕不同；後臺只有 Admin 進得去，API 每次請求都檢查帳號狀態與 Admin 身分 | `frontend/src/router.tsx`、`backend/app/auth.py`、`docs/spec/pages.md` |
| Demo 時至少兩個前端連同一個後端，展示同步與併行控制 | 交易提交後以 SSE 通知所有前端；T-01～T-05 以腳本同時送出請求，畫面顯示結果；Playwright 以兩個 browser context 自動驗證 | `README.md`「簡短示例」第 7、8 步、`docs/report/concurrency_demo.md`、`scripts/concurrency_demo.py`、`frontend/e2e/` |
| 至少一個關聯式資料庫（交易資料） | PostgreSQL 18（正式環境 Neon，本機 Docker） | `backend/migrations/`、`docs/spec/data_dictionary.md` |
| 至少一個 NoSQL 資料庫（行為資料），且至少被一項分析使用 | MongoDB：搜尋、課程瀏覽、按讚與收藏事件；N01、N02 兩項分析讀取它 | `backend/app/behavior.py`、`docs/spec/nosql_spec.md`、`backend/app/sql/queries/N01.mongo.jsonc`、`N02.mongo.jsonc` |
| 關聯式資料庫至少 10 張表 | 19 張表 | `backend/migrations/0001_schema.sql`、`0004_course_term.sql`、`docs/figures/fig5_relational_schema.png` |
| 至少一張表上萬筆資料，盡量使用真實資料 | 課程網 115-1、114-2 全部班次（`course_offering` 約 1.9 萬筆）、PTT 站外評價、Dcard 成績表單為真實資料；使用者與互動為合成資料（`remark_like` 8 萬筆）。各表筆數見 `backups/manifest.json` | `docs/report/data_provenance.md`、`backups/README.md` |
| 效能分析放入大量資料 | `perf` branch 約 300 萬筆 `REMARK_LIKE`，以固定種子的產生腳本重現；MVP 資料量另外量測各查詢的目標 | `docs/report/performance.md`、`backend/etl/perfdata.py`、`scripts/perf.py`、`scripts/perf_mvp.py`、`README.md`「重現效能實驗的大量資料」 |
| 建立索引 | 主鍵、Unique、外鍵基本索引；效能分析採用的 partial + covering 索引 I1。production 直到 12/10 才套用 0005（I1），MVP 量測是在沒有 I1 時進行、已全部達標，所以不重量；繳交的備份在套用後重新匯出（藍圖 3.0.38） | `backend/migrations/0001_schema.sql`、`0005_perf_indexes.sql`、`performance.md` 第 4～6 節 |
| 交易管理與併行控制 | 每個寫入是一個交易（`READ COMMITTED`），以列鎖、條件式 `UPDATE`、樂觀鎖與交易層級的 advisory lock 處理 T-01～T-07；衝突回 HTTP 409 | `backend/app/writes/`、`docs/spec/transactions.md`、`backend/tests/api/`（每個併行情境以多執行緒重複 20 輪） |
| 刪除以 status 欄位處理，不無差別 Cascade | 主檔、評價、留言、帳號都用狀態欄位；Cascade 只用在資料字典核准、離開所屬資料就沒有意義的列（`ADMIN`、`REMARK_TAG`、收藏、按讚、評價子類別、`OFFERING_INSTRUCTOR`） | `docs/spec/data_dictionary.md`、`docs/spec/design_rationale.md`、`docs/spec/state_machines.md` |
| 只涵蓋一般使用者與業務經營者 | 訪客、註冊使用者、Admin（由後臺把註冊使用者設為 Admin） | `docs/spec/business_rules.md` |
| GitHub：程式碼 | 本 repo | — |
| GitHub：資料庫備份檔 | PostgreSQL 與 MongoDB 各一個壓縮檔，含筆數與 SHA-256；Docker Compose 第一次啟動時自動還原 | `backups/`、`compose.yaml`、`scripts/submission_backup.py` |
| GitHub：README（專案簡介、安裝說明、簡短示例） | 安裝以 Docker Compose 在本機還原備份，不需要任何雲端帳號或金鑰 | `README.md` |
| 報告：至少 10 個功能對應的 SQL／NoSQL 指令（≥ 5 操作、≥ 5 分析、≥ 1 NoSQL） | 14 個功能：7 個操作、7 個分析，其中 2 個用到 MongoDB（第 2 節） | `docs/spec/query_catalog.md` 第 6 節 |

## 2 功能與對應的指令

查詢由組員撰寫，一個查詢一個檔，放在 `backend/app/sql/queries/`（檔頭寫參數、回傳欄位與要求，`-- BEGIN SQL` 與 `-- END SQL` 之間是查詢本體）；API 只透過 `backend/app/queries/` 執行這些檔案，程式中沒有其他 `SELECT`（H-03，關卡的 query-boundary 檢查）。寫入交易在 `backend/app/writes/`。

### 2.1 一般使用者與業務經營者的操作

| 編號 | 功能 | 使用者 | 查詢檔 | 寫入交易 | 併行情境 |
|---|---|---|---|---|---|
| F-01 | 依多條件與分數搜尋課程，舊課名導向新課程 | 訪客 | `U01.sql` | MongoDB `search_events`（`backend/app/behavior.py`） | |
| F-02 | 瀏覽課程頁的評價列表並按讚 | 訪客、註冊使用者 | `U02.sql`、`U04.sql` | W-07 `writes/remarks.py` `set_like` | T-01 |
| F-03 | 發表與修改站內評價，在我的頁面查看審核狀態 | 註冊使用者 | `U07.sql` | W-04 `create_internal`、W-05 `author_update`（`writes/remarks.py`） | T-04 |
| F-04 | 投稿歷年成績，查看各班次成績分布 | 註冊使用者 | `U06.sql` | W-12 `writes/grades.py` `submit` | T-03 |
| F-05 | 審核站內評價 | Admin | `B01.sql` | W-14 `writes/remarks.py` `review` | T-02、T-06 |
| F-06 | 審核成績並與現有資料比對 | Admin | `B03.sql` | W-22 `writes/grades.py` `review` | T-02 |
| F-07 | 預覽並執行課程整併 | Admin | `B05.sql` | W-23 `writes/master.py` `merge` | T-05 |

### 2.2 分析功能

| 編號 | 功能 | 查詢檔 | 資料庫 | 負責組員 |
|---|---|---|---|---|
| F-08 | 評價甜度與實際高分比例的落差 | `X01.sql` | PostgreSQL | MC-Chiang-777 |
| F-09 | 教師跨學期品質趨勢（window function） | `X02.sql` | PostgreSQL | wangLJ1015 |
| F-10 | 各系所評價覆蓋率與互動量 | `X03.sql` | PostgreSQL | wangLJ1015 |
| F-11 | 審核時效與待審積壓 | `X04.sql` | PostgreSQL | wangLJ1015 |
| F-12 | 標籤共現與分數關聯 | `X05.sql` | PostgreSQL | MC-Chiang-777 |
| F-13 | 零結果搜尋詞排行 | `N01.mongo.jsonc` | MongoDB | SuperYoruko |
| F-14 | 高瀏覽但評價少的課程 | `N02.mongo.jsonc`＋`N02.sql` | MongoDB＋PostgreSQL | SuperYoruko |

- 每個查詢都有合約測試 `backend/tests/queries/test_<代號>.py`，每個查詢跑兩次：`[fake]` 以 Python 算出預期結果，`[sql]`／`[mongo]` 執行查詢檔，兩者必須相同。
- 效能分析（報告的「最複雜、需要最長執行時間的指令」）以各組員的調校對象為主：X02、U01、U04、X01（`performance.md` 第 4、7 節）；所有查詢在 MVP 資料量上的量測見 `performance.md` 第 8 節。

## 3 實作者照 README 的安裝驗證（藍圖 3.0.34）

2026-12-10，在 Windows 11、PowerShell 上，從 GitHub 全新 clone `phase/P12-submission`（commit `23111d6`）到空的目錄，依 `README.md`「安裝與啟動」與「簡短示例」執行：

| 步驟 | 結果 |
|---|---|
| 第 3 步 `docker compose up -d --wait` | 下載映像檔並還原兩個備份，72 秒後兩個服務都是 healthy；`.sh` 在 Windows checkout 後仍是 LF |
| 還原後核對 | `scripts/submission_backup.py verify`：19 張表、3 個集合的筆數都和 `backups/manifest.json` 相同，SHA-256 相符 |
| 第 4、5 步 | 複製 `docker/local.env.example`；`uv sync` 4 秒、`npm ci` 34 秒 |
| 第 6 步 Admin 密碼 | `set_password.py` 以 getpass 從主控台讀密碼，自動化環境無法輸入，所以改呼叫同一支腳本的 `set_password()` 寫入臨時的測試密碼；寫入的內容和手動執行相同 |
| 第 7 步 | 後端 `/api/health` 回傳兩個 `ok`；前端 5173 回傳 200，經前端轉送的 `/api/health` 也正常；瀏覽器開啟課程頁可正常顯示 |
| 示例 1～6 | 經由前端的 `/api` 實際操作：搜尋（U01）、課程頁（U02、U03、U04、U06、U05）、註冊與登入、按讚與收藏（W-07、W-08）、發表評價後在「我的」看到待審（W-04、U07、U08）、admin1 在依課程篩選的待審佇列（B01）核准（W-14）後訪客讀得到；7 項分析 X01～X05、N01、N02 都回傳結果。README 的兩個 `curl` 範例都回傳資料 |
| 示例 7 | 第二個前端 5174 啟動；在 5173 按讚後，5174 的 SSE 連線收到 `remark.liked` 事件 |
| 示例 8 | `scripts/concurrency_demo.py` 以 getpass 詢問密碼並在每個情境暫停等待 Enter，沒有在這次驗證中執行；T-01～T-05 由 API 測試以多執行緒驗證（下一列） |
| 測試 | 在這份 clone 中執行 README「測試」一節的指令：後端與 scripts 1,793 個測試全部通過（Docker 的 `ntucdb_test`，109 秒），前端 84 個測試全部通過 |

這次驗證用的是 12/9 的第一版備份。12/10 依藍圖 3.0.38 對 production 套用 migration 0005 並重新產生 `backups/` 之後，實作者只重做了備份的部分：以 Docker Compose 從新備份重新還原，`verify` 的筆數與 SHA-256 一致，還原後的 47 個索引和 `migrate.py` 套用 0001～0005 建出來的完全相同（`backups/README.md`「驗證」）。

以上都是實作者自己的紀錄。依 3.0.38 P12-r1-2，J30 由 MC-Chiang-777 以 P12 合併後 `main` 的最終版本，在沒有裝過本專案的電腦上、不使用 agent 照 README 安裝，並把 `submission_backup.py verify` 的輸出附在 J30 的 Issue，由 wangLJ1015 據此確認 P12 關卡的這兩項（下一節）。

## 4 繳交前的人工步驟

| 步驟 | 負責 | 內容 |
|---|---|---|
| J30 乾淨環境安裝測試 | MC-Chiang-777 | 在沒有裝過本專案的電腦或新帳號上，只看 `README.md`、不使用 agent，從「安裝與啟動」做到「簡短示例」；遇到的問題開 issue |
| J31 繳交確認 | wangLJ1015 | 確認 `main` 上的程式碼、`backups/`、`README.md` 都是最終版本；repo 改為公開，或依課程規定邀請助教存取；12/14 23:59 前完成 |
| `perf` branch | wangLJ1015 | 保留到課程評分結束後在 Neon console 刪除；評分結束前逼近 1 GB 時優先刪除（藍圖 3.0.33、`performance.md` 1.1 節） |
