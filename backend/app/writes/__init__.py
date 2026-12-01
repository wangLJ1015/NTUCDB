"""寫入動作 W-xx（docs/spec/transactions.md 第 3 節）。

每個函式在呼叫者給的交易（`app.db.Tx`）中執行一個寫入動作；交易的開始、提交、重試由
`Database.write` 負責。寫入交易內需要的讀取只限第 4 節的允許清單，語句以 `-- AL-xx` 標註
（AGENTS.md H-03，scripts/gate.py 會檢查）。時間一律取資料庫的 now()（第 1 節「時間」）。
"""
