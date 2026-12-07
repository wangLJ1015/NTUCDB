# Migration

依序編號的 SQL migration。內容以 [`docs/spec/data_dictionary.md`](../../docs/spec/data_dictionary.md) 為準：改 schema 之前要先改資料字典並經 wangLJ1015 同意（`AGENTS.md` H-07）。

| 檔案 | 內容 |
|---|---|
| `0001_schema.sql` | 原本的 18 張資料表、值域 `CHECK`、外鍵動作、外鍵基本索引 |
| `0002_triggers.sql` | G-01（互斥且完全特化）、G-10（同文章同班次唯一）、G-12（併入不可成環） |
| `0003_seed.sql` | 種子資料：`system` 使用者與兩位 Admin（`admin1`、`admin2`） |
| `0004_course_term.sql` | P4 資料剖析後的變更（藍圖 3.0.4）：新增 `course_term` 並把當期課名搬過去、班次改參照 `course_term`、(`course_code`, `academic_year`, `term`, `class_code`) 唯一（NULLS NOT DISTINCT）、`credits` ≥ 0、`schedule_text` 放寬為 varchar(100) |
| `0005_perf_indexes.sql` | P11 效能分析採用的索引（J27）：`remark` 上只收已公開評價、帶四項分數的 partial covering index `ix_remark_published_offering_scores`，依據見 [`docs/report/performance.md`](../../docs/report/performance.md) 第 4、6 節 |

## 執行

在專案根目錄執行，連線走 Neon 的 direct 端點：

```bash
uv run --project backend python scripts/migrate.py                # 自己的開發 branch（DATABASE_URL_DIRECT）
uv run --project backend python scripts/migrate.py --target test  # test branch（TEST_DATABASE_URL_DIRECT）
```

腳本依檔名順序執行每個檔案，一個檔一個交易。它不記錄已經套用過哪些檔案，每次都全部重跑，所以每個 migration 都必須能重複執行。

## 撰寫規則

- 檔名為 `NNNN_名稱.sql`（四位數編號、小寫英數字與底線），編號不可重複。已經合併的檔案不再修改，變更一律新增下一個編號。
- 每個語句都要能重複執行：`CREATE TABLE IF NOT EXISTS`、`CREATE INDEX IF NOT EXISTS`、`CREATE OR REPLACE FUNCTION`、`ALTER TABLE … ADD COLUMN IF NOT EXISTS`；trigger 先 `DROP TRIGGER IF EXISTS` 再建立；資料用 `ON CONFLICT DO NOTHING`。
- 表名、函式名不加 schema，依連線的 `search_path` 解析（自動測試會套用在專用的 schema）。
- 約束一律具名：`pk_<表>`、`uq_<表>_<欄位>`、`fk_<表>_<欄位>`、`ck_<表>_<欄位或規則>`；索引為 `ix_<表>_<欄位>`。
- 資料字典沒有規定預設值，所以欄位不設 `DEFAULT`，寫入時明確給每個欄位的值。
- `ON DELETE CASCADE` 只能用在資料字典「Cascade 核准名單」的外鍵（H-06）。

## Trigger 回報的錯誤

| Trigger | SQLSTATE | 約束名稱（`diag.constraint_name`） |
|---|---|---|
| G-01 互斥且完全特化（提交時） | `NT001` | `remark_specialization` |
| G-10 同文章同班次唯一 | `23505` | `external_review_article_offering_unique` |
| G-12 併入不可成環 | `NT012` | `course_merge_no_cycle` |

錯誤碼與 HTTP 的對應見 [`docs/spec/transactions.md`](../../docs/spec/transactions.md) 1.1。

## 種子帳號

三個種子帳號的 `password_hash` 都是 `!`，不是任何密碼的 bcrypt 雜湊，所以都無法登入，版控中也沒有任何密碼。`system` 永遠不能登入；`admin1`、`admin2` 要等寫入真正的 bcrypt 雜湊之後才能登入：以 `scripts/set_password.py` 設定（藍圖 3.0.12 P5-2，密碼以 getpass 讀入，不經命令列）。重跑 migration 不會覆寫已經改過的帳號。

```bash
uv run --project backend python scripts/set_password.py admin1
```

## 測試

`backend/tests/schema/` 在 test branch 的專用 schema（`schema_test`）套用 migration 後檢查：

- `test_dictionary_match.py`：欄位、型態、鍵、外鍵動作、值域、trigger 與資料字典逐一比對。
- `test_constraints.py`：每個 NOT NULL、主鍵、Unique、外鍵、`CHECK` 各有該失敗的負面測試。
- `test_triggers.py`：G-01、G-10、G-12 的負面測試。
- `test_migrations.py`：從空的 schema 套用兩次，結果相同；種子資料的內容。
