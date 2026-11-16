# 查詢目錄

> 2026-11-11 新增，2026-11-12 依藍圖 3.0.1 節的 P0 裁決與 3.0.2 節的補充修訂（R-01、R-07、R-10、R-13）修訂。2026-11-15 定案 U01 的比對方式（G-18），並依 P3 第一輪檢查（`docs/reviews/P3-r1.md` 建議 4、7）寫明原本沒寫死的計算與排序方式。依開發藍圖第 4、7 節與 `CONTRIBUTING.md` 的分工。共 26 個查詢。 2026-11-16 依 3.0.4 節新增通用要求 15（當期課名改存 `COURSE_TERM`）。
> **本檔只寫要求，不寫 SQL 或 MongoDB 查詢本身（AGENTS.md H-01）。** P3 依本檔建立 `backend/app/sql/queries/<ID>.sql` 的空白查詢檔，檔頭的 `params`、`returns`、`requirements` 由本檔抄錄；組員只在 `-- BEGIN SQL` 與 `-- END SQL` 之間撰寫。
> 回傳欄位名稱與 `api_spec.md` 的回應欄位一致，API 只做改名與組裝（例如把 `quality_score` 組成 `scores.quality`）。

## 1 通用要求

以下要求適用於每一個查詢，各查詢的「要求」不再重複。

1. 只用本檔列出的具名參數（`%(name)s`），不得拼接字串；參數型態以 PostgreSQL 型態表示，標 `NULL` 的參數可以是空值，空值表示「不套用這個條件」。
2. 單一唯讀語句：不寫入、不建立暫存表、不依賴 session 設定。
3. 回傳欄位的名稱、順序與型態依「回傳欄位」，不多也不少。陣列欄位沒有元素時回傳空陣列，不回傳空值。沒標 `NULL` 的欄位原則上不為空值；個別查詢的要求明文規定某欄位在特定情況為空值時，以該要求為準（例如 U05 要求 4、B01 要求 5、U08 要求 2）。
4. 「已公開評價」指 `REMARK.status = 'Published'`；「課程的評價」指評論該課程目前所有開課班次的評價。課程整併時班次已移到新課程（BR-43），所以統計評價不需要跟隨併入鏈。
5. 「最終課程」指沿 `merged_into` 一路跟到 `merged_into` 為空的那門課（BR-50）。
6. 「平均分數」是四項分數的平均（BR-16）；課程或班次的各項平均依 BR-52 計算：所有已公開評價同權，站內與站外不分。除非另有規定，平均與比例四捨五入到小數第二位，沒有資料時為空值。計算時先用完整的精確度算出結果，最後才四捨五入：課程的 `avg_score` 是所有已公開評價四項分數的總平均再四捨五入，不是把四個已四捨五入的平均再平均一次。排序鍵沒寫方向的是遞增；寫「依 A、B 由大到小」時 A、B 都遞減。
7. 排序一定要完全確定：列出的排序鍵相同時，以最後列出的代號欄位決定，同樣的資料每次回傳的順序都相同。
8. 列表查詢的 `limit`、`offset` 由 API 傳入（API 會傳 `limit + 1` 判斷是否還有下一頁），查詢照實套用。
9. 字串比對中使用者輸入的 `%`、`_`、`\` 必須當成一般字元，不得變成萬用字元。
10. 匿名規則（BR-24、BR-48）：回傳作者顯示名稱的查詢一律遵守——站內非匿名且作者帳號未刪除為 username；作者帳號已刪除為 `已刪除的使用者`；匿名一律為 `匿名`；站外為空值。匿名評價在任何欄位都不得出現作者的代號、名稱或信箱。
11. 回傳 `instructor_ids`、`instructor_names` 的查詢，兩個陣列都列出該班次的全部教師，依 `instructor_id` 排序，位置一一對應（同 M03 要求 4）。
12. 評價的讚數一律取 `REMARK.like_count`（與 `REMARK_LIKE` 的列數一致，`transactions.md` T-01）；`REMARK_LIKE` 只用來判斷某位使用者是否按過讚（`liked_by_me`）。
13. 計數不得因多表連接而重複計算（例如同時連接按讚、標籤、留言時，讚數被標籤數放大）。每個含計數的查詢都有對應的測試。
14. 主檔狀態（11/12 補充修訂，R-01、BR-59）：除非該查詢另有規定，系所、教師、課程只取 `status = Active` 的列。班次的 `Cancelled`（已停開）只影響「有沒有開課」的判斷：M03 的可選班次、U01 的學期與教師篩選和 `last_offered_*`、U02 的 `last_offered_*`、X03 的開課期間都只算 Active 的班次；已停開班次上的評價與成績照常計入分數、計數與分析。已刪除的課程不會有班次（`state_machines.md` M6），所以不影響評價與成績的統計。
15. 當期課名（11/16，藍圖 3.0.4 節，P4-3）：當期課名存在 `COURSE_TERM.course_name`，班次以 (`course_code`, `academic_year`, `term`) 對應到它；`COURSE_OFFERING` 沒有課名欄位。回傳欄位 `offering_course_name` 就是班次對應的這個值。要求中的「班次的當期課名」都指這個值；`COURSE_TERM` 中沒有任何班次對應的列不算任何班次的當期課名。

### 1.1 效能量測方式

- 「MVP」指主 branch 的 MVP 資料量；「perf」指 P11 的 `perf` branch（約 300 萬筆 `REMARK_LIKE`，D-07）。
- 使用者操作的查詢：暖機後連續執行 20 次，取資料庫端執行時間的 p95。分析查詢：暖機後執行 5 次取中位數（藍圖 P11）。
- P3 的合約測試只驗證正確性；效能目標在 P11 量測，未達標時由組員提供替代寫法、agent 提出索引（D-03）。

### 1.2 分工總表

| 代號 | 負責人 | 批次 | 難度 | 功能 | API |
|---|---|---|---|---|---|
| A01 | wangLJ1015 | T1 | 簡單 | 登入：依帳號或信箱取得使用者 | API-02 |
| A02 | wangLJ1015 | T1 | 簡單 | 目前使用者、狀態與 Admin 身分 | 所有需登入的端點、API-04 |
| M01 | SuperYoruko | T1 | 簡單 | 系所列表 | API-07 |
| M02 | SuperYoruko | T1 | 簡單 | 教師搜尋 | API-08 |
| M03 | MC-Chiang-777 | T1 | 簡單 | 學期、課程、教師對應到班次 | API-09 |
| U01 | SuperYoruko | T2 | 困難 | 課程搜尋 | API-10 |
| U02 | SuperYoruko | T2 | 中等 | 課程基本資料與併入鏈 | API-11 |
| U03 | SuperYoruko | T2 | 中等 | 歷年開課班次與教師 | API-12 |
| U04 | MC-Chiang-777 | T2 | 困難 | 評價列表 | API-13 |
| U05 | MC-Chiang-777 | T2 | 中等 | 單篇評價與留言 | API-15、標籤抽取工作 |
| U06 | MC-Chiang-777 | T2 | 中等 | 各班次成績分布 | API-14 |
| U07 | MC-Chiang-777 | T2 | 中等 | 我的評價、留言、投稿與狀態 | API-27 |
| U08 | MC-Chiang-777 | T2 | 簡單 | 我的收藏 | API-28 |
| B01 | wangLJ1015 | T2 | 中等 | 待審評價佇列 | API-29 |
| B02 | SuperYoruko | T2 | 中等 | 站外文章管理與待處理清單 | API-39 |
| B03 | wangLJ1015 | T2 | 中等 | 待審成績與現有資料比對 | API-43 |
| B04 | wangLJ1015 | T2 | 中等 | 管理紀錄查詢 | API-46 |
| B05 | wangLJ1015 | T2 | 中等 | 課程整併影響範圍預覽 | API-47 |
| S01 | SuperYoruko | T2 | 中等 | 產生 AI 摘要所需的課程資料 | API-59、AI 摘要批次 |
| X01 | MC-Chiang-777 | T3 | 困難 | 評價甜度與實際高分比例的落差 | API-60 |
| X02 | wangLJ1015 | T3 | 困難 | 教師跨學期品質趨勢 | API-60 |
| X03 | wangLJ1015 | T3 | 困難 | 各系所評價覆蓋率與互動量 | API-60 |
| X04 | wangLJ1015 | T3 | 困難 | 審核時效與待審積壓 | API-60 |
| X05 | MC-Chiang-777 | T3 | 困難 | 標籤共現與分數關聯 | API-60 |
| N01 | SuperYoruko | T3 | 困難 | 〔MongoDB〕零結果搜尋詞排行 | API-60 |
| N02 | SuperYoruko | T3 | 困難 | 〔MongoDB＋SQL〕高瀏覽但評價少的課程 | API-60 |

測試檔一律為 `backend/tests/queries/test_<代號小寫>.py`，例如 `test_u04.py`。

## 2 T1：登入、權限、主檔

### A01 登入：依帳號或信箱取得使用者

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T1／簡單 |
| 相關 BR | BR-04、BR-47、BR-48 |
| 參數 | `login text` |
| 回傳欄位 | `user_id bigint`、`username text`、`email text`、`password_hash text`、`account_status text`、`admin_id bigint NULL` |
| 排序與分頁 | 最多一列 |
| 效能目標 | MVP p95 < 20 ms |

要求：
1. `login` 與 `username` 完全相同（區分大小寫），或與 `email` 相同（不分大小寫），就回傳該使用者。
2. 不論 `account_status` 為何都回傳，由 API 判斷能否登入。
3. `admin_id` 為該使用者在 `ADMIN` 中的代號，不是 Admin 時為空值。

邊界情況：查無資料回傳 0 列；`system` 使用者照常回傳（API 會拒絕）；username 只含英數字與底線、email 必含 `@`，所以同一個 `login` 不會同時命中兩人。

測試要點：用 username 命中；用大小寫不同的 email 命中；查無資料；停權與已刪除的帳號仍回傳；Admin 與非 Admin 的 `admin_id`。

### A02 目前使用者、狀態與 Admin 身分

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T1／簡單 |
| 相關 BR | BR-03、BR-04、BR-46 |
| 參數 | `user_id bigint` |
| 回傳欄位 | `user_id bigint`、`username text`、`email text`、`account_status text`、`created_at timestamptz`、`admin_id bigint NULL` |
| 排序與分頁 | 最多一列 |
| 效能目標 | MVP p95 < 10 ms（每個需登入的請求都會執行） |

要求：
1. 回傳該 `user_id` 的使用者；`admin_id` 同 A01。
2. 不回傳 `password_hash`。

邊界情況：不存在回傳 0 列；停權的 Admin 仍回傳 `admin_id`（由 API 依狀態擋下）。

測試要點：一般使用者、Admin、停權、不存在、回傳欄位中沒有密碼雜湊。

### M01 系所列表

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T1／簡單 |
| 相關 BR | BR-07 |
| 參數 | `include_deleted boolean` |
| 回傳欄位 | `dept_code text`、`dept_name text`、`college_name text`、`status text`、`course_count bigint` |
| 排序與分頁 | `college_name`、`dept_code`；不分頁 |
| 效能目標 | MVP p95 < 50 ms |

要求：
1. 回傳所有 Active 的系所，包括沒有任何課程的系所（`course_count = 0`）；`include_deleted` 為真時另含已刪除的系所（供後臺恢復）。
2. `course_count` 只計算該系所開設、Active、且 `merged_into` 為空的課程。

測試要點：沒有課程的系所出現且計數為 0；已併入他課與已刪除的課程不計入；已刪除的系所只在 `include_deleted` 為真時出現。

### M02 教師搜尋

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T1／簡單 |
| 相關 BR | BR-11 |
| 參數 | `q text`、`dept_code text NULL`、`include_deleted boolean`、`limit int` |
| 回傳欄位 | `instructor_id bigint`、`instructor_name text`、`dept_code text NULL`、`dept_name text NULL`、`status text`、`offering_count bigint` |
| 排序與分頁 | 姓名與 `q` 完全相同者在前（比對方式同要求 1：去掉前後空白、英文不分大小寫），其次 `offering_count` 由多到少，再依 `instructor_id`；套用 `limit` |
| 效能目標 | MVP p95 < 50 ms |

要求：
1. 教師姓名包含 `q`（去掉前後空白後比對，英文不分大小寫）。
2. `dept_code` 有值時只回傳主要所屬系所為該系所的教師。只回傳 Active 的教師；`include_deleted` 為真時另含已刪除的教師。教師所屬的系所已刪除時，`dept_code`、`dept_name` 仍照常回傳。
3. `offering_count` 是該教師授課的班次數。

邊界情況：同名教師分別回傳；沒有所屬系所的教師 `dept_code`、`dept_name` 為空值；`q` 含 `%` 或 `_`。

測試要點：部分比對；同名兩人；排序的三層規則；萬用字元被當成一般字元。

### M03 學期、課程、教師對應到班次

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T1／簡單 |
| 相關 BR | BR-08、BR-10、BR-12、BR-35 |
| 參數 | `academic_year smallint`、`term smallint`、`course_code text NULL`、`instructor_id bigint NULL`、`q text NULL`、`limit int` |
| 回傳欄位 | `offering_id bigint`、`course_code text`、`course_name text`、`offering_course_name text`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`instructor_ids bigint[]`、`instructor_names text[]` |
| 排序與分頁 | `course_code`、`class_code`（空值在前）、`serial_no`；套用 `limit` |
| 效能目標 | MVP p95 < 50 ms |

要求：
1. 只回傳該學年度與學期、`status = Active`、且所屬課程為 Active 的班次（BR-59：已停開的班次不能選）；`course_code`、`instructor_id`、`q` 有值的條件同時成立（API 保證至少有一個）。
2. `q` 比對目前課名或當期課名，部分比對。
3. `instructor_id` 有值時，回傳該教師參與授課的班次，但 `instructor_ids`、`instructor_names` 仍列出該班次的全部教師。
4. 兩個陣列依 `instructor_id` 排序，位置一一對應。

邊界情況：合授班次；已整併的班次出現在新課程之下。

測試要點：三種條件各自與組合；合授班次只出現一次且列出所有教師；陣列順序一致。

## 3 T2：前臺

### U01 課程搜尋：多條件、依分數排序、標籤篩選、舊課名導向

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T2／困難（P11 調校對象） |
| 相關 BR | BR-09、BR-43、BR-50、BR-52 |
| 參數 | `q text NULL`、`dept_code text NULL`、`instructor_id bigint NULL`、`academic_year smallint NULL`、`term smallint NULL`、`tags text[] NULL`、`min_quality numeric NULL`、`min_coolness numeric NULL`、`min_sweetness numeric NULL`、`min_substance numeric NULL`、`min_avg numeric NULL`、`sort text`、`order_desc boolean`、`limit int`、`offset int` |
| 回傳欄位 | `course_code text`、`course_identifier text`、`course_name text`、`credits smallint`、`dept_code text`、`dept_name text`、`avg_quality numeric`、`avg_coolness numeric`、`avg_sweetness numeric`、`avg_substance numeric`、`avg_score numeric`、`internal_count bigint`、`external_count bigint`、`top_tags text[]`、`matched_old_name text NULL`、`last_offered_year smallint NULL`、`last_offered_term smallint NULL` |
| 排序與分頁 | 依 `sort`、`order_desc`；`limit`、`offset` |
| 效能目標 | MVP p95 < 200 ms；perf p95 < 300 ms |

要求：
1. 只回傳 Active 的最終課程（`merged_into` 為空）。
2. `q` 有值時，課程符合下列任一項即命中：課號、課程識別碼、目前課名、該課任一班次的當期課名（BR-09）、任何併入本課的舊課程（含多層）的課名（BR-43）。比對方式為部分比對：該欄位包含 `q` 即命中，不使用相似度比對（G-18；依 P1 實測，`docs/reviews/P1-spike.md` 5.3 節選項 A，wangLJ1015 於 11/15 決定）。
3. `matched_old_name`：目前課名、課號、識別碼都沒命中，而是因舊課程課名或當期課名命中時，回傳命中的那個名稱（多個時取字串最小者）；否則為空值。被併入的舊課程本身不出現在結果中。
4. `dept_code`：課程的開設系所。`instructor_id`：課程至少有一個 Active 的班次由該教師授課。`academic_year`、`term`：課程至少有一個 Active 的班次在該學期（只給學年度時比對整個學年度）。
5. `tags`：陣列中的每個標籤，都至少出現在該課的一份已公開評價上（不必在同一份）。
6. 各項平均、`avg_score`、`internal_count`、`external_count` 依通用要求 6 計算（BR-52）。任一個 `min_*` 有值時，沒有已公開評價的課程不回傳；`min_*` 以四捨五入後的回傳值比較（回傳值大於或等於門檻才回傳）。
7. `top_tags`：該課已公開評價中出現次數最多的最多 5 個標籤，次數相同依標籤字串排序。
8. `last_offered_year`、`last_offered_term`：該課最晚的 Active 班次學期（學年度優先，再比學期）；沒有 Active 班次時為空值。
9. `sort` 為 `avg_score`、`quality`、`coolness`、`sweetness`、`substance`、`remark_count`（站內加站外）或 `course_code`；不論升降冪，空值一律排在最後；相同時依已公開評價數由多到少，再依 `course_code`。

邊界情況：`q` 為空回傳所有最終課程；舊課名與新課名同時命中時課程只出現一次；三層併入鏈；沒有班次的課程；所有評價都是 Hidden 的課程（分數為空值）。

測試要點：分數與 Python 獨立計算一致；Pending、Hidden、Deleted 不影響分數；標籤需全部符合；舊課名導向到最終課程；計數沒有被班次、標籤或按讚放大；空值排序；萬用字元。

### U02 課程基本資料與併入鏈（遞迴）

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T2／中等 |
| 相關 BR | BR-07、BR-40、BR-41、BR-43、BR-50、BR-51、BR-52 |
| 參數 | `course_code text` |
| 回傳欄位 | `course_code text`、`course_identifier text`、`course_name text`、`credits smallint`、`status text`、`dept_code text`、`dept_name text`、`college_name text`、`final_course_code text`、`merged_from_codes text[]`、`merged_from_names text[]`、`avg_quality numeric`、`avg_coolness numeric`、`avg_sweetness numeric`、`avg_substance numeric`、`avg_score numeric`、`internal_count bigint`、`external_count bigint`、`ai_summary text NULL`、`ai_summary_updated_at timestamptz NULL`、`last_offered_year smallint NULL`、`last_offered_term smallint NULL` |
| 排序與分頁 | 最多一列 |
| 效能目標 | MVP p95 < 50 ms |

要求：
1. `final_course_code`：沿 `merged_into` 遞迴跟到最末端；沒有併入他課時等於自己。
2. `merged_from_codes`、`merged_from_names`：所有最終會併入本課的課程（含多層），依課號排序，位置一一對應。
3. 分數與計數同 U01 要求 6；`last_offered_*` 同 U01 要求 8。
4. 不論課程狀態都回傳，`status` 為課程狀態；訪客是否看得到已刪除的課程由 API 判斷（BR-59、`api_spec.md` 1.1 節）。`merged_from_*` 列出所有併入本課的課程；這些課程不可能是已刪除的，因為已併入他課的課程不能刪除（`state_machines.md` M6）。

邊界情況：課程不存在回傳 0 列；A→B→C 時，查 A 得 `final_course_code = C`，查 C 得 `merged_from_codes = {A, B}`；已併入的舊課程沒有班次，分數為空值。

測試要點：單層與多層併入鏈；沒有評價的課程；摘要為空。

### U03 歷年開課班次與教師

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T2／中等 |
| 相關 BR | BR-08、BR-09、BR-10、BR-12 |
| 參數 | `course_code text` |
| 回傳欄位 | `offering_id bigint`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`offering_course_name text`、`status text`、`schedule_text text NULL`、`location_text text NULL`、`instructor_ids bigint[]`、`instructor_names text[]`、`remark_count bigint`、`avg_score numeric NULL`、`has_grade_report boolean` |
| 排序與分頁 | `academic_year` 由新到舊、`term` 由大到小、`class_code`（空值在前）、`serial_no`；不分頁 |
| 效能目標 | MVP p95 < 100 ms |

要求：
1. 回傳目前屬於該課程的所有班次（含整併移入的），Active 與 Cancelled 都要回傳，`status` 讓前端標示「已停開」（BR-59）。
2. 教師陣列同 M03 要求 4。
3. `remark_count`、`avg_score` 只算該班次的已公開評價；`has_grade_report` 表示該班次有 Published 的成績資料。

測試要點：合授班次；計數不被教師數放大；沒有評價的班次 `avg_score` 為空值。

### U04 評價列表：分數、標籤、讚數、匿名處理

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T2／困難（P11 調校對象之一） |
| 相關 BR | BR-13、BR-16、BR-18、BR-19、BR-24、BR-34、BR-48 |
| 參數 | `course_code text`、`kind text NULL`、`offering_id bigint NULL`、`instructor_id bigint NULL`、`tag text NULL`、`sort text`、`viewer_id bigint NULL`、`limit int`、`offset int` |
| 回傳欄位 | `remark_id bigint`、`kind text`、`course_code text`、`course_name text`、`offering_id bigint`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`offering_course_name text`、`instructor_ids bigint[]`、`instructor_names text[]`、`quality_score smallint`、`coolness_score smallint`、`sweetness_score smallint`、`substance_score smallint`、`avg_score numeric`、`score_source text`、`tags text[]`、`like_count bigint`、`comment_count bigint`、`liked_by_me boolean`、`bookmarked_by_me boolean`、`is_mine boolean`、`published_at timestamptz`、`updated_at timestamptz`、`author_display text NULL`、`content text NULL`、`article_id bigint NULL`、`platform text NULL`、`article_title text NULL`、`article_url text NULL`、`article_posted_at timestamptz NULL`、`article_status text NULL` |
| 排序與分頁 | 見要求 6；`limit`、`offset` |
| 效能目標 | perf 上前 10 頁（`offset < 10 × limit`）p95 < 300 ms（約 300 萬筆按讚）；更深的分頁不設目標，keyset 分頁留到 P11 比較（11/12 裁決，檢查 10） |

要求：
1. 只回傳該課程的已公開評價。
2. `kind`（`internal` 或 `external`）、`offering_id`、`instructor_id`（班次由該教師授課）、`tag`（評價帶有該標籤）有值時同時套用。
3. `author_display` 依通用要求 10。`is_mine` 只在 `viewer_id` 等於站內評價作者時為真，其餘為假。
4. `like_count` 取 `REMARK.like_count`（通用要求 12）；`comment_count` 只算 Visible 的留言；`liked_by_me`、`bookmarked_by_me` 在 `viewer_id` 為空時為假。
5. `tags` 依字串排序。站內評價的 `content` 為內文、文章欄位為空值；站外評價相反。`course_code`、`course_name` 為評價所屬班次目前的課程。`updated_at` 為 `REMARK.updated_at`，作者修改（API-17 的 `expected_updated_at`）與標籤抽取工作（W-28）以它作為讀取當下的版本。
6. `sort`：`newest` 依 `published_at` 由新到舊；`likes` 依 `like_count` 由多到少，再依 `published_at` 由新到舊；`avg_score` 依平均分數由高到低，再依 `published_at` 由新到舊。三種最後都依 `remark_id` 由大到小。

邊界情況：課程沒有評價回傳 0 列；作者帳號已刪除；匿名評價的作者正在查看（`is_mine` 為真，`author_display` 仍為 `匿名`）；站外文章為 Broken 時照常回傳，`article_status` 讓前端標示。

測試要點：匿名評價的任何欄位都沒有作者資訊；Pending、Hidden、Deleted 不出現；`like_count` 與 `REMARK_LIKE` 列數一致；留言數不被標籤數或教師數放大；三種排序與同分時的順序；`viewer_id` 不同時布林欄位正確。

### U05 單篇評價與留言

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T2／中等 |
| 相關 BR | BR-19、BR-24、BR-32、BR-48 |
| 參數 | `remark_id bigint`、`viewer_id bigint NULL`、`viewer_is_admin boolean` |
| 回傳欄位 | U04 的全部欄位，另加 `status text`、`comments jsonb` |
| 排序與分頁 | 最多一列 |
| 效能目標 | MVP p95 < 50 ms |

要求：
1. 評價為 Published 時任何人都可讀取；不是 Published 時，只有 `viewer_id` 是站內作者本人，或 `viewer_is_admin` 為真時才回傳，否則回傳 0 列。
2. `author_display`、`is_mine` 同 U04；Admin 讀取匿名評價時 `author_display` 仍為 `匿名`。
3. `comments` 是 JSON 陣列，依 `created_at`、`comment_id` 由舊到新；`viewer_is_admin` 為假時只含 Visible 的留言，為真時另含 Hidden 的留言（供 Admin 恢復，BR-58），Deleted 一律不含。每個元素為 `{comment_id, user_display, content, status, created_at, updated_at, is_mine}`，`user_display` 為留言者 username，帳號已刪除時為 `已刪除的使用者`。沒有留言時為空陣列。
4. `published_at` 在從未公開過時為空值（U04 欄位允許空值的例外）。

測試要點：三種身分對 Published、Pending、Hidden、Deleted 的可見性；匿名；Hidden 與 Deleted 的留言不出現；留言順序。

### U06 各班次成績分布

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T2／中等 |
| 相關 BR | BR-35～BR-39 |
| 參數 | `course_code text`、`offering_id bigint NULL` |
| 回傳欄位 | `offering_id bigint`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`offering_course_name text`、`instructor_ids bigint[]`、`instructor_names text[]`、`report_id bigint`、`class_size int NULL`、`pct_a_plus`～`pct_f`（十欄，`numeric NULL`，名稱同資料字典）、`submitted_at timestamptz`、`is_latest boolean` |
| 排序與分頁 | 班次依 `academic_year` 由新到舊、`term` 由大到小、`offering_id`；同一班次內 `is_latest` 為真者在前，其餘依 `submitted_at`、`report_id` 由新到舊；不分頁 |
| 效能目標 | MVP p95 < 100 ms |

要求：
1. 每列是一份 Published 的成績資料；沒有 Published 成績的班次不回傳。
2. `is_latest`：該班次 Published 成績中 `submitted_at` 最晚者，相同時取 `report_id` 較大者，每個班次恰好一列為真（BR-39）。
3. 不合併、不加總多份成績（BR-39）。

測試要點：同班次多份時只有一份 `is_latest`；Pending 與 Rejected 不出現；`submitted_at` 相同時的判定。

### U07 我的評價、留言、投稿與狀態

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T2／中等 |
| 相關 BR | BR-06、BR-19、BR-24 |
| 參數 | `user_id bigint`、`item_type text NULL`、`limit int`、`offset int` |
| 回傳欄位 | `item_type text`、`item_id bigint`、`remark_id bigint NULL`、`course_code text`、`course_name text`、`academic_year smallint`、`term smallint`、`serial_no text`、`status text`、`is_anonymous boolean NULL`、`excerpt text NULL`、`created_at timestamptz`、`updated_at timestamptz NULL` |
| 排序與分頁 | `created_at` 由新到舊，再依 `item_type`、`item_id` 由大到小；`limit`、`offset` |
| 效能目標 | MVP p95 < 100 ms |

要求：
1. 合併三種項目：該使用者撰寫的站內評價（`item_type = remark`）、留言（`comment`）、投稿的成績（`grade`），各種狀態都要列出，`item_type` 有值時只列該種。
2. 評價：`remark_id = item_id`、`is_anonymous` 有值、`excerpt` 為內文前 100 字。留言：`remark_id` 為所屬評價、`excerpt` 為內容前 100 字、`is_anonymous` 為空值。成績：`remark_id`、`is_anonymous`、`excerpt` 為空值，`created_at` 用 `submitted_at`，`updated_at` 用 `reviewed_at`。
3. 課程與學期取該項目所屬班次（留言取其評價的班次）目前所屬的課程。

測試要點：三種項目都出現且狀態正確；其他使用者的資料不出現；`item_type` 篩選；排序。

### U08 我的收藏

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T2／簡單 |
| 相關 BR | BR-33 |
| 參數 | `user_id bigint`、`limit int`、`offset int` |
| 回傳欄位 | `bookmarked_at timestamptz`、`is_available boolean`，再接 U04 的全部欄位 |
| 排序與分頁 | `bookmarked_at` 由新到舊、`remark_id` 由大到小；`limit`、`offset` |
| 效能目標 | MVP p95 < 100 ms |

要求：
1. 回傳該使用者的所有收藏。`is_available` 表示評價目前為 Published。
2. `is_available` 為假時，除了 `remark_id` 以外的 U04 欄位都為空值（陣列欄位為空陣列、布林欄位為假），不得透露未公開評價的內容。
3. `is_available` 為真時，U04 欄位的規則與 U04 相同，`viewer_id` 即 `user_id`。

測試要點：收藏的評價被隱藏後仍列出但不含內容；匿名；排序。

## 4 T2：後臺

### B01 待審評價佇列

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T2／中等 |
| 相關 BR | BR-19、BR-22、BR-24、BR-45 |
| 參數 | `status text`、`kind text NULL`、`course_code text NULL`、`viewer_user_id bigint`、`limit int`、`offset int` |
| 回傳欄位 | U04 的全部欄位（`liked_by_me`、`bookmarked_by_me`、`is_mine` 以 `viewer_user_id` 計算），另加 `status text`、`created_at timestamptz`、`is_own boolean`、`last_log_action text NULL`、`last_log_at timestamptz NULL`、`last_log_reason text NULL` |
| 排序與分頁 | `status = Pending` 時依 `updated_at` 由舊到新（先送先審）；其他狀態依 `updated_at` 由新到舊；最後依 `remark_id`；`limit`、`offset` |
| 效能目標 | MVP p95 < 200 ms |

要求：
1. 回傳指定狀態的評價（站內與站外），`kind`、`course_code` 有值時套用。
2. `is_own`：站內評價的作者是 `viewer_user_id`（前端據此停用核准與退回）。
3. `author_display` 依通用要求 10，Admin 也看不到匿名作者。
4. `last_log_*`：該評價最近一筆管理紀錄（依 `action_at`、`log_id`），沒有時為空值。
5. `published_at` 從未公開過時為空值（U04 欄位允許空值的例外）。

測試要點：Pending 佇列順序；`is_own`；匿名；最近一筆紀錄的判定。

### B02 站外文章管理與待處理清單

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T2／中等 |
| 相關 BR | BR-25、BR-28、BR-55、BR-56、BR-57 |
| 參數 | `pending_only boolean`、`status text NULL`、`platform text NULL`、`is_multi_course boolean NULL`、`q text NULL`、`limit int`、`offset int` |
| 回傳欄位 | `article_id bigint`、`platform text`、`original_url text`、`title text`、`posted_at timestamptz NULL`、`crawled_at timestamptz`、`is_multi_course boolean`、`status text`、`review_count bigint`、`reviewed_offerings jsonb`、`is_pending boolean` |
| 排序與分頁 | `pending_only` 為真時依 `crawled_at` 由舊到新；否則由新到舊；最後依 `article_id`；`limit`、`offset` |
| 效能目標 | MVP p95 < 200 ms |

要求：
1. `review_count`：由該文章產生、狀態不是 Deleted 的站外評價數。
2. `reviewed_offerings`：上述評價對應的班次，JSON 陣列，元素為 `{offering_id, course_code, academic_year, term}`，依 `offering_id` 排序；沒有時為空陣列。
3. `is_pending`：文章狀態為 Active 或 Broken，且 `review_count = 0`（BR-56、`state_machines.md` 第 5 節）。`pending_only` 為真時只回傳待處理的文章。
4. `q` 對標題做部分比對。

測試要點：多課文章已建立部分評價時不再是待處理；評價全被刪除後回到待處理；Removed 的文章不是待處理；計數不被班次放大。

### B03 待審成績與現有資料比對

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T2／中等 |
| 相關 BR | BR-37、BR-38、BR-39、BR-47 |
| 參數 | `status text`、`course_code text NULL`、`viewer_user_id bigint`、`limit int`、`offset int` |
| 回傳欄位 | `report_id bigint`、`status text`、`offering_id bigint`、`course_code text`、`course_name text`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`offering_course_name text`、`instructor_ids bigint[]`、`instructor_names text[]`、`class_size int NULL`、`pct_a_plus`～`pct_f`（十欄）、`submitter_username text`、`is_system_submitter boolean`、`submitted_at timestamptz`、`is_own boolean`、`current_report_id bigint NULL`、`current_class_size int NULL`、`current_pct_a_plus`～`current_pct_f`（十欄）、`max_abs_diff numeric NULL`、`published_count bigint` |
| 排序與分頁 | `submitted_at` 由舊到新、`report_id`；`limit`、`offset` |
| 效能目標 | MVP p95 < 200 ms |

要求：
1. 回傳指定狀態的成績資料（預設 Pending，也可查 Published 以便下架）。
2. `current_*`：同一班次中，排除這份本身之後，依 BR-39 定義的最新一份 Published 成績；沒有時全部為空值。
3. `max_abs_diff`：十個等第中，這份與 `current` 比例差距絕對值的最大值，空白比例當作 0；沒有 `current` 時為空值。
4. `published_count`：同一班次中，排除這份本身之後的 Published 成績數。
5. `is_system_submitter`：投稿者是 `system`（BR-47）。`is_own`：投稿者是 `viewer_user_id`。Admin 自己投稿時直接公開，但投稿後才被設為 Admin 的使用者，其投稿可能仍在 Pending；前端據 `is_own` 停用核准與退回（R-13）。

測試要點：沒有現有成績；有多份 Published 時取最新一份；空白比例當 0；查 Published 時排除自己。

### B04 管理紀錄查詢

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T2／中等（R-10 之後要合併兩張紀錄表） |
| 相關 BR | BR-45、BR-58 |
| 參數 | `target_type text NULL`、`admin_id bigint NULL`、`action text NULL`、`remark_id bigint NULL`、`comment_id bigint NULL`、`course_code text NULL`、`from_time timestamptz NULL`、`to_time timestamptz NULL`、`limit int`、`offset int` |
| 回傳欄位 | `target_type text`、`log_id bigint`、`action text`、`reason text NULL`、`action_at timestamptz`、`admin_id bigint`、`admin_username text`、`remark_id bigint`、`comment_id bigint NULL`、`kind text`、`course_code text`、`course_name text` |
| 排序與分頁 | `action_at` 由新到舊，再依 `target_type`、`log_id` 由大到小；`limit`、`offset` |
| 效能目標 | MVP p95 < 200 ms |

要求：
1. 合併兩張管理紀錄表（11/12 補充修訂，R-10）：`MODERATION_LOG` 的每一列 `target_type = remark`、`comment_id` 為空值；`COMMENT_MODERATION_LOG` 的每一列 `target_type = comment`，`remark_id` 為該留言所屬的評價。`target_type` 有值時只列該種。兩張表的 `log_id` 各自編號，只在同一種 `target_type` 內唯一。
2. 各條件有值時同時套用；`remark_id` 對兩種紀錄都適用（留言的紀錄以所屬評價比對），`comment_id` 有值時只會列出留言的紀錄；`action` 依字面比對，`Hide`、`Restore` 兩種紀錄都有，需要時與 `target_type` 一起用。時間範圍包含 `from_time`、不包含 `to_time`。
3. `kind`、`course_code`、`course_name` 指該評價（留言的紀錄則為留言所屬的評價）目前所屬班次的課程。

測試要點：兩種紀錄合併後的順序（同一時間時依 `target_type`、`log_id`）；`target_type`、`comment_id`、`action` 的篩選；兩張表 `log_id` 相同時都出現且不互相覆蓋；時間邊界；整併後以新課程查得到舊紀錄。

### B05 課程整併影響範圍預覽

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T2／中等 |
| 相關 BR | BR-43、BR-45 |
| 參數 | `from_course_code text`、`into_course_code text` |
| 回傳欄位 | `offering_id bigint`、`academic_year smallint`、`term smallint`、`serial_no text`、`class_code text NULL`、`offering_course_name text`、`instructor_ids bigint[]`、`instructor_names text[]`、`internal_count bigint`、`external_count bigint`、`published_remark_count bigint`、`grade_report_count bigint`、`comment_count bigint`、`like_count bigint` |
| 排序與分頁 | `academic_year` 由新到舊、`term` 由大到小、`serial_no`；不分頁 |
| 效能目標 | MVP p95 < 200 ms |

要求：
1. 每列是來源課程目前的一個班次。`into_course_code` 只用來確認目標存在：目標不存在時回傳 0 列。來源或目標課程是否存在由 API 另以 U02 判斷（來源存在但沒有班次時本查詢也回傳 0 列）。
2. `internal_count`、`external_count`：該班次所有狀態的評價數，與整併時寫入的 `Move` 紀錄數一致（W-23）。`published_remark_count`：其中 Published 的數量。
3. `grade_report_count`：所有狀態的成績資料數。`comment_count`：這些評價的 Visible 留言數。`like_count`：這些評價的讚數加總（通用要求 12）。

測試要點：各計數不互相放大；加總與實際整併後的 `Move` 紀錄數相同；來源沒有班次時回傳 0 列。

### S01 產生 AI 摘要所需的課程資料

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T2／中等 |
| 相關 BR | BR-24、BR-40、BR-41 |
| 參數 | `course_code text NULL`、`limit int`、`max_remarks int` |
| 回傳欄位 | `course_code text`、`course_name text`、`dept_name text`、`credits smallint`、`data_as_of timestamptz`、`summary_version timestamptz NULL`、`avg_quality numeric`、`avg_coolness numeric`、`avg_sweetness numeric`、`avg_substance numeric`、`avg_score numeric`、`internal_count bigint`、`external_count bigint`、`top_tags text[]`、`recent_remarks jsonb`、`grade_summary jsonb` |
| 排序與分頁 | `course_code` 為空時：先列從未生成過的，再列已失效的（`ai_summary` 為空、時間不為空），其餘依 `ai_summary_updated_at` 由舊到新；同一組內依 `course_code`；套用 `limit` |
| 效能目標 | MVP 一批 20 門課 < 2 s |

要求：
1. `data_as_of`：這次查詢所在交易的開始時間，W-27 寫回時存為新的 `ai_summary_updated_at`。`summary_version`：讀取當下該課程的 `ai_summary_updated_at`（可為空值），W-27 以它做樂觀鎖，該欄位已改變就不寫回（T-07，11/12 裁決 P0-r3 問題 1）。兩者都必須出自同一次讀取。
2. `course_code` 有值時只回傳該課程，不論是否需要更新；該課已併入他課或已刪除時回傳 0 列。
3. `course_code` 為空時，回傳需要重新生成的最終課程，也就是符合下列任一項者：
   - 從未生成過（`ai_summary_updated_at` 為空），且至少有一份已公開評價或 Published 成績。
   - 摘要已失效（`ai_summary` 為空、`ai_summary_updated_at` 不為空），且至少有一份已公開評價或 Published 成績。摘要失效由寫入交易設定，涵蓋跨課移動評價的來源課程（W-16）、整併的目標課程（W-23）與課程、班次主檔中 S01 用到的欄位改變（W-24），這些變動沒有可比對的時間（`transactions.md` 第 5 節）。
   - 下列任一個時間晚於「`ai_summary_updated_at` 減 5 分鐘」：
     - 該課曾經公開過的評價（`published_at` 不為空，不論目前狀態）的 `published_at` 或 `updated_at`。這涵蓋新公開、作者修改已公開評價而回到待審（R3）、作者撤回（R9）、AI 標籤寫入（W-28），因為這些動作都會更新 `updated_at`（`data_dictionary.md` REMARK 註）。
     - 該課評價在 `MODERATION_LOG` 的管理紀錄的 `action_at`（`COMMENT_MODERATION_LOG` 不算，留言不進摘要），涵蓋核准、退回、隱藏、恢復、刪除、移入本課的移動、改分數與標籤、文章下架、課程整併移入的評價。移出本課的評價與只移入成績的整併由上一項「摘要已失效」涵蓋。
     - 該課成績資料的 `reviewed_at`（涵蓋審核通過、下架 G4，以及 Admin 投稿直接公開，此時 `reviewed_at` 等於 `submitted_at`），以及沒有審核者的 Published 成績（直接公開的第一份）的 `submitted_at`。
   - 減 5 分鐘的緩衝是為了涵蓋在 `data_as_of` 之前開始、之後才提交的寫入交易（它們的時間早於 `data_as_of`，但上一輪讀不到）；代價是緩衝內的變動最多讓下一輪多生成一次。
4. 分數、計數同 U01；`top_tags` 最多 10 個，規則同 U01 要求 7。符合要求 3 但已沒有任何已公開評價與 Published 成績的課程照常回傳（計數為 0、陣列為空），由 W-27 清空摘要。
5. `recent_remarks`：最多 `max_remarks` 份已公開評價，依 `published_at` 由新到舊（相同時依 `remark_id` 由大到小），元素為 `{kind, academic_year, term, quality, coolness, sweetness, substance, tags, content, article_title}`；站內有 `content`、站外有 `article_title`。**不得包含任何作者資訊**，匿名或非匿名皆同。
6. `grade_summary`：該課每個有 Published 成績的班次取最新一份（BR-39），最多 8 個班次、由新到舊（學年度、學期，相同時依 `offering_id` 由大到小），元素為 `{academic_year, term, class_size, pct}`，`pct` 為十個等第的物件，鍵名與 API 的 `pct` 相同（`a_plus`、`a`、`a_minus`……`f`）。

測試要點：`summary_version` 等於讀取當下的 `ai_summary_updated_at`；需要更新的判定（摘要已失效、新公開、R3 修改回待審、R9 撤回、標籤寫入、管理紀錄、成績審核與下架、直接公開的成績各一；5 分鐘緩衝的邊界；沒有變動的課程不回傳）；資料全部撤下的課程仍回傳；已併入的課程不回傳；`recent_remarks` 沒有作者資訊；成績只取每班次最新一份。

## 5 T3：分析

### X01 評價甜度與實際高分比例的落差

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T3／困難（P11 調校對象之一） |
| 相關 BR | BR-14、BR-36、BR-39、BR-52 |
| 參數 | `min_remarks int`、`dept_code text NULL`、`direction text`、`limit int` |
| 回傳欄位 | `course_code text`、`course_name text`、`dept_code text`、`remark_count bigint`、`avg_sweetness numeric`、`sweetness_rank_pct numeric`、`graded_offering_count bigint`、`high_grade_pct numeric`、`high_grade_rank_pct numeric`、`gap numeric` |
| 排序與分頁 | 見要求 5；套用 `limit` |
| 效能目標 | perf 中位數 < 2 s |

要求：
1. 對象是最終課程，`dept_code` 有值時只看該系所開設的課；該課已公開評價數至少 `min_remarks`，且至少一個班次有 Published 成績。沒有已公開評價的課程一律不列入（即使 `min_remarks` 為 0），因為沒有甜度可以比較。
2. 每個班次的高分比例 = 該班次最新一份 Published 成績（BR-39）的 A+、A、A- 比例相加，空白當 0。課程的 `high_grade_pct` 是這些班次高分比例的平均（每個班次同權），`graded_offering_count` 是班次數。
3. `sweetness_rank_pct`、`high_grade_rank_pct`：在符合要求 1 的所有課程中，`avg_sweetness`、`high_grade_pct` 由小到大的百分位排名：（名次 − 1）÷（課程數 − 1），同值同名次，只有一門課時為 0；四捨五入到小數第四位。排名用的 `avg_sweetness`、`high_grade_pct` 是四捨五入後的回傳值，所以回傳值相同的課程同名次。
4. `gap = sweetness_rank_pct − high_grade_rank_pct`。正值表示評價說甜、但實際高分比例相對低。
5. `direction`：`over` 只回傳 `gap > 0`，依 `gap` 由大到小；`under` 只回傳 `gap < 0`，依 `gap` 由小到大；`both` 全部回傳，依 `gap` 絕對值由大到小。最後都依 `course_code`。

測試要點：同班次多份成績只用最新一份；沒有成績的班次不計入；百分位只在篩選後的課程中計算；一門課時的排名；三種方向。

### X02 教師跨學期品質趨勢（window function）

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T3／困難（P11 調校對象） |
| 相關 BR | BR-10、BR-12、BR-14 |
| 參數 | `instructor_id bigint NULL`、`dept_code text NULL`、`min_remarks int`、`limit int` |
| 回傳欄位 | `instructor_id bigint`、`instructor_name text`、`academic_year smallint`、`term smallint`、`remark_count bigint`、`avg_quality numeric`、`prev_avg_quality numeric NULL`、`delta numeric NULL`、`moving_avg_3 numeric`、`cumulative_avg numeric` |
| 排序與分頁 | 教師依要求 5 的順序，同一教師內依 `academic_year`、`term` 由舊到新 |
| 效能目標 | perf 中位數 < 2 s；P11 以前後對照量測 |

要求：
1. 每列是一位教師在一個學期的統計：該學期由他授課（合授也算）的班次上的已公開評價數與品質分數平均。`dept_code` 指教師的主要所屬系所。
2. 只保留 `remark_count ≥ min_remarks` 的學期；以下的「前一學期」都指同一位教師保留下來的前一個學期（依學年度、再依學期排序）。
3. `prev_avg_quality`：前一學期的 `avg_quality`，沒有時為空值；`delta = avg_quality − prev_avg_quality`。
4. `moving_avg_3`：本學期與前兩個學期（不足時有幾個算幾個）`avg_quality` 的平均，各學期同權。`cumulative_avg`：從第一個保留學期到本學期所有評價的品質平均（依評價數加權）。
5. `instructor_id` 有值時只回傳該教師；否則依保留學期的評價總數由多到少、再依 `instructor_id` 選出前 `limit` 位教師，回傳他們的所有保留學期。

測試要點：合授時兩位教師都計入；學期 3（暑期）排在同學年的 2 之後；低於門檻的學期不參與前後比較；移動平均在前兩學期的處理；`limit` 作用在教師而不是列。

### X03 各系所評價覆蓋率與互動量

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T3／困難 |
| 相關 BR | BR-07、BR-31～BR-34、BR-52 |
| 參數 | `from_year smallint`、`to_year smallint`、`college_name text NULL` |
| 回傳欄位 | `dept_code text`、`dept_name text`、`college_name text`、`course_count bigint`、`covered_course_count bigint`、`coverage_ratio numeric`、`remark_count bigint`、`internal_count bigint`、`external_count bigint`、`like_count bigint`、`comment_count bigint`、`bookmark_count bigint`、`interactions_per_remark numeric NULL`、`coverage_rank bigint` |
| 排序與分頁 | `coverage_rank`、`dept_code`；不分頁 |
| 效能目標 | perf 中位數 < 3 s |

要求：
1. `course_count`：該系所開設、Active、`merged_into` 為空、且在 `from_year`～`to_year`（含兩端）至少有一個 Active 班次的課程數。為 0 的系所不回傳；`college_name` 有值時只看該學院。
2. `covered_course_count`：上述課程中，在該期間的班次上至少有一份已公開評價的課程數；`coverage_ratio` 為兩者相除，四捨五入到小數第四位。
3. `remark_count`（以及站內、站外拆分）：上述課程在該期間班次上的已公開評價數。`like_count`、`comment_count`（Visible）、`bookmark_count`：這些評價收到的互動數。
4. `interactions_per_remark` =（讚數＋留言數＋收藏數）÷ `remark_count`，評價數為 0 時為空值。
5. `coverage_rank`：依 `coverage_ratio` 由高到低排名，同值同名次，下一名跳號。

測試要點：期間外的班次不計入；各計數不互相放大（同一份評價同時有讚、留言、收藏）；同值同名次；學院篩選。

### X04 審核時效與待審積壓

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | wangLJ1015／T3／困難 |
| 相關 BR | BR-22、BR-38、BR-45 |
| 參數 | `from_time timestamptz`、`to_time timestamptz`、`bucket text` |
| 回傳欄位 | `period_start timestamptz`、`item_type text`、`decided_count bigint`、`approved_count bigint`、`approve_rate numeric NULL`、`median_latency_hours numeric NULL`、`p90_latency_hours numeric NULL`、`backlog_at_end bigint` |
| 排序與分頁 | `period_start`、`item_type`；不分頁 |
| 效能目標 | MVP 中位數 < 3 s |

要求：
1. 以台北時間（`Asia/Taipei`）把 `from_time`～`to_time` 切成 `bucket`（`day` 或 `week`，週從星期一開始）的連續區間，第一個區間從 `from_time` 所在的那一天（或那一週）的開頭起算；沒有任何審核的區間也要回傳，每個區間對 `remark`、`grade` 各一列。
2. 站內評價（`item_type = remark`）：每份評價的第一筆 `Approve` 或 `Reject` 紀錄算一次審核，落在 `action_at` 所在的區間；時效 = 該紀錄的 `action_at` − 評價的 `created_at`。作者修改後的再次審核不計入（已知限制，報告中說明）。
3. 成績（`item_type = grade`）：有 `reviewed_at` 的成績資料算一次審核，落在 `reviewed_at` 所在的區間；時效 = `reviewed_at − submitted_at`。直接公開的不計入：沒有審核者的第一份，以及審核者的 `user_id`（經 `ADMIN` 對應）等於 `submitter_id` 的 Admin 投稿（Q-04；辨識方式依 11/12 補充修訂 R-07，不以 `reviewed_at = submitted_at` 判斷）。R-13 禁止 Admin 核准或退回自己的投稿，所以審核（G2、G3）的審核者一定不是投稿者，這個條件不會誤把真正的審核排除。已知限制：下架（G4）會覆寫 `reviewer_id`、`reviewed_at`，所以被其他 Admin 下架的成績一律算成一次審核，原本直接公開的也無法再辨識；Admin 下架自己投稿的成績時，仍會被辨識為直接公開。
4. `approved_count`：評價為 `Approve`、成績為審核後 Published。`approve_rate` = `approved_count ÷ decided_count`，四捨五入到小數第四位，沒有審核時為空值。
5. `median_latency_hours`、`p90_latency_hours`：區間內時效的中位數與第 90 百分位（連續內插），以小時表示，四捨五入到小數第二位。
6. `backlog_at_end`：區間結束時仍待審的數量。評價：`created_at` 早於區間結束，且第一筆審核紀錄晚於區間結束或不存在（不存在時排除目前為 Deleted 的）。成績：`submitted_at` 早於區間結束、不是直接公開的（定義同要求 3），且 `reviewed_at` 晚於區間結束或為空值。已知限制：同要求 3，原本直接公開、後來被下架的成績，會在「送出到下架」期間被算成待審（實際上當時是公開的）；schema 沒有記錄下架前的狀態，報告中說明。

測試要點：跨日界線的台北時間；沒有審核的區間；第一筆審核的判定；直接公開的成績（第一份與 Admin 投稿）不計入；積壓在區間邊界的計算。

### X05 標籤共現與分數關聯

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | MC-Chiang-777／T3／困難 |
| 相關 BR | BR-16、BR-17 |
| 參數 | `min_pair_count int`、`kind text NULL`、`limit int` |
| 回傳欄位 | `tag_a text`、`tag_b text`、`pair_count bigint`、`tag_a_count bigint`、`tag_b_count bigint`、`lift numeric`、`avg_score_with_pair numeric`、`avg_score_overall numeric`、`score_diff numeric` |
| 排序與分頁 | `lift` 由大到小、`pair_count` 由多到少、`tag_a`、`tag_b`；套用 `limit` |
| 效能目標 | perf 中位數 < 3 s |

要求：
1. 母體 N：至少有一個標籤的已公開評價（`kind` 有值時只看該種）。
2. `tag_a_count`、`tag_b_count`：母體中帶有該標籤的評價數；`pair_count`：同時帶有兩個標籤的評價數。每一對只出現一次，`tag_a` 依位元組順序（C collation）小於 `tag_b`。
3. `lift` = `pair_count × N ÷ (tag_a_count × tag_b_count)`，四捨五入到小數第四位。
4. `avg_score_with_pair`：同時帶有兩個標籤的評價的平均分數；`avg_score_overall`：母體的平均分數；`score_diff` 為兩者相減。
5. 只回傳 `pair_count ≥ min_pair_count` 的組合。

測試要點：每對只出現一次；lift 與 Python 計算一致；沒有標籤的評價不在母體；`kind` 篩選同時影響母體與計數。

### N01 〔MongoDB〕零結果搜尋詞排行

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T3／困難 |
| 資料來源 | MongoDB 集合 `search_events`（`nosql_spec.md`） |
| 相關 BR | BR-01（訪客也會被記錄） |
| 參數 | `since date`、`until date`、`min_count int`、`limit int`（MongoDB 的 `date` 即 BSON Date） |
| 回傳欄位 | `q_norm string`、`zero_result_count int`、`search_count int`、`zero_ratio double`、`distinct_visitors int`、`last_searched_at date`、`last_result_count int` |
| 排序與分頁 | `distinct_visitors` 由多到少、`zero_result_count` 由多到少、`q_norm`；套用 `limit` |
| 效能目標 | 50 萬筆行為資料下中位數 < 1 s |

要求：
1. 只看 `ts` 在 `since`（含）到 `until`（不含）之間、`q_norm` 不為空字串的搜尋事件。
2. 依 `q_norm` 分組：`search_count` 為總次數；`zero_result_count` 為 `result_count = 0` 的次數；`distinct_visitors` 為零結果搜尋中不同 `visitor_id` 的數量；`last_searched_at`、`last_result_count` 取該詞最近一次搜尋。
3. 只保留 `zero_result_count ≥ min_count` 且 `last_result_count = 0`（最近一次仍查不到）的詞。
4. `zero_ratio` = `zero_result_count ÷ search_count`，四捨五入到小數第四位。
5. 必須以 MongoDB 的 aggregation 在資料庫端完成，不得把事件全部讀回 Python 再計算。查詢檔的格式由 P3 定義，要能標出組員撰寫的範圍並以具名參數代入。

測試要點：時間邊界；最近一次有結果的詞被排除；不同訪客的計數；空字串被排除。

### N02 〔MongoDB＋SQL〕高瀏覽但評價少的課程

| 項目 | 內容 |
|---|---|
| 負責人／批次／難度 | SuperYoruko／T3／困難 |
| 資料來源 | MongoDB 集合 `course_view_events`，加上 PostgreSQL |
| 相關 BR | BR-43、BR-50、BR-52 |
| 參數 | MongoDB 部分：`since date`、`until date`、`top_n int`。SQL 部分：`course_codes text[]`、`view_counts bigint[]`、`visitor_counts bigint[]`、`max_remarks int`、`recent_since timestamptz`、`limit int` |
| 回傳欄位 | MongoDB 部分：`course_code string`、`view_count int`、`distinct_visitors int`。SQL 部分：`course_code text`、`course_name text`、`dept_name text`、`distinct_visitors bigint`、`view_count bigint`、`published_remark_count bigint`、`recent_remark_count bigint`、`visitors_per_remark numeric NULL`、`rank bigint` |
| 排序與分頁 | MongoDB 部分：`distinct_visitors` 由多到少、`course_code`，取前 `top_n`。SQL 部分：`distinct_visitors` 由多到少、`published_remark_count` 由少到多、`course_code`；套用 `limit` |
| 效能目標 | MongoDB 部分 < 1 s；SQL 部分 MVP < 300 ms |

要求：
1. MongoDB 部分：`ts` 在 `since`（含）到 `until`（不含）之間，依 `course_code` 分組，計算瀏覽次數與不同 `visitor_id` 數。規則同 N01 要求 5。
2. API 把 MongoDB 部分的結果依原順序拆成三個等長陣列，交給 SQL 部分。
3. SQL 部分：把每個 `course_code` 對應到最終課程（整併前記錄的瀏覽仍算在新課程上）；對應到同一門最終課程的多個課號，`view_count` 與 `distinct_visitors` 相加（不同課號的訪客可能重複，報告中說明這是上限估計）。不存在於 `COURSE` 的課號，以及最終課程已刪除的課號都忽略。
4. `published_remark_count`：最終課程的已公開評價數；`recent_remark_count`：其中 `published_at ≥ recent_since` 的數量。只回傳 `published_remark_count ≤ max_remarks` 的課程。
5. `visitors_per_remark` = `distinct_visitors ÷ published_remark_count`，評價數為 0 時為空值。`rank` 為依排序的名次（從 1 開始、不並列）。

測試要點：舊課號的瀏覽併到新課程；不存在的課號被忽略；評價數為 0 的課程；陣列長度不一致時由 API 擋下（422）。

## 6 課程報告用的功能清單

課程要求報告列出至少 10 個功能對應的 SQL／NoSQL 指令：至少 5 個一般使用者或業務經營者的操作、至少 5 個分析功能，其中至少 1 個用到 NoSQL（`docs/course/DB115-1_project.pdf`）。以下為預定清單；寫入指令由 agent 撰寫（`transactions.md`），查詢由組員撰寫。

### 6.1 一般使用者與業務經營者的操作（7 個）

| 編號 | 功能 | 使用者 | 查詢 | 寫入 | 併行情境 |
|---|---|---|---|---|---|
| F-01 | 依多條件與分數搜尋課程，舊課名導向新課程 | 訪客 | U01 | —（MongoDB 寫入搜尋事件） | |
| F-02 | 瀏覽課程頁的評價列表並按讚 | 訪客、註冊使用者 | U02、U04 | W-07 | T-01 |
| F-03 | 發表與修改站內評價，在我的頁面查看審核狀態 | 註冊使用者 | U07 | W-04、W-05 | T-04 |
| F-04 | 投稿歷年成績，查看各班次成績分布 | 註冊使用者 | U06 | W-12 | T-03 |
| F-05 | 審核站內評價 | Admin | B01 | W-14 | T-02、T-06 |
| F-06 | 審核成績並與現有資料比對 | Admin | B03 | W-22 | T-02 |
| F-07 | 預覽並執行課程整併 | Admin | B05 | W-23 | T-05 |

### 6.2 分析功能（7 個，其中 2 個用到 MongoDB）

| 編號 | 功能 | 查詢 | 資料庫 |
|---|---|---|---|
| F-08 | 評價甜度與實際高分比例的落差 | X01 | PostgreSQL |
| F-09 | 教師跨學期品質趨勢 | X02 | PostgreSQL |
| F-10 | 各系所評價覆蓋率與互動量 | X03 | PostgreSQL |
| F-11 | 審核時效與待審積壓 | X04 | PostgreSQL |
| F-12 | 標籤共現與分數關聯 | X05 | PostgreSQL |
| F-13 | 零結果搜尋詞排行 | N01 | MongoDB |
| F-14 | 高瀏覽但評價少的課程 | N02 | MongoDB＋PostgreSQL |

效能分析（報告「最複雜、需要最長執行時間的指令」）以 P11 的調校對象為主：X02、U01、U04 或 X01。
