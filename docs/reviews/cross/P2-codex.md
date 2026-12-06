# J17 交叉審查：P2 Schema 與約束

結果：PASS（附建議）
階段：P2
commit：535865f4a02213f892ba27c355e20dc3648dd216

審查者：SuperYoruko（Codex 交叉審查）
任務：Refs #19

原始程式審查基準為 `d10ee598087122c3232883649c84b4dd74a55b71`。兩次基準更新只新增並修訂藍圖 §3.0.23（`docs/plan/roadmap.md:459–469`），及在 `docs/spec/api_spec.md:558` 補充 API-60 未設定 MongoDB 時的 501 說明。P9-2 維持原裁決，P9-3～P9-5 涉及 API-60 說明、N02 驗證順序及 P6 歷史文件，與本報告的發現或建議無衝突。兩版的受審程式、SQL、migration、測試與相關規格行為一致。本輪僅比對版本與引用，未重新執行驗證。

## 審查範圍

依 J17 對照資料字典、migration、G-01／G-10／G-12、FK、CHECK、UNIQUE 及負面測試。比對 P2-r1～r2 並納入 P4 已核准的 Schema 變更。分別評估正常 API、直接 DML 與具較高權限的維護操作。靜態查核未確認必須修正的 Schema 偏差。

## 逐項查核

| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| Schema 與資料字典 | 靜態相符。原有 18 表，P4-3 加入 COURSE_TERM 後為 19 表。現行 migration 含複合 FK、分班組合唯一、零學分及時段長度變更。目錄測試比對表、欄位型態、空值、預設值、identity 和鍵。 | `docs/spec/data_dictionary.md:7,41–50,134–175`、`backend/migrations/0004_course_term.sql:15–24,29–55,60–99`、`backend/tests/schema/test_dictionary_match.py:80–126,152–210` |
| ON DELETE CASCADE | 九個關聯皆符合核准名單：Admin 的使用者、授課關聯的班次、標籤與兩個子類別的評價、收藏與按讚各兩個 FK。COURSE_TERM 相關 FK 刪除採 RESTRICT、更新採 CASCADE。 | `docs/spec/data_dictionary.md:34–36`、`backend/migrations/0001_schema.sql:38,123,165,178,209,242,244,256,258`、`backend/migrations/0004_course_term.sql:20–23,70–74`、`backend/tests/schema/test_dictionary_match.py:213–230` |
| FK、CHECK、UNIQUE | 目錄比對及行為測試涵蓋缺父列、刪除動作、複合 FK 跨課誤配、重複鍵、空分班代碼及成績比例全空與超標。負面測試核對拒絕的是哪個約束。 | `backend/tests/schema/test_constraints.py:63–119,129–138,292–418,472–506,540–559`、`backend/tests/schema/test_dictionary_match.py:169–177` |
| G-01 互斥且完全特化 | 一般 DML 靜態符合。延後 trigger 檢查父列與子類別變更，測試涵蓋鎖等待及重試後的 NT001。具 TRUNCATE 權限的維護操作屬既有限制。 | `backend/migrations/0002_triggers.sql:16–73`、`backend/tests/schema/test_triggers.py:32–158` |
| G-10 同文章同班次唯一 | 正常路徑使用文章列鎖。既有測試含新增、改文章、移班、Hidden／Deleted 差異及同文章的鎖等待。跨表直接 DML 見 P2-01。 | `docs/spec/data_dictionary.md:278`、`backend/migrations/0002_triggers.sql:81–156`、`backend/tests/schema/test_triggers.py:166–285` |
| G-12 課程併入不可成環 | 單交易有自指、兩節點、多節點及同一句多列測試。正常 W-23 有共同 advisory lock；獨立維護交易見 P2-02。 | `docs/spec/data_dictionary.md:131`、`backend/migrations/0002_triggers.sql:164–197`、`backend/app/writes/master.py:122–132,598–603`、`backend/tests/schema/test_triggers.py:295–344` |

## 問題與建議

| 編號 | 嚴重度 | 檔案:行號 | 相關規格或規則 | 說明 |
|---|---|---|---|---|
| P2-01 | 建議 | `backend/migrations/0001_schema.sql:204–211`、`backend/migrations/0002_triggers.sql:81–109,120–156`、`backend/app/writes/remarks.py:561–581`、`backend/tests/schema/test_triggers.py:210–248,262–285` | G-10，`docs/spec/data_dictionary.md:278`。 | **直接 DML 的靜態疑慮，尚未在 PostgreSQL 重現。** `remark.offering_id` 與 `external_review.article_id` 位於不同實體表。即使 UPDATE 涉及相同 `remark_id`，也不一定取得互斥列鎖。改班次時 G-10 可能讀到並鎖住舊文章，改文章時則鎖新文章。兩邊在對方提交前完成檢查，可能合成同文章、同班次的兩筆未刪除評價。正常 API 移動評價先鎖文章再鎖評價，本次未發現正常 API 重新指定 `external_review.article_id` 的路徑。 |
| P2-02 | 建議 | `backend/migrations/0002_triggers.sql:158–197`、`backend/app/writes/master.py:122–132,598–603`、`scripts/api_role.py:42–51` | G-12，`docs/spec/data_dictionary.md:131`。 | **直接 DML 的靜態疑慮。** 正常 API 由 W-23 序列化。其他獲授權的維護路徑直接更新 `merged_into` 時，尚需確認兩個並行寫入是否可能各自通過而合成環。 |
| P2-03 | 建議 | `backend/migrations/0004_course_term.sql:29–55`、`backend/tests/schema/test_migrations.py:38–80` | P4-3 與 P2 migration 關卡。`docs/plan/roadmap.md:110,649–651`。 | **已確認測試缺口。** 空 schema 重跑驗證目錄及種子不變，尚未覆蓋已有舊版班次時課名搬移，以及原課名衝突時的中止。 |
| P2-04 | 建議 | `backend/tests/schema/catalog.py:49–60`、`backend/tests/schema/test_dictionary_match.py:233–257,274–280`、`backend/tests/schema/test_constraints.py:472–506,550–559` | P2 的約束比對及負面測試。`docs/plan/roadmap.md:650–651`。 | **已確認測試範圍。** 目錄測試比對 trigger 名稱及延後屬性，未比對已讀出的定義或取得啟用狀態。兩個成績跨欄 CHECK 在字典比對只核對名稱，另有行為測試涵蓋部分語意。 |

## 驗證情境

### P2-01

僅在一次性 PostgreSQL 18 使用合成資料，兩條連線皆採 READ COMMITTED。外鍵值 `external_review.remark_id` 不變，因此 PostgreSQL 可略過該 FK 重驗；即使該檢查取得 KEY SHARE，也與修改 `remark.offering_id` 的 NO KEY UPDATE 相容。普通讀取仍只看到已提交資料。這是靜態分析，尚未執行下列交易。

1. 建立並提交兩篇文章 A、B、兩個班次 X、Y，以及未刪除評價 R、S。R 對應 (A, X)，S 對應 (B, Y)。確認 (A, Y) 與 (B, X) 沒有其他未刪除評價。
2. T1 將 R 的 `remark.offering_id` 從 X 改為 Y，等 UPDATE 回傳後暫不提交。預期 G-10 檢查 (A, Y) 並持有文章 A 的鎖。
3. T1 未提交時，T2 設定有限等待時間，將 R 的 `external_review.article_id` 從 A 改為 B。預期 G-10 鎖 B，再讀到 R 已提交的舊班次 X，檢查 (B, X)。若語句等待或拒絕，記錄鎖等待或 SQLSTATE。
4. 若兩次 UPDATE 均成功回傳，依序提交 T1、T2。從第三條連線查 R、S 是否同為 (B, Y) 的未刪除評價。循序對照則讓 T1 先提交、T2 再 UPDATE，確認 T2 是否因 G-10 收到 `23505`。

[PostgreSQL 18 列鎖](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS) · [READ COMMITTED](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-READ-COMMITTED) · [外鍵重驗原始碼](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/utils/adt/ri_triggers.c#L1408-L1427)

### P2-02～P2-04

- **P2-02。** 用兩筆合成課程及兩個維護交易各自設定 `merged_into`，查是否可能都提交並成環。以正常 W-23 驗證共同鎖作為對照。若維護路徑需同等保證，建議明訂共同鎖定約定。
- **P2-03。** 在舊版 Schema 填入班次，一致時核對課名搬移和班次保留；衝突時核對升級中止後舊欄位與資料仍在。
- **P2-04。** 補目錄測試核對觸發事件、啟用狀態與約束語意，保留目前正負行為測試。

## 既有裁決與限制

- P2-r2 已記錄 TRUNCATE 略過 row trigger、函式依呼叫端 search_path 解析表名。P5 的角色腳本未授予一般 API 角色 TRUNCATE，維護連線仍須遵守既定約定。`docs/reviews/P2-r2.md:61–65`、`backend/migrations/0002_triggers.sql:8,63–73`、`scripts/api_role.py:42–51`。
- G-10 的寫入前鎖文章、死結重試及 READ COMMITTED 已裁決。`docs/plan/roadmap.md:102`、`docs/spec/transactions.md:13–17`。
- 本輪未連線現有資料庫或重跑建庫及 DML 測試。P2-01、P2-02 尚未重現；PASS 反映目前未確認阻擋性的 Schema 偏差。
