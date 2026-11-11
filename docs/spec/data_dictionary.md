# Data Dictionary

> 來源：期末專案計畫書 2.3 節（17 張資料表）。實作時以本檔為準；若要改欄位，請先討論並同步更新計畫書、ERD 與本檔。

## Relational schema（底線＝主鍵，→ 為外部鍵參照）

- **USER**(<u>user_id</u>, username, email, password_hash, account_status, created_at)
- **ADMIN**(<u>admin_id</u>, user_id → USER)
- **DEPARTMENT**(<u>dept_code</u>, dept_name, college_name)
- **INSTRUCTOR**(<u>instructor_id</u>, instructor_name, dept_code → DEPARTMENT)
- **COURSE**(<u>course_code</u>, course_identifier, course_name, credits, dept_code → DEPARTMENT, merged_into → COURSE, ai_summary)
- **COURSE_OFFERING**(<u>offering_id</u>, course_code → COURSE, academic_year, term, serial_no, class_code, offering_course_name, schedule_text, location_text)
- **OFFERING_INSTRUCTOR**(<u>offering_id</u> → COURSE_OFFERING, <u>instructor_id</u> → INSTRUCTOR)
- **REMARK**(<u>remark_id</u>, offering_id → COURSE_OFFERING, quality_score, coolness_score, sweetness_score, substance_score, score_source, status, created_at, updated_at, published_at)
- **REMARK_TAG**(<u>remark_id</u> → REMARK, <u>tag</u>)
- **INTERNAL_REVIEW**(<u>remark_id</u> → REMARK, author_id → USER, content, is_anonymous)
- **EXTERNAL_ARTICLE**(<u>article_id</u>, platform, original_url, title, posted_at, crawled_at, is_multi_course, status)
- **EXTERNAL_REVIEW**(<u>remark_id</u> → REMARK, article_id → EXTERNAL_ARTICLE)
- **COMMENT**(<u>comment_id</u>, remark_id → REMARK, user_id → USER, content, status, created_at, updated_at)
- **BOOKMARK**(<u>user_id</u> → USER, <u>remark_id</u> → REMARK, created_at)
- **REMARK_LIKE**(<u>user_id</u> → USER, <u>remark_id</u> → REMARK, created_at)
- **MODERATION_LOG**(<u>log_id</u>, remark_id → REMARK, admin_id → ADMIN, action, reason, action_at)
- **GRADE_REPORT**(<u>report_id</u>, class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b, pct_b_minus, pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id → COURSE_OFFERING, submitter_id → USER, reviewer_id → ADMIN, status, submitted_at, reviewed_at)

## 共通約定

- 主檔以狀態欄位做軟刪除（`account_status`、`status` 等），交易紀錄不刪除。
- Referential triggers 寫在每張表下方，格式為 On Delete / On Update。
- `Unique*` 表示與同表其他標 `*` 的欄位組合唯一。

## USER

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK | Not Null |  |
| `username` | 使用者名稱 | varchar(30) |  | Not Null, Unique |  |
| `email` | 電子郵件 | varchar(100) |  | Not Null, Unique |  |
| `password_hash` | 密碼雜湊值 | varchar(255) |  | Not Null |  |
| `account_status` | 帳號狀態 | varchar(10) |  | Not Null | {Active, Suspended, Deleted} |
| `created_at` | 註冊時間 | datetime |  | Not Null |  |

## ADMIN

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `admin_id` | 業務經營者代號 | bigint | PK | Not Null |  |
| `user_id` | 對應的使用者代號 | bigint | FK: USER | Not Null, Unique |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | USER | Cascade | Cascade |

## DEPARTMENT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `dept_code` | 系所代碼 | varchar(10) | PK | Not Null |  |
| `dept_name` | 系所名稱 | varchar(50) |  | Not Null, Unique |  |
| `college_name` | 所屬學院 | varchar(50) |  | Not Null |  |

## INSTRUCTOR

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `instructor_id` | 教師代號 | bigint | PK | Not Null |  |
| `instructor_name` | 教師姓名 | varchar(50) |  | Not Null |  |
| `dept_code` | 所屬系所 | varchar(10) | FK: DEPARTMENT |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `dept_code` | DEPARTMENT | Set Null | Cascade |

## COURSE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `course_code` | 課號 | varchar(10) | PK | Not Null |  |
| `course_identifier` | 課程識別碼 | varchar(12) |  | Not Null, Unique |  |
| `course_name` | 目前課名 | varchar(100) |  | Not Null |  |
| `credits` | 學分數 | smallint |  | Not Null | ≥ 1 |
| `dept_code` | 開設系所 | varchar(10) | FK: DEPARTMENT | Not Null |  |
| `merged_into` | 併入的新課程 | varchar(10) | FK: COURSE | ≠ course_code |  |
| `ai_summary` | AI 摘要內容 | text |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `dept_code` | DEPARTMENT | Restrict | Cascade |
| `merged_into` | COURSE | Restrict | Cascade |

## COURSE_OFFERING

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `offering_id` | 開課班次代號 | bigint | PK | Not Null |  |
| `course_code` | 課號 | varchar(10) | FK: COURSE | Not Null |  |
| `academic_year` | 學年度 | smallint |  | Not Null, Unique* |  |
| `term` | 學期 | smallint |  | Not Null, Unique* | {1, 2, 3} |
| `serial_no` | 流水號 | varchar(10) |  | Not Null, Unique* |  |
| `class_code` | 分班代碼 | varchar(10) |  |  |  |
| `offering_course_name` | 當期課名 | varchar(100) |  | Not Null |  |
| `schedule_text` | 上課時間 | varchar(50) |  |  |  |
| `location_text` | 上課地點 | varchar(50) |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `course_code` | COURSE | Restrict | Cascade |

> 註 \*：(`academic_year`, `term`, `serial_no`) 組合唯一；term 的 1、2、3 分別為上、下學期與暑期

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
| `created_at` | 建立時間 | datetime |  | Not Null |  |
| `updated_at` | 最後修改時間 | datetime |  | Not Null |  |
| `published_at` | 公開時間 | datetime |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `offering_id` | COURSE_OFFERING | Restrict | Cascade |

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
| `author_id` | 作者代號 | bigint | FK: USER | Not Null |  |
| `content` | 評價內文 | text |  | Not Null |  |
| `is_anonymous` | 是否匿名 | boolean |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Cascade | Cascade |
| `author_id` | USER | Restrict | Cascade |

## EXTERNAL_ARTICLE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `article_id` | 文章代號 | bigint | PK | Not Null |  |
| `platform` | 來源平台 | varchar(20) |  | Not Null | {PTT, Dcard} |
| `original_url` | 原文網址 | varchar(500) |  | Not Null, Unique |  |
| `title` | 文章標題 | varchar(200) |  | Not Null |  |
| `posted_at` | 原文發文時間 | datetime |  |  |  |
| `crawled_at` | 收錄時間 | datetime |  | Not Null |  |
| `is_multi_course` | 是否提及多門課 | boolean |  | Not Null |  |
| `status` | 連結狀態 | varchar(10) |  | Not Null | {Active, Broken, Removed} |

## EXTERNAL_REVIEW

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `article_id` | 文章代號 | bigint | FK: EXTERNAL_ARTICLE | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Cascade | Cascade |
| `article_id` | EXTERNAL_ARTICLE | Restrict | Cascade |

## COMMENT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `comment_id` | 留言代號 | bigint | PK | Not Null |  |
| `remark_id` | 評價代號 | bigint | FK: REMARK | Not Null |  |
| `user_id` | 留言者代號 | bigint | FK: USER | Not Null |  |
| `content` | 留言內容 | varchar(1000) |  | Not Null |  |
| `status` | 留言狀態 | varchar(10) |  | Not Null | {Visible, Hidden, Deleted} |
| `created_at` | 留言時間 | datetime |  | Not Null |  |
| `updated_at` | 最後修改時間 | datetime |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Restrict | Cascade |
| `user_id` | USER | Restrict | Cascade |

## BOOKMARK

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK, FK: USER | Not Null |  |
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `created_at` | 收藏時間 | datetime |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | USER | Cascade | Cascade |
| `remark_id` | REMARK | Cascade | Cascade |

## REMARK_LIKE

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `user_id` | 使用者代號 | bigint | PK, FK: USER | Not Null |  |
| `remark_id` | 評價代號 | bigint | PK, FK: REMARK | Not Null |  |
| `created_at` | 按讚時間 | datetime |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `user_id` | USER | Cascade | Cascade |
| `remark_id` | REMARK | Cascade | Cascade |

## MODERATION_LOG

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `log_id` | 紀錄代號 | bigint | PK | Not Null |  |
| `remark_id` | 評價代號 | bigint | FK: REMARK | Not Null |  |
| `admin_id` | 業務經營者代號 | bigint | FK: ADMIN | Not Null |  |
| `action` | 管理動作 | varchar(15) |  | Not Null | {Create, Approve, Reject, Hide, Delete, Restore, EditScore} |
| `reason` | 原因 | varchar(200) |  |  |  |
| `action_at` | 執行時間 | datetime |  | Not Null |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `remark_id` | REMARK | Restrict | Cascade |
| `admin_id` | ADMIN | Restrict | Cascade |

## GRADE_REPORT

| Column | Meaning | Type | Key | Constraint | Domain |
|---|---|---|---|---|---|
| `report_id` | 成績資料代號 | bigint | PK | Not Null |  |
| `class_size` | 上課人數 | int |  | > 0 |  |
| `pct_a_plus` | A+ 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_a` | A 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_a_minus` | A- 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_b_plus` | B+ 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_b` | B 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_b_minus` | B- 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_c_plus` | C+ 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_c` | C 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_c_minus` | C- 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `pct_f` | F 比例（%） | decimal(5,2) |  | \* | 0–100 |
| `offering_id` | 開課班次（學期、課程與授課教師） | bigint | FK: COURSE_OFFERING | Not Null |  |
| `submitter_id` | 投稿者代號 | bigint | FK: USER | Not Null |  |
| `reviewer_id` | 審核者代號 | bigint | FK: ADMIN |  |  |
| `status` | 審核狀態 | varchar(10) |  | Not Null | {Pending, Published, Rejected} |
| `submitted_at` | 送出時間 | datetime |  | Not Null |  |
| `reviewed_at` | 審核時間 | datetime |  |  |  |

| FK | References | On Delete | On Update |
|---|---|---|---|
| `offering_id` | COURSE_OFFERING | Restrict | Cascade |
| `submitter_id` | USER | Restrict | Cascade |
| `reviewer_id` | ADMIN | Restrict | Cascade |

> 註 \*：`pct_a_plus` 到 `pct_f` 不可全部為空

