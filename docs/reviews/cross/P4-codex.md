# J17 交叉審查：P4 資料管線

結果：FAIL
階段：P4
commit：535865f4a02213f892ba27c355e20dc3648dd216

審查者：SuperYoruko（Codex 交叉審查）
任務：Refs #19

原始程式審查基準為 `d10ee598087122c3232883649c84b4dd74a55b71`。兩次基準更新只新增並修訂藍圖 §3.0.23（`docs/plan/roadmap.md:459–469`），及在 `docs/spec/api_spec.md:558` 補充 API-60 未設定 MongoDB 時的 501 說明。P9-2 維持原裁決，P9-3～P9-5 涉及 API-60 說明、N02 驗證順序及 P6 歷史文件，與本報告的發現或建議無衝突。兩版的受審程式、SQL、migration、測試與相關規格行為一致。本輪僅比對版本與引用，未重新執行驗證。

## 審查範圍

依 J17 查核重複資料及 H-14。對照 P4-r1～r7、藍圖裁決、資料字典及交易規格。查核 UNIQUE、FK、URL 正規化、ETL 重跑、競爭寫入，以及記憶體、外部傳輸、日誌、資料庫與檔案的全文處理。文章班次對應沿用 J12 審查與裁決。

FAIL 的依據是 P4-01。以合成模型回應確認文字進入日誌與預備寫入 CSV 的 detail。尚無證據顯示真實 PTT 全文曾進入持久化紀錄。

## 逐項查核

| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| URL 正規化及文章去重 | 靜態符合。爬蟲和 Admin API 共用正規化，標準網址由 UNIQUE 保護。ETL 以 ON CONFLICT DO NOTHING 處理插入競爭，輸家回滾該篇交易及其歷史班次回填。PTT 路徑保留大小寫符合規格。 | `docs/spec/data_dictionary.md:249,256–264`、`backend/app/external_url.py:39–65`、`backend/etl/ptt.py:54–64`、`backend/app/api/admin.py:300–317`、`backend/migrations/0001_schema.sql:186–198`、`backend/etl/articles.py:235–297` |
| 同文章同班次站外評價 | 正常新增路徑靜態符合。文章列鎖、G-10、FK 與同一交易保護評價、子類別及標籤。跨表直接 DML 疑慮見 P2-01，本報不另計。 | `docs/spec/data_dictionary.md:266–278`、`backend/etl/articles.py:273–307`、`backend/app/writes/remarks.py:619–651`、`backend/migrations/0002_triggers.sql:81–156` |
| 課程、課程學期、班次與授課關聯 | PK、Unique、複合 FK 及 ON CONFLICT 保護鍵與循序重跑。教師去重與競爭時的班次歸屬見 P4-02、P4-03。 | `backend/migrations/0001_schema.sql:57–65,71–128`、`backend/migrations/0004_course_term.sql:15–24,60–88`、`backend/etl/courses.py:244–303,345–434` |
| 成績重跑 | 靜態符合。匯入以班次和十個比例去重，批次內取最早一筆。按順序鎖班次後才查既有比例，讓共用班次鎖的匯入依序比較。 | `backend/etl/grades.py:382–404,463–471,484–522,546–568`、`backend/tests/etl/test_load.py:377–449` |
| 合成資料重跑 | 循序重跑遇既有 syn_ 使用者即略過。首次匯入以 max(id)+1 配號，COPY 後同步 sequence。並行時有主鍵衝突、整批回滾或 sequence 同步疑慮。未確認有重複列提交。 | `backend/etl/synthetic.py:172–209,230–248,354–372`、`backend/etl/cli.py:243–253`、`backend/tests/etl/test_load.py:354–376` |
| H-14 記憶體與外部傳輸 | PTT 取文未傳 cache_path，正文在記憶體處理，finally 清空正文欄位。Gemini 請求最多含 12,000 字正文，短文可能完整包含在請求中。提供者端留存無法由 repo 判定。 | `backend/etl/ptt.py:69–78,86–105`、`backend/etl/fetch.py:36–57`、`backend/etl/articles.py:311–353`、`backend/etl/gemini.py:17–19,107–114,176–192` |
| H-14 資料庫與正常檔案輸出 | 抽查正常路徑未見正文持久化。站外文章沒有正文欄，站外評價保存關聯、分數與標籤。Gemini 結果快取存解析後欄位，CSV 和 JSON 統計存中繼資料與結果。追加重跑紀錄與資料庫文章列的唯一性分開。 | `docs/spec/data_dictionary.md:243–254,266–276`、`backend/etl/articles.py:61–82,273–298,356–404,454–466`、`backend/etl/gemini.py:152–174`、`backend/etl/cli.py:216–239` |
| H-14 錯誤日誌及 CSV | 已確認未清理的例外路徑，見 P4-01。 | `backend/etl/gemini.py:117–131,199–214`、`backend/etl/articles.py:383–404,420–430`、`backend/etl/cli.py:216–219,332` |

## 問題

| 編號 | 嚴重度 | 檔案:行號 | 違反的規格或規則 | 說明 |
|---|---|---|---|---|
| P4-01 | 必須修正 | `backend/etl/gemini.py:117–131,199–214`、`backend/etl/articles.py:383–404,420–430`、`backend/etl/cli.py:202,216–219,332` | H-14 與 P4 全文不落地。`AGENTS.md`、`docs/plan/roadmap.md:673,682`。 | **已重現錯誤處理缺口。** 模型 JSON 缺欄或型態錯誤時，parse_extraction 把整份回應物件放入 GeminiError 並串接原例外。run 以 logger.exception 輸出例外鏈，並取 str(exc) 的前 200 字作為 detail。CLI 的 progress callback 交給 append_outcomes 寫入 CSV。非重試 HTTP 錯誤也可能帶入供應商回應前 300 字。實測只用合成模型回應。 |
| P4-02 | 建議 | `backend/migrations/0001_schema.sql:57–65`、`backend/etl/courses.py:257–262,291–301,319–325,419–433` | P4-6 按姓名及系所去重。`docs/plan/roadmap.md:113`。 | **靜態疑慮。** 教師先讀索引、查無後新增，Schema 沒有該組合的唯一約束。兩個匯入交易若同時首次遇到同一教師鍵，可能各建一列。 |
| P4-03 | 建議 | `backend/etl/courses.py:390–433` | 循序重跑保留既有授課關聯。`backend/etl/courses.py:21–23`、`backend/tests/etl/test_load.py:116–143`。 | **靜態疑慮。** 用寫入前後的班次集合差異判定本交易新增的班次。若同一班次由另一交易先新增，衝突略過可避免重複班次，但集合差異可能將對方新增的班次歸給本交易並附加授課關聯。 |
| P4-04 | 建議 | `backend/tests/etl/test_load.py:93–143,253–275,354–449`、`backend/tests/etl/test_rules.py:252–276` | P4 重跑及 H-14 查核。`docs/plan/roadmap.md:680–682`。 | **回歸測試缺口。** 既有循序重跑與 Gemini 驗證測試尚未覆蓋同網址競爭輸家的班次回填回滾，也未檢查模型回送正文時的所有輸出路徑。 |

## 重現與驗收

- **P4-01。** 讓模擬模型把整段短合成文字放在應為數字的欄位。已在記憶體日誌及待寫入 CSV 的 detail 觀察到該文字，未寫入 CSV。建議只記錄固定錯誤碼、欄位名與必要的執行識別，驗收例外鏈、日誌及 CSV 欄位均無模型或 HTTP 原回應。
- **P4-02。** 以一次性 PostgreSQL 18 和不同班次，固定兩個匯入交易都查無同一教師鍵後才新增，查兩班是否只共用一個教師代號。
- **P4-03。** 固定 ETL 先查不到班次，另一交易新增班次與授課關聯並提交，再讓 ETL 經衝突略過。驗證既有授課關聯未被附加或改變。
- **P4-04。** 補同網址競爭的交易回滾測試。H-14 測試以合成字串核查日誌、CSV detail、快取及資料庫寫入參數。

## 既有裁決與限制

- 沿用 P4-2 的既有文章及評價重跑保護、P4-14 的備份還原，以及先鎖文章或死結重試的裁決。J12 分類及個案裁決未重審。`docs/plan/roadmap.md:101–102,136,446–457`。
- 資料來源報告的循序重跑統計是歷史證據，並行匯入及錯誤輸出需要獨立驗證。`docs/report/data_provenance.md:313–328`、`docs/reviews/P4-r7.md:21–29`。
- 只查閱原審查 SHA 的檔案及執行記憶體替身。未連線現有資料庫、查 production、檢查歷史日誌或抓取及留存 PTT 全文。P4-02、P4-03 尚未在 PostgreSQL 重現。
