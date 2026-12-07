# 課程評價網站

資料庫管理（115-1）期末專案，第 9 組。

把散落在 PTT、Dcard 與口耳相傳的課程資訊收攏到同一門課底下：開課資訊、站內外評價、歷年成績分布與 AI 摘要。

> 目前完成基礎建設（P1）、資料庫 schema（P2）與查詢合約（P3）：前後端骨架、健康檢查、關卡腳本與 CI，19 張資料表、約束、trigger 的 migration，以及 26 個查詢的空白查詢檔、載入器與合約測試。功能尚未實作，完整的安裝說明與使用示例會在 P12 補上。

## 開發環境

### 安裝工具（只做一次）

| 工具 | 版本 | 用途 | 什麼時候需要 |
|---|---|---|---|
| Git | | 取得專案、提交變更 | 一開始 |
| [uv](https://docs.astral.sh/uv/) | 0.5 以上 | Python 套件與虛擬環境，鎖定檔為 `backend/uv.lock` | 一開始 |
| Python | 3.12 | 後端 | 不用自己裝，uv 會依 `backend/.python-version` 自動下載 |
| Node.js | 24 | 前端，鎖定檔為 `frontend/package-lock.json` | 要跑前端時；只寫 SQL 可以先不裝 |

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

Node.js 從 <https://nodejs.org/> 下載 **24.x** 的安裝程式。最新的 LTS 版不一定是 24，請在下載頁選擇版本。

裝好以後**關掉終端機再重新開啟**（用 VS Code 的話要整個重開），新的 `PATH` 才會生效。確認：

```bash
git --version
uv --version
node --version   # 應該是 v24.x
```

出現「找不到指令」時，通常是終端機沒有重開。如果是用官方安裝指令裝的 uv，重開後仍找不到，就用完整路徑執行一次 `uv tool update-shell` 把它加進 `PATH`，再重開終端機：Windows 是 `%USERPROFILE%\.local\bin\uv.exe tool update-shell`，macOS 與 Linux 是 `~/.local/bin/uv tool update-shell`。

第一次使用 Git，先設定提交者名稱與 email（建議與 GitHub 帳號相同）：

```bash
git config --global user.name "<GitHub 帳號>"
git config --global user.email "<GitHub 帳號的 email>"
```

虛擬環境不用自己建：`uv sync` 會建立 `backend/.venv`，之後的 `uv run --project backend ...` 會自動使用它，不需要 activate。也不要用 `pip install` 或 `python -m venv`，那樣裝的套件在另一個環境，uv 不會用到。

### 取得專案

本 repo 是私人的，要先接受 GitHub 的協作邀請才能下載：

```bash
git clone https://github.com/wangLJ1015/NTUCDB.git
cd NTUCDB
```

第一次 clone 或 push 時會跳出 GitHub 的登入視窗（Windows 的 Git 內建 Git Credential Manager），用瀏覽器登入即可。

### 設定與執行

步驟（在專案根目錄執行）。只寫 SQL 的組員做完第 1、2 步，再依 [`docs/team/sql_guide.md`](docs/team/sql_guide.md) 第 2 節確認環境即可，第 3 步以後用不到：

1. 複製 `.env.example` 為 `.env`，填入 wangLJ1015 私下提供的連線資訊。`.env` 不進版控，不要貼到 issue、PR 或群組。
2. 安裝後端套件：`uv sync --project backend`
3. 安裝前端套件：`npm ci --prefix frontend`
4. 在自己的開發資料庫建立資料表（可以重複執行，說明見 [`backend/migrations/README.md`](backend/migrations/README.md)）：

   ```bash
   uv run --project backend python scripts/migrate.py
   ```

5. 啟動後端（預設 <http://localhost:8000>）：

   ```bash
   uv run --project backend uvicorn app.main:app --app-dir backend --reload
   ```

6. 另開一個終端機啟動前端（預設 <http://localhost:5173>，`/api` 會轉送到後端）：

   ```bash
   npm run dev --prefix frontend
   ```

7. 開啟前端首頁，或直接呼叫 `GET http://localhost:8000/api/health`。兩個資料庫都連得上時回傳 `{"postgres": "ok", "mongodb": "ok"}`。

展示併行控制時要開第二個前端：`npm run dev --prefix frontend -- --port 5174`。兩個瀏覽器的同步與 T-01～T-05 的展示步驟（含同時送出請求的 `scripts/concurrency_demo.py`）見 [`docs/report/concurrency_demo.md`](docs/report/concurrency_demo.md)。

## 後端 API（P5）

端點、權限與錯誤碼見 [`docs/spec/api_spec.md`](docs/spec/api_spec.md)，寫入交易與併行控制見 [`docs/spec/transactions.md`](docs/spec/transactions.md)。

- 種子的 Admin（`admin1`、`admin2`）要先設定密碼才能登入。密碼以 getpass 讀入，不經命令列：

  ```bash
  uv run --project backend python scripts/set_password.py admin1
  ```

- 資料庫角色：`DATABASE_URL`（pooled 端點）給 API 用，使用只有 DML 權限的角色；`DATABASE_URL_DIRECT`（direct 端點）給 migration、`COPY`、`pg_dump`、ETL 用，使用 owner 角色。API 角色先在 Neon 主控台建立，再以 owner 角色授權：

  ```bash
  uv run --project backend python scripts/api_role.py ntucdb_api
  ```

- 登入以 JWT 放在 httpOnly cookie（有效期 1 天）；寫入請求的 `Origin` 必須列在 `.env` 的 `FRONTEND_ORIGINS`。
- 有設定 `GEMINI_API_KEY` 時，後端每小時為資料有變動的課程重新生成 AI 摘要，Admin 核准站內評價後自動抽取標籤。
- 已知限制：登入失敗次數記在後端行程的記憶體，重新啟動後歸零、多個後端行程不共用；登出只清除 cookie，已發出的 token 在到期前仍有效（停權與刪除每次請求都會擋下）；SSE 廣播在後端行程內完成，展示時只啟動一個後端行程；標籤抽取失敗的評價記在後端行程記憶體中的重試清單，下一輪摘要批次前重試，重新啟動後清單清空（藍圖 3.0.12 P5-8）；「近期開課」依藍圖 3.0.7 P4-19 以最晚的 Active 班次判斷，最晚的班次是前一學期之後的暑期（或比目前學期更晚）時，即使目前學期與前一學期都沒有開課也會顯示為近期開課。

## 資料建置（P4）

課程主檔來自台大課程網，站外評價來自 PTT NTUcourse 版（Gemini 抽取分數與標籤），成績的等第比例來自 Dcard 文章附的成績表單統計，其餘為合成資料；來源、各表筆數與界線見 [`docs/report/data_provenance.md`](docs/report/data_provenance.md)。

```bash
uv run --project backend python scripts/etl.py all
```

- 依序執行 `courses`（115-1 與 114-2 全部班次）、`articles`（PTT 文章與歷史班次回填）、`synthetic`（合成資料）、`grades`（`data/grades/` 的成績表單 CSV，不進版控）、`report`（檢查與統計），也可以單獨執行其中一步。可以重跑：已存在的資料不動，只新增。
- 需要 `.env` 的 `DATABASE_URL_DIRECT` 與 `GEMINI_API_KEY`。PTT 文章的內文只在處理時留在記憶體，不寫入任何檔案；課程網的查詢結果與 Gemini 的抽取結果快取在 `data/cache/`（不進版控）。
- 寫入 production 時加 `--env-file .env.prod`（migration 的 `scripts/migrate.py` 也一樣）；後端則在啟動前設定環境變數 `NTUCDB_ENV_FILE=.env.prod`。只由 wangLJ1015 執行。

## 行為資料（P6）

搜尋、課程瀏覽、按讚與收藏事件寫入 MongoDB（規格見 [`docs/spec/nosql_spec.md`](docs/spec/nosql_spec.md)，合成資料的統計見 [`docs/report/behavior_data.md`](docs/report/behavior_data.md)）。

```bash
uv run --project backend python scripts/mongo_setup.py --stats
```

```bash
uv run --project backend python scripts/gen_behavior.py --end 2026-12-02
```

- `mongo_setup.py` 建立三個集合、`$jsonSchema` validator 與索引，可以重複執行；後端寫入前也以同一份定義檢查（`backend/app/behavior.py`）。
- `gen_behavior.py` 依 `DATABASE_URL_DIRECT` 的課程、按讚與收藏產生約 62 萬筆事件寫入 `MONGODB_DB`；同樣的資料、`--seed` 與 `--end` 產生同樣的結果。`--dry-run` 只列出統計。合成文件都帶 `synthetic: true`；已有合成資料時拒絕寫入，`--replace` 先刪除舊的合成資料，後端記錄的真實事件不會被刪除；集合因此變空時整個刪除重建，先寫資料、後建索引。`--target test` 改用 test branch 與 `MONGODB_TEST_DB`。
- 後端有設定 `MONGODB_URI` 時才記錄事件，以背景執行緒寫入，MongoDB 連不上或逾時（500 ms）只寫日誌，不影響 API。

## 備份與還原

需要 PostgreSQL 的用戶端工具（`pg_dump`、`psql`），主版本不得低於資料庫的版本；不在 `PATH` 時把環境變數 `PG_BIN` 設為它們所在的目錄。

```bash
uv run --project backend python scripts/backup.py
```

```bash
uv run --project backend python scripts/restore.py data/backups/<備份檔>.sql
```

- 備份是純文字的 SQL 檔，預設寫到 `data/backups/`（不進版控）；加 `--target test` 改用 test branch。
- 還原只能在空的資料庫上進行：目標已經有資料表時會拒絕，不會刪除或覆寫任何東西。
- 還原後會對整個資料庫執行 `ANALYZE`：備份不含統計資訊，不更新的話查詢計畫會依空表估計。直接用 `psql` 還原時，之後另外執行 `psql --command=ANALYZE <連線字串>`。

MongoDB 的行為資料用 MongoDB Database Tools（100.3 版以上）的 `mongodump`、`mongorestore`；不在 `PATH` 時把環境變數 `MONGO_TOOLS_BIN` 設為它們所在的目錄。

```bash
uv run --project backend python scripts/mongo_backup.py
```

```bash
uv run --project backend python scripts/mongo_restore.py data/backups/<備份檔>.archive.gz
```

- 只備份 `MONGODB_DB`（`ntucdb`），封存檔含文件、索引與 validator，預設寫到 `data/backups/`。連線字串寫在暫存設定檔，不出現在命令列。
- 還原同樣只能寫入空的資料庫；`--target test` 還原到 `MONGODB_TEST_DB`。沒有 `.env` 時可以直接執行 `mongorestore --uri=<連線字串> --archive=<封存檔> --gzip --nsInclude="ntucdb.*"`。

## 測試與關卡

```bash
uv run --project backend python -m pytest backend/tests scripts/tests
```

- 自動測試只連 `.env` 中的 `TEST_DATABASE_URL`（Neon 的 `test` branch）與 MongoDB 的 `MONGODB_TEST_DB`，不會碰開發或正式資料。
- 缺少連線設定時，需要資料庫的測試會直接失敗，不會跳過。
- 查詢的合約測試（`backend/tests/queries/`）：每個查詢一個測試檔，每個測試跑兩次，`[fake]` 用 Python 算出的預期結果，`[sql]`／`[mongo]` 執行 `backend/app/sql/queries/` 的查詢檔；查詢檔仍是空白時後者顯示為 `xfailed`（待完成）。走 `TEST_DATABASE_URL_DIRECT`，每次在名稱隨機的 schema 中進行，結束時刪除。組員怎麼寫查詢見 [`docs/team/sql_guide.md`](docs/team/sql_guide.md)。
- API 的測試（`backend/tests/api/`）走 `TEST_DATABASE_URL_DIRECT`，每次在名稱隨機的 schema 中進行，結束時刪除；併行情境 T-01～T-07 各以多執行緒重複 20 輪，整組約需 15 分鐘。
- schema 的測試（`backend/tests/schema/`）走 `TEST_DATABASE_URL_DIRECT`，在 test branch 的專用 schema `schema_test` 套用 migration，每次重建，不動 `public`。
- 端對端測試（`npm run test:e2e --prefix frontend`，Playwright）：前端連到真的後端，後端由 `scripts/e2e_server.py` 啟動，走 `TEST_DATABASE_URL_DIRECT` 中名稱隨機的 schema 與 MongoDB 的 `MONGODB_TEST_DB_e2e_…` 資料庫，結束時刪除。資料是 `frontend/src/mock/seed.ts` 的虛構資料，每個測試開始前重新寫入，所以測試依序執行。第一次執行前要先安裝瀏覽器：`npx --prefix frontend playwright install chromium`。
- 前端預設連到後端（`.env` 的 `VITE_API_MODE=real`）；沒有後端時可以設成 `mock`，改用前端內建的模擬後端開發畫面。
- `python scripts/gate.py P1` 執行某一階段的關卡（測試、前端建置、查詢邊界、規格鎖定、機密掃描），結果寫到 `.gate/P1.json`。檢查項目見 `scripts/gate.py` 開頭與 `docs/plan/roadmap.md` 5.4 節。
- Lint：`uv run --project backend ruff check .`、`uv run --project backend ruff format --check .`

## 目錄

| 路徑 | 內容 |
|---|---|
| `backend/` | FastAPI 後端：`app/`（API 與交易）、`app/sql/queries/`（組員撰寫的查詢）、`etl/`（P4 資料建置，不在 `app/` 中）、`migrations/`、`tests/` |
| `frontend/` | React 前端（Vite、TypeScript、TanStack Query、React Router） |
| `scripts/` | 關卡腳本 `gate.py`、migration 腳本 `migrate.py`、備份還原 `backup.py` 與 `restore.py`、行為資料的 `mongo_setup.py`、`gen_behavior.py`、`mongo_backup.py` 與 `mongo_restore.py`、查詢試寫用的 `query_sandbox.py`、資料建置的入口 `etl.py`、實測腳本 `spike/` |
| `data/` | ETL 的中間產物（不進版控） |
| `docs/` | 規格、藍圖、角色、檢查報告；`docs/report/` 是資料來源說明與人工標註 |

## 文件

- 組員分工：`CONTRIBUTING.md`
- AI agent 工作規範：`AGENTS.md`
- 開發藍圖與進度：`docs/plan/`
- 計畫書：`docs/proposal/`
- 資料字典與業務規則：`docs/spec/`
- ER Diagram 與 relational schema diagram：`docs/figures/`
