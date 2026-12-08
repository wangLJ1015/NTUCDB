# 查詢的替代寫法（J28）

P11 的調校對象（W：X02；Y：U01；M：U04 或 X01）由組員本人寫出替代寫法（藍圖 D-03、H-01），放在這個目錄，由 `scripts/perf.py measure` 和原查詢在相同的資料、索引與程序下量測（`docs/report/performance.md` 第 2 節）。

- 一個寫法一個檔，檔名 `<查詢代號>_<寫法名稱>.sql`，例如 `X02_no_window.sql`。
- 第一行寫 `-- variant-of: <查詢代號>`，可以再加 `-- author:` 與一兩行說明這個寫法改了什麼。
- 查詢寫在 `-- BEGIN SQL` 與 `-- END SQL` 之間，參數名稱與原查詢相同（具名參數 `%(name)s`）。
- keyset 分頁這類需要上一頁資料的寫法，另外以 `-- cursor: <回傳欄位>=<參數>, ...` 宣告游標，例如 `-- cursor: published_at=after_published_at, remark_id=after_remark_id`。量測時用原查詢取得上一頁最後一列（`offset - 1`）的這些欄位當作參數，`offset` 為 0 時游標參數都是空值。
- `U04_keyset.sql` 是藍圖 3.0.27 對 H-01 的例外：由實作者撰寫，供 MC-Chiang-777 在 J28 參考。
- `U01_page_tags.sql`（SuperYoruko 的調校對象）與 `X01_graded_first.sql`（MC-Chiang-777 的調校對象）也是 H-01 的例外（藍圖 3.0.31 J28-1、J28-2）：J28 期限已過而兩位的替代寫法還沒開始，由實作者依 `docs/report/performance.md` 的執行計畫撰寫，由本人審閱。要不要換進查詢檔，由本人決定並在自己的 `sql/` 分支提交（H-01 照舊）。例外只限這三個檔，其他替代寫法仍由組員本人撰寫。
- 量測時會先確認替代寫法和原查詢回傳完全相同的結果（含順序）；不同時 `results.md` 會標「結果不同」，速度不列入比較。
- 這裡的查詢不會被 API 執行。要改用替代寫法，由本人在自己的 `sql/` 分支修改 `backend/app/sql/queries/` 中的查詢檔。
