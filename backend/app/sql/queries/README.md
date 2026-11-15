# 組員撰寫的查詢

這個目錄只放 `docs/spec/query_catalog.md` 列出的 26 個查詢，一個查詢一個檔（N02 有 MongoDB 與 SQL 兩個部分，各一個檔，共 27 個檔）。怎麼寫、怎麼測，見 [`docs/team/sql_guide.md`](../../../../docs/team/sql_guide.md)。

| 檔名 | 內容 | 標記 |
|---|---|---|
| `<代號>.sql` | SQL 查詢 | `-- BEGIN SQL`、`-- END SQL` |
| `<代號>.mongo.jsonc` | MongoDB aggregation pipeline（JSON 陣列） | `// BEGIN MONGO`、`// END MONGO` |

- 組員只在開始標記與結束標記之間撰寫。標記各自獨占一行，不要更動。
- 標記以外全部是註解，叫做檔頭：參數（`params`）、回傳欄位（`returns`）、排序、要求、測試要點等，逐字抄自 `docs/spec/query_catalog.md`。`backend/app/queries/` 的載入器會讀 `id`、`params`、`returns`（MongoDB 另讀 `collection`），所以檔頭不要手改；查詢目錄修改後由 `backend/tests/queries/support/catalog.py` 的 `--sync-headers` 重寫檔頭，本體不會被更動。
- 查詢檔空白時，API 回 `501 query_not_implemented` 與查詢代號，對應的測試標記為待完成（xfail）。
- AI agent 不得撰寫、修改或補完標記之間的內容（`AGENTS.md` H-01）。`scripts/gate.py` 會檢查：未填的查詢檔必須維持空白，已填的查詢檔內容不得與 `main` 不同；只有 `sql/<GitHub 帳號>/<查詢代號>` 分支可以修改。
- 除了本檔、`__init__.py` 與 `.gitkeep`，這個目錄的每個檔案都必須有標記。
