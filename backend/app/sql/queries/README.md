# 組員撰寫的查詢

這個目錄只放 `docs/spec/query_catalog.md` 列出的 26 個查詢，一個查詢一個檔（N02 有 MongoDB 與 SQL 兩個部分，各一個檔，共 27 個檔）。怎麼寫、怎麼測，見 [`docs/team/sql_guide.md`](../../../../docs/team/sql_guide.md)。

| 檔名 | 內容 | 標記 |
|---|---|---|
| `<代號>.sql` | SQL 查詢 | `-- BEGIN SQL`、`-- END SQL` |
| `<代號>.mongo.jsonc` | MongoDB aggregation pipeline（JSON 陣列） | `// BEGIN MONGO`、`// END MONGO` |

- 組員只在開始標記與結束標記之間撰寫。標記各自獨占一行，不要更動。
- 標記以外全部是註解，叫做檔頭：參數（`params`）、回傳欄位（`returns`）、排序、要求、測試要點等，逐字抄自 `docs/spec/query_catalog.md`。`backend/app/queries/` 的載入器會讀 `id`、`params`、`returns`（MongoDB 另讀 `collection`），所以檔頭不要手改；查詢目錄修改後由 `backend/tests/queries/support/catalog.py` 的 `--sync-headers` 重寫檔頭，本體不會被更動。
- 查詢檔空白時，API 回 `501 query_not_implemented` 與查詢代號，對應的測試標記為待完成（xfail）。
- 標記之間的內容只能在負責組員的 `sql/` 分支修改；組員可以請 AI 產出，協調者、實作者等階段工作的 agent 則不得修改（`AGENTS.md` H-01）。`scripts/gate.py` 會檢查：未填的查詢檔必須維持空白，已填的查詢檔內容不得與 `main` 不同；只有 `sql/` 開頭的分支（`sql/<GitHub 帳號>/<任務代號>`）可以修改。
- 除了本檔、`__init__.py` 與 `.gitkeep`，這個目錄的每個檔案都必須有標記。

**本檔後半是寫查詢用的參考資料**：第 1 節是 relational schema，第 2 節把規格裡的名詞對應到表與欄位，第 3 節是共通的陷阱，第 4 節把每個查詢改寫成作業題目的形式，並附上用到的表與提示，第 5 節是怎麼試寫、測試與交出前的檢查。

> 本檔只是改寫與提示，**要求以查詢檔的檔頭與 [`docs/spec/query_catalog.md`](../../../../docs/spec/query_catalog.md) 為準**，兩者不一致時以檔頭為準，並在批次的 Issue 提出。本檔不含任何 SQL；提示只說明要用哪些表、哪些觀念，寫法由負責的組員決定（可以請 AI 協助，H-01）。

## 1 Relational schema

共 19 張表。表名與欄位名都是 snake_case 小寫，`USER` 在資料庫中叫 `app_user`。欄位的完整說明見 [`docs/spec/data_dictionary.md`](../../../../docs/spec/data_dictionary.md)，實際的建表語句見 [`backend/migrations/0001_schema.sql`](../../../../backend/migrations/0001_schema.sql) 與 [`0004_course_term.sql`](../../../../backend/migrations/0004_course_term.sql)。

> 11/16（藍圖 3.0.4）：P4 剖析課程資料後，當期課名從 `course_offering` 移到新表 `course_term`（同課同學期的各班共用一個課名）。查詢回傳的 `offering_course_name` 改由 `course_term.course_name` 取得（`query_catalog.md` 通用要求 15）。

### 1.1 Schema diagram

GitHub 會把下圖畫成 ER 圖。`PK` 是主鍵，`FK` 是外部鍵，`UK` 是唯一；連線上的 `||` 表示「恰好一個」，`o|` 表示「零或一個」，`o{` 表示「零或多個」。

```mermaid
erDiagram
    app_user {
        bigint user_id PK
        varchar username UK
        varchar email UK "一律存小寫"
        varchar password_hash
        varchar account_status "Active, Suspended, Deleted"
        timestamptz created_at
    }
    admin {
        bigint admin_id PK
        bigint user_id FK, UK
    }
    department {
        varchar dept_code PK
        varchar dept_name UK
        varchar college_name
        varchar status "Active, Deleted"
    }
    instructor {
        bigint instructor_id PK
        varchar instructor_name
        varchar dept_code FK "可為空"
        varchar status "Active, Deleted"
    }
    course {
        varchar course_code PK
        varchar course_identifier UK
        varchar course_name "目前課名"
        smallint credits
        varchar dept_code FK
        varchar merged_into FK "併入的課程，可為空"
        text ai_summary
        timestamptz ai_summary_updated_at
        varchar status "Active, Deleted"
    }
    course_term {
        varchar course_code PK, FK
        smallint academic_year PK
        smallint term PK "1, 2, 3"
        varchar course_name "當期課名"
    }
    course_offering {
        bigint offering_id PK
        varchar course_code FK "與 academic_year、term 一起參照 course_term"
        smallint academic_year FK "UK 之一"
        smallint term FK "UK 之一；1, 2, 3"
        varchar serial_no "UK 之一"
        varchar class_code "可為空"
        varchar schedule_text
        varchar location_text
        varchar status "Active, Cancelled"
    }
    offering_instructor {
        bigint offering_id PK, FK
        bigint instructor_id PK, FK
    }
    remark {
        bigint remark_id PK
        bigint offering_id FK
        smallint quality_score "1-5"
        smallint coolness_score "1-5"
        smallint sweetness_score "1-5"
        smallint substance_score "1-5"
        varchar score_source "User, AI, Admin"
        varchar status "Pending, Published, Rejected, Hidden, Deleted"
        integer like_count
        timestamptz created_at
        timestamptz updated_at
        timestamptz published_at "可為空"
    }
    remark_tag {
        bigint remark_id PK, FK
        varchar tag PK
    }
    internal_review {
        bigint remark_id PK, FK
        bigint author_id FK
        text content
        boolean is_anonymous
    }
    external_article {
        bigint article_id PK
        varchar platform "PTT, Dcard"
        varchar original_url UK
        varchar title
        timestamptz posted_at "可為空"
        timestamptz crawled_at
        boolean is_multi_course
        varchar status "Active, Broken, Removed"
    }
    external_review {
        bigint remark_id PK, FK
        bigint article_id FK
    }
    comment {
        bigint comment_id PK
        bigint remark_id FK
        bigint user_id FK
        varchar content
        varchar status "Visible, Hidden, Deleted"
        timestamptz created_at
        timestamptz updated_at
    }
    bookmark {
        bigint user_id PK, FK
        bigint remark_id PK, FK
        timestamptz created_at
    }
    remark_like {
        bigint user_id PK, FK
        bigint remark_id PK, FK
        timestamptz created_at
    }
    moderation_log {
        bigint log_id PK
        bigint remark_id FK
        bigint admin_id FK
        varchar action "Create, Approve, Reject, Hide, Delete, Restore, EditScore, EditTag, Move"
        varchar reason "可為空"
        timestamptz action_at
    }
    comment_moderation_log {
        bigint log_id PK
        bigint comment_id FK
        bigint admin_id FK
        varchar action "Hide, Restore"
        varchar reason "可為空"
        timestamptz action_at
    }
    grade_report {
        bigint report_id PK
        integer class_size "可為空"
        numeric pct_a_plus "十個比例皆可為空"
        numeric pct_a
        numeric pct_a_minus
        numeric pct_b_plus
        numeric pct_b
        numeric pct_b_minus
        numeric pct_c_plus
        numeric pct_c
        numeric pct_c_minus
        numeric pct_f
        bigint offering_id FK
        bigint submitter_id FK "投稿者，參照 app_user"
        bigint reviewer_id FK "審核者，參照 admin，可為空"
        varchar status "Pending, Published, Rejected"
        timestamptz submitted_at
        timestamptz reviewed_at "可為空"
    }

    app_user ||--o| admin : "被設為"
    department |o--o{ instructor : "主要所屬"
    department ||--o{ course : "開設"
    course |o--o{ course : "merged_into"
    course ||--o{ course_term : "各學期課名"
    course_term ||--|{ course_offering : "開課"
    course_offering ||--o{ offering_instructor : "授課"
    instructor ||--o{ offering_instructor : "授課"
    course_offering ||--o{ remark : "被評論"
    remark ||--o{ remark_tag : "帶有"
    remark ||--o| internal_review : "站內"
    remark ||--o| external_review : "站外"
    app_user ||--o{ internal_review : "撰寫"
    external_article ||--o{ external_review : "產生"
    remark ||--o{ comment : "留言"
    app_user ||--o{ comment : "撰寫"
    app_user ||--o{ bookmark : "收藏"
    remark ||--o{ bookmark : "被收藏"
    app_user ||--o{ remark_like : "按讚"
    remark ||--o{ remark_like : "被按讚"
    remark ||--o{ moderation_log : "被管理"
    admin ||--o{ moderation_log : "執行"
    comment ||--o{ comment_moderation_log : "被管理"
    admin ||--o{ comment_moderation_log : "執行"
    course_offering ||--o{ grade_report : "成績"
    app_user ||--o{ grade_report : "投稿"
    admin |o--o{ grade_report : "審核"
```

### 1.2 文字版（課堂的表示法：底線為主鍵，→ 為外部鍵）

圖看不到時用這一版。

| 表 | 欄位 | 一句話說明 |
|---|---|---|
| `app_user` | (<u>user_id</u>, username, email, password_hash, account_status, created_at) | 註冊使用者。另有一位 `system` 使用者，只用來當成績匯入的投稿者 |
| `admin` | (<u>admin_id</u>, user_id → app_user) | 哪些使用者是 Admin。不是 Admin 的使用者在這裡沒有列 |
| `department` | (<u>dept_code</u>, dept_name, college_name, status) | 系所 |
| `instructor` | (<u>instructor_id</u>, instructor_name, dept_code → department, status) | 教師；`dept_code` 是主要所屬系所，可為空 |
| `course` | (<u>course_code</u>, course_identifier, course_name, credits, dept_code → department, merged_into → course, ai_summary, ai_summary_updated_at, status) | 跨學期的課程。`merged_into` 不為空表示已併入另一門課，可以多層 |
| `course_term` | (<u>course_code</u> → course, <u>academic_year</u>, <u>term</u>, course_name) | 一門課在某學期的當期課名，該學期的各班共用 |
| `course_offering` | (<u>offering_id</u>, (course_code, academic_year, term) → course_term, serial_no, class_code, schedule_text, location_text, status) | 某學期的一個班次。(`academic_year`, `term`, `serial_no`) 唯一，(`course_code`, `academic_year`, `term`, `class_code`) 也唯一；`term` 為 1、2、3（3 是暑期）。當期課名在 `course_term` |
| `offering_instructor` | (<u>offering_id</u> → course_offering, <u>instructor_id</u> → instructor) | 班次與教師的多對多關係（合授時一班多列） |
| `remark` | (<u>remark_id</u>, offering_id → course_offering, quality_score, coolness_score, sweetness_score, substance_score, score_source, status, like_count, created_at, updated_at, published_at) | 評價（父類別），四項分數各 1–5 |
| `remark_tag` | (<u>remark_id</u> → remark, <u>tag</u>) | 評價的標籤，一份評價可以有零到多個 |
| `internal_review` | (<u>remark_id</u> → remark, author_id → app_user, content, is_anonymous) | 站內評價（子類別） |
| `external_article` | (<u>article_id</u>, platform, original_url, title, posted_at, crawled_at, is_multi_course, status) | PTT、Dcard 文章，只存連結與標題 |
| `external_review` | (<u>remark_id</u> → remark, article_id → external_article) | 站外評價（子類別）；一篇文章可以產生多份，各評一個班次 |
| `comment` | (<u>comment_id</u>, remark_id → remark, user_id → app_user, content, status, created_at, updated_at) | 評價下的留言 |
| `bookmark` | (<u>user_id</u> → app_user, <u>remark_id</u> → remark, created_at) | 收藏 |
| `remark_like` | (<u>user_id</u> → app_user, <u>remark_id</u> → remark, created_at) | 按讚 |
| `moderation_log` | (<u>log_id</u>, remark_id → remark, admin_id → admin, action, reason, action_at) | 評價的管理紀錄，只新增 |
| `comment_moderation_log` | (<u>log_id</u>, comment_id → comment, admin_id → admin, action, reason, action_at) | 留言的隱藏與恢復紀錄，只新增；`log_id` 與上一張表各自編號 |
| `grade_report` | (<u>report_id</u>, class_size, pct_a_plus, pct_a, pct_a_minus, pct_b_plus, pct_b, pct_b_minus, pct_c_plus, pct_c, pct_c_minus, pct_f, offering_id → course_offering, submitter_id → app_user, reviewer_id → admin, status, submitted_at, reviewed_at) | 一個班次的一份成績分布；同一班次可以有多份 |

### 1.3 外部鍵：從一張表走到另一張表

寫連接條件時對照這張表。左欄的欄位參照右欄的主鍵。

| 外部鍵 | 參照 | 常見用途 |
|---|---|---|
| `admin.user_id` | `app_user.user_id` | 判斷使用者是不是 Admin；從 Admin 找回 username |
| `instructor.dept_code` | `department.dept_code` | 教師的主要所屬系所（可為空） |
| `course.dept_code` | `department.dept_code` | 課程的開設系所 |
| `course.merged_into` | `course.course_code` | 舊課 → 新課；多層時要一路跟下去 |
| `course_term.course_code` | `course.course_code` | 課程學期 → 課程 |
| `course_offering`.(`course_code`, `academic_year`, `term`) | `course_term` 的主鍵 | 班次 → 當期課名；`course_offering.course_code` 也就是班次目前所屬的課程（整併時班次會改到新課程） |
| `offering_instructor.offering_id`、`.instructor_id` | `course_offering`、`instructor` | 班次 ↔ 教師 |
| `remark.offering_id` | `course_offering.offering_id` | 評價 → 班次 → 課程 |
| `remark_tag.remark_id` | `remark.remark_id` | 評價的標籤 |
| `internal_review.remark_id`、`external_review.remark_id` | `remark.remark_id` | 判斷評價是站內還是站外 |
| `internal_review.author_id` | `app_user.user_id` | 站內評價的作者 |
| `external_review.article_id` | `external_article.article_id` | 站外評價來自哪篇文章 |
| `comment.remark_id`、`comment.user_id` | `remark`、`app_user` | 留言屬於哪份評價、誰寫的 |
| `bookmark`、`remark_like` 的兩個欄位 | `app_user`、`remark` | 誰收藏、按讚了哪份評價 |
| `moderation_log.remark_id`、`.admin_id` | `remark`、`admin` | 評價的管理紀錄 |
| `comment_moderation_log.comment_id`、`.admin_id` | `comment`、`admin` | 留言的管理紀錄（要再經 `comment` 才知道是哪份評價） |
| `grade_report.offering_id` | `course_offering.offering_id` | 成績屬於哪個班次 |
| `grade_report.submitter_id` | `app_user.user_id` | 投稿者 |
| `grade_report.reviewer_id` | `admin.admin_id` | 審核者（注意是 `admin_id`，不是 `user_id`） |

## 2 規格名詞對應到表與欄位

| 規格裡的說法 | 對應到 schema |
|---|---|
| 已公開評價 | `remark.status = 'Published'` |
| 站內評價／站外評價（`kind` 為 `internal`／`external`） | 該 `remark_id` 出現在 `internal_review` 或 `external_review`。每份評價恰好出現在其中一張 |
| 課程的評價 | 評論該課程**目前**所有班次的評價：`remark` → `course_offering`（`course_code` 等於該課）。不需要跟隨併入鏈 |
| 班次的當期課名（`offering_course_name`） | `course_term.course_name`：以班次的 (`course_code`, `academic_year`, `term`) 連到 `course_term`（通用要求 15）。`course_term` 中沒有任何班次的列不算任何班次的當期課名 |
| 班次的教師、教師授課的班次 | 經 `offering_instructor`；合授的班次有多列 |
| 最終課程 | 沿 `merged_into` 一路跟到 `merged_into` 為空的那門課。只有一層時一次連接就夠，但規格允許多層，所以要用遞迴 |
| 併入本課的課程（含多層） | 反方向：所有沿 `merged_into` 最後會走到本課的課程 |
| 作者、作者顯示名稱 | 只有站內評價有作者（`internal_review.author_id`）。顯示名稱：匿名一律 `匿名`；作者帳號 `account_status = 'Deleted'` 時為 `已刪除的使用者`；其餘為 `username`；站外評價為空值 |
| 是不是 Admin、`admin_id` | 在 `admin` 中有沒有 `user_id` 相同的列 |
| 讚數 | `remark.like_count`，不要自己數 `remark_like` |
| 留言數 | 只算 `comment.status = 'Visible'` |
| 單份評價的平均分數 `avg_score` | 四項分數的平均，四捨五入到小數第二位 |
| 課程或班次的各項平均 | 所有已公開評價同權平均，站內、站外不分；沒有評價時為空值 |
| 最新一份成績 | 該班次 `status = 'Published'` 的成績中 `submitted_at` 最晚者，相同時取 `report_id` 較大者 |
| 直接公開的成績 | 第一份（`reviewer_id` 為空的 Published），以及 Admin 投稿（`reviewer_id` 經 `admin` 對到的 `user_id` 等於 `submitter_id`） |
| `system` 使用者 | `app_user.username = 'system'`，成績匯入的投稿者 |
| 主檔只取 Active | 系所、教師、課程除非另有規定，只取 `status = 'Active'`。班次的 `Cancelled` 只影響「有沒有開課」，停開班次上的評價與成績照常計入 |

## 3 共通的陷阱

這些都會被測試抓到，寫之前先看一遍。完整的 15 條通用要求在 `query_catalog.md` 第 1 節。

1. **計數被放大。** 同時連接標籤、按讚、留言、教師時，一份評價會變成好幾列，再計數或加總就會算錯。做法是先在子查詢或 CTE 裡把每一種東西各自彙總到「一份評價一列」或「一個班次一列」，再連接起來。
2. **沒有資料的也要出現。** 「沒有課程的系所計數為 0」「沒有評價的班次分數為空值」這類要求要用外部連接。外部連接後，把右邊表的篩選條件寫在 `WHERE` 會讓左邊沒有對應的列消失；條件要放在連接條件裡，或先在子查詢中篩好。另外，數「對到幾列」時要數右邊表的欄位，數 `*` 會把沒有對應的那一列也算成 1。
3. **加總沒有資料時是空值。** 沒有任何列可以加總時結果是空值，要求是 0 的地方要自己換成 0。
4. **整數相除。** 四項分數都是 `smallint`，四個加起來再除以 4 會捨去小數。比例、平均的除法要先轉成 `numeric`。
5. **先算完再四捨五入。** 課程的 `avg_score` 是所有已公開評價四項分數的總平均再四捨五入，不是把四個已四捨五入的平均再平均。
6. **空陣列不是空值。** 沒有元素的陣列欄位（教師、標籤）要回傳空陣列；把沒有元素的群組聚合成陣列時，結果會是空值，要自己處理。
7. **陣列內的順序。** 教師陣列依 `instructor_id` 排序，兩個陣列位置一一對應；標籤依字串排序。聚合成陣列時可以指定順序。
8. **排序要完全確定。** 排序鍵都相同時，一定要再用代號欄位分出先後。「依 A、B 由大到小」表示 A、B 都遞減。`class_code` 等可為空的排序鍵，要寫明空值在前或在後。
9. **萬用字元。** 使用者輸入的 `%`、`_`、`\` 要當成一般字元（通用要求 9）；查詢中的百分號要寫成 `%%`（`sql_guide.md` 4.2）。
10. **匿名。** 匿名評價在任何欄位都不能出現作者的代號、名稱或信箱，Admin 看也一樣。
11. **型態。** `like_count` 是 `integer`，回傳要 `bigint`；`returns` 寫 `int` 的計數要轉型。對照 `sql_guide.md` 4.4。

## 4 題目

每題的格式：

- **用到的表**：寫這題一定會碰到的表，不一定是全部。
- **題目**：把檔頭的要求改寫成作業題目的說法。數字、名稱以檔頭為準。
- **提示**：容易卡住或寫錯的地方，以及可以去查的觀念。

難度與批次見 [`CONTRIBUTING.md`](../../../../CONTRIBUTING.md)。U04 的回傳欄位會在 U05、U08、B01 重複使用，負責這幾題的人可以先看 U04 的題目。

### wangLJ1015

#### A01 登入：依帳號或信箱取得使用者（T1，簡單）

- **用到的表**：`app_user`、`admin`
- **題目**：給定一個字串 `login`。找出 `username` 與 `login` 完全相同（區分大小寫），或 `email` 與 `login` 相同（不分大小寫）的使用者，列出 `user_id`、`username`、`email`、`password_hash`、`account_status`，以及他在 `admin` 中的 `admin_id`；不是 Admin 時這一欄為空值。不論帳號狀態都要列出；查無資料時回傳 0 列。
- **提示**：
  - 大部分使用者在 `admin` 中沒有列，但仍要回傳，所以要用外部連接。
  - `email` 儲存時一律是小寫，但 `login` 可能有大寫。
  - `username` 只含英數字與底線，`email` 一定含 `@`，所以同一個 `login` 不會同時命中兩個人。

#### A02 目前使用者、狀態與 Admin 身分（T1，簡單）

- **用到的表**：`app_user`、`admin`
- **題目**：給定 `user_id`，列出該使用者的 `user_id`、`username`、`email`、`account_status`、`created_at` 與 `admin_id`（不是 Admin 時為空值）。不要回傳密碼雜湊。
- **提示**：和 A01 的連接方式相同；停權的 Admin 仍然要回傳 `admin_id`，由 API 判斷能不能用。

#### B01 待審評價佇列（T2，中等）

- **用到的表**：`remark`、`internal_review`、`external_review`、`external_article`、`course_offering`、`course_term`、`course`、`offering_instructor`、`instructor`、`remark_tag`、`comment`、`remark_like`、`bookmark`、`app_user`、`moderation_log`
- **題目**：給定狀態 `status`（例如 `Pending`），列出所有該狀態的評價（站內與站外都要）；`kind`、`course_code` 有值時再篩選。每列包含 U04 的全部欄位，其中 `liked_by_me`、`bookmarked_by_me`、`is_mine` 以 `viewer_user_id` 計算；另外加上評價的 `status`、`created_at`、`is_own`（站內評價的作者是 `viewer_user_id`），以及該評價最近一筆管理紀錄的動作、時間與理由（沒有紀錄時為空值）。`Pending` 時依 `updated_at` 由舊到新（先送先審），其他狀態由新到舊，最後依 `remark_id`。
- **提示**：
  - U04 的欄位怎麼組，先讀 U04 的題目與提示；這題是 MC-Chiang-777 的 U04 加上狀態篩選與管理紀錄。
  - 「最近一筆」依 `action_at`、再依 `log_id` 決定。可以想成「每份評價只取一列」的問題：window function 編號後取第一名，或對每份評價找最大值都可以，但不要讓管理紀錄的多列放大其他計數。
  - `published_at` 從未公開過時為空值，這題允許。
  - Admin 也看不到匿名作者：`author_display` 一樣是 `匿名`。

#### B03 待審成績與現有資料比對（T2，中等）

- **用到的表**：`grade_report`、`course_offering`、`course_term`、`course`、`offering_instructor`、`instructor`、`app_user`
- **題目**：給定狀態 `status`，列出所有該狀態的成績資料，每列除了這份成績本身（十個比例、人數、投稿者 username、送出時間）與班次資訊之外，再附上「同一班次中，排除這份本身之後的最新一份 Published 成績」的代號、人數與十個比例（`current_*`，沒有時全為空值）、兩份在十個等第中比例差距絕對值的最大值 `max_abs_diff`（空白比例當 0；沒有 `current` 時為空值），以及同一班次排除這份本身後的 Published 份數。`is_system_submitter` 表示投稿者是 `system`，`is_own` 表示投稿者是 `viewer_user_id`。依 `submitted_at` 由舊到新、再依 `report_id`。
- **提示**：
  - 這題和作業二 2(b)「找出各部門薪水第二高的員工」是同一類問題：對每一列，到同一群組裡找「除了自己以外排第一」的那一列。可以用相關子查詢、lateral join，或先排名再連接，但記得要排除自己。
  - 「最新一份」的定義見第 2 節，`submitted_at` 相同時比 `report_id`。
  - 十個差距取最大值，PostgreSQL 有一次比較多個值的函式；比較前先把空白比例換成 0。
  - 查 `Published` 時，這份本身也是 Published，一樣要排除。

#### B04 管理紀錄查詢（T2，中等）

- **用到的表**：`moderation_log`、`comment_moderation_log`、`comment`、`remark`、`internal_review`、`course_offering`、`course`、`admin`、`app_user`
- **題目**：把評價的管理紀錄與留言的管理紀錄合併成一張清單。評價紀錄的 `target_type` 為 `remark`、`comment_id` 為空值；留言紀錄的 `target_type` 為 `comment`，`remark_id` 為該留言所屬的評價。每列列出動作、理由、時間、執行的 Admin 與其 username，以及評價的種類與目前所屬班次的課程。所有篩選條件有值時同時套用；時間範圍包含 `from_time`、不包含 `to_time`。依 `action_at` 由新到舊，再依 `target_type`、`log_id` 由大到小。
- **提示**：
  - 兩張表的列要「疊起來」而不是「接起來」：用集合運算把兩個結果上下合併。兩邊的欄位數、順序、型態要一致；兩張表的 `log_id` 各自編號，可能相同，所以不能用會去掉重複列的那種合併。
  - Admin 的 username 要經過 `admin` 再到 `app_user`。
  - 留言的紀錄要經過 `comment` 才知道是哪份評價、哪門課。
  - `comment_id` 有值時，評價的紀錄自然不會符合；`remark_id` 對兩種紀錄都適用。
  - 「依 `target_type`、`log_id` 由大到小」表示兩個都遞減。

#### B05 課程整併影響範圍預覽（T2，中等）

- **用到的表**：`course`、`course_offering`、`course_term`、`offering_instructor`、`instructor`、`remark`、`internal_review`、`external_review`、`grade_report`、`comment`
- **題目**：準備把課程 `from_course_code` 併入 `into_course_code`。對來源課程目前的每個班次，列出班次資訊與教師，以及該班次上的站內評價數、站外評價數（都含所有狀態）、其中 Published 的評價數、成績資料數（所有狀態）、這些評價的 Visible 留言數，以及這些評價的讚數加總。目標課程不存在時回傳 0 列。依學年度由新到舊、學期由大到小、`serial_no` 排序。
- **提示**：
  - 這題的重點是第 3 節第 1 點：評價、成績、留言是三種不同的子表，全部直接連接在一起會互相放大。每一種先各自彙總到「一個班次一列」再連接。
  - 目標課程只用來確認存在，可以用「存在」條件，不需要連接它的資料。
  - 沒有評價的班次，各計數要是 0 而不是空值。

#### X02 教師跨學期品質趨勢（T3，困難）

- **用到的表**：`instructor`、`offering_instructor`、`course_offering`、`remark`
- **題目**：對每位教師的每個學期，算出他授課（合授也算）的班次上的已公開評價數與品質分數平均。只保留評價數至少 `min_remarks` 的學期，並在保留下來的學期中，依時間順序算出：前一學期的平均與差值、本學期加前兩學期（不足時有幾個算幾個）平均的同權平均，以及從第一個保留學期到本學期所有評價的品質平均（依評價數加權）。`instructor_id` 有值時只看該教師，否則依保留學期的評價總數由多到少、再依 `instructor_id` 選出前 `limit` 位教師，回傳他們的所有保留學期。`dept_code` 指教師的主要所屬系所。
- **提示**：
  - 分三步想：先彙總成「教師 × 學期」一列，再篩門檻，最後才算前後比較。篩選要在 window function 之前完成，否則「前一學期」會指到被篩掉的學期。
  - 前一列的值、移動平均都用 window function：去查「取前一列的函數」與「視窗框架（frame）」怎麼指定「前兩列到目前這列」。
  - 累積平均要依評價數加權，所以不能把各學期的平均再平均；要累加的是分數總和與評價數。
  - 學期順序先比學年度、再比學期，暑期（3）排在同學年的 2 之後。
  - `limit` 作用在教師而不是列：先決定要哪些教師，再取他們的所有學期。
  - 計算過程保留完整精確度，最後才四捨五入。

#### X03 各系所評價覆蓋率與互動量（T3，困難）

- **用到的表**：`department`、`course`、`course_offering`、`remark`、`internal_review`、`external_review`、`comment`、`bookmark`
- **題目**：給定學年度範圍 `from_year`～`to_year`（含兩端）。對每個系所，計算它開設、Active、沒有併入他課、且在期間內至少有一個 Active 班次的課程數；其中在期間內班次上至少有一份已公開評價的課程數與覆蓋率；這些課程在期間內班次上的已公開評價數（含站內、站外拆分）；這些評價收到的讚數、Visible 留言數、收藏數；每份評價的平均互動數；並依覆蓋率由高到低排名（同值同名次，下一名跳號）。課程數為 0 的系所不回傳；`college_name` 有值時只看該學院。
- **提示**：
  - 讚數用 `like_count` 加總；留言與收藏要自己數，而且同一份評價同時有讚、留言、收藏時不能互相放大（第 3 節第 1 點）。
  - 「同值同名次、下一名跳號」是一種特定的排名函數；另一種是不跳號，兩者不要混用。
  - 覆蓋率四捨五入到小數第四位；評價數為 0 時平均互動數為空值，注意不要除以 0。
  - 期間外的班次與 Cancelled 的班次不算「有開課」，但期間內班次的評價照常計入。

#### X04 審核時效與待審積壓（T3，困難）

- **用到的表**：`remark`、`moderation_log`、`grade_report`、`admin`
- **題目**：以台北時間把 `from_time`～`to_time` 切成連續的「日」或「週」（週從星期一開始）區間，第一個區間從 `from_time` 所在那天（或那週）的開頭起算。每個區間對評價與成績各一列，列出：該區間內完成的審核數、其中通過的數量與通過率、審核時效（小時）的中位數與第 90 百分位，以及區間結束時仍待審的數量。沒有任何審核的區間也要回傳。評價的「一次審核」是每份評價的第一筆 `Approve` 或 `Reject` 紀錄，時效從評價的 `created_at` 算起；成績的審核是有 `reviewed_at` 的成績，時效從 `submitted_at` 算起，但直接公開的成績不算。
- **提示**：
  - 先產生所有區間，再把審核放進去：PostgreSQL 有產生一連串時間的函數。用外部連接保留沒有審核的區間。
  - 時區：`timestamptz` 先換成台北的當地時間再截到日或週的開頭，邊界才會是台北的午夜。PostgreSQL 的週截斷正好從星期一開始。
  - 「第一筆」審核紀錄：每份評價只取最早一筆 `Approve` 或 `Reject`，作者修改後的再次審核不算。
  - 兩個時間相減得到的是時間間隔，要換成小時的數字。
  - 中位數與百分位（連續內插）是 ordered-set aggregate，查 PostgreSQL 文件的 Aggregate Functions。
  - Admin 投稿直接公開的辨識：`reviewer_id` 經 `admin` 對到的 `user_id` 等於 `submitter_id`。不要用 `reviewed_at = submitted_at` 判斷。
  - 積壓的定義在檔頭要求 6，評價與成績的條件不同，逐條對照。

### SuperYoruko

#### M01 系所列表（T1，簡單）

- **用到的表**：`department`、`course`
- **題目**：列出所有 Active 的系所（`include_deleted` 為真時另含已刪除的系所），每列包含代號、名稱、學院、狀態，以及該系開設、Active、且沒有併入他課的課程數。沒有任何這種課程的系所也要列出，計數為 0。依學院名稱、系所代號排序。
- **提示**：
  - 和作業一 4(g)、作業二 2(e)「沒有的記為 0」同一類：外部連接加計數。
  - 課程的條件（Active、`merged_into` 為空）寫在哪裡會影響結果，見第 3 節第 2 點。

#### M02 教師搜尋（T1，簡單）

- **用到的表**：`instructor`、`department`、`offering_instructor`
- **題目**：給定關鍵字 `q`，找出姓名包含 `q` 的教師（去掉前後空白、英文不分大小寫），列出代號、姓名、主要所屬系所的代號與名稱、狀態，以及他授課的班次數。只回傳 Active 的教師，`include_deleted` 為真時另含已刪除的；`dept_code` 有值時只回傳該系所的教師。姓名與 `q` 完全相同者排在前面，其次依班次數由多到少，再依 `instructor_id`，取前 `limit` 筆。
- **提示**：
  - 教師的 `dept_code` 可以是空值，系所已刪除時也照常回傳系所名稱，所以連接系所要用外部連接，而且不篩系所的狀態。
  - 「完全相同者在前」可以把「是否完全相同」當成一個排序鍵。
  - `q` 裡的 `%`、`_` 要當成一般字元（第 3 節第 9 點）。

#### U01 課程搜尋（T2，困難）

- **用到的表**：`course`、`department`、`course_offering`、`course_term`、`offering_instructor`、`remark`、`internal_review`、`external_review`、`remark_tag`
- **題目**：多條件搜尋最終課程（Active、`merged_into` 為空）。`q` 可以命中課號、課程識別碼、目前課名、任一班次的當期課名，或任何併入本課的舊課程（含多層）的課名；只因舊課名或當期課名命中時，回傳命中的名稱（多個時取字串最小者）。其他條件：開設系所、某位教師曾在 Active 班次授課、某學期有 Active 班次、帶有全部指定標籤、各項平均不低於門檻。每門課列出基本資料、四項平均與總平均、站內與站外評價數、最常見的最多 5 個標籤，以及最近一次開課的學期。依 `sort` 與 `order_desc` 排序並分頁。
- **提示**：
  - 舊課名要找「所有最終會併入本課的課程」，層數不固定，要用遞迴 CTE。可以先做 U02，再回來寫這題。
  - 「帶有全部指定標籤」是課堂上「全部都要符合」的除法類問題：可以數符合的相異標籤數是否等於陣列長度，也可以用「不存在一個不符合的標籤」來寫。陣列的長度與展開，查 PostgreSQL 的陣列函數。
  - 分數與計數只看已公開評價，而且連接標籤時不能放大（第 3 節第 1 點）。
  - `min_*` 以四捨五入後的回傳值比較；任一個有值時，沒有評價的課程不回傳。
  - 排序欄位由參數決定：可以在排序子句中依參數選擇不同的值。不論升降冪，空值一律排最後。
  - 這題最複雜，建議分成多個 CTE，一個 CTE 只做一件事。

#### U02 課程基本資料與併入鏈（T2，中等）

- **用到的表**：`course`、`department`、`course_offering`、`remark`、`internal_review`、`external_review`
- **題目**：給定課號，列出這門課的基本資料、所屬系所與學院、它最終併入的課程（沒有併入時等於自己）、所有最終會併入本課的課程（含多層，依課號排序的兩個陣列），以及分數、計數、AI 摘要與最近一次開課學期。不論課程狀態都要回傳。
- **提示**：
  - 往下找最終課程、往上找併入本課的課程都是遞迴問題（遞迴 CTE），方向相反。A→B→C 時，查 A 得到 C，查 C 得到 {A, B}。
  - 已併入的舊課程沒有班次，所以分數為空值、計數為 0。

#### U03 歷年開課班次與教師（T2，中等）

- **用到的表**：`course_offering`、`course_term`、`offering_instructor`、`instructor`、`remark`、`grade_report`
- **題目**：給定課號，列出目前屬於該課程的所有班次（Active 與 Cancelled 都要），每列包含班次資訊、教師代號與姓名陣列、該班次的已公開評價數與平均分數，以及是否有 Published 的成績。依學年度由新到舊、學期由大到小、`class_code`（空值在前）、`serial_no` 排序。
- **提示**：
  - 合授的班次有多位教師，評價數不能被教師數放大（第 3 節第 1 點）。
  - 「是否有」可以用「存在」條件得到布林值。
  - 沒有評價的班次 `avg_score` 為空值。

#### S01 產生 AI 摘要所需的課程資料（T2，中等）

- **用到的表**：`course`、`department`、`course_offering`、`remark`、`internal_review`、`external_review`、`external_article`、`remark_tag`、`moderation_log`、`grade_report`
- **題目**：`course_code` 有值時，回傳該課程（已併入或已刪除時回傳 0 列）；為空時，回傳需要重新生成摘要的最終課程（判斷條件見檔頭要求 3）。每門課列出基本資料、查詢所在交易的開始時間、讀取當下的 `ai_summary_updated_at`、分數與計數、最多 10 個常見標籤、最近 `max_remarks` 份已公開評價（JSON 陣列），以及每個有成績的班次的最新一份成績（最多 8 個班次，JSON 陣列）。
- **提示**：
  - 交易開始時間：PostgreSQL 的時間函數有的回傳交易開始時間、有的回傳實際執行當下，查 Date/Time Functions 的說明。
  - JSON 欄位：查 PostgreSQL 的 JSON 建構函數與 JSON 聚合函數；聚合時可以指定元素順序。鍵名要與檔頭一致。
  - `recent_remarks` 不得包含任何作者資訊，匿名與否都一樣。
  - 「每班次最新一份、最多 8 個班次」是兩層的「取前幾名」：先每班次取一份，再取前 8 個班次。
  - 要求 3 的條件很多，逐條寫成「存在」條件再用「或」組合，比較好檢查。

#### B02 站外文章管理與待處理清單（T2，中等）

- **用到的表**：`external_article`、`external_review`、`remark`、`course_offering`
- **題目**：列出站外文章，每列包含文章資料、由該文章產生且狀態不是 Deleted 的站外評價數、這些評價對應的班次（JSON 陣列，依 `offering_id` 排序，沒有時為空陣列），以及是否待處理（文章為 Active 或 Broken，且評價數為 0）。`pending_only` 為真時只列待處理的文章並依 `crawled_at` 由舊到新，否則由新到舊；最後依 `article_id`。`status`、`platform`、`is_multi_course`、`q`（標題部分比對）有值時篩選。
- **提示**：
  - 沒有評價的文章也要列出（外部連接），JSON 陣列要是空陣列而不是空值。
  - 排序方向由參數決定。
  - `q` 裡的萬用字元要當成一般字元。

#### N01 〔MongoDB〕零結果搜尋詞排行（T3，困難）

- **用到的集合**：`search_events`（欄位見 [`docs/spec/nosql_spec.md`](../../../../docs/spec/nosql_spec.md) 2.1 節：`ts`、`q_norm`、`result_count`、`visitor_id`）
- **題目**：在 `since`（含）到 `until`（不含）之間、`q_norm` 不是空字串的搜尋事件中，依 `q_norm` 分組，算出總搜尋次數、零結果次數、零結果比例、零結果搜尋中的不同訪客數，以及最近一次搜尋的時間與結果數。只保留零結果次數至少 `min_count`、且最近一次仍然查無結果的詞。依不同訪客數、零結果次數由多到少，再依 `q_norm` 排序，取前 `limit` 筆。
- **提示**：
  - aggregation pipeline 的階段大致是：篩選 → 排序 → 分組 → 篩選 → 整理欄位 → 排序 → 限制筆數。
  - 分組前先依時間由新到舊排序，分組時取「第一筆」就是最近一次。
  - 「只數零結果的不同訪客」：分組時把符合條件的 `visitor_id` 收進集合再數集合大小；不符合條件的不要放進集合（查 `$$REMOVE`）。
  - 最後要去掉 `_id`，欄位型態見檔頭。

#### N02 〔MongoDB＋SQL〕高瀏覽但評價少的課程（T3，困難）

- **用到的集合與表**：`course_view_events`（`ts`、`course_code`、`visitor_id`）；`course`、`department`、`course_offering`、`remark`
- **題目**：MongoDB 部分：在時間範圍內依 `course_code` 計算瀏覽次數與不同訪客數，取不同訪客數最多的前 `top_n` 個。SQL 部分：API 把結果拆成三個等長陣列傳入；把每個課號對應到最終課程（多個舊課號對到同一門課時相加），忽略不存在的課號與最終課程已刪除的課號，再算出最終課程的已公開評價數、`recent_since` 之後公開的評價數與每份評價的訪客數，只保留評價數不超過 `max_remarks` 的課程，排名後取前 `limit` 筆。
- **提示**：
  - 三個陣列要依位置一起展開成多列：PostgreSQL 的陣列展開函數可以一次展開多個陣列，或帶出位置編號。
  - 對應到最終課程同 U02 的遞迴。
  - `rank` 從 1 開始、不並列，與 X03 的排名函數不同。
  - 評價數為 0 時 `visitors_per_remark` 為空值。

### MC-Chiang-777

#### M03 學期、課程、教師對應到班次（T1，簡單）

- **用到的表**：`course_offering`、`course_term`、`course`、`offering_instructor`、`instructor`
- **題目**：給定學年度與學期，列出該學期 Active、且所屬課程為 Active 的班次。`course_code`、`instructor_id`、`q`（目前課名或當期課名的部分比對）有值時同時篩選。每列包含班次資訊、課程名稱，以及該班次全部教師的代號與姓名陣列。依課號、`class_code`（空值在前）、`serial_no` 排序，取前 `limit` 筆。
- **提示**：
  - 用 `instructor_id` 篩選時，陣列仍要列出該班次的**全部**教師。如果直接用教師條件過濾連接後的列，其他教師就不見了；篩選與組陣列要分開做（例如用「存在」條件篩班次）。
  - 合授班次只能出現一次。
  - 兩個陣列都依 `instructor_id` 排序，位置一一對應。

#### U04 評價列表（T2，困難）

- **用到的表**：`remark`、`internal_review`、`external_review`、`external_article`、`course_offering`、`course_term`、`course`、`offering_instructor`、`instructor`、`remark_tag`、`comment`、`remark_like`、`bookmark`、`app_user`
- **題目**：給定課號，列出該課程的已公開評價。`kind`、`offering_id`、`instructor_id`、`tag` 有值時同時篩選。每列包含評價的種類、所屬班次與課程、班次的教師陣列、四項分數與平均分數、分數來源、標籤陣列、讚數、Visible 留言數、目前的使用者（`viewer_id`）是否按讚、是否收藏、是否為作者、公開與修改時間、作者顯示名稱；站內評價另有內文，站外評價另有文章的代號、平台、標題、網址、發文時間與狀態。依 `sort` 指定的方式排序並分頁。
- **提示**：
  - 建議分成幾個 CTE：教師陣列（一個班次一列）、標籤陣列（一份評價一列）、留言數（一份評價一列），最後再和評價連接，計數就不會被放大。
  - 種類由評價出現在哪一張子類別表決定，兩張子類別表都用外部連接，再看哪一邊有對應。
  - `liked_by_me`、`bookmarked_by_me` 是「存在」問題；`viewer_id` 為空時為假。
  - `author_display` 的三種情況見第 2 節，用條件運算式依序判斷。`is_mine` 只在 `viewer_id` 等於站內作者時為真，匿名也一樣。
  - 單份評價的 `avg_score` 是四項分數的平均，注意整數相除（第 3 節第 4 點）。
  - 三種排序最後都依 `remark_id` 由大到小，讓順序完全確定。

#### U05 單篇評價與留言（T2，中等）

- **用到的表**：U04 的表，加上 `comment` 的內容與留言者的 `app_user`
- **題目**：給定 `remark_id`，回傳 U04 的全部欄位，另加評價狀態與留言（JSON 陣列）。評價為 Published 時任何人都看得到；不是 Published 時只有站內作者本人或 Admin 看得到，否則回傳 0 列。留言依建立時間、`comment_id` 由舊到新；一般讀者只看到 Visible，Admin 另外看到 Hidden，Deleted 一律不含。每個留言元素包含留言者顯示名稱（帳號已刪除時為 `已刪除的使用者`）、內容、狀態、時間與是否為自己的留言。
- **提示**：
  - 先寫好 U04，這題的欄位幾乎可以照搬。
  - 可見性是一個 `WHERE` 條件：「是 Published，或是作者本人，或是 Admin」。
  - JSON 陣列：查 PostgreSQL 的 JSON 建構與聚合函數；沒有留言時要是空陣列。
  - Admin 讀取匿名評價時，`author_display` 仍是 `匿名`。

#### U06 各班次成績分布（T2，中等）

- **用到的表**：`grade_report`、`course_offering`、`course_term`、`offering_instructor`、`instructor`
- **題目**：給定課號（`offering_id` 有值時只看該班次），列出該課程每一份 Published 的成績資料，附上班次資訊與教師陣列，並標出每個班次中哪一份是最新一份（`is_latest`，每個班次恰好一份為真）。不要把多份成績合併或加總。班次依學年度由新到舊、學期由大到小、`offering_id`；同一班次內最新一份在前，其餘依 `submitted_at`、`report_id` 由新到舊。
- **提示**：
  - 「每個班次中排第一的那份」是 window function 的典型用法：在每個班次內依時間編號，編號 1 就是最新一份。
  - Pending 與 Rejected 的成績不出現。

#### U07 我的評價、留言、投稿與狀態（T2，中等）

- **用到的表**：`internal_review`、`remark`、`comment`、`grade_report`、`course_offering`、`course`
- **題目**：給定 `user_id`，把該使用者寫的站內評價（`remark`）、留言（`comment`）與投稿的成績（`grade`）合併成一張清單，各種狀態都要列出；`item_type` 有值時只列該種。每列包含項目代號、所屬評價、所屬班次目前的課程與學期、狀態、是否匿名、內容前 100 字、建立與修改時間（成績用 `submitted_at` 與 `reviewed_at`）。依建立時間由新到舊，再依 `item_type`、`item_id` 由大到小，並分頁。
- **提示**：
  - 和 B04 一樣是把三種來源「疊起來」的集合運算；三段的欄位數、順序、型態要一致，某一種沒有的欄位用型態正確的空值補上。
  - 留言的課程要經過它所屬的評價找到班次。
  - 取字串前幾個字，查 PostgreSQL 的字串函數。

#### U08 我的收藏（T2，簡單）

- **用到的表**：`bookmark`，加上 U04 的表
- **題目**：給定 `user_id`，列出他的所有收藏：收藏時間、評價目前是否為 Published（`is_available`），再接 U04 的全部欄位（以 `user_id` 當作 `viewer_id`）。評價不是 Published 時，除了 `remark_id` 以外的 U04 欄位都要是空值（陣列為空陣列、布林為假），不能透露內容。依收藏時間由新到舊、`remark_id` 由大到小，並分頁。
- **提示**：
  - 可以重用 U04 的寫法，再用條件運算式依 `is_available` 決定每個欄位要不要遮掉。
  - 收藏的評價被隱藏後仍要列出，所以不能用狀態篩掉收藏。

#### X01 評價甜度與實際高分比例的落差（T3，困難）

- **用到的表**：`course`、`course_offering`、`remark`、`grade_report`
- **題目**：對已公開評價數至少 `min_remarks`（且至少 1 份）、至少一個班次有 Published 成績的最終課程（`dept_code` 有值時只看該系所），算出平均甜度，以及各班次最新一份成績的 A+、A、A- 比例相加後、再對班次取平均的高分比例。兩個值各自在這些課程中算百分位排名（（名次 − 1）÷（課程數 − 1），同值同名次，只有一門課時為 0），兩者相減得到 `gap`。依 `direction` 篩選與排序，取前 `limit` 筆。
- **提示**：
  - 每個班次只用最新一份成績：先用 window function 在每個班次內編號，取第一名。
  - 空白比例當 0 再相加。
  - PostgreSQL 有一個排名函數的定義正好是（名次 − 1）÷（總數 − 1），查 window function 文件。排名要用四捨五入後的值，所以先四捨五入、再排名。
  - 百分位只在篩選後的課程中計算，所以篩選要在排名之前完成。

#### X05 標籤共現與分數關聯（T3，困難）

- **用到的表**：`remark`、`remark_tag`、`internal_review`、`external_review`
- **題目**：母體是至少有一個標籤的已公開評價（`kind` 有值時只看該種），數量為 N。對每一對標籤（`tag_a` 小於 `tag_b`），算出同時帶有兩者的評價數、各自出現的評價數、lift（`pair_count × N ÷ (tag_a_count × tag_b_count)`）、同時帶有兩者的評價的平均分數、母體的平均分數，以及兩者的差。只回傳 `pair_count` 至少 `min_pair_count` 的組合，依 lift 由大到小、`pair_count` 由多到少、`tag_a`、`tag_b` 排序，取前 `limit` 筆。
- **提示**：
  - 「一對標籤」可以把 `remark_tag` 和自己連接（self join），條件是同一份評價、而且 `tag_a` 小於 `tag_b`，每對才只出現一次。
  - 字串比較要用位元組順序（C collation），查 PostgreSQL 的 `COLLATE`。
  - N、單一標籤計數、成對計數是三個不同粒度的彙總，各自算好再組合。
  - 平均分數是每份評價四項分數的平均，再對評價取平均。

## 5 檢查與測試

以下指令都在**專案根目錄**執行，例子用 U08，換成自己的代號即可（測試檔名用小寫，例如 `test_u08.py`）。更完整的說明見 [`docs/team/sql_guide.md`](../../../../docs/team/sql_guide.md) 第 2、5、6 節。

### 5.1 第一次使用前

1. 專案根目錄要有 `.env`（複製 `.env.example` 後填入 wangLJ1015 私下給的連線資訊）。跑測試要 `TEST_DATABASE_URL_DIRECT`，試寫查詢要 `DATABASE_URL_DIRECT`；N01、N02 另外要 `MONGODB_URI`、`MONGODB_TEST_DB`。
2. 安裝套件：

   ```bash
   uv sync --project backend
   ```

3. 確認環境沒問題，應該全部通過：

   ```bash
   uv run --project backend python -m pytest backend/tests/queries/test_mechanism.py
   ```

   這個測試用示範查詢 [`backend/tests/queries/demo/D01.sql`](../../../tests/queries/demo/D01.sql) 跑完整個流程，可以打開它看填好的查詢檔長什麼樣子。

### 5.2 邊寫邊試：把測試資料放進自己的開發 branch

測試用的資料不是正式資料，而是每個測試檔開頭的 `DATASET`（多數查詢共用 [`support/scenarios.py`](../../../tests/queries/support/scenarios.py) 的「校園」資料，檔案開頭列出所有使用者、系所、教師、課程與班次）。想實際看到這些資料：

```bash
uv run --project backend python scripts/query_sandbox.py U08
```

這會在自己開發 branch 建立 `query_sandbox` schema 並放入 U08 的測試資料，不會動到 `public`。之後在 Neon 的 SQL Editor（或 psql）先執行 `SET search_path TO query_sandbox;`，就能查看各表內容、一段一段試寫查詢。在 SQL Editor 試寫時，把 `%(user_id)s` 這類參數暫時換成實際的值、`%%` 換回 `%`；貼回查詢檔時記得改回來。

寫進查詢檔之後，也可以直接執行查詢檔看結果。先寫一個參數檔（沒列出的參數視為空值；這個檔不要 commit）：

```json
{"user_id": 4, "limit": 20, "offset": 0}
```

```bash
uv run --project backend python scripts/query_sandbox.py U08 --run params.json
```

建議的試寫順序：先把最內層的 CTE 單獨執行，確認列數和內容對了，再往外加一層。計數類的欄位，用 sandbox 的資料手算一兩個值對照。

### 5.3 跑自己的測試

```bash
uv run --project backend python -m pytest backend/tests/queries/test_u08.py
```

每個測試會跑兩次：

| 標記 | 做什麼 | 要看嗎 |
|---|---|---|
| `[fake]` | 用 Python 算出的預期結果比對自己，確認測試本身沒寫錯 | 不用，永遠通過 |
| `[sql]` | 把測試資料寫進 test branch 的臨時 schema，執行你的查詢檔，逐列逐欄比對 | **要，這是你的結果** |
| `[mongo]` | N01、N02 的 MongoDB 部分，執行你的 pipeline | N01、N02 要看 |

查詢檔還空白時 `[sql]` 顯示 `xfailed`（待完成）。標記之間有內容後就會真的執行，**全部 `passed`、沒有 `failed` 才算完成**。

只看 `[sql]`，並在第一個失敗時停下來：

```bash
uv run --project backend python -m pytest backend/tests/queries/test_u08.py -k sql -x
```

只跑某一個測試（名稱見測試檔裡的 `def test_...`）：

```bash
uv run --project backend python -m pytest "backend/tests/queries/test_u08.py::test_order"
```

測試不會留下資料：每次執行都建立一個名稱隨機的 schema，結束時刪除，多人同時跑也不會互相影響。

### 5.4 測試沒過時

1. **先看訊息屬於哪一類**：

   | 訊息 | 原因 |
   |---|---|
   | `缺少環境變數 TEST_DATABASE_URL_DIRECT` | 專案根目錄（不是 `backend/`）沒有 `.env`，或變數名稱不對，見 5.1 |
   | `回傳欄位與檔頭的 returns 不同` | `SELECT` 的欄位名稱、數量或順序不對 |
   | `回傳欄位的型態與檔頭的 returns 不同` | 型態不符，見 `sql_guide.md` 4.4 的型態表與第 3 節第 11 點 |
   | `用了檔頭沒有列出的參數` | 參數名稱打錯 |
   | `查詢中的百分號要寫成 %%` | 見第 3 節第 9 點 |
   | `U08 的結果與預期不同` | 內容不對，訊息會列出參數，以及「第幾列的哪一欄：預期多少、實際多少」 |
   | `psycopg.errors.SyntaxError` 等 | SQL 本身的錯誤，PostgreSQL 會標出位置 |
   | `ReadOnlySqlTransaction` | 查詢寫入了資料；查詢只能是一個唯讀語句 |

2. **讀失敗的那個測試**：測試名稱就是它檢查的情況（例如 `test_hidden_remark_is_listed_without_content`），內容會寫出用的參數與預期值，旁邊常有註解說明為什麼。
3. **用 5.2 的方法重現**：用同樣的參數在 sandbox 執行，對照資料手算。
4. **還是覺得預期錯了**：預期值由測試檔與 [`support/oracles.py`](../../../tests/queries/support/oracles.py)（依目錄要求用 Python 計算，沒有 SQL）產生，可以讀它確認某條要求的意思。仍有疑問就開 `bug` Issue 指派給 wangLJ1015，附上測試名稱與你的算法。**不要修改測試**（H-08）。

### 5.5 交出前的自我檢查

- [ ] 分支名稱是 `sql/<GitHub 帳號>/<任務代號>`（一個批次的 Issue 一個分支，例如 `sql/MC-Chiang-777/J15`），從最新的 `main` 開出來。
- [ ] 這批每一題的測試全部 `passed`，`[sql]`（或 `[mongo]`）沒有 `failed` 或 `xfailed`。
- [ ] 檔頭與標記沒有被改到。下面這個測試會逐字比對每個查詢檔的檔頭，應該全部通過：

  ```bash
  uv run --project backend python -m pytest backend/tests/queries/test_contract.py
  ```

- [ ] 只改了這批自己的查詢檔（N02 是兩個檔），一個查詢一個 commit。用下面的指令確認差異只有這些檔：

  ```bash
  git diff --stat main
  ```

- [ ] 標記之間只有一個唯讀語句，參數都用 `%(名稱)s`，沒有把值拼進字串。
- [ ] 對照檔頭的 `requirements`、`edge cases`、`test points` 逐條確認，再對照本檔第 3 節的陷阱。測試通過不代表每條都有測到。
- [ ] 能用自己的話說明每一段在做什麼。現場展示時助教會問。
- [ ] （選做）在 sandbox 用 `EXPLAIN ANALYZE` 看執行計畫。效能在 P11 才正式量測，覺得會慢的地方寫在 PR 說明。

### 5.6 PR 上的自動檢查

開 PR 後，GitHub Actions 會自動跑下列檢查，PR 頁面下方會顯示結果；失敗時點 **Details** 看紀錄。

| 檢查 | 內容 | 常見的失敗原因 |
|---|---|---|
| 後端測試 | 在乾淨的 PostgreSQL 上跑全部測試，包含你的查詢 | 本機有過、CI 沒過時，先檢查排序是否完全確定：排序鍵相同的列，順序可能因執行環境而不同 |
| 關卡腳本 | `scripts/gate.py`：只有 `sql/` 分支能改標記之間的內容、檔頭沒被改、沒有機密 | 分支名稱取錯、改到別人的查詢檔或檔頭 |
| PR 對應 Issue | PR 說明要有 `Closes #<批次 Issue 編號>` | 忘了寫 |
| 機密掃描 | 沒有連線字串、密碼 | 不小心 commit 了 `.env` |
| 文件連結 | Markdown 的相對連結都指得到檔案 | 查詢 PR 通常不會碰到 |

### 5.7 Review 別人的查詢

Reviewer 依 `CONTRIBUTING.md` 的順序（wangLJ1015 → SuperYoruko → MC-Chiang-777 → wangLJ1015）。在本機切到對方的分支跑一次測試：

```bash
git fetch origin
```

```bash
git switch sql/MC-Chiang-777/U08
```

```bash
uv run --project backend python -m pytest backend/tests/queries/test_u08.py -k sql
```

接著看三件事：是否符合檔頭的每一條要求（尤其是測試沒涵蓋的部分）、看不看得懂、有沒有明顯的效能問題（例如對每一列都重跑一次大型子查詢）。意見寫在 PR 上，由作者自己修改；reviewer 不直接改別人的查詢（H-11）。

本檔的提示和檔頭、測試不一致時，以檔頭為準，並在批次的 Issue 提出。
