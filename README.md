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
| 關聯式資料庫 | PostgreSQL 18：19 張資料表，存交易資料（正式環境為 Neon，本機以 Docker） |
| NoSQL | MongoDB 8：搜尋、課程瀏覽、按讚與收藏事件，供分析使用（正式環境為 MongoDB Atlas，本機以 Docker） |
| AI | Gemini：抽取站外評價的分數與標籤、生成課程摘要 |
| 測試 | pytest（後端、查詢、交易併行）、Playwright（端對端） |

- 前後端分離，透過 REST API 溝通；登入使用放在 httpOnly cookie 的 JWT。
- 課程主檔來自台大課程網 115-1 與 114-2 全部班次（各約 8,000 個班次），站外評價來自 PTT NTUcourse 版，成績比例來自 Dcard 文章附的成績表單統計，使用者與互動為合成資料。來源與各表筆數見 [`docs/report/data_provenance.md`](docs/report/data_provenance.md)。
- 26 個查詢（其中 N01、N02 用到 MongoDB）各自一個查詢檔，放在 [`backend/app/sql/queries/`](backend/app/sql/queries/)，要求見 [`docs/spec/query_catalog.md`](docs/spec/query_catalog.md)。
- 資料庫設計（鍵、正規化、軟刪除、刻意冗餘、隔離等級）見 [`docs/spec/design_rationale.md`](docs/spec/design_rationale.md)，ER Diagram 與 relational schema 見 [`docs/figures/`](docs/figures/)。

## 安裝與啟動

這一節是給助教與第一次安裝的人的做法：PostgreSQL 與 MongoDB 以 Docker Compose 在本機啟動，第一次啟動時自動從 repo 內的備份 [`backups/`](backups/) 還原 MVP 資料；後端與前端在本機執行。**不需要 Neon、MongoDB Atlas 的帳號，也不需要任何金鑰。** 組員連 Neon 與 Atlas 的做法見「[組員的開發環境](#組員的開發環境neon-與-mongodb-atlas)」。

以下指令都在專案根目錄執行。Windows 用 PowerShell，macOS 與 Linux 用終端機；只有複製設定檔那一步兩邊指令不同。

### 1. 安裝工具

| 工具 | 版本 |
|---|---|
| Git | 任一版本 |
| [uv](https://docs.astral.sh/uv/) | 0.5 以上（Python 3.12 不用自己裝，uv 會依 `backend/.python-version` 自動下載） |
| Node.js | 24.x |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/)（Linux 可以只裝 Docker Engine） | 含 Docker Compose v2（`docker compose` 指令） |

**Windows**（在 PowerShell 執行）：

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
winget install --id Docker.DockerDesktop -e
```

沒有 `winget` 時，Git 從 <https://git-scm.com/downloads/win> 下載安裝程式，uv 改用官方的安裝指令 `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`，Docker Desktop 從上表的連結下載。

**macOS**：`xcode-select --install`（內含 Git），再執行 `curl -LsSf https://astral.sh/uv/install.sh | sh`，Docker Desktop 從上表的連結下載。**Linux**：用套件管理員安裝 Git 與 Docker Engine，uv 的指令同 macOS。

Node.js 從 <https://nodejs.org/> 下載 **24.x** 的安裝程式。最新的 LTS 版不一定是 24，請在下載頁選擇版本。

裝好以後**關掉終端機再重新開啟**，新的 `PATH` 才會生效；Docker Desktop 要先開啟一次，等它顯示 Engine running。確認：

```bash
git --version
uv --version
node --version     # 應該是 v24.x
docker info        # 最後幾行不能出現 error；出現時表示 Docker Desktop 還沒啟動完成
```

出現「找不到指令」時，通常是終端機沒有重開。如果是用官方安裝指令裝的 uv，重開後仍找不到，就用完整路徑執行一次 `uv tool update-shell` 把它加進 `PATH`，再重開終端機：Windows 是 `%USERPROFILE%\.local\bin\uv.exe tool update-shell`，macOS 與 Linux 是 `~/.local/bin/uv tool update-shell`。

### 2. 取得專案

```bash
git clone https://github.com/wangLJ1015/NTUCDB.git
cd NTUCDB
```

### 3. 啟動資料庫並還原備份

```bash
docker compose up -d --wait
```

- 第一次執行會下載 `postgres:18.7` 與 `mongo:8.0.20` 映像檔，並從 `backups/ntucdb_pg.sql.gz`、`backups/ntucdb_mongo.archive.gz` 還原資料，兩個資料庫都還原完成後指令才結束（視網路而定，約 1～3 分鐘）。之後再執行只是啟動，不會重新還原。
- PostgreSQL 在 `127.0.0.1:15432`，MongoDB 在 `127.0.0.1:17017`，只有本機連得到，沒有設定密碼。用這兩個埠是為了不和本機已安裝的資料庫衝突，也避開 Windows 的動態連接埠範圍（49152 以上，Hyper-V／WSL 會從中保留一段）。
- 啟動時出現連接埠被占用或無法綁定（例如 `bind: An attempt was made to access a socket in a way forbidden by its access permissions`），可以用 `netsh int ipv4 show excludedportrange protocol=tcp` 查看 Windows 保留的範圍。換埠的方法：在 `.env` 加上 `NTUCDB_PG_PORT=<埠>`、`NTUCDB_MONGO_PORT=<埠>`，並把 `.env` 中連線字串的 `15432`、`17017` 改成同樣的埠。
- 還原時另外建立 API 用的 `ntucdb_api` 角色（只有 DML 權限）與自動測試用的空資料庫 `ntucdb_test`（[`docker/postgres/10_restore.sh`](docker/postgres/10_restore.sh)）。
- `docker compose ps` 查看狀態（兩個服務都是 `healthy`）。要回到剛還原的狀態時，執行 `docker compose down -v`（刪除容器與資料）再重新 `up`。

### 4. 設定環境變數

把 Docker 用的設定檔複製成 `.env`。這份檔案只有本機的連線位址，沒有任何機密。

```powershell
Copy-Item docker\local.env.example .env
```

macOS 與 Linux：

```bash
cp docker/local.env.example .env
```

`GEMINI_API_KEY` 留空時不會生成 AI 摘要、不會抽取新評價的標籤，其他功能照常；備份中已有的摘要與標籤照樣顯示。

### 5. 安裝套件

```bash
uv sync --project backend
```

```bash
npm ci --prefix frontend
```

`uv sync` 會建立 `backend/.venv`，之後的 `uv run --project backend ...` 會自動使用它，不需要 activate，也不要用 `pip install`。套件版本以 `backend/uv.lock` 與 `frontend/package-lock.json` 鎖定（主要版本見「[套件版本](#套件版本)」）。

### 6. 設定 Admin 的密碼

備份中所有帳號的密碼欄都是無法比對的值（藍圖 3.0.35），所以要先為業務經營者帳號 `admin1` 設定密碼才能使用後臺；`admin2` 也一併設定（輸入兩次，不會顯示在畫面上；至少 8 個字元）。一般使用者直接在網站上註冊。

```bash
uv run --project backend python scripts/set_password.py admin1
```

```bash
uv run --project backend python scripts/set_password.py admin2
```

`admin2` 用在 Admin 不能審核自己寫的評價與成績時，以及併行控制的展示（兩位 Admin 同時審核）。

### 7. 啟動系統

啟動後端（<http://localhost:8000>），這個終端機保持開著：

```bash
uv run --project backend uvicorn app.main:app --app-dir backend
```

另開一個終端機啟動前端（<http://localhost:5173>，`/api` 會轉送到後端）：

```bash
npm run dev --prefix frontend
```

開啟 <http://localhost:5173>。也可以開 <http://localhost:8000/api/health> 確認兩個資料庫都連得上：回傳 `{"postgres":"ok","mongodb":"ok"}`。

## 簡短示例

照「安裝與啟動」完成後，依序操作。括號內是對應的查詢檔（[`backend/app/sql/queries/`](backend/app/sql/queries/)）或寫入交易（[`backend/app/writes/`](backend/app/writes/)）。

**訪客**

1. 首頁輸入「微積分」搜尋；在搜尋頁改用標籤「涼課」篩選、依甜度排序（U01）。搜尋紀錄會寫進 MongoDB 的 `search_events`。
2. 點一門課：課程頁顯示課程資料與 AI 摘要（U02）、歷年開課班次與教師（U03）、評價列表（U04）與各班次的成績分布（U06）。點一篇評價看留言（U05）。

**註冊使用者**

3. 右上角「註冊」建立帳號並登入。在課程頁按讚、收藏（W-07、W-08），發表一篇站內評價（W-04，可以勾選匿名）。
4. 到「我的」頁面：剛才的評價狀態是「待審核」（U07），收藏列在「我的收藏」（U08）。

**業務經營者**

5. 另開一個無痕視窗，以 `admin1` 登入，進入「後臺」→「評價審核」：剛才的評價出現在待審佇列（B01），按「核准」（W-14）。回到課程頁，評價已經公開。
6. 「後臺」→「分析」：依序查看 X01～X05 與 N01、N02（N01、N02 讀 MongoDB 的行為資料）。

**兩個前端：同步與併行控制**

7. 另開一個終端機啟動第二個前端，兩個瀏覽器分別開 <http://localhost:5173> 與 <http://localhost:5174> 的同一門課。在一邊按讚，另一邊不用重新整理，讚數就會更新（SSE）。

   ```bash
   npm run dev --prefix frontend -- --port 5174
   ```

8. 同時送出請求的併行情境 T-01～T-05（同時按讚、兩位 Admin 同時審核、同時投稿第一份成績、樂觀鎖、整併時有新評價）由腳本以多條執行緒同時送出，兩個畫面經由 SSE 顯示結果。腳本會詢問兩位 Admin 的密碼，並建立兩個展示用的一般使用者：

   ```bash
   uv run --project backend python scripts/concurrency_demo.py all
   ```

   每個情境會先印出兩個瀏覽器要開的網址，按 Enter 後才同時送出。步驟與畫面上應該看到的變化見 [`docs/report/concurrency_demo.md`](docs/report/concurrency_demo.md)。

**直接呼叫 API**（Windows 的 PowerShell 請把 `curl` 寫成 `curl.exe`）

```bash
curl "http://localhost:8000/api/courses?sort=remark_count&limit=3"
```

```bash
curl "http://localhost:8000/api/departments"
```

課程報告列出的 14 個功能（7 個操作、7 個分析，其中 2 個用到 MongoDB）與對應的查詢檔、寫入交易見 [`docs/report/submission_checklist.md`](docs/report/submission_checklist.md)。

## 資料庫備份

| 檔案 | 內容 |
|---|---|
| [`backups/ntucdb_pg.sql.gz`](backups/) | PostgreSQL：19 張表的結構與資料（`pg_dump` 純文字格式，gzip 壓縮） |
| [`backups/ntucdb_mongo.archive.gz`](backups/) | MongoDB：`ntucdb` 資料庫的三個集合，含文件、索引與 validator（`mongodump --archive --gzip`） |

- 備份的時間點、各表與各集合的筆數、SHA-256，以及產生備份的指令見 [`backups/README.md`](backups/README.md)。
- 使用者與互動是合成資料。repo 會公開，所以備份遮蔽了帳號資料（藍圖 3.0.35）：所有帳號的密碼欄都改成無法比對的 `!`，合成資料以外的帳號（包括 `admin1`、`admin2`）的信箱改成 `<帳號>@ntucdb.invalid`；只改這兩欄，筆數不變。所以還原後要先依第 6 步設定 Admin 的密碼才能使用後臺。
- Docker Compose 第一次啟動時自動還原（上面第 3 步）。要還原到其他空的資料庫時，`.env` 指向目標後執行：

  ```bash
  uv run --project backend python scripts/restore.py backups/ntucdb_pg.sql.gz
  ```

  ```bash
  uv run --project backend python scripts/mongo_restore.py backups/ntucdb_mongo.archive.gz --source-db <backups/manifest.json 的 mongodb.database>
  ```

  兩支腳本都只寫入空的資料庫，目標已有資料時直接拒絕。需要 PostgreSQL 用戶端工具（`psql`，主版本 18 以上）與 MongoDB Database Tools（`mongorestore` 100.3 以上）；不在 `PATH` 時，把環境變數 `PG_BIN`、`MONGO_TOOLS_BIN` 設為它們所在的目錄。

## 重現效能實驗的大量資料

效能分析（[`docs/report/performance.md`](docs/report/performance.md)）在約 300 萬筆 `REMARK_LIKE` 的資料上量測。這批資料以 [`backend/etl/perfdata.py`](backend/etl/perfdata.py) 用固定的亂數種子產生，可以在本機的 Docker PostgreSQL 中另開一個資料庫重現（約需 1 GB 磁碟空間）。以下步驟接在「安裝與啟動」的第 5 步之後。

1. 在 Docker 的 PostgreSQL 中另建 `ntucdb_perf`，並還原同一份備份：

   ```bash
   docker compose exec postgres createdb -U postgres ntucdb_perf
   ```

   ```bash
   docker compose exec postgres sh -c "gunzip -c /backups/ntucdb_pg.sql.gz | psql -q -v ON_ERROR_STOP=1 --single-transaction -U postgres -d ntucdb_perf"
   ```

2. 建立 `.env.perf`（不進版控），只放這個資料庫的連線。量測工具只連這份設定檔，和 `.env` 的資料庫相同時拒絕執行，所以不會把大量資料寫進第 3 步還原的資料庫。

   ```powershell
   Set-Content -Path .env.perf -Value "DATABASE_URL_DIRECT=postgresql://postgres@127.0.0.1:15432/ntucdb_perf"
   ```

   macOS 與 Linux：

   ```bash
   echo "DATABASE_URL_DIRECT=postgresql://postgres@127.0.0.1:15432/ntucdb_perf" > .env.perf
   ```

3. 產生大量資料（一個交易以 `COPY` 寫入，之後 `VACUUM ANALYZE`）。`--as-of` 是 `performance.md` 1.2 節記錄的資料「現在」，給同一個值才會抽出同一串亂數：

   ```bash
   uv run --project backend python scripts/perf.py load --env-file .env.perf --as-of "2026-12-07 07:08:15.680950+00:00"
   ```

4. 查看筆數，再量測每一組索引設定（全部約 1～2 小時；中斷時加 `--resume` 接續，`--config adopted` 只量採用的索引）：

   ```bash
   uv run --project backend python scripts/perf.py counts --env-file .env.perf
   ```

   ```bash
   uv run --project backend python scripts/perf.py measure --env-file .env.perf
   ```

   結果寫在 `.perf/results/`。要整理成表格時執行 `uv run --project backend python scripts/perf.py export --config <設定> --export-dir docs/report/perf/<子目錄>`：只匯出指定的設定，不同 commit 量的結果不能一起匯出。

- 新增的筆數（使用者 50,000、評價 150,000，按讚補到恰好 3,000,000 筆等）與分布都由種子與 `as_of` 決定。要得到和正式數據**逐列相同**的資料，起點也必須是 12/7 的 MVP 資料（`performance.md` 1.2 節）。`backups/` 是 12/13 從 production 匯出的，和 12/10 的版本只差在 3,508 門課補上了 AI 摘要（`course.ai_summary`），各表筆數和 12/7 開出 `perf` branch 時相同；12/10 套用 I1 之前量測時，production 的 `pg_database_size`（40,255,488 bytes）也和當時相同（`performance.md` 8.1 節），所以摘要以外的資料很可能是同一份，但沒有逐列比對。這份備份已含 I1，`perf.py measure` 的每組設定會先拿掉候選索引再建立該組的索引，所以不影響量測。12/7 的資料保留在 Neon 的 `perf` branch，到課程評分結束為止（藍圖 3.0.33）。
- 時間會因機器而不同，所以比較的是同一台機器上各組設定之間的差異，以及讀到的頁數與執行計畫（`performance.md` 第 2 節）。
- 完成後以 `docker compose exec postgres dropdb -U postgres ntucdb_perf` 刪除，並刪除 `.env.perf`。

## 測試

```bash
uv run --project backend python -m pytest backend/tests scripts/tests
```

```bash
npm test --prefix frontend
```

- 自動測試只連 `.env` 中的 `TEST_DATABASE_URL` 與 MongoDB 的 `MONGODB_TEST_DB`，不會碰其他資料：用 Docker 時是本機的 `ntucdb_test`，組員是 Neon 的 `test` branch。缺少連線設定時，需要資料庫的測試會直接失敗，不會跳過。
- 查詢、API 與 schema 的測試各在名稱隨機的 schema（schema 測試用專用的 `schema_test`）中進行，結束時刪除。查詢的合約測試每個查詢跑兩次：`[fake]` 用 Python 算出的預期結果，`[sql]`／`[mongo]` 執行查詢檔。
- API 測試包含併行情境 T-01～T-07，各以多執行緒重複 20 輪；連 Neon 時整組約需 15 分鐘。
- 端對端測試（Playwright）：第一次執行前先安裝瀏覽器 `npx --prefix frontend playwright install chromium`，再執行 `npm run test:e2e --prefix frontend`。後端由 `scripts/e2e_server.py` 啟動，使用 `frontend/src/mock/seed.ts` 的虛構資料。
- 階段關卡：`python scripts/gate.py <階段>`（例如 `P1`）執行測試、前端建置、查詢邊界、規格鎖定與機密掃描，結果寫到 `.gate/`。
- Lint：`uv run --project backend ruff check .`、`uv run --project backend ruff format --check .`

## 組員的開發環境（Neon 與 MongoDB Atlas）

組員連雲端的資料庫：關聯式資料庫是 Neon（每位組員一個開發 branch、自動測試用 `test` branch、`main` 為 production），NoSQL 是 MongoDB Atlas。工具同「安裝與啟動」第 1 步（不需要 Docker），另外在備份與還原時需要 PostgreSQL 用戶端工具（`pg_dump`、`psql`，主版本不低於資料庫）與 MongoDB Database Tools（`mongodump`、`mongorestore` 100.3 以上），分別從 <https://www.postgresql.org/download/> 與 <https://www.mongodb.com/try/download/database-tools> 下載。這兩組工具不在 `PATH` 時，執行前把環境變數 `PG_BIN`、`MONGO_TOOLS_BIN` 設為它們所在的目錄，例如 Windows 的 PowerShell：

```powershell
$env:PG_BIN = "C:\Program Files\PostgreSQL\18\bin"
$env:MONGO_TOOLS_BIN = "C:\Program Files\MongoDB\Tools\100\bin"
```

複製 `.env.example` 為 `.env`，填入 Neon 與 Atlas 的連線資訊（由 wangLJ1015 私下提供）；各欄位的說明寫在 `.env.example` 中。`.env` 不進版控，不要貼到 issue、PR 或群組。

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

之後依「安裝與啟動」的第 5、7 步安裝套件並啟動（開發時後端可以加 `--reload`）。開發 branch 已有資料，不需要建立資料庫；要從零重現時見「附錄 1：建立資料庫」。

**備份**（寫到 `data/backups/`，不進版控；加 `--target test` 改用 test branch，加 `--env-file .env.prod` 改用 production）：

```bash
uv run --project backend python scripts/backup.py
```

```bash
uv run --project backend python scripts/mongo_backup.py
```

關聯式資料庫備份為純文字 SQL 檔，MongoDB 備份為 gzip 壓縮的封存檔。繳交用的 `backups/` 另外以 `scripts/submission_backup.py` 產生，遮蔽帳號資料後才放進 repo；未遮蔽的備份只留在 wangLJ1015 本機的 `data/backups/`，作為 production 的災難復原用（藍圖 3.0.35，[`backups/README.md`](backups/README.md)）。同樣需要上面的 `PG_BIN`、`MONGO_TOOLS_BIN`；本機沒有 MongoDB Database Tools 時，改用 Docker 映像檔中的 `mongodump`（Docker Desktop 要開著）：

```bash
uv run --project backend python scripts/submission_backup.py create --env-file .env.prod --original-dir data/backups
```

## 套件版本

Python 套件以 `backend/uv.lock` 鎖定，前端套件以 `frontend/package-lock.json` 鎖定。主要版本：

| Python 套件 | 版本 | 前端套件 | 版本 |
|---|---|---|---|
| `fastapi` | 0.162.5 | `react`、`react-dom` | 19.3.1 |
| `uvicorn[standard]` | 0.54.0 | `react-router-dom` | 7.18.5 |
| `psycopg[binary,pool]` | 3.3.8 | `@tanstack/react-query` | 5.107.1 |
| `pymongo` | 4.19.0 | `vite`（開發用） | 8.3.8 |
| `pydantic-settings` | 2.16.2 | `@vitejs/plugin-react`（開發用） | 6.3.0 |
| `bcrypt` | 5.0.0 | `typescript`（開發用） | 7.0.2 |
| `pyjwt` | 2.15.1 | `@playwright/test`（開發用） | 1.65.1 |
| `pytest`、`httpx`、`ruff`（開發用） | 8.4.2、0.28.1、0.17.4 | `oxlint`（開發用） | 1.94.0 |

## 專案架構

```text
瀏覽器（React 前端 ×2）
   │  REST API（JSON）＋ SSE 同步通知
   ▼
FastAPI 後端 ──┬── PostgreSQL（Neon／Docker）：交易資料（19 張表，查詢檔為純 SQL）
               ├── MongoDB（Atlas／Docker）：行為事件（搜尋、瀏覽、按讚、收藏）
               └── Gemini：AI 摘要與標籤抽取（背景工作）
```

### 目錄

```text
.
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI 進入點
│   │   ├── api/                # API 路由
│   │   ├── writes/             # 寫入交易
│   │   ├── queries/            # 查詢檔的載入與執行
│   │   └── sql/queries/        # 26 個查詢檔（組員撰寫）
│   ├── etl/                    # 資料建置（課程網、PTT、成績、合成資料）
│   ├── migrations/             # PostgreSQL schema
│   └── tests/                  # pytest 測試
├── frontend/
│   ├── src/
│   │   ├── pages/              # 頁面（admin/ 為後臺）
│   │   ├── components/         # 共用元件
│   │   ├── api/                # 前端 API 用戶端與 SSE
│   │   └── mock/               # 模擬後端
│   ├── tests/                  # 單元測試
│   └── e2e/                    # 端對端測試
├── scripts/
│   ├── migrate.py              # 套用 migration
│   ├── etl.py                  # 資料建置入口
│   ├── backup.py、restore.py   # PostgreSQL 備份與還原
│   ├── mongo_*.py              # MongoDB 設定、備份與還原
│   ├── submission_backup.py    # 繳交用的備份（backups/）
│   ├── perf.py、perf_mvp.py    # 效能量測（perf branch／MVP 資料量）
│   ├── concurrency_demo.py     # 併行控制展示
│   └── gate.py                 # 階段關卡
├── backups/                    # 繳交用的資料庫備份（MVP 資料）
├── docker/                     # Docker Compose 的還原腳本與本機設定檔
├── compose.yaml                # 本機的 PostgreSQL 與 MongoDB
├── data/                       # ETL 中間產物與組員自己的備份（不進版控）
├── docs/
│   ├── spec/                   # 規格
│   ├── plan/                   # 開發藍圖與任務
│   ├── report/                 # 報告素材
│   ├── figures/                # ER Diagram 與 schema 圖
│   └── reviews/                # 檢查報告
└── .env.example                # 環境變數範本
```

## 附錄 1：建立資料庫

依序完成 1.1～1.3，指令都在專案根目錄執行。

### 1.1 建立關聯式資料庫

擇一進行：

**做法 A：從備份還原（建議）。** 還原只能在空的資料庫上進行，目標已有資料表時會拒絕，不會刪除或覆寫任何東西；還原後自動執行 `ANALYZE`。繳交用的備份在 `backups/`，也可以換成自己用 `scripts/backup.py` 產生的 `.sql` 檔。

```bash
uv run --project backend python scripts/restore.py backups/ntucdb_pg.sql.gz
```

**做法 B：從頭建置。** 先建立資料表（可以重複執行，說明見 [`backend/migrations/README.md`](backend/migrations/README.md)），再執行資料建置：

```bash
uv run --project backend python scripts/migrate.py
```

```bash
uv run --project backend python scripts/etl.py all
```

- `etl.py all` 依序執行 `courses`（台大課程網 115-1 與 114-2 全部班次）、`articles`（PTT 文章與歷史班次回填）、`synthetic`（合成資料）、`grades`（成績表單）、`report`（檢查與統計），也可以單獨執行其中一步。可以重跑：已存在的資料不動，只新增。
- 需要 `DATABASE_URL_DIRECT` 與 `GEMINI_API_KEY`；`grades` 需要先把成績表單的 CSV 放在 `data/grades/`（不進版控）。課程網與 Gemini 的結果快取在 `data/cache/`；PTT 文章的內文只在處理時留在記憶體，不寫入任何檔案。

### 1.2 建立 MongoDB 行為資料

**從備份還原**（同樣只能寫入空的資料庫）：

```bash
uv run --project backend python scripts/mongo_restore.py backups/ntucdb_mongo.archive.gz --source-db <backups/manifest.json 的 mongodb.database>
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

### 1.3 設定資料庫角色與 Admin 密碼

（Docker Compose 的還原腳本已經做好這兩件事中的角色；Admin 密碼仍要設定。）

API 使用只有 DML 權限的角色。先在 Neon 主控台建立角色，再以 owner 角色授權，並把這個角色的連線字串填進 `DATABASE_URL`：

```bash
uv run --project backend python scripts/api_role.py ntucdb_api
```

種子的 Admin 帳號（`admin1`、`admin2`）要先設定密碼才能登入。密碼以互動方式讀入，不經命令列：

```bash
uv run --project backend python scripts/set_password.py admin1
```

## 附錄 2：補充說明

- **AI 摘要**：有設定 `GEMINI_API_KEY` 時，後端每小時為資料有變動的課程重新生成摘要；Admin 核准站內評價後自動抽取標籤。
- **模擬後端**：`.env` 的 `VITE_API_MODE` 預設為 `real`（連到後端）；改成 `mock` 時前端使用內建的模擬資料，不需要啟動後端，只用來開發畫面。
- **寫入 production**：腳本加 `--env-file .env.prod`；後端在啟動前設定環境變數 `NTUCDB_ENV_FILE=.env.prod`。
- **已知限制**：
  - 登入失敗次數記在後端行程的記憶體，重新啟動後歸零，多個後端行程不共用。
  - 登出只清除 cookie，已發出的 token 在到期（1 天）前仍有效；停權與刪除在每次請求時都會擋下。
  - SSE 廣播在後端行程內完成，展示時只啟動一個後端行程。
  - 標籤抽取失敗的評價記在後端行程記憶體中的重試清單，下一輪摘要批次前重試，重新啟動後清空。
  - 「近期開課」以最晚的 Active 班次判斷；最晚的班次是前一學期之後的暑期時，即使目前學期與前一學期都沒有開課，也會顯示為近期開課。
