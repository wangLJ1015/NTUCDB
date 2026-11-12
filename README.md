# 課程評價網站

資料庫管理（115-1）期末專案，第 9 組。

把散落在 PTT、Dcard 與口耳相傳的課程資訊收攏到同一門課底下：開課資訊、站內外評價、歷年成績分布與 AI 摘要。

> 目前完成基礎建設（P1）：前後端骨架、健康檢查、關卡腳本與 CI。功能尚未實作，完整的安裝說明與使用示例會在 P12 補上。

## 開發環境

需要的工具：

| 工具 | 版本 | 用途 |
|---|---|---|
| Python | 3.12 | 後端（由 uv 依 `backend/.python-version` 安裝） |
| [uv](https://docs.astral.sh/uv/) | 0.5 以上 | Python 套件與虛擬環境，鎖定檔為 `backend/uv.lock` |
| Node.js | 24 | 前端，鎖定檔為 `frontend/package-lock.json` |
| Git | | |

步驟（在專案根目錄執行）：

1. 複製 `.env.example` 為 `.env`，填入 wangLJ1015 私下提供的連線資訊。`.env` 不進版控，不要貼到 issue、PR 或群組。
2. 安裝後端套件：`uv sync --project backend`
3. 安裝前端套件：`npm ci --prefix frontend`
4. 啟動後端（預設 <http://localhost:8000>）：

   ```bash
   uv run --project backend uvicorn app.main:app --app-dir backend --reload
   ```

5. 另開一個終端機啟動前端（預設 <http://localhost:5173>，`/api` 會轉送到後端）：

   ```bash
   npm run dev --prefix frontend
   ```

6. 開啟前端首頁，或直接呼叫 `GET http://localhost:8000/api/health`。兩個資料庫都連得上時回傳 `{"postgres": "ok", "mongodb": "ok"}`。

展示併行控制時要開第二個前端：`npm run dev --prefix frontend -- --port 5174`。

## 測試與關卡

```bash
uv run --project backend python -m pytest backend/tests scripts/tests
```

- 自動測試只連 `.env` 中的 `TEST_DATABASE_URL`（Neon 的 `test` branch）與 MongoDB 的 `MONGODB_TEST_DB`，不會碰開發或正式資料。
- 缺少連線設定時，需要資料庫的測試會直接失敗，不會跳過。
- `python scripts/gate.py P1` 執行某一階段的關卡（測試、前端建置、查詢邊界、規格鎖定、機密掃描），結果寫到 `.gate/P1.json`。檢查項目見 `scripts/gate.py` 開頭與 `docs/plan/roadmap.md` 5.4 節。
- Lint：`uv run --project backend ruff check .`、`uv run --project backend ruff format --check .`

## 目錄

| 路徑 | 內容 |
|---|---|
| `backend/` | FastAPI 後端：`app/`（API 與交易）、`app/sql/queries/`（組員撰寫的查詢）、`migrations/`、`tests/` |
| `frontend/` | React 前端（Vite、TypeScript、TanStack Query、React Router） |
| `scripts/` | 關卡腳本 `gate.py`、實測腳本 `spike/`，之後的資料產生與備份還原腳本 |
| `data/` | ETL 的中間產物（不進版控） |
| `docs/` | 規格、藍圖、角色、檢查報告 |

## 文件

- 組員分工：`CONTRIBUTING.md`
- AI agent 工作規範：`AGENTS.md`
- 開發藍圖與進度：`docs/plan/`
- 計畫書：`docs/proposal/`
- 資料字典與業務規則：`docs/spec/`
- ER Diagram 與 relational schema diagram：`docs/figures/`
