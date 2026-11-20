# 專案開發藍圖（討論稿）

> 狀態：11/11 決策全部定案（見 3.0 節）。P0 完成並經你簽核後，agent 依第 6 節逐階段執行。
> 依據：`docs/course/DB115-1_project.pdf`、`docs/spec/`、`docs/proposal/`。規格衝突時以 `docs/spec/` 為準。

## 1. 已確定的條件

| 項目 | 內容 |
|---|---|
| 前端 | React |
| 後端 | Python |
| 關聯式資料庫 | Neon（PostgreSQL） |
| 分工 | 查詢類 SQL 由組員寫，agent 只留空與要求；其餘由 agent 實作 |
| 前端風格 | 提供五種風格，由你選定 |
| 品質流程 | 每階段一個實作 session、一個檢查 session；檢查者只讀文件和程式碼，看不到實作者的思考過程 |
| 階段推進 | 當前階段的 workflow 通過後才進入下一階段 |

已採用的技術選擇（11/11 定案）：NoSQL 用 MongoDB Atlas，另有 FastAPI、psycopg 3（純 SQL，不用 ORM）、Vite + TypeScript、TanStack Query、pytest、Playwright。不用 ORM 是必要條件：ORM 會自動產生查詢，等於繞過「查詢由組員寫」。

## 2. 課程要求對照

| 課程要求 | 落實階段 | 狀態 |
|---|---|---|
| 圖形介面、前後端分離、API 溝通 | P5、P8 | 待實作 |
| 同一個前端系統，依權限顯示不同功能 | P8 | 待實作 |
| 至少兩個前端連同一後端，展示同步與併行控制 | P10 | 已定案：Server-Sent Events（D-08） |
| 關聯式資料庫 ≥ 10 表、至少一表上萬筆 | P2、P4 | 17 表已設計 |
| 盡量使用真實資料，效能分析放大量資料 | P4、P11 | 已定案（D-06、D-07） |
| NoSQL 存行為資料，並被至少一項分析使用 | P6、P9 | 已定案：MongoDB Atlas（D-01） |
| 索引、SQL 優化分析 | P11 | 待實作 |
| 交易管理與併行控制 | P5、P10 | 情境見 P5 |
| 用 status 軟刪除，不無差別 Cascade | P2 | 已定案：評價、留言、帳號用狀態欄位，主檔不提供刪除（G-04） |
| ≥ 10 個功能的 SQL／NoSQL 指令（≥ 5 操作、≥ 5 分析、≥ 1 NoSQL） | P3、T 軌 | 草案見第 7 節 |
| GitHub：程式碼、資料庫備份、README（簡介、安裝、示例） | P12 | 備份檔大小要注意（見 P12） |
| 書面報告 ≤ 20 頁、影片 10–15 分鐘 | 不在本藍圖內 | 專案外工作，需要資料時另外索取（D-09） |
| 12/14 23:59 繳交、12/16 現場展示 | P12 | |

## 3. 需要你決定的事項

### 3.0 決策紀錄（11/11）

| 項目 | 結果 |
|---|---|
| D-01～D-05、D-08、D-10 | 照 3.1 節的建議 |
| D-06 | 最新一學期的課程資料全部匯入；歷史班次只補被站外評價或成績引用到的那幾筆（做法見 P4） |
| D-07 | 保留 `REMARK_LIKE`。主資料庫只放 MVP 量的資料；P11 另開 Neon branch，灌入約 300 萬筆按讚做效能實驗，結束後刪除該 branch。繳交的備份放 MVP 量的資料，另附可重現大量資料的產生腳本 |
| D-09 | 報告與影片是專案外的工作，需要資料時另外索取 |
| G-01～G-18 | 照 3.2 節的建議，包括會改 schema 的 G-02、G-03、G-13、G-16 |
| BR-15、BR-23、BR-37 | 照 3.3 節的建議 |
| 組員分工 | 見 T 軌的分工表 |

### 3.0.1 P0 決策紀錄（11/12）

P0 實作者列出的待決定事項（`docs/spec/traceability.md` 第 4 節）與第一輪檢查的建議，由 wangLJ1015 裁決如下：

| 項目 | 結果 |
|---|---|
| Q-01 | 爬蟲自動建立的站外評價不寫 `MODERATION_LOG`，以 `score_source = AI` 辨識 |
| Q-02 | 只有 Published 的評價可以隱藏，恢復一律回到 Published；Deleted 不能恢復 |
| Q-03 | 成績投稿送出後不能修改或撤回，有誤時重新投稿 |
| Q-04 | Admin 的成績投稿直接公開，`reviewer_id` 填自己、審核時間等於送出時間；站內評價維持 BR-22（Admin 的評價仍須由其他 Admin 審核） |
| Q-05 | 十個等第比例的加總 ≤ 102：schema 加 `CHECK`，API 也驗證（schema 變更，已核准） |
| Q-06 | 停權、恢復帳號、設為 Admin 本期不記錄 |
| Q-07 | 成績匯入以 P4 腳本執行，後臺不提供匯入介面 |
| Q-08 | H-03 只適用 `backend/app/`；ETL 與測試可以讀取資料庫，但不得重做查詢清單中任何查詢的功能 |
| Q-09 | 被隱藏的留言可以恢復：`MODERATION_LOG` 新增可為空的 `comment_id`（外鍵指向留言），值域新增 `RestoreComment`（schema 變更，已核准） |
| 檢查 5 | 健康檢查的連線測試列為 H-03 允許清單中唯一的非交易例外 |
| 檢查 10 | 保留 `REMARK_LIKE`，另在 `REMARK` 新增 `like_count`，按讚與取消在同一交易中更新兩者（刻意的反正規化，schema 變更，已核准）；U04 用 limit／offset 分頁，效能目標只要求前 10 頁；keyset 分頁留到 P11 比較 |
| Q-10 | `MODERATION_LOG` 加 `CHECK`：`comment_id` 有值若且唯若 `action` 為 `HideComment` 或 `RestoreComment`；`COMMENT` 加 (`comment_id`, `remark_id`) Unique，`MODERATION_LOG` 以此複合外鍵參照（schema 變更，11/12 已核准） |
| P0-r3 問題 1 | AI 摘要改用樂觀鎖：S01 回傳讀取當下的 `ai_summary_updated_at`，W-27 只在該值未變時寫入；失效時以 `clock_timestamp()` 更新該欄位（不用交易開始時間）。讀取後發生過任何失效，寫回一律被拒絕，留待下一批重新生成。不改 schema |
| P0-r3 問題 2 | 修改班次（API-56）的鎖定順序改為先課程、後班次，與全域順序一致 |
| P0-r3 問題 3 | 修改系所名稱不讓摘要失效（已知限制：摘要中的系所名稱可能過時，直到下次重新生成）；修改班次時，只有 S01 實際用到的欄位改變才讓摘要失效 |

### 3.0.2 P0 補充修訂（11/12，依課程簡報）

wangLJ1015 依課程簡報（DB2-02 資料模型、DB2-03 正規化、DB2-04 交易與併行控制、DB2-05 實作）檢視凍結後的規格，裁決重開 P0 做以下修訂。下一輪檢查者要以簡報為參考資料檢查。

| 項目 | 結果 |
|---|---|
| R-01 主檔狀態 | 改寫 G-04：`DEPARTMENT`、`INSTRUCTOR`、`COURSE` 新增 `status`，值域 {Active, Deleted}；`COURSE_OFFERING` 新增 `status`，值域 {Active, Cancelled}。主檔以狀態欄位做軟刪除（DB2-02 p22、p37）。schema 變更，已核准 |
| R-02 管理紀錄的冗餘 | （已由 R-10 取代）原裁決：`MODERATION_LOG` 的 `comment_id → remark_id` 是遞移相依，不滿足 3NF，保留並列為刻意反正規化 |
| R-03 按讚與收藏的歷史 | `REMARK_LIKE`、`BOOKMARK` 維持只存目前狀態（取消時刪列）；按讚、取消按讚、收藏、取消收藏的事件另寫入 MongoDB 行為紀錄，保留歷史並可供分析 |
| R-04 空值 | `merged_into`、成績的十個比例欄、`comment_id` 等可為空欄位維持，在設計說明中逐一寫出理由（DB2-03 p15） |
| R-05 隔離等級 | `transactions.md` 為每個交易情境寫出防止的併行異常；會依序呼叫多個查詢的讀取 API 改用 `REPEATABLE READ READ ONLY` 交易 |
| R-06 待確認的函數相依 | (`course_code`, `academic_year`, `term`) → `offering_course_name` 是否成立，記為待驗證，由 P4 資料剖析確認；若成立，須回報 wangLJ1015 決定處理方式 |
| R-07 Admin 直接公開的辨識 | 改以「審核者的 `user_id` 等於 `submitter_id`」辨識 Admin 投稿直接公開，不再以 `reviewed_at = submitted_at` 判斷 |
| R-08 密碼雜湊 | 定為 bcrypt |
| R-09 設計說明 | 新增 `docs/spec/design_rationale.md`：鍵的選擇、主檔與交易檔、軟刪除政策、每張表的候選鍵與函數相依、正規式分析、刻意反正規化、空值理由、隔離等級摘要、不用 ORM 的理由、密碼雜湊 |
| R-10 管理紀錄拆表 | 取代 R-02 與 Q-10：留言的管理紀錄拆到新表 `COMMENT_MODERATION_LOG`(log_id, comment_id, admin_id, action {Hide, Restore}, reason, action_at)；`MODERATION_LOG` 只記評價的動作，拿掉 `comment_id`、`HideComment`、`RestoreComment` 與 Q-10 的約束。共 18 張表，除 R-06 待 P4 驗證外，各表都達到 BCNF 與 4NF。schema 變更，已核准 |
| R-11 主檔刪除的前提（Q-11） | 系所：底下沒有使用中的課程才能刪除。教師：沒有參與任何班次才能刪除。課程：沒有任何班次、沒有併入他課、也沒有他課併入才能刪除。班次：停開不設前提，停開後不能再發表評價、建立站外評價、投稿成績或移入評價。寫入時參照到非使用中的主檔回 422；修改非使用中的主檔回 409。主檔的狀態變更不寫管理紀錄 |
| R-12 整併目標已刪除 | 課程整併（API-48）時，來源課程非使用中回 409；目標課程非使用中回 422（參照到非使用中的主檔，依 R-11） |
| R-13 成績不得審核自己的投稿 | Admin 不得審核自己投稿的成績，回 403 `self_review`（與 BR-22 一致）。涵蓋「投稿時還不是 Admin、之後才被設為 Admin」的情況 |

### 3.0.3 P4 開工前決策（11/16）

J10（#12）留言列出的開工前事項，由 wangLJ1015 裁決如下：

| 項目 | 結果 |
|---|---|
| P4-1 正式資料寫入 production | 不新增變數，另備一份不進版控的 `.env.prod`（變數名稱與 `.env` 相同，填 Neon production branch 的連線字串）。後端、migration 與 ETL 都支援在啟動時指定設定檔，未指定時用 `.env`。P4 檢查通過後，由 wangLJ1015 對 production 跑一次 migration 與 ETL；之後三位組員各自對開發 branch 做 Reset from parent。展示與 P12 的 `pg_dump` 都以 production 為準 |
| P4-2 ETL 重跑與既有站外評價 | 已存在的站外評價（包括 Admin 依 BR-29 改過分數或標籤的）重跑時一律不動，ETL 只新增（`api_spec.md` 第 9 節） |
| P2-r2 建議 4（11/14 裁決） | ETL 與爬蟲新增站外評價時，寫入前先鎖住該篇文章的列，或在遇到死結（`40P01`）時重試。G-10 的檢查只在 READ COMMITTED 下成立，寫入交易不得改用 REPEATABLE READ |

### 3.0.4 P4 資料剖析裁決（11/16）

P4 實作者剖析台大課程網 115-1 的資料（12,024 個班次、6,272 個課號），R-06 成立，G-17 的假設也有違反，依規定停下來回報。wangLJ1015 裁決如下。schema 變更都已核准（H-07），規格已同步修改：`data_dictionary.md`、`design_rationale.md` 第 3、4、5、7、11 節、`business_rules.md`（BR-07、BR-09、BR-11、BR-12、BR-43）、`transactions.md`（W-23、W-24、AL-20、AL-21）、`api_spec.md`（1.3、API-48、API-55、API-56）、`query_catalog.md` 通用要求 15、`pages.md`、`traceability.md`。

| 項目 | 結果 |
|---|---|
| P4-3 R-06 拆表 | (`course_code`, `academic_year`, `term`) → 當期課名沒有反例。新增 `COURSE_TERM`(<u>course_code</u>, <u>academic_year</u>, <u>term</u>, course_name)，`COURSE_OFFERING` 拿掉 `offering_course_name`，改以 (`course_code`, `academic_year`, `term`) 參照 `COURSE_TERM`。課程整併時兩門課在同一學期都有 `COURSE_TERM` 列回 409 `term_conflict`。新增班次時該課該學期已有課名且與請求不同回 409 `name_conflict`；修改班次的課名改的是 `COURSE_TERM`，同課同學期的各班一起改。整個 schema 為 19 張表，都達 BCNF 與 4NF。schema 變更，已核准 |
| P4-4 班次的第二組候選鍵 | (`course_code`, `academic_year`, `term`, `class_code`) 沒有反例，加上 `UNIQUE NULLS NOT DISTINCT`。schema 變更，已核准 |
| P4-5 課號與識別碼 | 識別碼第 4 個字元的 `E` 正規化為空白；校際課程（`TA*`、`TB*`）不匯入。處理後一對一，BR-07 的約束不變 |
| P4-6 教師去重 | 以（姓名, 所屬系所）去重；所屬系所取學校教師代號的前 3 碼加 `0`，共用代號 `000001` 與對不到的設為空。schema 不變 |
| P4-7 0 學分的課 | `COURSE.credits` 值域改為 ≥ 0。0 學分的課只匯入全民國防教育軍事訓練（`MilTr*`）與進階英語（`AdvEng*`）；碩博士論文、專題討論等其餘 0 學分的課不匯入。schema 變更，已核准 |
| P4-8 上課時間長度 | `COURSE_OFFERING.schedule_text` 放寬為 varchar(100)。schema 變更，已核准 |
| P4-9 沒有教師的班次 | BR-10 不變，沒有列出教師的班次不匯入。這是 D-06「最新一學期全部匯入」的例外，P4-5、P4-7、P4-9 排除的筆數都寫入 `data_provenance.md` |
| 記錄 | Dcard 回 403（Cloudflare 阻擋），不繞過，本期只有 PTT 文章；找不到可合法取得的公開成績分布，成績改用合成資料，由合成使用者以站內投稿送出並在 `data_provenance.md` 標明 |

### 3.0.5 P4 第一輪檢查的裁決（11/16）

P4 第一輪檢查 FAIL（`docs/reviews/P4-r1.md`），其中問題 1 是實作者未經裁決自行加的匯入規則。wangLJ1015 裁決如下，P4 依此修正。都不改 schema。

| 項目 | 結果 |
|---|---|
| P4-10 課程的開設系所 | 核准以課程識別碼前 3 碼加 `0` 對應系所代碼。對不到的學程等單位（例如 `P01`、`P05`、`P37`、`405`），以課程網上的單位名稱建立 `DEPARTMENT` 列後匯入，學院記為「未隸屬學院」；取不到可靠的單位名稱時才不匯入，並在 `data_provenance.md` 列出筆數與原因 |
| P4-11 學分不是整數、課號或識別碼衝突 | 核准不匯入（`credits` 為整數；衝突表示來源資料矛盾）。115-1 與回填的歷史班次各排除幾筆，都寫進 `data_provenance.md` |
| P4-12 檢查建議 | 採納 P4-r1 的建議 3～9 與 11；建議 10（課名比對偏寬）等 J11 的準確度出來再決定 |
| P4-13 ERD fig2、fig3 | 與 fig1、fig5 一樣改用 Graphviz 重畫（fig2 補 `REMARK.like_count`，fig3 補 `COMMENT_MODERATION_LOG`），來源檔與 PNG 一起提交；fig4 與資料字典沒有差異，不重畫 |

### 3.0.6 production 的資料改以備份還原寫入（11/17）

wangLJ1015 裁決：取代 3.0.3 P4-1 中「對 production 跑一次 migration 與 ETL」的做法。

| 項目 | 結果 |
|---|---|
| P4-14 production 的資料 | 不對 production 重跑 ETL。由 wangLJ1015 以 `scripts/backup.py` 備份已通過 P4 檢查的開發 branch，再以 `scripts/restore.py --env-file .env.prod` 還原到空的 production；之後三位組員各自對開發 branch 做 Reset from parent。production 的筆數與 `docs/report/data_provenance.md` 完全相同。代價是開發 branch 的試跑痕跡一起帶過去：3 篇對應規則調整前收錄、20 篇學程課的文章維持只存文章（3.0.3 P4-2），留在 Admin 的待處理清單，記在 `data_provenance.md` 第 9 節。`.env.prod` 的做法（P4-1 的其餘部分）不變 |

### 3.0.7 P4 第二輪檢查建議的裁決與成績改用真實資料（11/20）

P4 第二輪檢查 PASS（`docs/reviews/P4-r2.md`），另有 3 項建議。wangLJ1015 裁決如下，P4 依此修正，修正後重跑 P4 關卡並由新的檢查者重審。都不改 schema。P4-18 是同日補充的裁決。

| 項目 | 結果 |
|---|---|
| P4-15 Gemini 抽取篇數（P4-r2 建議 1） | 471 篇正確，修正文件即可：情況 1 的 476 篇中，4 篇多課文章是 `matching.py` 依標題課名中的分隔符號判定的，沒有呼叫 Gemini；另 1 篇是試跑時已依標題收錄為多課文章的補記。`data_provenance.md` 第 4.1、4.2 節改正「Gemini 判斷其實評了多門課」的寫法並寫明 471 ＝ 476 − 4 − 1。這 5 篇其實是正式課名本身含「、」或「/」的單門課（例如「音樂、演化與大腦」），記在第 9 節的限制，不改對應程式，已收錄的文章依 3.0.3 P4-2 不再改動 |
| P4-16 成績投稿的狀態（P4-r2 建議 3） | 投稿的狀態改以「送出時該班次是否已經有 Published」決定（BR-38、G1a），不再以投稿順序判斷；`report.py` 加一項檢查：有成績投稿卻沒有任何 Published 的班次數應為 0 |
| P4-17 成績改用真實資料（取代 P4-r2 建議 2） | 拿掉合成的成績投稿，改用 Dcard 文章〈台大歷年課程評價&成績比例 表單/統計結果 統整〉（https://www.dcard.tw/f/ntu/p/256267037）附的三份表單統計（106–110、111、112–113 學年，共約 3,560 筆）。三份 CSV 放在 `data/grades/`，不進版控（`data/` 已在 `.gitignore`）；`data_provenance.md` 寫明出處與各類筆數。依 BR-35、BR-47 由 P4 腳本匯入，十個等第的比例全部用表單的數字，`class_size` 為 NULL。規則見下 |
| P4-18 合成資料的刪除（H-06 的範圍） | 合成資料可以硬刪除，其他資料只能軟刪除。只限 ETL 在開發 branch 或 test branch 重建資料時，刪除 P4 合成產生的列（例如合成的成績投稿，以及需要重新產生時的合成使用者、評價、留言、收藏、按讚與管理紀錄）。真實資料（系所、教師、課程、課程學期、班次、站外文章與站外評價、從表單匯入的成績）與應用程式中的所有刪除，仍依 H-06 以狀態欄位處理。agent 不對 production 執行任何寫入 |

P4-17 的匯入規則：

- 對應班次：沿用 `matching.py` 對應文章的規則（課名、教師、學期），表單有填班次時再以分班代碼縮小範圍，最後要恰好一個班次才匯入。需要時依 D-06 從課程網回填該歷史班次（含課程、課程學期與教師）。對不上唯一班次的不匯入（`grade_report` 必須參照班次，不能像文章那樣等 Admin 處理）。
- 不匯入、只記筆數：格式無法解析（例如「以上47.53」、學期寫成 `112`）、比例全空或加總超過 102、學期不存在或尚未結束、表單時間早於學期結束、對不上唯一班次。單純的格式差異（例如 `11.43%%`、沒有 `%`）照常解析。
- 重複：同一班次、十個比例都相同的多筆視為同一份，只留最早的一筆；比例不同的分開成為多份成績資料（BR-39）。
- 投稿者與時間：表單時間早於網站開放（`SITE_OPEN`，2025-09-01）或沒有時間（106–110 那份）的，以 `system` 使用者在網站開放前匯入，`submitted_at` 用表單時間，沒有時間的用開放前的固定時間。表單時間在網站開放之後的（約 550 筆），以表單時間為 `submitted_at`，投稿者是當時已註冊的合成使用者。
- 狀態：依 BR-38 與 P4-16，送出時該班次還沒有 Published 的直接公開；其餘為待審，由合成的 Admin 以原本合成資料的比例審核（約 40% 留在 Pending、40% 核准、20% 退回），審核時間在網站開放之後且不早於送出時間，審核者不是投稿者（R-13）。`system` 匯入的待審成績同樣處理。所以等第比例全部是真實資料，合成的只有開放後的投稿者與審核紀錄，界線寫進 `data_provenance.md`。
- 重跑：不產生重複（P4 關卡）。
- 寫入 production：P4 重審通過後，由 wangLJ1015 清空 production，再依 3.0.6 P4-14 以備份還原寫入；三位組員之後再對開發 branch 做一次 Reset from parent。

### 3.1 會影響階段規劃的決策

| 編號 | 問題 | 建議 | 取捨 |
|---|---|---|---|
| D-01 | NoSQL 用哪一款？ | MongoDB Atlas 免費叢集 | 課程要求另一個 NoSQL，Neon 的 JSONB 不算數。Atlas 免費版 0.5 GB、每秒 100 次操作，放幾十萬筆行為紀錄足夠 |
| D-02 | 「留空的 query」範圍？ | 所有 `SELECT` 與 MongoDB 讀取、彙總都留空，包含登入查詢；只有寫入交易內的鎖定與狀態檢查由 agent 寫 | 若連交易內的 `SELECT ... FOR UPDATE` 都留空，寫入流程在組員完成前完全無法測試 |
| D-03 | 效能索引由誰做？ | 組員改寫查詢，agent 寫索引 DDL 和量測工具 | 這些索引取決於組員的查詢。現場展示可能出題考索引，所以組員要能解釋每個索引 |
| D-04 | 檢查者可以自己跑測試嗎？ | 不行。檢查者只有 Read、Grep、Glob；測試由協調者跑，結果交給檢查者 | Bash 可以讀到 session 紀錄，移除才是真正隔離。代價是檢查者不能臨時做實驗 |
| D-05 | 助教怎麼安裝？ | 開發和展示用 Neon；README 另提供 Docker Compose，在本機還原備份 | 只靠 Neon 時，連線字串要交給助教，現場沒網路也無法展示。多一條路徑要多驗證一次 |
| D-06 | 真實課程資料抓幾個學年？ | 近 5 學年 | 太少時舊 PTT 文章對不到班次，太多時 ETL 與對應成本變高 |
| D-07 | 大量資料放哪、預算多少？ | `REMARK_LIKE` 約 300 萬筆，先用免費版，超過再升級一個月 | 見第 3.4 節的容量估算 |
| D-08 | 兩個前端如何同步？ | Server-Sent Events，後端在交易提交後廣播 | 輪詢最簡單但有延遲；WebSocket 雙向但這裡用不到。Neon pooler 不支援 `LISTEN/NOTIFY`，所以由後端廣播 |
| D-09 | 報告與影片怎麼分工？ | agent 產出表格、指令、量測數據和草稿；分工、心得、影片旁白由組員寫 | 課程明講旁白太像 AI 會影響分數 |
| D-10 | 登入機制？ | JWT 放 httpOnly cookie，每次請求檢查 `account_status` | 伺服器端 session 要多一張表，但能立即登出 |

### 3.2 規格缺口

以下都是目前文件無法直接實作或互相矛盾之處。「建議」都盡量不改 schema；有改動的已標明。

| 編號 | 問題 | 建議 |
|---|---|---|
| G-01 | 計畫書說 `REMARK` 互斥且完全特化，但 schema 無法保證一份評價恰好有一個子類別 | 用 deferred constraint trigger，不新增欄位 |
| G-02 | BR-42 的「移動評價」、BR-29 的「修改標籤」不在 `MODERATION_LOG.action` 值域內 | 值域加 `Move`、`EditTag` |
| G-03 | `CLAUDE.md` 寫管理動作都要記錄，但 `remark_id` 是 Not Null，留言隱藏、文章下架、課程整併都記不進去 | 留言隱藏記在所屬評價上，新增 `HideComment`；文章下架與整併對每份受影響評價各記一筆。成績審核維持用 `reviewer_id` |
| G-04 | 共通約定說主檔有狀態欄位，但四張主檔都沒有；BR-10 的「正式發布」也沒有對應欄位 | 依計畫書，主檔只開放新增與修改、不提供刪除；BR-10 改成「班次建立時至少一位教師」，並修正共通約定 |
| G-05 | `ADMIN` 被 `MODERATION_LOG` Restrict 參照，有紀錄後刪不掉，無法解除權限 | 本期不做解除；需要時直接停權該帳號 |
| G-06 | 校方與論壇成績匯入時 `submitter_id` 是 Not Null，但沒有對應的人 | 建一個不可登入的 `system` 使用者 |
| G-07 | 爬蟲產生的站外評價，初始狀態沒有規定 | 單課文章直接 Published 並標註 AI；多課文章先不建評價，等 Admin 處理 |
| G-08 | 評價狀態流轉不完整：撤回算什麼、退回能否再編輯、恢復回到哪個狀態 | P0 訂狀態轉移表。作者撤回設為 Deleted、退回可修改後重送、恢復回到隱藏前狀態（需從 `MODERATION_LOG` 判斷） |
| G-09 | 成績規則不足：比例總和沒限制、「第一份」的定義、被自動公開的錯誤資料如何下架、多份如何顯示 | 比例總和 ≤ 102（容許四捨五入）；第一份＝該班次尚無 Published 成績；Admin 可改為 Rejected；頁面預設顯示最新一份，可切換 |
| G-10 | 同一篇文章可能對同一班次重複建立站外評價，這個唯一性跨兩張表 | 用 trigger 檢查；P0 同時定義網址標準化規則 |
| G-11 | 帳號刪除後 `username`、`email` 仍佔用；沒有信箱寄送機制 | 刪除後顯示「已刪除的使用者」並保留佔用；忘記密碼不在本期範圍，只做修改密碼 |
| G-12 | `merged_into` 只禁止指向自己，A→B→A 的環沒有被擋 | 用 trigger 擋環；查詢端用遞迴 CTE 跟隨鏈 |
| G-13 | AI 摘要的更新時機未定，也無法判斷是否過期 | 改 schema：`COURSE` 加 `ai_summary_updated_at`；批次更新有新評價的課程，避免每次寫入都呼叫 Gemini |
| G-14 | 課程總分的算法未定：站內與 AI 分數是否同權、跨班次如何合併 | 同權計算，但顯示站內與站外筆數；定義寫進 query 要求 |
| G-15 | 舊文章對不到班次時，`REMARK.offering_id` 是 Not Null，無法建立 | 只存 `EXTERNAL_ARTICLE`，放進 Admin 待處理清單 |
| G-16 | 命名與型態 | PostgreSQL 中 `USER` 是保留字、`COMMENT` 不是：只把 `USER` 改為 `app_user`。`datetime` 用 `timestamptz`，值域用 `CHECK` |
| G-17 | 課號與識別碼一對一、欄位長度、教師去重等假設未經真實資料驗證 | P4 先做資料剖析，有違反再回來討論，不直接改約束 |
| G-18 | 中文搜尋：`pg_trgm` 索引對兩字以下的詞幫助有限，例如「微積」 | P1 實測後決定搜尋做法，寫進 U01 的要求 |

### 3.3 文件中待確認的推論

| 規則 | 建議 |
|---|---|
| BR-15 涼度方向 | 分數越高負擔越輕 |
| BR-23 修改後審核前 | 不公開，也不保留舊版（否則要多一張版本表） |
| BR-37 比例範圍 | 0–100% |

### 3.4 Neon 容量估算

免費版目前每專案 1 GB 儲存、每月 100 CU-hours，閒置 5 分鐘後暫停。估算值需在 P1 實測：`REMARK_LIKE` 每筆含索引約 120 bytes，300 萬筆約 0.36 GB，加上其他表約可放進 1 GB，但 500 萬筆以上就很緊。

- 超過時可升級 Launch 方案，儲存 US$0.35/GB-月、運算 US$0.106/CU-hour，專案期間的費用估計在 US$10 以內。
- API 走 pooled 連線；migration、`COPY`、`pg_dump` 走 direct 連線。pooled 連線不支援 session 層級的 `SET`、advisory lock 與 `LISTEN/NOTIFY`，交易層級的 `pg_advisory_xact_lock` 可用。
- 展示前先喚醒資料庫，避免第一次請求的冷啟動延遲。量測要先暖機並取多次中位數。

## 4. SQL 分工

| 類別 | 由誰寫 |
|---|---|
| 所有獨立的 `SELECT`、MongoDB 讀取與彙總 | 組員 |
| 查詢的要求、參數、回傳欄位、測試資料、自動測試 | agent |
| Schema、約束、trigger、migration、種子資料 | agent |
| `INSERT`、`UPDATE`、`DELETE` 與交易控制 | agent |
| 寫入交易內的鎖定與狀態檢查（依 D-02） | agent |
| 爬蟲、ETL、合成資料、API、前端、測試、部署 | agent |

查詢以獨立檔案留空，位置 `backend/app/sql/queries/<ID>.sql`：

```sql
-- id: U04_list_remarks
-- feature: 課程頁的評價列表
-- rules: BR-13, BR-19, BR-24
-- params: course_code text, sort text, limit int, offset int, viewer_id bigint NULL
-- returns: remark_id, kind, 四項分數, avg_score, tags[], like_count, liked_by_me, author_display
-- requirements:
--   1. 只回傳 Published 的評價
--   2. 匿名評價的 author_display 必須是「匿名」，不得回傳作者代號
--   3. 依 sort 排序，並用 limit／offset 分頁
-- performance: 300 萬筆按讚下，前 10 頁 p95 < 300 ms
-- tests: backend/tests/queries/test_u04.py
-- BEGIN SQL

-- END SQL
```

運作規則：

- 查詢未完成時，API 回 `501` 與查詢代號，前端顯示「等待 U04」的提示，其餘功能照常運作。
- 前端開發用模擬資料，後端用 fake repository，所以 agent 能在查詢留空時完成自己的測試。
- 測試的預期結果由 Python 獨立算出，不依賴參考答案，repo 裡也不會存在參考答案。
- 組員填入後，agent 不得修改 `backend/app/sql/queries/`。組員可以自己跑 `pytest backend/tests/queries/test_u04.py` 驗證。

## 5. 雙 session 流程

### 5.1 角色

| 角色 | 形式 | 權限 | 看得到什麼 |
|---|---|---|---|
| 協調者 | 主 session | 跑關卡、合併、推進階段；不寫功能程式 | 全部 |
| 實作者 | 全新 session，獨立 worktree 與分支 | 讀寫程式碼；不能改 `docs/spec/`、`docs/plan/`、關卡腳本 | 文件、程式碼、歷次檢查報告 |
| 檢查者 | 自訂 subagent `phase-checker`，每輪全新啟動 | 只有 Read、Grep、Glob | 指定 commit 的文件與程式碼、關卡輸出 |

檢查者用 subagent 而不是一般 session，是因為 `start_session` 無法限制工具，而 subagent 定義可以用白名單。

### 5.2 隔離機制

1. 檢查者一律全新啟動，不 fork，不繼承對話。
2. 給檢查者的 prompt 是固定範本，只填階段代號、commit SHA、檢查目錄路徑。實作者的回報、PR 說明、對話摘要都不傳。
3. `.claude/settings.json` 拒絕 `Read(~/.claude/projects/**/*.jsonl)`，避免讀到 session 紀錄。只擋 `.jsonl` 是因為同一目錄下還有 Claude Code 的記憶檔（`.md`），擋整個目錄會讓所有 session 讀不到記憶。
4. 檢查者沒有 Bash，也不能用 session 管理工具，所以無法搜尋對話紀錄或寫入程式碼。
5. 實作者的 commit 訊息只寫做了什麼，不寫思考過程。
6. 檢查者對照規格讀程式碼，不接受程式註解裡的自我辯護當作通過依據。

### 5.3 單一階段的流程

1. 協調者確認前一階段已通過，建立 `phase/Pn-<name>` 分支。
2. 實作者讀本檔與規格，實作，commit，結束時只回報 commit SHA。
3. 協調者在該 commit 上執行 `python scripts/gate.py Pn`，輸出到 `.gate/Pn.json`。不通過就退回實作者。
4. 協調者建立指定 commit 的唯讀 worktree，把關卡輸出放進去，啟動檢查者。
5. 檢查者依該階段的查核清單逐項判定，回傳 PASS 或 FAIL，FAIL 附檔案、行號、違反的規格。
6. 協調者把報告存為 `docs/reviews/Pn-rK.md`。
7. FAIL 時實作者只憑報告修正，回到步驟 3；下一輪用全新的檢查者，可以讀前幾輪報告以確認修復。
8. PASS 且人工關卡完成後，協調者合併回 `main`，推進下一階段。

規則：

- 同一階段最多三輪，第三輪仍 FAIL 就停下來問你。（P0 經 wangLJ1015 同意破例進行第四輪，11/12。）
- 實作者對檢查結果有異議時不自行認定，由你裁決。
- 實作者認為規格有錯時，停下來回報，不自行改規格或降低要求。
- 人工關卡只在 P0、P7、P9、P12。其餘階段通過後自動推進。

### 5.4 共通關卡

`scripts/gate.py` 在每個階段都會檢查：

- 該階段的測試全部通過，測試沒有被跳過。
- 查詢邊界：程式碼中沒有允許清單以外的 `SELECT` 或 MongoDB 讀取；未填的查詢檔仍為空；已填的查詢檔未被 agent 修改。
- 規格鎖定：`docs/spec/`、`docs/plan/`、`scripts/gate.py` 未被實作者更動。
- 沒有連線字串、API key 等機密被提交。

## 6. 階段與 workflow

目標日期於 11/11 依實際進度壓縮前幾個階段，可再隨進度調整。組員 SQL 是平行軌道，只在 P9 擋住流程。

| 階段 | 內容 | 目標日期 | 人工關卡 |
|---|---|---|---|
| P0 | 規格定案 | 11/11–11/12 | 你簽核 |
| P1 | 基礎建設與關卡工具 | 11/13 | |
| P2 | Schema 與約束 | 11/14 | |
| P3 | Query 合約 | 11/15–11/16 | |
| P4 | 資料建置 | 11/17–11/21 | |
| P5 | 後端 API 與交易 | 11/22–11/24 | |
| P6 | NoSQL 行為資料 | 11/25 | |
| P7 | 前端風格選擇 | 11/26 | 你選風格 |
| P8 | 前端實作 | 11/27–11/30 | |
| P9 | 組員 SQL 整合 | 12/1–12/2 | 組員完成查詢 |
| P10 | 同步與併行展示 | 12/2–12/3 | |
| P11 | 效能分析 | 12/5–12/7 | |
| P12 | 繳交準備 | 12/8–12/13 | 你確認繳交內容 |

12/4 是第二次專案諮詢，P10 完成後可帶可執行的系統去問。

### P0 規格定案

- 工作：處理第 3 節所有決策；更新 `business_rules.md`、`data_dictionary.md`；新增 `api_spec.md`（端點、權限、錯誤碼）、`query_catalog.md`（每個查詢的完整要求）、`state_machines.md`（評價、成績、留言的狀態轉移）、`transactions.md`、`nosql_spec.md`、`pages.md`（頁面與權限）。
- 查核：每條 BR 都能對應到 API、約束或查詢；每個端點都有權限與錯誤定義；課程要求對照表沒有空缺。
- 人工關卡：你簽核後規格凍結。之後改規格要回到你這裡。

### P1 基礎建設與關卡工具

- 前置準備：Neon 專案、Atlas 叢集、Gemini API key、GitHub 遠端已於 11/11 完成。機密只放本機 `.env`，agent 不代辦帳號。
- 工作：建立 monorepo（`backend/`、`frontend/`、`scripts/`、`data/`）與 `.gitignore`、`.env.example`；前後端骨架；Neon `main`、`test` 及每位組員的 branch；`scripts/gate.py`；在既有 CI（11/11 建立：機密掃描、文件連結、PR 規則）加上後端測試、前端建置與關卡腳本。`phase-checker` 定義與權限設定已在 P0 前建立（P0 也要經檢查者審查），P1 只需確認仍符合 5.2 節。
- 實測：寫入 100 萬筆估算容量、台灣到 Neon 的延遲、`pg_trgm` 對中文的效果（G-18）。
- 關卡：前後端可啟動；健康檢查能連到兩個資料庫；`gate.py` 對故意違規的樣本能報錯；實測結果寫入 `docs/reviews/P1-spike.md`。
- 查核：隔離設定符合 5.2 節；沒有機密進版控。

### P2 Schema 與約束

- 工作：以 `backend/migrations/*.sql` 建立 18 張表、`CHECK`、外鍵動作、G 系列的 trigger；FK 基本索引；小型種子資料（含 `system` 使用者與至少兩位 Admin，因為 Admin 不能審自己）；備份與還原腳本。
- 關卡：在空資料庫上 migration 可重複執行；每個約束與 trigger 都有一個該失敗的負面測試；欄位型態與值域和資料字典自動比對一致。
- 查核：Cascade 只出現在核准名單（`ADMIN`、`REMARK_TAG`、收藏、按讚、評價子類別、`OFFERING_INSTRUCTOR`）；欄位逐一比對資料字典；互斥特化不可被繞過。

### P3 Query 合約

- 工作：依 `query_catalog.md` 建立全部空白查詢檔、查詢載入器、501 行為、fake repository、合約測試與已知答案的測試資料；組員使用說明 `docs/team/sql_guide.md`。
- 關卡：查詢檔數量與目錄一致；全部 body 為空；空白時測試標記為待完成；用一個不在目錄內的示範查詢驗證測試機制，不得用目錄內的查詢試跑。
- 查核：每個查詢的要求可以追溯到 BR；要求足以讓人動手寫；回傳欄位與 API 規格一致；程式碼中沒有隱藏的查詢。
- 通過後：組員 T1、T2 批次開工。

### P4 資料建置

- 工作：先剖析再匯入。最新一學期的台大課程資料全部匯入 → `DEPARTMENT`、`INSTRUCTOR`、`COURSE`、`COURSE_OFFERING`；歷史班次只回填被站外文章或成績資料引用到的（D-06），文章依下表對應：

| 情況 | 處理 |
|---|---|
| 課名、教師、學期都對得上 | 回填該歷史班次（含課程與教師），建立站外評價 |
| 對到課程與教師，但文章沒寫學期 | 只存文章，進 Admin 待處理清單，由 Admin 指定班次 |
| 學校資料完全查不到 | 只存文章連結與標題，不建評價，進待處理清單；不得自編流水號 |

- 停開的課程只要曾經開過，就會有課程頁，標示「近期未開課」，舊評價與成績照常顯示。
- 先確認學校課程網能否查詢舊學期；查不到時停下來回報，不改用其他做法。
- 資料剖析時確認 (`course_code`, `academic_year`, `term`) → `offering_course_name` 是否成立（R-06），結果寫進資料來源說明；成立時停下來回報。
- 其餘資料：PTT 文章與 Dcard 文章 → `EXTERNAL_ARTICLE`；Gemini 抽取分數與標籤 → `EXTERNAL_REVIEW`；成績資料（11/20 改，3.0.7 P4-17：改用 Dcard 文章附的表單統計，不再合成等第比例）；合成使用者、評價、留言、收藏、按讚（用 `COPY`，分布要合理，例如冪律）。全文只在處理時使用，不落地。
- 需要注意：爬蟲需遵守各網站規範與速率限制，Dcard 可能阻擋自動抓取；抓不到時改用可取得的公開資料或合成資料，並在報告說明來源。
- 重跑：已存在的站外評價一律不動，只新增（3.0.3 P4-2）。新增站外評價時先鎖住該篇文章的列，或遇到死結（`40P01`）時重試；寫入交易維持 READ COMMITTED（3.0.3 P2-r2 建議 4）。
- 設定檔：後端、migration 執行腳本與 ETL 支援在啟動時指定設定檔（例如 `.env.prod`），未指定時用 `.env`；`.env.prod` 不進版控（3.0.3 P4-1）。
- schema 變更（3.0.4 P4-3、P4-4、P4-7、P4-8）：P4 一併負責，以新的 migration 實作（不改已合併的 migration），並更新 P2 的 schema 測試與 P3 的合約：查詢檔檔頭（`-- BEGIN SQL` 與 `-- END SQL` 之間不動）、合約測試與已知答案的測試資料、fake repository、`backend/app/sql/queries/README.md`、`backend/migrations/README.md`，以及 `README.md` 的表數；ERD 圖 `docs/figures/fig1_erd_course_offering.png` 與 `docs/figures/fig5_relational_schema.png` 也要依資料字典重畫：原圖沒有來源檔，改用可進版控的格式（例如 Graphviz dot）畫，來源檔與轉出的 PNG 一起提交，風格盡量接近原圖；除了 `COURSE_TERM`，也補上原圖已過時的部分（主檔的 `status`、`REMARK.like_count`、`COURSE.ai_summary_updated_at`、`COMMENT_MODERATION_LOG`）。fig2～fig4 只比對、回報與資料字典的差異，不重畫（11/16 wangLJ1015 裁決）。
- 匯入規則（3.0.4 P4-5～P4-9）：識別碼正規化、校際課程不匯入、教師去重、0 學分只收軍訓與進階英語、沒有教師的班次不匯入；排除的筆數寫入 `data_provenance.md`。
- 寫入 production（11/17 改，3.0.6 P4-14）：P4 檢查通過後，由 wangLJ1015 以備份還原把開發 branch 的資料寫入 production，不重跑 ETL。原做法：用 `.env.prod` 對 production 跑一次 migration 與 ETL，之後組員各自對開發 branch 做 Reset from parent。agent 不對 production 執行任何寫入。
- 關卡：ETL 可重跑且不產生重複；每個回填的歷史班次都至少被一份評價或成績引用；三種對應情況的筆數與比例寫入資料來源說明；各表筆數達標；約束全部成立；儲存量在 D-07 預算內；輸出 `docs/report/data_provenance.md`（來源與各表筆數）。
- 人工標註：抽約 50 篇 PTT 文章，由人工判讀四項分數、標籤與對應的班次，用來檢驗 Gemini 抽取和文章對應的準確度。原則上由沒有 agent 的組員負責，其他組員可分擔。其中約 10 篇由兩人各自標註，用來檢查標註是否一致。agent 提供標註表與判讀準則，再把準確度寫進資料來源說明。
- 查核：沒有存文章全文；抽樣比對對應正確性；合成資料的分布與時間順序合理（例如按讚不早於評價公開）；真實與合成資料的界線有記錄。

### P5 後端 API 與交易

- 工作：實作所有 API，身分驗證，權限，寫入 SQL，交易，AI 摘要批次。

| 編號 | 情境 | 做法 |
|---|---|---|
| T-01 | 同一人連按兩次讚或收藏 | 主鍵加 `ON CONFLICT DO NOTHING` |
| T-02 | 兩位 Admin 同時審同一份評價 | 條件式 `UPDATE ... WHERE status='Pending'`，輸的一方回 409 |
| T-03 | 兩人同時送出同班次第一份成績 | 鎖定班次列，確保只有一份自動公開 |
| T-04 | 作者修改時 Admin 正在審核 | 以 `updated_at` 做樂觀鎖，過期回 409 |
| T-05 | 課程整併時有新評價寫入 | 單一交易，依固定順序鎖定 |
| T-06 | 狀態變更與管理紀錄 | 同一交易，不能只成功一半 |
| T-07 | 舊的 AI 摘要工作蓋掉新的 | 比對版本時間，只有較新的能寫入 |

- 關卡：API 測試覆蓋每個端點的成功、權限不足、驗證失敗；T-01～T-07 都有多執行緒測試，重複跑 20 次皆穩定。
- 查核：匿名評價在任何 API 回應都不洩漏作者；Admin 不能審自己的評價；使用者只能改自己的資料；狀態轉移符合 `state_machines.md`；每個管理動作都留下紀錄。

### P6 NoSQL 行為資料

- 工作：記錄搜尋與課程瀏覽事件（訪客用匿名識別碼），寫入失敗不影響主流程；合成約 50 萬筆行為資料；索引與備份腳本；空白的分析查詢檔。
- 關卡：API 延遲不受記錄影響；事件格式符合 `nosql_spec.md`；資料量在 Atlas 限制內。
- 查核：資料放 NoSQL 的理由成立；沒有記錄不必要的個資；分析用得到記下來的欄位。

### P7 前端風格選擇

- 工作：用同一份模擬資料，把「課程頁」與「搜尋結果」各做成五種風格，樣式全部收斂在設計 token，選定後能直接延用。
- 草案（P7 時可再調整）：

| 風格 | 視覺方向 | 適合的情境 |
|---|---|---|
| 校刊 | 米白紙質、宋體標題、墨綠點綴 | 閱讀長評價 |
| 課表 | 細格線、高資料密度、等寬數字 | 比較多門課 |
| 椰林 | 暖綠色系、圓角卡片、親切插圖 | 親和、偏社群 |
| BBS | 深色、終端字型、ANSI 配色 | 致敬 PTT 文化、展示時有記憶點 |
| 數據 | 雷達圖與分布圖為主、儀表板版面 | 強調成績與分數分析 |

- 關卡：五種都可在瀏覽器開啟，手機與桌面寬度都不破版，基本對比度達標。
- 人工關卡：你選定一種，或指定混合方式。

### P8 前端實作

- 工作：實作 `pages.md` 全部頁面；訪客、註冊使用者、Admin 共用一個前端，依權限顯示；查詢未完成時顯示 501 提示。
- 關卡：Playwright 在模擬資料下走完主要流程；TypeScript 與 lint 通過；手機寬度可用。
- 查核：每個頁面都對應規格；權限不只靠隱藏按鈕，API 也有擋；AI 生成的評價有標註（BR-18）；匿名與狀態顯示正確。

### T 軌：組員 SQL（平行）

| 批次 | 內容 | 可開始 | 建議完成 |
|---|---|---|---|
| T1 | 登入、權限、主檔查詢 | P3 後 | 11/18 |
| T2 | 前臺與後臺核心查詢 | P3 後 | 11/27 |
| T3 | 分析查詢與 NoSQL 查詢 | P6 後 | 12/1 |

#### 組員分工（11/11 定案）

原則：每人的查詢數量與難度相近，且每人都有複雜查詢、分析查詢和一個 P11 調校對象，因為現場展示會問到每個人做的內容。難度分級：簡單＝單表或簡單連接；中等＝多表連接、聚合或遞迴；困難＝多條件組合、window function、跨資料庫或效能敏感。

| 成員 | 領域 | 簡單 | 中等 | 困難 | 合計 | P11 調校對象 |
|---|---|---|---|---|---|---|
| 你（Claude Code） | 帳號與後臺 | A01、A02 | B01、B03、B04、B05 | X02、X03、X04 | 9 | X02 |
| 有 Codex 的組員 | 搜尋、課程頁與站外文章 | M01、M02 | U02、U03、S01、B02 | U01、N01、N02 | 9 | U01 |
| 沒有 agent 的組員 | 評價、成績與個人頁 | M03、U08 | U05、U06、U07 | U04、X01、X05 | 8 | U04 或 X01 |

- 沒有 agent 的組員另外負責人工標註，所以少一個查詢。
- 不論個人有沒有 agent，查詢都由本人撰寫；agent 只能解釋概念或回答問題。這條無法用工具檢查，靠組員自律。
- 使用 Codex 的組員在自己的分支工作，只改自己負責的查詢檔。
- 角色：你同時擔任流程協調者（推進階段、讀檢查報告、裁決爭議）。

### P9 組員 SQL 整合

- 進入條件：所有查詢的合約測試都通過。agent 不代寫，有失敗就回報給組員。
- 工作：關閉模擬資料，前後端接上真實查詢；Playwright 改跑真實資料；修正整合問題時不得更動組員的查詢。
- 人工關卡：組員確認查詢都是自己寫的，版本已鎖定。

### P10 同步與併行展示

- 工作：完成 D-08 的同步機制；把 T-01～T-05 做成可在畫面上重現的腳本；至少兩個前端同時連線的展示流程 `docs/report/concurrency_demo.md`。
- 關卡：Playwright 用兩個瀏覽器情境自動驗證同步與衝突處理。
- 查核：衝突時使用者看到合理訊息；沒有資料遺失或狀態不一致；展示步驟他人照做可重現。

### P11 效能分析

- 實驗環境（D-07）：從主 branch 另開 `perf` branch，用產生腳本以 `COPY` 灌入約 300 萬筆 `REMARK_LIKE` 及相應的評價與使用者；實驗結束、數據記錄完成後刪除 `perf` branch，主資料庫維持 MVP 資料量。產生腳本要固定亂數種子，確保可重現。
- 工作：對最複雜的查詢比較不同寫法與有無索引，至少包含每位組員的調校對象（X02、U01、U04 或 X01）；量測工具輸出 `EXPLAIN (ANALYZE, BUFFERS)`，每組暖機後至少跑 5 次取中位數；實作者提出索引 DDL；組員提供查詢的替代寫法（依 D-03）。
- 需要注意：索引的寫入成本與空間也要記錄，索引不是越多越好。
- 關卡：`docs/report/performance.md` 含前後對照的執行計畫與數據；每個新增索引都有量測依據；記錄的資料量與 `perf` branch 實際筆數一致；`perf` branch 已刪除，主資料庫儲存量在免費額度內。
- 查核：數據可重現；結論與執行計畫吻合，沒有把快取效果誤認為索引效果。

### P12 繳交準備

- 工作：README（簡介、安裝、示例，含如何用產生腳本重現效能實驗的大量資料）；MVP 資料量的 `pg_dump` 與 `mongodump` 備份；系統面的繳交清單。報告與影片不在範圍內（D-09）。
- 需要注意：GitHub 單檔上限 100 MB，備份超過時要用 Git LFS，或放在 GitHub Release 並在 README 附連結。
- 關卡：在全新 clone 與乾淨環境中，完全照 README 從零裝起並成功跑示例；備份可完整還原，筆數一致；10 個以上功能的指令與實際程式碼一致。
- 查核：逐條對照第 2 節中屬於系統的課程要求。
- 人工關卡：你確認後推上 GitHub。12/14 23:59 前完成，建議 12/13 前全部上傳。
- 備忘（專案外）：計畫書有幾處可在期末報告修正：圖 4 段落重複、4NF 段落開頭的錯字、舊稱 grade_counts。

## 7. 查詢清單草案

P0 會展開成 `query_catalog.md`。報告至少需要 10 個功能，以下先列足夠的候選。

| 批次 | 代號 | 內容 |
|---|---|---|
| T1 | A01 | 登入：依帳號或信箱取得使用者 |
| T1 | A02 | 目前使用者、狀態與 Admin 身分 |
| T1 | M01 | 系所列表 |
| T1 | M02 | 教師搜尋 |
| T1 | M03 | 學期、課程、教師對應到班次 |
| T2 | U01 | 課程搜尋：多條件、依分數排序、標籤篩選、舊課名導向 |
| T2 | U02 | 課程基本資料與併入鏈（遞迴） |
| T2 | U03 | 歷年開課班次與教師 |
| T2 | U04 | 評價列表：分數、標籤、讚數、匿名處理 |
| T2 | U05 | 單篇評價與留言 |
| T2 | U06 | 各班次成績分布 |
| T2 | U07 | 我的評價、留言、投稿與狀態 |
| T2 | U08 | 我的收藏 |
| T2 | B01 | 待審評價佇列 |
| T2 | B02 | 站外文章管理與待處理清單 |
| T2 | B03 | 待審成績與現有資料比對 |
| T2 | B04 | 管理紀錄查詢（評價與留言兩張紀錄表） |
| T2 | B05 | 課程整併影響範圍預覽 |
| T2 | S01 | 產生 AI 摘要所需的課程資料 |
| T3 | X01 | 評價甜度與實際高分比例的落差 |
| T3 | X02 | 教師跨學期品質趨勢（window function） |
| T3 | X03 | 各系所評價覆蓋率與互動量 |
| T3 | X04 | 審核時效與待審積壓 |
| T3 | X05 | 標籤共現與分數關聯 |
| T3 | N01 | 〔MongoDB〕零結果搜尋詞排行 |
| T3 | N02 | 〔MongoDB＋SQL〕高瀏覽但評價少的課程 |

## 8. 資料來源

- Neon 方案：<https://neon.com/docs/introduction/plans>
- Neon 連線池限制：<https://neon.com/docs/connect/connection-pooling>
- MongoDB Atlas 免費叢集限制：<https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/>
