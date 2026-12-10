# 資料庫備份（繳交用）

MVP 資料量的 PostgreSQL 與 MongoDB 備份，2026-12-09 08:25 UTC 由 wangLJ1015 從 production（Neon `main`、MongoDB Atlas）以 [`scripts/submission_backup.py`](../scripts/submission_backup.py) 產生（藍圖 P12、3.0.35）。產生時的筆數與檢查碼都記錄在 [`manifest.json`](manifest.json)。

| 檔案 | 內容 | 大小 |
|---|---|---:|
| `ntucdb_pg.sql.gz` | PostgreSQL 18.7：19 張表的結構與資料。`pg_dump` 18.6 的純文字格式，不含擁有者與權限，以 gzip 壓縮 | 3.3 MB |
| `ntucdb_mongo.archive.gz` | MongoDB：`ntucdb` 資料庫的三個集合，含文件、索引與 validator（`mongodump --archive --gzip`） | 36.2 MB |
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
| `search_events` | 200,000 |
| `course_view_events` | 300,018 |
| `interaction_events` | 122,820 |

2026-12-09 已在本機以 Docker Compose 從這兩個檔案還原，`verify` 確認 19 張表與 3 個集合的筆數都和 manifest 相同，SHA-256 相符；並另外確認遮蔽後的備份中沒有任何 bcrypt 雜湊，所有帳號的信箱都是 `@ntucdb.invalid`。
