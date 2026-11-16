"""P4 資料建置（ETL）：台大課程網、PTT 文章、Gemini 抽取、合成資料。

這個套件刻意不放在 `backend/app/`（`docs/spec/transactions.md` 4.1）：ETL 可以讀取資料庫
做文章對應與去重，但不得重做 `docs/spec/query_catalog.md` 中任何查詢的功能。
執行方式見 `scripts/etl.py` 與 `docs/report/data_provenance.md`。
"""
