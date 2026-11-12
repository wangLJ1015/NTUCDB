# 組員撰寫的查詢

這個目錄只放 `docs/spec/query_catalog.md` 列出的查詢，一個查詢一個檔，P3 才會建立空白查詢檔。

- 組員只在開始標記與結束標記之間撰寫。SQL 查詢的標記是 `-- BEGIN SQL` 與 `-- END SQL`；MongoDB 查詢的標記是 `BEGIN MONGO` 與 `END MONGO`，前面加該檔案格式的註解符號（`--`、`//` 或 `#`）。標記各自獨占一行。
- `.sql` 檔在標記以外只能有註解（檔頭的參數、回傳欄位與要求）。
- AI agent 不得撰寫、修改或補完標記之間的內容（`AGENTS.md` H-01）。`scripts/gate.py` 會檢查：未填的查詢檔必須維持空白，已填的查詢檔內容不得與 `main` 不同；只有 `sql/<GitHub 帳號>/<查詢代號>` 分支可以修改。
- 除了本檔、`__init__.py` 與 `.gitkeep`，這個目錄的每個檔案都必須有標記。
