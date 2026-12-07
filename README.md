# 課程評價網站（NTUCDB）

資料庫管理（115-1）期末專案，第 9 組：B13705002 梁世脩、B13705030 江明哲、B13705041 王荏甲。

## 專案簡介

台大的課程資訊散落在 PTT、Dcard 與口耳相傳之間。本網站把它們收攏到同一門課底下：開課資訊、站內外評價、歷年成績分布與 AI 摘要。

### 使用者與功能

| 角色 | 可以做的事 |
|---|---|
| 訪客 | 搜尋課程（多條件、依分數排序、標籤篩選、舊課名導向），閱讀公開評價、歷年開課班次、成績分布與 AI 摘要 |
| 註冊使用者 | 另外可以發表站內評價（可匿名）、留言、收藏、按讚、投稿成績，查看自己的評價與投稿狀態 |
| 業務經營者（Admin） | 在後臺審核與管理評價、留言、站外文章與成績，整併課程，維護系所、教師、課程等主檔，管理帳號，查看分析報表 |

- **評價**：站內評價與站外評價（PTT 文章，由 Gemini 抽取分數與標籤）共用四項分數（品質、涼度、甜度、扎實度，各 1–5）、標籤、收藏、按讚與留言。
- **成績**：每個開課班次的十個等第比例；每班次的第一份投稿與 Admin 的投稿直接公開，其餘須審核。
- **AI 摘要**：課程資料有變動時，由 Gemini 重新生成課程摘要。
- **同步與併行控制**：寫入交易提交後，後端以 Server-Sent Events 通知所有前端；同時操作的衝突回 HTTP 409。展示步驟見 [`docs/report/concurrency_demo.md`](docs/report/concurrency_demo.md)。
- **分析**：甜度與實際高分比例的落差、教師跨學期品質趨勢、系所評價覆蓋率、審核時效、標籤共現，以及用 MongoDB 行為資料做的零結果搜尋詞排行、高瀏覽但評價少的課程。

### 技術與資料

| 部分 | 使用 |
|---|---|
| 前端 | React、Vite、TypeScript、TanStack Query、React Router |
| 後端 | Python 3.12、FastAPI、psycopg 3（純 SQL，不用 ORM） |
| 關聯式資料庫 | Neon（PostgreSQL）：19 張資料表，存交易資料 |
| NoSQL | MongoDB Atlas：搜尋、課程瀏覽、按讚與收藏事件，供分析使用 |
| AI | Gemini：抽取站外評價的分數與標籤、生成課程摘要 |
| 測試 | pytest（後端、查詢、交易併行）、Playwright（端對端） |

- 前後端分離，透過 REST API 溝通；登入使用放在 httpOnly cookie 的 JWT。
- 課程主檔來自台大課程網 115-1 與 114-2 全部班次（各約 8,000 個班次），站外評價來自 PTT NTUcourse 版，成績比例來自 Dcard 文章附的成績表單統計，使用者與互動為合成資料。來源與各表筆數見 [`docs/report/data_provenance.md`](docs/report/data_provenance.md)。
- 26 個查詢（其中 N01、N02 用到 MongoDB）各自一個查詢檔，放在 [`backend/app/sql/queries/`](backend/app/sql/queries/)，要求見 [`docs/spec/query_catalog.md`](docs/spec/query_catalog.md)。
- 資料庫設計（鍵、正規化、軟刪除、刻意冗餘、隔離等級）見 [`docs/spec/design_rationale.md`](docs/spec/design_rationale.md)，ER Diagram 與 relational schema 見 [`docs/figures/`](docs/figures/)。

## 需要安裝的套件

### 系統工具

| 工具 | 版本 | 用途 | 什麼時候需要 |
|---|---|---|---|
| Git | 任一版本 | 取得專案 | 一開始 |
| [uv](https://docs.astral.sh/uv/) | 0.5 以上 | Python 套件與虛擬環境，鎖定檔為 `backend/uv.lock` | 一開始 |
| Python | 3.12 | 後端 | 不用自己裝，uv 會依 `backend/.python-version` 自動下載 |
| Node.js | 24.x | 前端，鎖定檔為 `frontend/package-lock.json` | 要跑前端時 |
| PostgreSQL 用戶端工具（`pg_dump`、`psql`） | 主版本不低於資料庫 | 備份與還原關聯式資料庫 | 還原或備份時 |
| MongoDB Database Tools（`mongodump`、`mongorestore`） | 100.3 以上 | 備份與還原行為資料 | 還原或備份時 |

**Windows**（在 PowerShell 執行）：

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
```

沒有 `winget` 時，Git 從 <https://git-scm.com/downloads/win> 下載安裝程式，uv 改用官方的安裝指令：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**macOS**：`xcode-select --install`（內含 Git），再執行 `curl -LsSf https://astral.sh/uv/install.sh | sh`。**Linux**：用套件管理員安裝 Git，uv 的指令同 macOS。

Node.js 從 <https://nodejs.org/> 下載 **24.x** 的安裝程式。最新的 LTS 版不一定是 24，請在下載頁選擇版本。PostgreSQL 用戶端工具與 MongoDB Database Tools 分別從 <https://www.postgresql.org/download/> 與 <https://www.mongodb.com/try/download/database-tools> 下載；不在 `PATH` 時，把環境變數 `PG_BIN`、`MONGO_TOOLS_BIN` 設為它們所在的目錄。

裝好以後**關掉終端機再重新開啟**（用 VS Code 的話要整個重開），新的 `PATH` 才會生效。確認：

```bash
git --version
uv --version
node --version   # 應該是 v24.x
```

出現「找不到指令」時，通常是終端機沒有重開。如果是用官方安裝指令裝的 uv，重開後仍找不到，就用完整路徑執行一次 `uv tool update-shell` 把它加進 `PATH`，再重開終端機：Windows 是 `%USERPROFILE%\.local\bin\uv.exe tool update-shell`，macOS 與 Linux 是 `~/.local/bin/uv tool update-shell`。

### 外部服務

| 服務 | 用途 | 必要性 |
|---|---|---|
| Neon（PostgreSQL） | 關聯式資料庫；API 走 pooled 端點，migration、`COPY`、`pg_dump`、ETL 走 direct 端點 | 必要 |
| MongoDB Atlas | 行為資料與 NoSQL 分析 | 必要（沒設定時後端仍可啟動，但不記錄事件，N01、N02 分析無法使用） |
| Gemini API | AI 摘要、站外評價的分數與標籤抽取 | 選用（沒設定時不重新生成摘要；重跑 ETL 的站外文章步驟需要） |

### Python 套件（`backend/pyproject.toml`）

由 `uv sync` 依鎖定檔安裝，不需要自己 `pip install`。

| 套件 | 用途 |
|---|---|
| `fastapi`、`uvicorn[standard]` | Web 框架與伺服器 |
| `psycopg[binary,pool]` | PostgreSQL 驅動與連線池 |
| `pymongo` | MongoDB 驅動 |
| `pydantic-settings` | 讀取 `.env` 設定 |
| `bcrypt`、`pyjwt` | 密碼雜湊與登入 token |
| `pytest`、`httpx`、`ruff`（開發用） | 測試、API 測試用戶端、lint |

### 前端套件（`frontend/package.json`）

由 `npm ci` 依鎖定檔安裝。

| 套件 | 用途 |
|---|---|
| `react`、`react-dom` | UI |
| `react-router-dom` | 路由 |
| `@tanstack/react-query` | 伺服器資料快取與重新取得 |
| `vite`、`@vitejs/plugin-react`、`typescript`（開發用） | 開發伺服器與建置 |
| `@playwright/test`、`oxlint`（開發用） | 端對端測試、lint |

## 專案建置步驟

以下指令都在專案根目錄執行。

### 1. 取得專案

```bash
git clone https://github.com/wangLJ1015/NTUCDB.git
cd NTUCDB
```

### 2. 設定環境變數

複製 `.env.example` 為 `.env`，填入連線資訊。各欄位的說明寫在 `.env.example` 中。`.env` 不進版控，不要貼到 issue、PR 或群組。

| 變數 | 內容 |
|---|---|
| `DATABASE_URL` | Neon pooled 端點（主機名稱含 `-pooler`），API 用，使用只有 DML 權限的角色 |
| `DATABASE_URL_DIRECT` | Neon direct 端點，migration、ETL、備份還原用，使用 owner 角色 |
| `TEST_DATABASE_URL`、`TEST_DATABASE_URL_DIRECT` | 自動測試用的 Neon `test` branch |
| `MONGODB_URI`、`MONGODB_DB`、`MONGODB_TEST_DB` | MongoDB Atlas 的連線字串與資料庫名稱 |
| `GEMINI_API_KEY` | Gemini API key（選用） |
| `JWT_SECRET` | 簽登入 token 的隨機字串，至少 32 個字元；開發環境可留空 |
| `FRONTEND_ORIGINS` | 允許送出寫入請求的前端來源，預設已列入 5173 與 5174 兩個埠 |
| `CURRENT_ACADEMIC_YEAR`、`CURRENT_TERM` | 目前學期（預設 115-1） |

### 3. 安裝套件

```bash
uv sync --project backend
```

```bash
npm ci --prefix frontend
```

虛擬環境不用自己建：`uv sync` 會建立 `backend/.venv`，之後的 `uv run --project backend ...` 會自動使用它，不需要 activate。

### 4. 建立關聯式資料庫

擇一進行：

**做法 A：從備份還原（建議）。** 還原只能在空的資料庫上進行，目標已有資料表時會拒絕，不會刪除或覆寫任何東西；還原後自動執行 `ANALYZE`。

```bash
uv run --project backend python scripts/restore.py data/backups/<備份檔>.sql
```

> 繳交用的備份檔與取得方式會在 P12（J29）補上。

**做法 B：從頭建置。** 先建立資料表（可以重複執行，說明見 [`backend/migrations/README.md`](backend/migrations/README.md)），再執行資料建置：

```bash
uv run --project backend python scripts/migrate.py
```

```bash
uv run --project backend python scripts/etl.py all
```

- `etl.py all` 依序執行 `courses`（台大課程網 115-1 與 114-2 全部班次）、`articles`（PTT 文章與歷史班次回填）、`synthetic`（合成資料）、`grades`（成績表單）、`report`（檢查與統計），也可以單獨執行其中一步。可以重跑：已存在的資料不動，只新增。
- 需要 `DATABASE_URL_DIRECT` 與 `GEMINI_API_KEY`；`grades` 需要先把成績表單的 CSV 放在 `data/grades/`（不進版控）。課程網與 Gemini 的結果快取在 `data/cache/`；PTT 文章的內文只在處理時留在記憶體，不寫入任何檔案。

### 5. 建立 MongoDB 行為資料

**從備份還原**（同樣只能寫入空的資料庫）：

```bash
uv run --project backend python scripts/mongo_restore.py data/backups/<備份檔>.archive.gz
```

沒有 `.env` 時可以直接執行 `mongorestore --uri=<連線字串> --archive=<封存檔> --gzip --nsInclude="ntucdb.*"`。

**或從頭產生**：先建立集合、validator 與索引，再依關聯式資料庫的課程、按讚與收藏產生約 62 萬筆合成事件（固定亂數種子，可以重現）：

```bash
uv run --project backend python scripts/mongo_setup.py --stats
```

```bash
uv run --project backend python scripts/gen_behavior.py --end 2026-12-02
```

重新產生合成資料前要先停止後端：`--replace` 會刪除舊的合成資料再寫入，後端在這段期間記錄的真實事件可能一起被刪除。

### 6. 設定資料庫角色與 Admin 密碼

API 使用只有 DML 權限的角色。先在 Neon 主控台建立角色，再以 owner 角色授權，並把這個角色的連線字串填進 `DATABASE_URL`：

```bash
uv run --project backend python scripts/api_role.py ntucdb_api
```

種子的 Admin 帳號（`admin1`、`admin2`）要先設定密碼才能登入。密碼以互動方式讀入，不經命令列：

```bash
uv run --project backend python scripts/set_password.py admin1
```

### 7. 啟動系統

啟動後端（<http://localhost:8000>）：

```bash
uv run --project backend uvicorn app.main:app --app-dir backend --reload
```

另開一個終端機啟動前端（<http://localhost:5173>，`/api` 會轉送到後端）：

```bash
npm run dev --prefix frontend
```

### 8. 確認

開啟 <http://localhost:5173>，或呼叫 `GET http://localhost:8000/api/health`。兩個資料庫都連得上時回傳 `{"postgres": "ok", "mongodb": "ok"}`。

展示同步與併行控制時，再開第二個前端，用兩個瀏覽器分別連 5173 與 5174：

```bash
npm run dev --prefix frontend -- --port 5174
```

同時送出請求的 T-01～T-05 情境可以用 `scripts/concurrency_demo.py` 重現，步驟見 [`docs/report/concurrency_demo.md`](docs/report/concurrency_demo.md)。

### 補充說明

- **AI 摘要**：有設定 `GEMINI_API_KEY` 時，後端每小時為資料有變動的課程重新生成摘要；Admin 核准站內評價後自動抽取標籤。
- **模擬後端**：`.env` 的 `VITE_API_MODE` 預設為 `real`（連到後端）；改成 `mock` 時前端使用內建的模擬資料，不需要啟動後端，只用來開發畫面。
- **寫入 production**：腳本加 `--env-file .env.prod`；後端在啟動前設定環境變數 `NTUCDB_ENV_FILE=.env.prod`。
- **已知限制**：
  - 登入失敗次數記在後端行程的記憶體，重新啟動後歸零，多個後端行程不共用。
  - 登出只清除 cookie，已發出的 token 在到期（1 天）前仍有效；停權與刪除在每次請求時都會擋下。
  - SSE 廣播在後端行程內完成，展示時只啟動一個後端行程。
  - 標籤抽取失敗的評價記在後端行程記憶體中的重試清單，下一輪摘要批次前重試，重新啟動後清空。
  - 「近期開課」以最晚的 Active 班次判斷；最晚的班次是前一學期之後的暑期時，即使目前學期與前一學期都沒有開課，也會顯示為近期開課。

### 備份

```bash
uv run --project backend python scripts/backup.py
```

```bash
uv run --project backend python scripts/mongo_backup.py
```

關聯式資料庫備份為純文字 SQL 檔，MongoDB 備份為 gzip 壓縮的封存檔（含文件、索引與 validator），都寫到 `data/backups/`（不進版控）。加 `--target test` 改用 test branch。

### 測試

```bash
uv run --project backend python -m pytest backend/tests scripts/tests
```

```bash
npm test --prefix frontend
```

- 自動測試只連 `.env` 中的 `TEST_DATABASE_URL`（Neon 的 `test` branch）與 MongoDB 的 `MONGODB_TEST_DB`，不會碰開發或正式資料；缺少連線設定時，需要資料庫的測試會直接失敗，不會跳過。
- 查詢、API 與 schema 的測試各在名稱隨機的 schema（schema 測試用專用的 `schema_test`）中進行，結束時刪除。查詢的合約測試每個查詢跑兩次：`[fake]` 用 Python 算出的預期結果，`[sql]`／`[mongo]` 執行查詢檔。
- API 測試包含併行情境 T-01～T-07，各以多執行緒重複 20 輪，整組約需 15 分鐘。
- 端對端測試（Playwright）：第一次執行前先安裝瀏覽器 `npx --prefix frontend playwright install chromium`，再執行 `npm run test:e2e --prefix frontend`。後端由 `scripts/e2e_server.py` 啟動，使用 `frontend/src/mock/seed.ts` 的虛構資料。
- 階段關卡：`python scripts/gate.py <階段>`（例如 `P1`）執行測試、前端建置、查詢邊界、規格鎖定與機密掃描，結果寫到 `.gate/`。
- Lint：`uv run --project backend ruff check .`、`uv run --project backend ruff format --check .`

## 專案架構

```text
瀏覽器（React 前端 ×2）
   │  REST API（JSON）＋ SSE 同步通知
   ▼
FastAPI 後端 ──┬── Neon PostgreSQL：交易資料（19 張表，查詢檔為純 SQL）
               ├── MongoDB Atlas：行為事件（搜尋、瀏覽、按讚、收藏）
               └── Gemini：AI 摘要與標籤抽取（背景工作）
```

### 根目錄

| 路徑 | 內容 |
|---|---|
| `backend/` | FastAPI 後端、資料建置（ETL）、migration 與後端測試 |
| `frontend/` | React 前端與前端測試 |
| `scripts/` | 命令列工具：migration、ETL 入口、備份還原、MongoDB 設定、關卡 |
| `data/` | ETL 的中間產物、快取與備份檔（只有 `data/README.md` 進版控） |
| `docs/` | 規格、開發藍圖、角色、檢查報告、報告素材、計畫書與圖 |
| `.github/` | CI（測試、lint、PR 格式檢查） |
| `.env.example` | 環境變數範本；實際的 `.env` 不進版控 |
| `AGENTS.md`、`CONTRIBUTING.md` | AI agent 的工作規範、組員分工 |

### `backend/`

| 路徑 | 內容 |
|---|---|
| `app/main.py` | FastAPI 應用程式的進入點，掛上各路由與背景工作 |
| `app/api/` | API 路由：`public.py`（公開瀏覽）、`accounts.py`（註冊與登入）、`members.py`（註冊使用者的評價、留言、收藏、按讚、成績投稿）、`admin.py`（後臺）、`stream.py`（SSE）、`health.py`（健康檢查） |
| `app/writes/` | 寫入交易：評價、互動與留言、成績、站外文章、主檔與課程整併、帳號、AI 摘要寫回；鎖定與狀態檢查都在交易內完成 |
| `app/sql/queries/` | 26 個查詢的查詢檔，一個查詢一個檔，由負責的組員撰寫：SQL 為 `A01.sql`～`X05.sql`，MongoDB 為 `N01.mongo.jsonc`、`N02.mongo.jsonc`（N02 另有 `N02.sql` 處理 PostgreSQL 的部分）。檔頭的合約說明見同目錄的 `README.md` |
| `app/queries/` | 查詢檔的載入、檔頭合約解析與執行介面（MongoDB 查詢檔轉成 aggregation pipeline） |
| `app/auth.py`、`app/security.py` | 權限判斷、密碼雜湊、JWT 與登入失敗次數限制 |
| `app/db.py`、`app/dberrors.py`、`app/errors.py` | PostgreSQL 連線池與交易、資料庫錯誤對應到 HTTP 狀態碼、錯誤格式 |
| `app/mongo.py`、`app/behavior.py` | MongoDB 連線與行為事件寫入 |
| `app/events.py`、`app/jobs.py` | SSE 事件廣播；背景工作（AI 摘要批次等） |
| `app/config.py` | 讀取 `.env` 設定 |
| `etl/` | 資料建置：課程網（`nol.py`、`courses.py`）、PTT（`ptt.py`、`matching.py`、`articles.py`）、Gemini 抽取（`gemini.py`）、成績（`grades.py`）、合成資料（`synthetic.py`）、人工標註（`annotation.py`）、統計（`report.py`） |
| `migrations/` | 依序編號的 SQL migration：`0001_schema.sql`（資料表與約束）、`0002_triggers.sql`、`0003_seed.sql`（種子帳號）、`0004_course_term.sql` |
| `tests/` | pytest：`schema/`（約束與 trigger）、`queries/`（查詢的合約與已知答案測試）、`api/`（API、交易與併行情境）、`etl/` |

### `frontend/`

| 路徑 | 內容 |
|---|---|
| `src/main.tsx`、`src/router.tsx` | 進入點與路由表 |
| `src/pages/` | 頁面：首頁、搜尋、課程頁、評價頁、發表評價、投稿成績、我的頁面、登入註冊、設定 |
| `src/pages/admin/` | 後臺頁面：評價審核、站外文章、成績審核、管理紀錄、主檔維護、課程整併、帳號管理、分析報表 |
| `src/components/` | 共用元件：成績表、評價卡片、互動按鈕、表單、分頁等 |
| `src/api/` | API 用戶端、端點定義、型別、SSE 訂閱與 TanStack Query 設定 |
| `src/app/` | 版面、登入狀態與路由守衛 |
| `src/lib/` | 日期、數字、學期格式化等工具函式 |
| `src/design/`、`src/styles/` | 設計 token 與樣式 |
| `src/mock/` | 模擬後端與虛構資料（`VITE_API_MODE=mock` 與端對端測試使用） |
| `src/pages/preview/`、`src/preview/` | P7 前端風格選擇時的預覽頁 |
| `tests/` | Node 內建測試：格式化、色彩對比、樣式規則 |
| `e2e/` | Playwright 端對端測試：訪客、會員、Admin、兩個前端的同步 |

### `scripts/`

| 檔案 | 用途 |
|---|---|
| `migrate.py` | 套用 `backend/migrations/` |
| `etl.py` | 資料建置的入口（實作在 `backend/etl/`） |
| `backup.py`、`restore.py`、`pgtools.py` | PostgreSQL 備份與還原（`pg_dump`、`psql`） |
| `mongo_setup.py`、`gen_behavior.py` | 建立 MongoDB 集合、validator 與索引；產生合成行為資料 |
| `mongo_backup.py`、`mongo_restore.py`、`mongotools.py` | MongoDB 備份與還原（`mongodump`、`mongorestore`） |
| `api_role.py`、`set_password.py` | API 資料庫角色授權；設定帳號密碼 |
| `concurrency_demo.py` | 併行控制展示：同時送出請求重現 T-01～T-05 |
| `e2e_server.py` | 端對端測試用的後端 |
| `query_sandbox.py` | 把查詢的測試資料放進自己開發 branch 的 schema，方便試寫查詢 |
| `draw_schema.py` | 由資料字典產生 relational schema 圖（Graphviz） |
| `gate.py` | 階段關卡 |
| `spike/`、`tests/` | P1 的技術驗證；腳本本身的測試 |

### `docs/`

| 路徑 | 內容 |
|---|---|
| `spec/` | 規格：資料字典、業務規則、API、查詢要求、狀態轉移、交易與併行、NoSQL、前端頁面、設計說明、需求對照 |
| `plan/` | 開發藍圖（含決策紀錄）與任務拆分 |
| `report/` | 報告素材：資料來源、行為資料統計、併行控制展示、人工標註 |
| `figures/` | ER Diagram（四張子圖）與 relational schema 圖 |
| `team/` | 組員撰寫查詢的說明（`sql_guide.md`） |
| `roles/` | AI agent 各角色的職責 |
| `reviews/` | 各階段的檢查報告與交叉審查 |
| `design/` | 前端風格的設計方向與截圖 |
| `proposal/`、`course/` | 已繳交的計畫書、課程的期末專案說明 |
