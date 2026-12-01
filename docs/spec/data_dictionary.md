# Data Dictionary

> 來源：期末專案計畫書 2.3 節（原 17 張資料表），2026-11-11 依開發藍圖 3.0 節修訂，2026-11-12 依 3.0.1 節的 P0 裁決與 3.0.2 節的 P0 補充修訂（R-01～R-10）修訂，2026-11-16 依 3.0.4 節的 P4 剖析裁決修訂。目前共 19 張表（R-10 新增 `COMMENT_MODERATION_LOG`，3.0.4 新增 `COURSE_TERM`）。實作時以本檔為準；若要改欄位，請先經 wangLJ1015 同意（AGENTS.md H-07），並同步更新 ERD 與本檔。
> 11/11 的 schema 變更只有：`MODERATION_LOG.action` 值域（G-02、G-03）、`COURSE.ai_summary_updated_at`（G-13）、`USER` 表名改為 `app_user` 與型態約定（G-16）。G-01、G-10、G-12 以 trigger 實作，不新增欄位，寫在對應表下方。
> 11/12 的 schema 變更只有：`GRADE_REPORT` 比例加總的 `CHECK`（Q-05）、`REMARK.like_count`（檢查 10）。Q-09 的 `MODERATION_LOG.comment_id` 與 Q-10 的兩項約束已由 R-10 撤銷並取代（見下一行）。
> 11/12 補充修訂的 schema 變更只有：`DEPARTMENT`、`INSTRUCTOR`、`COURSE`、`COURSE_OFFERING` 新增 `status`（R-01）；新增 `COMMENT_MODERATION_LOG`，`MODERATION_LOG` 拿掉 `comment_id` 與值域 `HideComment`、`RestoreComment`，撤銷 Q-10 的留言動作 `CHECK`、複合外鍵與 `COMMENT` 的 (`comment_id`, `remark_id`) Unique（R-10，取代 R-02 與 Q-10）。
> 11/16 的 schema 變更只有（藍圖 3.0.4 節，P4 資料剖析後裁決）：新增 `COURSE_TERM`，當期課名從 `COURSE_OFFERING.offering_course_name` 移到 `COURSE_TERM.course_name`（R-06 成立後拆表）；`COURSE_OFFERING` 的外鍵改為 (`course_code`, `academic_year`, `term`) 參照 `COURSE_TERM`，並新增 (`course_code`, `academic_year`, `term`, `class_code`) 組合唯一（NULLS NOT DISTINCT）；`COURSE.credits` 值域改為 ≥ 0；`COURSE_OFFERING.schedule_text` 放寬為 varchar(100)。
> 鍵的選擇、正規式分析、跨表的衍生資料與每個可為空欄位的理由，見 [`design_rationale.md`](design_rationale.md)。

## Relational schema（底線＝主鍵，→ 為外部鍵參照）

- **USER**（表名 `app_user`）(<u>user_id</u>, username, email, password_hash, account_status, created_at)
- **ADMIN**(<u>admin_id</u>, user_id → USER)
- **DEPARTMENT**(<u>dept_code</u>, dept_name, college_name, status)
- **INSTRUCTOR**(<u>instructor_id</u>, instructor_name, dept_code → DEPARTMENT, status)
- **COURSE**(<u>course_code</u>, course_identifier, course_name, credits, dept_code → DEPARTMENT, merged_into → COURSE, ai_summary, ai_summary_updated_at, status)
- **COURSE_TERM**(<u>course_code</u> → COURSE, <u>academic_year</u>, <u>term</u>, course_name)
- **COURSE_OFFERING**(<u>offering_id</u>, (course_code, academic_year, term) → COURSE_TERM, serial_no, class_code, schedule_text, location_text, status)
- **OFFERING_INSTRUCTOR**(<u>offering_id</u> → COURSE_OFFERING, <u>instructor_id</u> → INSTRUCTOR)
- **REMARK**(<u>remark_id</u>, offering_id → COURSE_OFFERING, quality_score, coolness_score, sweetness_score, substance_score, score_source, status, like_count, created_at, updated_at, published_at)
- **REMARK_TAG**(<u>remark_id</u> → REMARK, <u>tag</u>)
- **INTERNAL_REVIEW**(<u>remark_id</u> → REMARK, author_id → USER, content, is_anonymous)
- **EXTERNAL_ARTICLE**(<u>article_id</u>, platform, original_url, title, posted_at, crawled_at, is_multi_course, status)
- **EXTERNAL_REVIEW**(<u>remark_id</u> → REMARK, article_id → EXTERNAL_ARTICLE)
- **COMMENT**(<u>comment_id</u>, remark_id → REMARK, user_id → USER, content, status, created_at, updated_at)
- **BOOKMARK**(<u>user_id</u> → USER, <u>remark_id</u> → REMARK, created_at)
- **REMARK_LIKE**(<u>user_id</u> → USER, <u>remark_id</u> → REMARK, created_at)
- **MODERATION_LOG**(<u>log_id</u>, remark_id → REMARK, admin_id → ADMIN, action, reason, action_at)
- **COMMENT_MODERATION_LOG**(<u>log_id</u>, comment_id → COMMENT, admin_id → ADMIN, action, reason, action_at)
- **GRADE_REPORT**(<u>report_id</u>, class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b, pct_b_minus, pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id → COURSE_OFFERING, submitter_id → USER, reviewer_id → ADMIN, status, submitted_at, reviewed_at)

## 共通約定

- **軟刪除（11/11 改，G-04；11/12 補充修訂，R-01）**：主檔以狀態欄位軟刪除：`DEPARTMENT`、`INSTRUCTOR`、`COURSE` 的 `status` 為 {Active, Deleted}，`COURSE_OFFERING` 的 `status` 為 {Active, Cancelled}（停開）。評價（`REMARK.status`）、留言（`COMMENT.status`）、站外文章（`EXTERNAL_ARTICLE.status`）、成績資料（`GRADE_REPORT.status`）與帳號（`app_user.account_status`）也以狀態欄位處理刪除。這些表都不執行 `DELETE`（BR-44、BR-49）。`COURSE_TERM` 沒有狀態欄位，也不刪列：班次停開或改學期後，原本的課程學期列照常保留（11/16，3.0.4）。`MODERATION_LOG`、`COMMENT_MODERATION_LOG` 只新增、不修改也不刪除。政策與理由見 `design_rationale.md` 第 3 節。
- **允許 `DELETE` 的表**：只有取消收藏（`BOOKMARK`）、取消按讚（`REMARK_LIKE`）、覆寫標籤（`REMARK_TAG`）與修改授課教師（`OFFERING_INSTRUCTOR`）會刪列；這些列只表示目前的關係，離開所屬的資料就沒有意義。按讚與收藏的歷史另寫入 MongoDB 的行為紀錄（R-03，`nosql_spec.md` 2.3）。
- **Cascade 核准名單**：`ADMIN.user_id`、`OFFERING_INSTRUCTOR.offering_id`、`REMARK_TAG.remark_id`、`INTERNAL_REVIEW.remark_id`、`EXTERNAL_REVIEW.remark_id`、`BOOKMARK` 與 `REMARK_LIKE` 的兩個外鍵。其餘外鍵的 On Delete 一律為 Restrict 或 Set Null（以各表下方為準）。On Update 一律 Cascade。
- Referential triggers 寫在每張表下方，格式為 On Delete / On Update。
- `Unique*` 表示與同表其他標 `*` 的欄位組合唯一。
- **跨表的衍生資料冗餘（11/12 新增，檢查 10；R-10 改寫）**：`REMARK.like_count` 是 `REMARK_LIKE` 筆數的冗餘副本，用來讓評價列表依讚數排序時不必即時計數。兩者只能在同一交易一起改（`transactions.md` T-01）；批次匯入按讚（P4 的合成資料、P11 的 `perf` branch）後必須重算 `like_count`。`COURSE.ai_summary` 也是由其他表衍生的資料。兩者都是跨表的冗餘，不違反單表的正規式；每張表都達到 BCNF 與 4NF（R-06 在 P4 剖析後以拆出 `COURSE_TERM` 處理，3.0.4），分析與取捨見 `design_rationale.md` 第 5、6 節，報告的正規化分析需說明。

### 實作約定（11/11 新增，G-16）

| 項目 | 約定 |
|---|---|
| 表名與欄位名 | snake_case 小寫。表名即本檔標題的小寫，例如 `course_offering`、`remark_like`；唯一例外是 `USER` 改為 `app_user`（PostgreSQL 保留字）。`COMMENT` 不是保留字，表名維持 `comment`。 |
| 時間 | 本檔所有時間欄位一律 `timestamptz`（原計畫書的 `datetime`）。 |
| 值域 | Domain 欄的列舉與範圍一律以具名 `CHECK` 約束實作，不用 PostgreSQL `ENUM` 型態。 |
| 代理鍵 | `user_id`、`admin_id`、`instructor_id`、`offering_id`、`remark_id`（只在 `REMARK`）、`article_id`、`comment_id`、`log_id`（`MODERATION_LOG` 與 `COMMENT_MODERATION_LOG` 各自獨立編號）、`report_id` 使用 `bigint GENERATED BY DEFAULT AS IDENTITY`。子類別的 `remark_id` 不自動產生，取自父類別。 |
| decimal | 本檔的 `decimal(p,s)` 即 PostgreSQL 的 `numeric(p,s)`。 |
| 索引 | 主鍵、`Unique` 與 P2 的外鍵基本索引由 migration 建立；效能用的索引在 P11 依量測另外加，記在 `docs/report/performance.md`。 |
| 種子資料 | P2 的種子至少包含 `system` 使用者（BR-47，見 USER 下方）與兩位 Admin（Admin 不能審自己的評價）。 |

## USER（表名 `app_user`）

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK | Not Null |  |
| `username` | 使用者名稱 | varchar(30) |  | Not Null, Unique |  |
| `email` | 電子郵件 | varchar(100) |  | Not Null, Unique |  |
| `password_hash` | 密碼雜湊值 | varchar(255) |  | Not Null |  |
| `account_status` | 帳號狀態 | varchar(10) |  | Not Null | {Active, Suspended, Deleted} |
| `created_at` | 註冊時間 | timestamptz |  | Not Null |  |

> 註：
> - 帳號刪除後 `username`、`email` 仍佔用唯一值，不釋出（BR-48，G-11）。`email` 一律以小寫儲存，唯一性因此不分大小寫。
> - `system` 使用者（BR-47，G-06）：`username` 為 `system`，`password_hash` 存一個不可能由任何密碼雜湊得到的固定值，`account_status` 為 `Suspended`；登入 API 另外拒絕這個帳號。它只作為成績匯入的 `submitter_id`。

## ADMIN

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `admin_id` | 業務經營者代號 | bigint | PK | Not Null |  |
| `user_id` | 對應的使用者代號 | bigint | FK: app_user | Not Null, Unique |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | app_user | Cascade | Cascade |

> 註：本期不提供解除 Admin（BR-46，G-05）。`MODERATION_LOG`、`COMMENT_MODERATION_LOG` 與 `GRADE_REPORT` 以 Restrict 參照本表，因此有紀錄的 Admin 列本來就刪不掉；`app_user` 也不做硬刪除，所以這裡的 Cascade 實際上不會被觸發。

## DEPARTMENT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `dept_code` | 系所代碼 | varchar(10) | PK | Not Null |  |
| `dept_name` | 系所名稱 | varchar(50) |  | Not Null, Unique |  |
| `college_name` | 所屬學院 | varchar(50) |  | Not Null |  |
| `status` | 系所狀態 | varchar(10) |  | Not Null | {Active, Deleted} |

> 註（11/12 新增，R-01）：`Deleted` 表示誤建或已不使用的系所，不出現在公開頁面。刪除與恢復的條件見 `state_machines.md` 第 7 節。

## INSTRUCTOR

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `instructor_id` | 教師代號 | bigint | PK | Not Null |  |
| `instructor_name` | 教師姓名 | varchar(50) |  | Not Null |  |
| `dept_code` | 所屬系所 | varchar(10) | FK: DEPARTMENT |  |  |
| `status` | 教師狀態 | varchar(10) |  | Not Null | {Active, Deleted} |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `dept_code` | DEPARTMENT | Set Null | Cascade |

> 註（11/12 新增，R-01）：`Deleted` 表示誤建或重複建立的教師；只有沒有參與任何班次的教師可以刪除（`state_machines.md` 第 7 節）。

## COURSE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `course_code` | 課號 | varchar(10) | PK | Not Null |  |
| `course_identifier` | 課程識別碼 | varchar(12) |  | Not Null, Unique |  |
| `course_name` | 目前課名 | varchar(100) |  | Not Null |  |
| `credits` | 學分數 | smallint |  | Not Null | ≥ 0 |
| `dept_code` | 開設系所 | varchar(10) | FK: DEPARTMENT | Not Null |  |
| `merged_into` | 併入的新課程 | varchar(10) | FK: COURSE | ≠ course_code |  |
| `ai_summary` | AI 摘要內容 | text |  |  |  |
| `ai_summary_updated_at` | 摘要依據的資料時間 | timestamptz |  |  |  |
| `status` | 課程狀態 | varchar(10) |  | Not Null | {Active, Deleted} |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `dept_code` | DEPARTMENT | Restrict | Cascade |
| `merged_into` | COURSE | Restrict | Cascade |

> 註：
> - `course_name`（12/1 補記，藍圖 3.0.11 P4-33）：目前課名，等於該課最新學期（`academic_year`、`term` 最大）的 `COURSE_TERM.course_name`；沒有任何 `COURSE_TERM` 時為建立時的課名。這是跨表的刻意冗餘（`design_rationale.md` 第 6 節），由寫入交易同步（`transactions.md` W-24）。
> - `credits`（11/16 改，3.0.4）：學校有 0 學分的課（例如全民國防教育軍事訓練、進階英語），值域由 ≥ 1 改為 ≥ 0。
> - `ai_summary_updated_at`（11/11 新增，G-13）：產生這份摘要時讀取資料的時間點，不是寫入時間。從未生成過摘要時為空；課程已沒有任何公開資料時，批次把 `ai_summary` 清為空值，但這一欄仍記錄當次的時間。寫入交易讓摘要失效時，`ai_summary` 設為空值、這一欄設為 `clock_timestamp()`（`transactions.md` 第 5 節）。這一欄同時是摘要的樂觀鎖版本：批次寫回時要求它仍等於讀取當下的值，所以只有讀取之後另一個摘要工作的寫回，或一次摘要失效，會讓那次寫回被拒絕；一般的資料寫入（例如新評價公開）不改變這一欄，由 S01 要求 3 的時間比對在下一輪偵測（BR-41、`transactions.md` T-07，11/12 裁決）。
> - `status`（11/12 新增，R-01）：`Deleted` 表示誤建的課程，只有沒有任何班次、沒有併入他課、也沒有其他課程併入的課程可以刪除（`state_machines.md` 第 7 節）。停開的課程不是 `Deleted`：曾經開過的課程一直保留課程頁（BR-51）。
> - **Trigger：併入不可成環（11/11 新增，G-12）**。在 `COURSE` 新增或修改 `merged_into` 時，沿 `merged_into` 鏈往下走，若會回到這一列的 `course_code` 就拒絕（以自訂 SQLSTATE 回報，`transactions.md` 對應為 HTTP 409 `merge_cycle`）。併行的整併由 W-23 的交易層級 advisory lock 依序執行，避免兩個交易同時通過檢查。鏈可以多層；查詢端用遞迴跟隨到最末端（U02、U01）。

## COURSE_TERM

（11/16 新增，藍圖 3.0.4 節）一門課在某一學期的當期課名。

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `course_code` | 課號 | varchar(10) | PK, FK: COURSE | Not Null |  |
| `academic_year` | 學年度 | smallint | PK | Not Null |  |
| `term` | 學期 | smallint | PK | Not Null | {1, 2, 3} |
| `course_name` | 當期課名 | varchar(100) |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `course_code` | COURSE | Restrict | Cascade |

> 註：
> - 由來（R-06）：P4 剖析 115-1 的 6,272 個課號，(`course_code`, `academic_year`, `term`) → 當期課名沒有任何反例，當期課名若留在 `COURSE_OFFERING` 會違反 2NF。拆成本表後，同課同學期的各班共用一個當期課名（BR-09）。
> - 新增時機：ETL 匯入或 Admin 新增班次（API-55）時，若該課該學期還沒有列就同時新增；修改班次的當期課名（API-56）改的是本表的列，套用到同課同學期的所有班次（`transactions.md` W-24）。
> - 課程整併（W-23）把來源課程的列改為目標課號，班次經由外鍵的 On Update Cascade 一起改掛；兩門課在同一學期都有列時整併回 409 `term_conflict`（BR-43）。
> - 本表沒有狀態欄位，也不刪列（共通約定的軟刪除）。

## COURSE_OFFERING

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `offering_id` | 開課班次代號 | bigint | PK | Not Null |  |
| `course_code` | 課號 | varchar(10) | FK: COURSE_TERM | Not Null, Unique** |  |
| `academic_year` | 學年度 | smallint | FK: COURSE_TERM | Not Null, Unique*, Unique** |  |
| `term` | 學期 | smallint | FK: COURSE_TERM | Not Null, Unique*, Unique** | {1, 2, 3} |
| `serial_no` | 流水號 | varchar(10) |  | Not Null, Unique* |  |
| `class_code` | 分班代碼 | varchar(10) |  | Unique** |  |
| `schedule_text` | 上課時間 | varchar(100) |  |  |  |
| `location_text` | 上課地點 | varchar(50) |  |  |  |
| `status` | 班次狀態 | varchar(10) |  | Not Null | {Active, Cancelled} |

| FK | References | On Delete | On Update |
|---|---|---|---|
| (`course_code`, `academic_year`, `term`) | COURSE_TERM | Restrict | Cascade |

> 註 \*：(`academic_year`, `term`, `serial_no`) 組合唯一；term 的 1、2、3 分別為上、下學期與暑期。
> 註 \*\*（11/16 新增，3.0.4）：(`course_code`, `academic_year`, `term`, `class_code`) 組合唯一，以 `UNIQUE NULLS NOT DISTINCT` 實作：單班課程沒有分班代碼，同一門課同一學期最多一個這樣的班次。P4 剖析 115-1 的 12,024 個班次沒有反例。
> 註（11/16，3.0.4）：當期課名移到 `COURSE_TERM.course_name`；查詢回傳的 `offering_course_name` 欄位改由它取得（`query_catalog.md`）。`course_code` 不再單獨參照 `COURSE`，由 `COURSE_TERM` 的外鍵間接保證課程存在。
> 「至少一位授課教師」（BR-10，G-04）在建立與修改班次的交易中檢查，不以 schema 約束實作。
> 註（11/12 新增，R-01）：`Cancelled` 表示停開的班次。它仍出現在歷年班次並標示「已停開」，原有的評價與成績照常顯示；但不能再在這個班次上發表評價、建立站外評價、投稿成績或移入評價（BR-59）。

## OFFERING_INSTRUCTOR

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `offering_id` | 開課班次代號 | bigint | PK, FK: COURSE_OFFERING | Not Null |  |
| `instructor_id` | 教師代號 | bigint | PK, FK: INSTRUCTOR | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `offering_id` | COURSE_OFFERING | Cascade | Cascade |
| `instructor_id` | INSTRUCTOR | Restrict | Cascade |

## REMARK

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `remark_id` | 評價代號 | bigint | PK | Not Null |  |
| `offering_id` | 評論的開課班次 | bigint | FK: COURSE_OFFERING | Not Null |  |
| `quality_score` | 品質分數 | smallint |  | Not Null | 1–5 |
| `coolness_score` | 涼度分數 | smallint |  | Not Null | 1–5 |
| `sweetness_score` | 甜度分數 | smallint |  | Not Null | 1–5 |
| `substance_score` | 扎實度分數 | smallint |  | Not Null | 1–5 |
| `score_source` | 分數來源 | varchar(10) |  | Not Null | {User, AI, Admin} |
| `status` | 評價狀態 | varchar(10) |  | Not Null | {Pending, Published, Rejected, Hidden, Deleted} |
| `like_count` | 讚數 | int |  | Not Null | ≥ 0 |
| `created_at` | 建立時間 | timestamptz |  | Not Null |  |
| `updated_at` | 最後修改時間 | timestamptz |  | Not Null |  |
| `published_at` | 公開時間 | timestamptz |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `offering_id` | COURSE_OFFERING | Restrict | Cascade |

> 註：
> - `coolness_score` 越高表示負擔越輕（BR-15）。
> - `like_count`（11/12 新增，檢查 10）：等於該評價在 `REMARK_LIKE` 的列數。建立評價時為 0；只由按讚與取消的交易增減（T-01），改變它不更新 `updated_at`。
> - `updated_at`：內容（分數、內文、匿名設定、所屬班次、標籤，包括背景工作寫入 AI 抽取的標籤）最後一次變更的時間，以及作者撤回（`state_machines.md` R9）的時間；同時作為樂觀鎖的版本（`transactions.md` T-04）。Admin 只改狀態（核准、退回、隱藏、恢復、刪除）時不更新此欄，這些動作的時間記在 `MODERATION_LOG`。建立時等於 `created_at`。AI 摘要批次以此欄與 `MODERATION_LOG.action_at` 判斷課程資料是否有變動（`query_catalog.md` S01 要求 3）。
> - `published_at`：最近一次因核准（站內）或建立（站外）而公開的時間；從未公開過為空。作者修改已公開的評價回到 `Pending` 時保留原值，重新核准時更新；從 `Hidden` 恢復時不更新。
> - **Trigger：互斥且完全特化（11/11 新增，G-01）**。以 `DEFERRABLE INITIALLY DEFERRED` 的 constraint trigger 實作，在交易提交時檢查：每一列 `REMARK` 在 `INTERNAL_REVIEW` 與 `EXTERNAL_REVIEW` 中恰好有一列。觸發時機包括新增 `REMARK`、新增子類別列，以及子類別列的 `remark_id` 被修改或刪除。違反時整筆交易失敗。

## REMARK_TAG

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `tag` | 標籤 | varchar(30) | PK | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Cascade | Cascade |

## INTERNAL_REVIEW

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `author_id` | 作者代號 | bigint | FK: app_user | Not Null |  |
| `content` | 評價內文 | text |  | Not Null |  |
| `is_anonymous` | 是否匿名 | boolean |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Cascade | Cascade |
| `author_id` | app_user | Restrict | Cascade |

## EXTERNAL_ARTICLE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `article_id` | 文章代號 | bigint | PK | Not Null |  |
| `platform` | 來源平台 | varchar(20) |  | Not Null | {PTT, Dcard} |
| `original_url` | 原文網址（標準化後） | varchar(500) |  | Not Null, Unique |  |
| `title` | 文章標題 | varchar(200) |  | Not Null |  |
| `posted_at` | 原文發文時間 | timestamptz |  |  |  |
| `crawled_at` | 收錄時間 | timestamptz |  | Not Null |  |
| `is_multi_course` | 是否提及多門課 | boolean |  | Not Null |  |
| `status` | 連結狀態 | varchar(10) |  | Not Null | {Active, Broken, Removed} |

> 註：**網址標準化規則（11/11 新增，G-10）**。`original_url` 只存標準化後的網址，所有寫入（爬蟲與後臺）都先套用同一個函式，再依 Unique 判斷是否已收錄：
>
> 1. 去掉前後空白；scheme 一律改為 `https`；主機名稱轉小寫。
> 2. 去掉 query string（`?` 之後）與 fragment（`#` 之後），去掉路徑結尾的 `/`。
> 3. PTT：主機一律為 `www.ptt.cc`（`ptt.cc` 補上 `www.`），路徑保留 `/bbs/<看板>/<文章代號>.html`，看板名稱與文章代號維持原大小寫。
> 4. Dcard：主機一律為 `www.dcard.tw`（`dcard.tw`、`m.dcard.tw` 都改成 `www.dcard.tw`），路徑保留 `/f/<看板>/p/<文章編號>`，看板名稱轉小寫；路徑中文章編號之後的 slug 去掉。
> 5. 不符合上述兩種格式的網址拒絕收錄（後臺回 422）。
>
> 標準化函式放在後端共用模組，P4 的爬蟲與 P5 的 API 使用同一份，並以單元測試涵蓋每條規則。

## EXTERNAL_REVIEW

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `article_id` | 文章代號 | bigint | FK: EXTERNAL_ARTICLE | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Cascade | Cascade |
| `article_id` | EXTERNAL_ARTICLE | Restrict | Cascade |

> 註：**Trigger：同文章同班次唯一（11/11 新增，G-10）**。這個唯一性跨 `EXTERNAL_REVIEW.article_id` 與 `REMARK.offering_id` 兩張表，因此以 trigger 檢查：同一個 `article_id` 下、`status` 不是 `Deleted` 的站外評價，`offering_id` 不得重複（BR-54）。觸發時機為新增或修改 `EXTERNAL_REVIEW`，以及修改站外評價的 `REMARK.offering_id`（移動評價 BR-42）。只改 `REMARK.status` 不需檢查，因為 `Deleted` 是終止狀態，不會再回到其他狀態（`state_machines.md`）。在 `READ COMMITTED` 下兩個交易可能同時通過檢查，因此 trigger 檢查前先鎖定該 `EXTERNAL_ARTICLE` 列（`FOR UPDATE`），讓同一篇文章的寫入依序進行。違反時以 `unique_violation` 回報，錯誤碼對應為 HTTP 409。

## COMMENT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `comment_id` | 留言代號 | bigint | PK | Not Null |  |
| `remark_id` | 評價代號 | bigint | FK: REMARK | Not Null |  |
| `user_id` | 留言者代號 | bigint | FK: app_user | Not Null |  |
| `content` | 留言內容 | varchar(1000) |  | Not Null |  |
| `status` | 留言狀態 | varchar(10) |  | Not Null | {Visible, Hidden, Deleted} |
| `created_at` | 留言時間 | timestamptz |  | Not Null |  |
| `updated_at` | 最後修改時間 | timestamptz |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Restrict | Cascade |
| `user_id` | app_user | Restrict | Cascade |

> 註：Q-10 曾在本表加 (`comment_id`, `remark_id`) Unique 作為複合外鍵的參照目標，已由 R-10 撤銷。留言的管理紀錄見 `COMMENT_MODERATION_LOG`。

## BOOKMARK

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK, FK: app_user | Not Null |  |
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `created_at` | 收藏時間 | timestamptz |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | app_user | Cascade | Cascade |
| `remark_id` | REMARK | Cascade | Cascade |

## REMARK_LIKE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK, FK: app_user | Not Null |  |
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `created_at` | 按讚時間 | timestamptz |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | app_user | Cascade | Cascade |
| `remark_id` | REMARK | Cascade | Cascade |

## MODERATION_LOG

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `log_id` | 紀錄代號 | bigint | PK | Not Null |  |
| `remark_id` | 評價代號 | bigint | FK: REMARK | Not Null |  |
| `admin_id` | 業務經營者代號 | bigint | FK: ADMIN | Not Null |  |
| `action` | 管理動作 | varchar(15) |  | Not Null | {Create, Approve, Reject, Hide, Delete, Restore, EditScore, EditTag, Move} |
| `reason` | 原因 | varchar(200) |  |  |  |
| `action_at` | 執行時間 | timestamptz |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Restrict | Cascade |
| `admin_id` | ADMIN | Restrict | Cascade |

> 註（11/11 改，G-02、G-03；11/12 改，R-10）：
> - 本表只記對評價的管理動作。留言的隱藏與恢復記在 `COMMENT_MODERATION_LOG`（R-10，取代 Q-09、Q-10 的 `comment_id` 欄位、`HideComment`、`RestoreComment` 與兩項約束）。
> - `EditTag`：Admin 修改站外評價的標籤（BR-29）。`Move`：Admin 移動評價，或課程整併時每份受影響的評價各一筆（BR-42、BR-43）。
> - 文章下架時，每份被連帶隱藏的站外評價各記一筆 `Hide`，`reason` 註明文章代號（BR-57）。
> - 成績審核不寫本表，以 `GRADE_REPORT.reviewer_id`、`reviewed_at` 記錄。爬蟲自動建立的站外評價（Q-01）與帳號的停權、恢復、設為 Admin（Q-06）也不寫本表。
> - 每個動作要求 `reason` 必填與否見 `api_spec.md`。

## COMMENT_MODERATION_LOG

11/12 新增（R-10）。Admin 對留言的管理動作，只新增、不修改也不刪除。

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `log_id` | 紀錄代號 | bigint | PK | Not Null |  |
| `comment_id` | 留言代號 | bigint | FK: COMMENT | Not Null |  |
| `admin_id` | 業務經營者代號 | bigint | FK: ADMIN | Not Null |  |
| `action` | 管理動作 | varchar(10) |  | Not Null | {Hide, Restore} |
| `reason` | 原因 | varchar(200) |  |  |  |
| `action_at` | 執行時間 | timestamptz |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `comment_id` | COMMENT | Restrict | Cascade |
| `admin_id` | ADMIN | Restrict | Cascade |

> 註：
> - `Hide`：Admin 隱藏留言（`state_machines.md` C4）；`Restore`：Admin 恢復被隱藏的留言（C5，BR-58）。`reason` 必填與否見 `api_spec.md`（API-38 必填、API-63 選填）。
> - 留言所屬的評價由 `comment_id` 經 `COMMENT.remark_id` 取得，不在本表重複存放，所以本表沒有遞移相依（`design_rationale.md` 第 5 節）。

## GRADE_REPORT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `report_id` | 成績資料代號 | bigint | PK | Not Null |  |
| `class_size` | 上課人數 | int |  | > 0 |  |
| `pct_a_plus` | A+ 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_a` | A 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_a_minus` | A- 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_b_plus` | B+ 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_b` | B 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_b_minus` | B- 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_c_plus` | C+ 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_c` | C 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_c_minus` | C- 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `pct_f` | F 比例（%） | decimal(5,2) |  | \*, \*\* | 0–100 |
| `offering_id` | 開課班次（學期、課程與授課教師） | bigint | FK: COURSE_OFFERING | Not Null |  |
| `submitter_id` | 投稿者代號 | bigint | FK: app_user | Not Null |  |
| `reviewer_id` | 審核者代號 | bigint | FK: ADMIN |  |  |
| `status` | 審核狀態 | varchar(10) |  | Not Null | {Pending, Published, Rejected} |
| `submitted_at` | 送出時間 | timestamptz |  | Not Null |  |
| `reviewed_at` | 審核時間 | timestamptz |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `offering_id` | COURSE_OFFERING | Restrict | Cascade |
| `submitter_id` | app_user | Restrict | Cascade |
| `reviewer_id` | ADMIN | Restrict | Cascade |

> 註 \*：`pct_a_plus` 到 `pct_f` 不可全部為空。
> 註 \*\*（11/12 新增，Q-05）：有填的比例加總不得超過 102（BR-37），空白比例當作 0。以表層級的 `CHECK` 實作，API 與匯入程式也先驗證。
> 註（11/11，G-09；11/12，Q-04）：
> - 「第一份」指送出時該班次沒有 `status = Published` 的成績資料；這份直接存為 `Published`，`reviewer_id`、`reviewed_at` 為空。其餘存為 `Pending`，由 Admin 審核後填入 `reviewer_id`、`reviewed_at`（BR-38、`transactions.md` T-03）。
> - Admin 投稿的成績不論是否為第一份都直接存為 `Published`，`reviewer_id` 填該 Admin 自己的 `admin_id`，`reviewed_at` 等於 `submitted_at`（Q-04）。辨識「Admin 投稿直接公開」的條件是：`reviewer_id` 對應的 `ADMIN.user_id` 等於 `submitter_id`（11/12 補充修訂，R-07），不以 `reviewed_at = submitted_at` 判斷。X04 據此排除。核准與退回的審核者一定不是投稿者（R-13），所以這個條件只會命中直接公開的 Admin 投稿，以及 Admin 下架自己投稿的情況（X04 的已知限制）。
> - Admin 把已公開的成績改為 `Rejected` 時，也填入 `reviewer_id`、`reviewed_at`（覆寫原值）。
> - 「最新一份」指該班次 `Published` 的成績資料中 `submitted_at` 最晚者，相同時取 `report_id` 較大者（BR-39）。
