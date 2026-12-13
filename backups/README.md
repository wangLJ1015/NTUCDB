# 資料庫備份（繳交用）

MVP 資料量的 PostgreSQL 與 MongoDB 備份，2026-12-13 09:54 UTC 由 wangLJ1015 從 production（Neon `main`、MongoDB Atlas）以 [`scripts/submission_backup.py`](../scripts/submission_backup.py) `create --replace` 產生（藍圖 P12、3.0.35、3.0.38）。產生時的筆數與檢查碼都記錄在 [`manifest.json`](manifest.json)。

**為什麼在 12/10 重新產生**：P12 第一輪檢查發現 production 一直沒有套用 migration 0005，所以 12/9 的第一版備份缺少效能分析採用的索引 I1（`ix_remark_published_offering_scores`），和 migration 0001～0005 不一致（`docs/reviews/P12-r1.md` 建議 1）。wangLJ1015 在 12/10 對 production 套用 migration 後重新匯出（藍圖 3.0.38）。資料本身沒有變：各表與各集合的筆數、遮蔽的筆數都和第一版相同。

**為什麼在 12/13 再產生一次**：12/10 的備份中沒有任何 AI 摘要（`course.ai_summary` 全為空），因為 production 從未跑過摘要批次。12/11～12/13 依序替有公開評價或成績的 3,508 門課生成摘要並寫回 production（熱門課 352 門、1～4 份評價 2,406 門、只有成績 750 門），再重新匯出。和 12/10 的版本相比，PostgreSQL 只有這 3,508 列 `course` 的 `ai_summary` 與 `ai_summary_updated_at` 不同，其他各表逐列相同；MongoDB 的 `search_events` 多了 26 筆期間的搜尋紀錄。

**Neon 的欄位設定**：pg_dump 從 Neon 匯出時，會帶出 111 行 `ALTER TABLE ONLY … ALTER COLUMN … SET (pg_attver=…);`。這是 Neon 自己的設定，Docker Compose 用的 `postgres:18.7` 接受，但 18.6 以前的 PostgreSQL 不認得，以單一交易還原時整個停下來。12/13 起 `submission_backup.py` 匯出時刪掉這些行（筆數記在 manifest 的 `dropped_neon_options`），不影響結構與資料，任何版本的 `psql` 都能還原。

| 檔案 | 內容 | 大小 |
|---|---|---:|
| `ntucdb_pg.sql.gz` | PostgreSQL 18.7：19 張表的結構、索引（含 0005 的 I1）與資料。`pg_dump` 18.6 的純文字格式，不含擁有者與權限，以 gzip 壓縮 | 3.8 MB（3,770,112 bytes） |
| `ntucdb_mongo.archive.gz` | MongoDB：`ntucdb` 資料庫的三個集合，含文件、索引與 validator（`mongodump --archive --gzip`） | 35.5 MB（35,523,073 bytes） |
| `manifest.json` | 產生時間、來源、各表與各集合的筆數、遮蔽的筆數、兩個檔案的 SHA-256 | — |

## 還原

- **Docker Compose**（助教的安裝方式）：第一次執行 `docker compose up -d --wait` 時自動還原兩個檔案，步驟見 [`README.md`](../README.md)「安裝與啟動」。
- **其他空的資料庫**：`scripts/restore.py backups/ntucdb_pg.sql.gz`、`scripts/mongo_restore.py backups/ntucdb_mongo.archive.gz --source-db ntucdb`。
- **核對**：還原後執行 `uv run --project backend python scripts/submission_backup.py verify`，比對 `.env` 指向的資料庫與 manifest 的筆數，並檢查兩個檔案的 SHA-256。

## 遮蔽的帳號資料（藍圖 3.0.35）

repo 會公開，所以 `app_user` 的兩個欄位在備份中遮蔽，筆數不變：

- `password_hash` 不是 `!` 的一律改為 `!`（2 筆：admin1、admin2）。`!` 和任何 bcrypt 雜湊都比對不上，所以備份中的帳號都不能直接登入；還原後以 `scripts/set_password.py admin1` 設定 Admin 的密碼。
- 合成資料以外帳號的 `email` 改為 `<username>@ntucdb.invalid`。這份資料中所有帳號原本就是這個格式，所以實際改動 0 筆。

未遮蔽的備份只保留在 wangLJ1015 本機的 `data/backups/`（不進版控），作為 production 的災難復原用。

## 筆數

| 表 | 筆數 | 表 | 筆數 |
|---|---:|---|---:|
| `app_user` | 3,003 | `remark` | 12,448 |
| `admin` | 2 | `internal_review` | 12,000 |
| `department` | 246 | `external_review` | 448 |
| `instructor` | 3,100 | `external_article` | 713 |
| `course` | 8,306 | `remark_tag` | 22,020 |
| `course_term` | 11,388 | `remark_like` | 80,000 |
| `course_offering` | 18,858 | `bookmark` | 15,000 |
| `offering_instructor` | 18,858 | `comment` | 20,000 |
| `grade_report` | 2,795 | `moderation_log` | 11,359 |
| | | `comment_moderation_log` | 971 |

| MongoDB 集合 | 筆數 |
|---|---:|
| `search_events` | 200,026 |
| `course_view_events` | 300,018 |
| `interaction_events` | 122,820 |

## 驗證（2026-12-13，實作者在本機）

- 本機的 Docker Desktop 無法啟動，所以這次沒有以 Docker Compose 還原。改用本機 PostgreSQL 18.6 建立暫時的空資料庫，以 `psql --set ON_ERROR_STOP=1 --single-transaction` 直接還原 `ntucdb_pg.sql.gz`（沒有事先過濾）：19 張表的筆數和 manifest 相同，3,508 門課有摘要，47 個索引都在（含 I1），沒有任何 bcrypt 雜湊。和保留 `pg_attver` 的版本逐行比對，只差那 111 行。
- `ntucdb_mongo.archive.gz` 只確認 gzip 完整、SHA-256 與 manifest 相同；本機沒有 MongoDB 伺服器，沒有實際還原。dump 前後各集合的筆數相同（`submission_backup.py` 的檢查）。

### 2026-12-10 的版本

- 以 Docker Compose 從這兩個檔案重新還原（`docker compose down -v` 後 `up -d --wait`），`verify` 確認 19 張表與 3 個集合的筆數都和 manifest 相同，兩個檔案的 SHA-256 相符。
- 還原後的 47 個索引（名稱與定義）和在空的資料庫上以 `scripts/migrate.py` 套用 0001～0005 建出來的完全相同，包含 I1。
- 遮蔽後的備份中沒有任何 bcrypt 雜湊，所有帳號的信箱都是 `@ntucdb.invalid`。

以上是實作者自己的紀錄；依藍圖 3.0.38 P12-r1-2，J30 由 MC-Chiang-777 以最終版本照 README 安裝，並把 `verify` 的輸出附在 J30 的 Issue。
