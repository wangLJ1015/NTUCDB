# API 規格

> 2026-11-11 新增，2026-11-12 依藍圖 3.0.1 節的 P0 裁決與 3.0.2 節的補充修訂（R-01、R-03、R-05、R-08、R-10～R-13）修訂，2026-11-16 依 3.0.3 節（P4-2）修訂第 9 節、依 3.0.4 節（P4-3，`COURSE_TERM`）修訂 1.3、API-48、API-55、API-56。依開發藍圖 3.0 節（D-08、D-10）、`business_rules.md`、`state_machines.md`、`transactions.md`、`query_catalog.md`。
> 每個讀取端點對應一個主要查詢代號（`query_catalog.md`）；需要另一個查詢判斷 404 時，在該端點的「查詢」寫明。每個寫入端點對應一個寫入動作 W-xx（`transactions.md`）。程式中不得有這兩份文件以外的讀取（AGENTS.md H-03）。

## 1 共通約定

### 1.1 基本格式

| 項目 | 約定 |
|---|---|
| 路徑 | 一律以 `/api` 開頭；JSON 欄位名稱用 snake_case |
| 內容 | 請求與回應都是 `application/json; charset=utf-8`（SSE 除外） |
| 時間 | ISO 8601 含時區，例如 `2026-11-11T14:03:00+08:00` |
| 分數 | 四項分數為整數 1–5；平均類數值四捨五入到小數第二位，沒有評價時為 `null` |
| 學期 | `academic_year`（整數，如 115）與 `term`（1 上、2 下、3 暑）分開傳 |
| 近期開課 | `is_recently_offered`（BR-51）：課程在設定檔指定的目前學期（`CURRENT_ACADEMIC_YEAR`、`CURRENT_TERM`）或其前一個學期（目前為上學期時是前一學年的下學期，目前為下學期時是同學年的上學期；暑期不算）有 Active 的班次時為 `true`，否則為 `false`，前端顯示「近期未開課」。只用這兩個學期判斷，是因為依 D-06 只有這兩個學期完整匯入，較早的學期只回填被引用的班次，無法判斷當時是否有開課；兩個學期都算，是因為很多課只在上學期或只在下學期開（11/20 改，藍圖 3.0.7 P4-19） |
| 分頁 | 列表端點用 `limit`（預設 20，範圍 1–100）與 `offset`（預設 0）。回應為 `{"items": [...], "limit": n, "offset": n, "has_more": bool}`；API 以 `limit + 1` 呼叫查詢來判斷 `has_more` |
| 讀取交易 | 一個讀取端點依序呼叫多個查詢時（例如 API-12～14 先以 U02 判斷 404 再呼叫主要查詢），這些查詢在同一個 `REPEATABLE READ READ ONLY` 交易中執行，讓一次回應看到同一個快照；只呼叫一個查詢的端點用預設的 `READ COMMITTED`。A02 的身分檢查在資料查詢之前單獨執行，不在這個交易內。清單與理由見 `transactions.md` 第 6 節（R-05） |
| 主檔狀態 | 已刪除的系所、教師、課程與已停開的班次如何顯示見 BR-59。公開端點不回傳已刪除的主檔：課程已刪除時，API-11～14 對訪客與一般使用者回 404，Admin 仍可讀取（回應的 `status` 為 `Deleted`）以便恢復。參照到非 Active 主檔的寫入（例如在已停開的班次發表評價）回 422，`details.field` 指出該欄位（R-01） |
| 寫入回應 | 寫入端點只回傳寫入結果（新的代號、狀態、`updated_at` 等），由 SQL 的 `RETURNING` 取得，不另外查詢；前端需要完整資料時重新呼叫讀取端點 |

### 1.2 身分與登入（D-10）

| 身分 | 簡寫 | 判斷方式 |
|---|---|---|
| 訪客 | 訪 | 沒有有效的登入 cookie |
| 註冊使用者 | 註 | 登入 cookie 有效且 A02 回傳 `account_status = Active` |
| Admin | 管 | 同上，且 A02 回傳的 `admin_id` 不為空 |

- 「身分」欄列出可以呼叫的最低身分：標「訪」者所有人都可呼叫，標「註」者 Admin 也可呼叫。
- 登入成功後，後端發出 JWT，放在 cookie `ntucdb_session`：`HttpOnly`、`SameSite=Lax`、`Path=/api`，正式環境另加 `Secure`；有效期 1 天（12/1 裁決，藍圖 3.0.12 P5-6）；內容只有 `sub`（`user_id`）、`iat`、`exp`。登出只清除 cookie，已發出的 token 在到期前仍有效，停權與刪除由下述 A02 檢查擋下。
- **每次帶 cookie 的請求都以 A02 檢查帳號**（BR-04）：
  - 查不到或 `Deleted`：回 `401 unauthenticated` 並清除 cookie。
  - `Suspended`：回 `403 account_suspended`。
  - 公開端點（身分為「訪」）遇到上述情況時，改以訪客身分處理，不回錯誤。
  - A02 尚未完成時：需登入的端點回 `501`（`query_id: A02`）；公開端點以訪客身分處理。
- 寫入請求（`POST`、`PUT`、`PATCH`、`DELETE`）檢查 `Origin` 標頭必須在設定的前端來源清單中（展示時的兩個前端都要列入），否則回 `403 forbidden`。
- 密碼以 bcrypt 雜湊（11/12 補充修訂，R-08；DB2-05 p35–39），cost 定為 12，由後端以 Python 的 bcrypt 套件產生與驗證：A01 只取回 `password_hash`，比對在應用程式中完成，明文密碼不送進資料庫。bcrypt 只使用前 72 bytes，所以密碼長度上限以 UTF-8 的 72 bytes 計。`password_hash`（60 字元）存進長度 255 的欄位，日後提高 cost 或更換演算法仍放得下。登入成功時，若雜湊記錄的 cost 低於目前設定，以目前 cost 重新雜湊並寫回（W-31，藍圖 3.0.12 P5-3）。
- 登入失敗次數限制（藍圖 3.0.12 P5-4）：依「`login` 正規化後（去除前後空白、轉小寫）＋來源 IP」計數，15 分鐘內失敗 5 次後，該組合在剩餘時間內的登入一律回 `429 too_many_attempts`，不再比對密碼；登入成功時清除該組合的計數。計數放在後端行程的記憶體，後端重新啟動時歸零。
- 訪客識別碼 cookie `ntucdb_vid` 只用於行為紀錄，規格見 `nosql_spec.md` 第 3 節。

### 1.3 錯誤格式與錯誤碼

錯誤回應一律為：

```json
{"error": {"code": "stale_version", "message": "這份評價已被修改，請重新整理後再試", "query_id": null, "details": []}}
```

| HTTP | `code` | 何時 |
|---|---|---|
| 401 | `unauthenticated` | 需要登入但沒有有效 cookie；帳號已刪除或不存在 |
| 401 | `invalid_credentials` | 登入失敗（帳號不存在、密碼錯誤、`system` 帳號，訊息一律相同） |
| 403 | `account_suspended` | 帳號被停權 |
| 403 | `forbidden` | 不是 Admin 卻呼叫管理端點；不是本人卻修改他人資料；`Origin` 不在清單內 |
| 403 | `self_review` | Admin 核准或退回自己的站內評價（BR-22），或核准、退回自己投稿的成績（R-13；包括投稿時還不是 Admin、之後才被設為 Admin 的情況） |
| 404 | `not_found` | 資源不存在，或該身分看不到（例如訪客讀取未公開的評價），不透露資源是否存在 |
| 409 | `state_conflict` | 目前狀態不允許這個操作（`state_machines.md` 沒有這條轉移），包括兩位 Admin 同時審核時輸的一方（T-02） |
| 409 | `stale_version` | 請求帶的 `expected_updated_at` 與目前值不同（T-04） |
| 409 | `duplicate` | 違反唯一性：username、email、文章網址、同文章同班次（BR-54）、已是 Admin、同課同學期的分班代碼（11/16） |
| 409 | `merge_cycle` | 整併會讓併入關係成環（BR-50） |
| 409 | `term_conflict` | 整併的兩門課在同一學期都有課程學期，`details` 列出衝突的學期（BR-43，11/16） |
| 409 | `name_conflict` | 新增班次時，該課該學期已有當期課名，且與請求的 `offering_course_name` 不同（BR-09，11/16） |
| 409 | `concurrent_conflict` | 死結或序列化失敗，自動重試 3 次後仍失敗 |
| 422 | `validation_error` | 欄位格式、範圍、必填檢查失敗，或違反 CHECK／外鍵；`details` 列出 `[{"field": "...", "message": "..."}]` |
| 429 | `too_many_attempts` | 同一帳號與來源 IP 的登入失敗次數超過限制（API-02，第 1.2 節）；回應加 `Retry-After` 標頭（秒） |
| 501 | `query_not_implemented` | 對應的查詢檔仍是空白；`query_id` 填查詢代號（藍圖第 4 節） |
| 500 | `internal_error` | 其他未預期錯誤（不回傳堆疊或 SQL） |
| 503 | `service_unavailable` | 關聯式資料庫連不上 |

**共通錯誤**：下列錯誤適用於所有符合條件的端點，各端點的「錯誤」欄不再重複，只列該端點特有的。

- 身分為「註」或「管」的端點：401 `unauthenticated`、403 `account_suspended`；使用 A02 時另有 501（A02）。
- 身分為「管」的端點：403 `forbidden`。
- 有路徑參數、查詢參數或請求內容的端點：422 `validation_error`。
- 有對應查詢代號的端點：501 `query_not_implemented`。
- 所有寫入端點：403 `forbidden`（`Origin`）、409 `concurrent_conflict`。
- 所有端點：500、503。

MongoDB 寫入失敗不回錯誤，也不影響回應（`nosql_spec.md` 第 4 節）。

### 1.4 共用的回應物件

**OfferingBrief**：`offering_id`、`academic_year`、`term`、`serial_no`、`class_code`、`offering_course_name`、`instructors`（`[{instructor_id, instructor_name}]`）。

**Scores**：`quality`、`coolness`、`sweetness`、`substance`（整數 1–5），另附 `avg_score`（四項平均，BR-16）。

**RemarkItem**（U04、U05、U08 共用）：

| 欄位 | 說明 |
|---|---|
| `remark_id` | |
| `kind` | `internal` 或 `external` |
| `course_code`、`course_name` | 目前所屬課程 |
| `offering` | OfferingBrief |
| `scores` | Scores |
| `score_source` | `User`、`AI`、`Admin` |
| `is_ai_generated` | `score_source = AI` 時為 `true`，前端顯示「此評價由 AI 生成」（BR-18） |
| `tags` | 字串陣列，依字母排序 |
| `like_count`、`comment_count` | 讚數；`Visible` 留言數 |
| `liked_by_me`、`bookmarked_by_me` | 訪客一律 `false` |
| `published_at` | |
| `updated_at` | 評價的版本（`data_dictionary.md` REMARK 註）；作者修改時當作 API-17 的 `expected_updated_at` |
| `author_display` | 站內非匿名：作者 username；作者帳號已刪除：`已刪除的使用者`；匿名：`匿名`；站外：`null`（BR-24、BR-48） |
| `is_mine` | 目前使用者是作者時為 `true`；其他人（含 Admin）一律 `false` |
| `content` | 站內評價內文；站外為 `null` |
| `article` | 站外：`{article_id, platform, title, url, posted_at, link_status}`；站內為 `null` |

匿名評價在任何回應中都不得出現作者的 `user_id`、`username`、`email`，包括管理端點（BR-24）；只有作者本人讀取自己的評價時，才看得到自己是作者。

## 2 帳號

### API-01 `POST /api/auth/register` 註冊

- 身分：訪
- 請求：`username`（3–30 字元，英數字與底線）、`email`（≤ 100 字元，存為小寫）、`password`（8 字元以上，UTF-8 編碼後不超過 72 bytes）
- 回應：`201` `{user_id, username}`，同時設定登入 cookie
- 錯誤：409 `duplicate`（username 或 email 已被使用，含已刪除的帳號，BR-48）
- 寫入：W-01　BR：BR-02、BR-04、BR-48

### API-02 `POST /api/auth/login` 登入

- 身分：訪
- 請求：`login`（username 或 email）、`password`
- 回應：`200` `{user_id, username, is_admin}`，設定登入 cookie
- 錯誤：401 `invalid_credentials`（含 `system`、`Deleted`）；403 `account_suspended`；429 `too_many_attempts`
- 查詢：A01　寫入：W-31（只在需要重新雜湊時）　BR：BR-04、BR-47

### API-03 `POST /api/auth/logout` 登出

- 身分：訪（未登入也回成功）
- 回應：`204`，清除登入 cookie
- 錯誤：僅共通錯誤

### API-04 `GET /api/auth/me` 目前使用者

- 身分：訪
- 回應：`200` `{"user": null}`（訪客）或 `{"user": {user_id, username, email, account_status, is_admin, admin_id, created_at}}`
- 錯誤：僅共通錯誤（帶無效 cookie 時清除 cookie 並回 `user: null`）
- 查詢：A02　BR：BR-03、BR-04

### API-05 `PUT /api/me/password` 修改密碼

- 身分：註
- 請求：`current_password`、`new_password`（同 API-01 的密碼規則）
- 回應：`204`
- 錯誤：422（目前密碼錯誤，`details.field = current_password`）
- 寫入：W-02　BR：BR-04、BR-48（沒有忘記密碼）

### API-06 `DELETE /api/me` 刪除自己的帳號

- 身分：註
- 請求：`password`
- 回應：`204`，清除登入 cookie
- 錯誤：422（密碼錯誤）
- 寫入：W-03　BR：BR-04、BR-48

## 3 主檔與搜尋（公開）

### API-07 `GET /api/departments` 系所列表

- 身分：訪
- 請求：`include_deleted`（預設 `false`；只有 Admin 傳 `true` 才有效，其他人一律視為 `false`）
- 回應：`200` `{"items": [{dept_code, dept_name, college_name, status, course_count}]}`（不分頁）
- 錯誤：僅共通錯誤
- 查詢：M01　BR：BR-07、BR-59

### API-08 `GET /api/instructors` 教師搜尋

- 身分：訪
- 請求：`q`（必填，1–50 字元）、`dept_code`（選填）、`include_deleted`（同 API-07）、`limit`
- 回應：`200` `{"items": [{instructor_id, instructor_name, dept_code, dept_name, status, offering_count}]}`
- 錯誤：僅共通錯誤
- 查詢：M02　BR：BR-11、BR-59

### API-09 `GET /api/offerings` 學期、課程、教師對應到班次

- 身分：訪（發表評價、投稿成績、建立站外評價的表單使用）
- 請求：`academic_year`、`term`（必填）；`course_code`、`instructor_id`、`q`（課名關鍵字）至少一個；`limit`（預設 20，範圍 1–100，不分頁）
- 回應：`200` `{"items": [{course_code, course_name, ...OfferingBrief}]}`，只含 Active 課程的 Active 班次（BR-59）
- 錯誤：422（三個條件都沒給）
- 查詢：M03　BR：BR-08、BR-12、BR-35

### API-10 `GET /api/courses` 課程搜尋

- 身分：訪
- 請求：`q`、`dept_code`、`instructor_id`、`academic_year`、`term`、`tags`（可重複，需全部符合）、`min_quality`、`min_coolness`、`min_sweetness`、`min_substance`、`min_avg`（1–5）、`sort`（`avg_score` 預設、`quality`、`coolness`、`sweetness`、`substance`、`remark_count`、`course_code`）、`order`（`desc` 預設、`asc`）、`limit`、`offset`
- 回應：`200` 分頁，只含 Active 的最終課程（BR-59），每筆：`course_code`、`course_identifier`、`course_name`、`credits`、`dept_code`、`dept_name`、`avg`（Scores 的五個平均值）、`internal_count`、`external_count`、`top_tags`（最多 5 個）、`matched_old_name`（因舊課名命中時為該舊課名，否則 `null`）、`last_offered`（`{academic_year, term}` 或 `null`）、`is_recently_offered`；回應另含 `search_event_id`（`offset = 0` 時由後端產生的事件代號，否則為 `null`）
- 其他：`offset = 0` 時寫一筆搜尋事件到 MongoDB（`nosql_spec.md`）；中文搜尋採部分比對，見 U01 要求 2（G-18）
- 錯誤：僅共通錯誤
- 查詢：U01　BR：BR-43、BR-50、BR-52

## 4 課程頁（公開）

### API-11 `GET /api/courses/{course_code}` 課程基本資料與 AI 摘要

- 身分：訪
- 請求：`referrer`（`search`、`remark`、`bookmark`、`direct`、`other`，預設 `direct`）、`search_event_id`（選填），只用於瀏覽事件
- 回應：`200`：`course_code`、`course_identifier`、`course_name`、`credits`、`status`、`dept`（`{dept_code, dept_name, college_name}`）、`redirect_to`（課程已併入他課時為併入鏈最末端的課號，否則 `null`）、`merged_from`（併入本課的舊課程 `[{course_code, course_name}]`）、`avg`、`internal_count`、`external_count`、`ai_summary`、`ai_summary_updated_at`（`ai_summary` 為空時回 `null`：失效後資料庫中的時間是失效時間，不是摘要生成時間）、`last_offered`、`is_recently_offered`（BR-51，定義見 1.1）
- 其他：`redirect_to` 不為空時前端導向該課程，這次不記瀏覽事件；否則寫一筆課程瀏覽事件到 MongoDB
- 錯誤：404（課程不存在；或課程已刪除且呼叫者不是 Admin）
- 查詢：U02　BR：BR-07、BR-40、BR-41、BR-43、BR-50、BR-51、BR-52

### API-12 `GET /api/courses/{course_code}/offerings` 歷年開課班次

- 身分：訪
- 回應：`200` `{"items": [{...OfferingBrief, status, schedule_text, location_text, remark_count, avg_score, has_grade_report}]}`（不分頁；包含 `Cancelled` 的班次，前端標示「已停開」）
- 錯誤：404（課程不存在：API 先呼叫 U02，回傳 0 列時回 404；課程已刪除且呼叫者不是 Admin 也回 404；課程已併入他課時照常回傳，通常為空列表）
- 查詢：U03（另以 U02 判斷 404）　BR：BR-08、BR-09、BR-10、BR-12

### API-13 `GET /api/courses/{course_code}/remarks` 評價列表

- 身分：訪（登入時帶出 `liked_by_me` 等）
- 請求：`kind`（`internal`、`external`，選填）、`offering_id`、`instructor_id`、`tag`（選填）、`sort`（`newest` 預設、`likes`、`avg_score`）、`limit`、`offset`
- 回應：`200` 分頁，每筆為 RemarkItem
- 分頁：limit／offset；效能目標只要求前 10 頁（`offset < 10 × limit`），keyset 分頁留到 P11 比較（11/12 裁決，檢查 10）。`likes` 排序使用 `REMARK.like_count`
- 錯誤：404（同 API-12）
- 查詢：U04（另以 U02 判斷 404）　BR：BR-13、BR-16、BR-18、BR-19、BR-24、BR-34、BR-48

### API-14 `GET /api/courses/{course_code}/grades` 成績分布

- 身分：訪
- 請求：`offering_id`（選填）
- 回應：`200` `{"items": [{offering: OfferingBrief, reports: [{report_id, class_size, pct: {a_plus, a, a_minus, b_plus, b, b_minus, c_plus, c, c_minus, f}, submitted_at, is_latest}]}]}`；每個班次的 `reports` 依新到舊排序，第一份為預設顯示（BR-39）
- 錯誤：404（同 API-12）
- 查詢：U06（另以 U02 判斷 404）　BR：BR-35～BR-39

### API-15 `GET /api/remarks/{remark_id}` 單篇評價與留言

- 身分：訪
- 回應：`200` RemarkItem，另加 `status`、`comments`（`[{comment_id, user_display, content, status, created_at, updated_at, is_mine}]`，舊到新；一般使用者只看到 `Visible`，Admin 另外看得到 `Hidden` 以便恢復，`Deleted` 一律不回傳）
- 可見範圍：訪客與一般使用者只看得到 Published；作者本人看得到自己任何狀態的評價；Admin 看得到所有狀態（仍不顯示匿名作者）
- 錯誤：404（不存在或不可見）
- 查詢：U05　BR：BR-19、BR-24、BR-32

## 5 評價與互動（註冊使用者）

### API-16 `POST /api/remarks` 發表站內評價

- 身分：註
- 請求：`offering_id`、`quality`、`coolness`、`sweetness`、`substance`（1–5）、`content`（1–5000 字元，不可全為空白）、`is_anonymous`
- 回應：`201` `{remark_id, status: "Pending", updated_at}`
- 錯誤：422（班次不存在或已停開，BR-59）
- 寫入：W-04（R1）　BR：BR-02、BR-14、BR-20、BR-22、BR-24

### API-17 `PATCH /api/remarks/{remark_id}` 作者修改評價

- 身分：註（作者本人）
- 請求：`expected_updated_at`（必填）；`quality`、`coolness`、`sweetness`、`substance`、`content`、`is_anonymous` 至少一個
- 回應：`200` `{remark_id, status: "Pending", updated_at}`
- 錯誤：403 `forbidden`（不是作者）；404；409 `stale_version`；409 `state_conflict`（Hidden、Deleted 或站外評價）
- 寫入：W-05（R2～R4，T-04）　BR：BR-06、BR-23

### API-18 `DELETE /api/remarks/{remark_id}` 作者撤回評價

- 身分：註（作者本人）
- 回應：`204`
- 錯誤：403 `forbidden`；404；409 `state_conflict`（已是 Deleted）
- 寫入：W-06（R9）　BR：BR-06、BR-44、BR-53

### API-19 `PUT /api/remarks/{remark_id}/like`、API-20 `DELETE /api/remarks/{remark_id}/like` 按讚與取消

- 身分：註
- 回應：`200` `{remark_id, liked}`；重複按讚或重複取消都回成功（冪等，T-01）
- 其他：交易提交後，只有真的新增或刪除了一列時，才寫一筆 `like` 或 `unlike` 事件到 MongoDB（`nosql_spec.md` 2.3，R-03）；事件寫入失敗不影響回應
- 錯誤：404（按讚時評價不存在或不是 Published；取消時不檢查狀態）
- 寫入：W-07　BR：BR-31、BR-34

### API-21 `PUT /api/remarks/{remark_id}/bookmark`、API-22 `DELETE /api/remarks/{remark_id}/bookmark` 收藏與取消

- 身分：註
- 回應：`200` `{remark_id, bookmarked}`；冪等（T-01）
- 其他：同 API-19，寫 `bookmark` 或 `unbookmark` 事件（R-03）
- 錯誤：404（收藏時評價不存在或不是 Published）
- 寫入：W-08　BR：BR-31、BR-33

### API-23 `POST /api/remarks/{remark_id}/comments` 留言

- 身分：註
- 請求：`content`（1–1000 字元，不可全為空白）
- 回應：`201` `{comment_id, created_at}`
- 錯誤：404（評價不存在或不是 Published）
- 寫入：W-09（C1）　BR：BR-31、BR-32

### API-24 `PATCH /api/comments/{comment_id}` 修改留言

- 身分：註（留言者本人）
- 請求：`content`
- 回應：`200` `{comment_id, updated_at}`
- 錯誤：403 `forbidden`；404；409 `state_conflict`（不是 Visible）
- 寫入：W-10（C2）　BR：BR-06

### API-25 `DELETE /api/comments/{comment_id}` 刪除留言

- 身分：註（留言者本人）
- 回應：`204`
- 錯誤：403 `forbidden`；404；409 `state_conflict`（已是 Deleted）
- 寫入：W-11（C3）　BR：BR-06、BR-44

### API-26 `POST /api/grade-reports` 投稿成績

- 身分：註
- 請求：`offering_id`、`class_size`（選填，> 0）、`pct`（十個等第，各為 0–100 的數值或 `null`，小數兩位）
- 回應：`201` `{report_id, status}`，`status` 為 `Published`（該班次的第一份，或投稿者是 Admin，Q-04）或 `Pending`
- 錯誤：422（班次不存在或已停開、全部為空、超出 0–100、加總超過 102）
- 寫入：W-12（G1，T-03）　BR：BR-35～BR-38

## 6 我的頁面（註冊使用者）

### API-27 `GET /api/me/activity` 我的評價、留言、投稿

- 身分：註
- 請求：`type`（`remark`、`comment`、`grade`，選填）、`limit`、`offset`
- 回應：`200` 分頁，每筆：`item_type`、`item_id`、`remark_id`（留言所屬評價；評價本身同 `item_id`）、`course_code`、`course_name`、`offering`（`{academic_year, term, serial_no}`）、`status`、`is_anonymous`（只對評價）、`excerpt`（前 100 字；成績為 `null`）、`created_at`、`updated_at`
- 錯誤：僅共通錯誤
- 查詢：U07　BR：BR-06、BR-19、BR-24

### API-28 `GET /api/me/bookmarks` 我的收藏

- 身分：註
- 請求：`limit`、`offset`
- 回應：`200` 分頁，每筆：`bookmarked_at`、`is_available`（評價仍為 Published）、`remark`（`is_available` 為 `true` 時為 RemarkItem，否則只有 `remark_id`）
- 錯誤：僅共通錯誤
- 查詢：U08　BR：BR-33

## 7 管理（Admin）

### 7.1 評價審核與管理

#### API-29 `GET /api/admin/remarks` 評價管理佇列

- 身分：管
- 請求：`status`（預設 `Pending`；可為五種狀態之一）、`kind`、`course_code`、`limit`、`offset`
- 回應：`200` 分頁，每筆為 RemarkItem 另加 `status`、`created_at`、`is_own`（是否為目前 Admin 自己發表，用來停用核准按鈕）、`author_display`（匿名時仍為 `匿名`）、`last_log`（最近一筆管理紀錄 `{action, action_at, reason}` 或 `null`）
- 錯誤：僅共通錯誤
- 查詢：B01　BR：BR-19、BR-22、BR-24

#### API-30 `POST /api/admin/remarks/{remark_id}/approve` 核准

- 身分：管
- 請求：`expected_updated_at`（必填）、`reason`（選填）
- 回應：`200` `{remark_id, status: "Published", published_at}`
- 錯誤：403 `self_review`；404；409 `state_conflict`（不是 Pending，含另一位 Admin 已先處理）；409 `stale_version`（作者在審核期間修改）
- 寫入：W-14（R5，T-02、T-04、T-06）　BR：BR-22、BR-45

#### API-31 `POST /api/admin/remarks/{remark_id}/reject` 退回

- 身分：管
- 請求：`expected_updated_at`、`reason`（必填，1–200 字元）
- 回應：`200` `{remark_id, status: "Rejected"}`
- 錯誤：同 API-30
- 寫入：W-14（R6）　BR：BR-22、BR-45、BR-53

#### API-32 `POST /api/admin/remarks/{remark_id}/hide` 隱藏

- 身分：管
- 請求：`reason`（必填）
- 回應：`200` `{remark_id, status: "Hidden"}`
- 錯誤：404；409 `state_conflict`（不是 Published）
- 寫入：W-15（R7、E3）　BR：BR-42、BR-45

#### API-33 `POST /api/admin/remarks/{remark_id}/restore` 恢復

- 身分：管
- 請求：`reason`（選填）
- 回應：`200` `{remark_id, status: "Published"}`
- 錯誤：404；409 `state_conflict`（不是 Hidden；站外評價的文章已下架）
- 寫入：W-15（R8、E5）　BR：BR-45、BR-53

#### API-34 `POST /api/admin/remarks/{remark_id}/delete` 刪除

- 身分：管
- 請求：`reason`（必填）
- 回應：`200` `{remark_id, status: "Deleted"}`
- 錯誤：404；409 `state_conflict`（已是 Deleted）
- 寫入：W-15（R10、E6）　BR：BR-42、BR-44、BR-45

#### API-35 `POST /api/admin/remarks/{remark_id}/move` 移動到另一個班次

- 身分：管
- 請求：`target_offering_id`、`reason`（必填）
- 回應：`200` `{remark_id, offering_id, updated_at}`
- 錯誤：404；409 `state_conflict`（Deleted）；409 `duplicate`（站外評價違反 BR-54）；422（目標班次不存在、已停開或與原班次相同）
- 寫入：W-16（R11、E9）　BR：BR-42、BR-45、BR-54

#### API-36 `PUT /api/admin/remarks/{remark_id}/scores` 修改站外評價分數

- 身分：管
- 請求：四項分數、`reason`（選填）
- 回應：`200` `{remark_id, score_source: "Admin", updated_at}`
- 錯誤：404；409 `state_conflict`（Deleted）；422（站內評價不可由 Admin 改分數）
- 寫入：W-17（E7）　BR：BR-18、BR-29、BR-45

#### API-37 `PUT /api/admin/remarks/{remark_id}/tags` 修改站外評價標籤

- 身分：管
- 請求：`tags`（0–10 個，每個 1–30 字元，去除前後空白與重複）、`reason`（選填）
- 回應：`200` `{remark_id, tags, updated_at}`
- 錯誤：同 API-36
- 寫入：W-17（E8）　BR：BR-17、BR-29、BR-45

#### API-38 `POST /api/admin/comments/{comment_id}/hide` 隱藏留言

- 身分：管
- 請求：`reason`（必填）
- 回應：`200` `{comment_id, status: "Hidden"}`
- 錯誤：404；409 `state_conflict`（不是 Visible）
- 寫入：W-19（C4）　BR：BR-45、BR-58

#### API-63 `POST /api/admin/comments/{comment_id}/restore` 恢復留言

- 身分：管
- 請求：`reason`（選填）
- 回應：`200` `{comment_id, status: "Visible"}`
- 錯誤：404；409 `state_conflict`（不是 Hidden，包括留言者已刪除）
- 寫入：W-29（C5）　BR：BR-45、BR-58

### 7.2 站外文章

#### API-39 `GET /api/admin/articles` 站外文章與待處理清單

- 身分：管
- 請求：`pending_only`（預設 `false`）、`status`、`platform`、`is_multi_course`、`q`（標題關鍵字）、`limit`、`offset`
- 回應：`200` 分頁，每筆：`article_id`、`platform`、`url`、`title`、`posted_at`、`crawled_at`、`is_multi_course`、`status`、`review_count`（未刪除的站外評價數）、`reviewed_offerings`（`[{offering_id, course_code, academic_year, term}]`）、`is_pending`
- 錯誤：僅共通錯誤
- 查詢：B02　BR：BR-25、BR-28、BR-56、BR-57

#### API-40 `POST /api/admin/articles` 手動收錄文章

- 身分：管
- 請求：`platform`、`url`（套用標準化規則）、`title`、`posted_at`（選填）、`is_multi_course`
- 回應：`201` `{article_id, url}`
- 錯誤：409 `duplicate`（標準化後的網址已收錄）；422（網址不符合 PTT／Dcard 格式，或與 `platform` 不一致）
- 寫入：W-20（A1）　BR：BR-25、BR-30

#### API-41 `PUT /api/admin/articles/{article_id}/status` 變更文章狀態

- 身分：管
- 請求：`status`（`Active`、`Broken`、`Removed`）、`reason`（改為 `Removed` 時必填）
- 回應：`200` `{article_id, status, hidden_remark_ids}`（A4 連帶隱藏的評價）
- 錯誤：404；409 `state_conflict`（不允許的轉移）
- 寫入：W-21（A2～A5）　BR：BR-45、BR-57

#### API-42 `POST /api/admin/articles/{article_id}/reviews` 建立站外評價

- 身分：管
- 請求：`offering_id`、四項分數、`tags`（同 API-37）、`reason`（選填）
- 回應：`201` `{remark_id, status: "Published"}`
- 錯誤：404（文章不存在）；409 `state_conflict`（文章為 Removed）；409 `duplicate`（BR-54）；422（班次不存在或已停開）
- 寫入：W-18（E2）　BR：BR-26、BR-28、BR-42、BR-45、BR-54、BR-56

### 7.3 成績審核

#### API-43 `GET /api/admin/grade-reports` 待審成績與比對

- 身分：管
- 請求：`status`（預設 `Pending`；也可查 `Published`）、`course_code`、`limit`、`offset`
- 回應：`200` 分頁，每筆：`report_id`、`status`、`offering`（OfferingBrief 加 `course_code`、`course_name`）、`class_size`、`pct`、`submitter_display`（username；`system` 顯示「匯入資料」）、`submitted_at`、`is_own`、`current`（該班次目前預設顯示的 Published 成績 `{report_id, class_size, pct}` 或 `null`）、`max_abs_diff`、`published_count`
- 錯誤：僅共通錯誤
- 查詢：B03　BR：BR-38、BR-39

#### API-44 `POST /api/admin/grade-reports/{report_id}/approve`、API-45 `POST /api/admin/grade-reports/{report_id}/reject` 核准、退回或下架成績

- 身分：管
- 請求：`approve` 無；`reject` 必填 `expected_status`（`Pending` 表示退回待審的成績〔G3〕，`Published` 表示下架已公開的成績〔G4〕，即畫面上顯示的狀態），可帶 `reason`（只用於前端提示，不寫入資料庫）（12/6，藍圖 3.0.24 J17-1）
- 回應：`200` `{report_id, status, reviewed_at}`
- 錯誤：403 `self_review`（核准或退回 Pending 的成績時，投稿者是自己，R-13；下架已公開的成績不受限）；404；409 `state_conflict`（核准時不是 Pending；退回時目前狀態與 `expected_status` 不同，例如要退回的待審成績已被另一位 Admin 核准；另一位 Admin 已先處理）；422（`expected_status` 缺少或不是 `Pending`、`Published`）
- 寫入：W-22（G2～G4）　BR：BR-38、BR-45

### 7.4 管理紀錄

#### API-46 `GET /api/admin/logs` 管理紀錄查詢

- 身分：管
- 請求：`target_type`（`remark`、`comment`，選填；不給時兩種都列）、`admin_id`、`action`、`remark_id`、`comment_id`、`course_code`、`from`、`to`（皆選填）、`limit`、`offset`
- 回應：`200` 分頁，同時涵蓋評價與留言的管理紀錄（`MODERATION_LOG`、`COMMENT_MODERATION_LOG`，R-10）。每筆：`target_type`、`log_id`（只在同一種 `target_type` 內唯一）、`action`、`reason`、`action_at`、`admin`（`{admin_id, username}`）、`remark`（`{remark_id, kind, course_code, course_name}`；留言的紀錄為該留言所屬的評價）、`comment_id`（`target_type = comment` 時才有值，否則 `null`）
- 錯誤：僅共通錯誤
- 查詢：B04　BR：BR-45

### 7.5 課程整併

#### API-47 `GET /api/admin/courses/{course_code}/merge-preview` 整併影響範圍預覽

- 身分：管
- 請求：`into`（目標課號，必填）
- 回應：`200` `{"from": course_code, "into": ..., "offerings": [{...OfferingBrief, internal_count, external_count, published_remark_count, grade_report_count, comment_count, like_count}], "totals": {...同上各欄加總}}`
- 錯誤：404（任一課程不存在：API 先以 U02 分別確認來源與目標課程，任一回傳 0 列時回 404）；422（兩者相同）
- 查詢：B05（另以 U02 判斷 404）　BR：BR-43

#### API-48 `POST /api/admin/courses/{course_code}/merge` 執行整併

- 身分：管
- 請求：`into`、`reason`（必填）
- 回應：`200` `{from, into, moved_offering_count, logged_remark_count}`
- 錯誤：404；409 `state_conflict`（來源課程已併入他課，或來源課程已刪除，R-12）；409 `merge_cycle`；409 `term_conflict`（兩門課在同一學期都有課程學期，BR-43）；422（兩者相同，或目標課程已刪除：參照到非使用中的主檔，R-12）
- 寫入：W-23（T-05、T-06）　BR：BR-43、BR-45、BR-50

### 7.6 主檔維護

主檔由 Admin 新增、修改與變更狀態，不做硬刪除（BR-49）。修改端點的請求只帶要改的欄位；主鍵（`dept_code`、`course_code`）不可修改；非 Active 的主檔要先恢復才能修改（409 `state_conflict`）。新增或修改時參照到非 Active 的系所、課程或教師回 422（BR-59）。編輯畫面需要的現有值由 M01、M02（`include_deleted = true`）、U02、U03 取得。

| 編號 | 方法與路徑 | 請求 | 回應 | 特有錯誤 | 寫入 | BR |
|---|---|---|---|---|---|---|
| API-49 | `POST /api/admin/departments` | `dept_code`、`dept_name`、`college_name` | `201` `{dept_code}` | 409 `duplicate` | W-24 | BR-49 |
| API-50 | `PATCH /api/admin/departments/{dept_code}` | `dept_name`、`college_name` | `200` `{dept_code}` | 404；409 `duplicate`（名稱） | W-24 | BR-49 |
| API-51 | `POST /api/admin/instructors` | `instructor_name`、`dept_code`（可空） | `201` `{instructor_id}` | 422（系所不存在） | W-24 | BR-11、BR-49 |
| API-52 | `PATCH /api/admin/instructors/{instructor_id}` | 同上 | `200` `{instructor_id}` | 404；422 | W-24 | BR-11、BR-49 |
| API-53 | `POST /api/admin/courses` | `course_code`、`course_identifier`、`course_name`、`credits`、`dept_code` | `201` `{course_code}` | 409 `duplicate`（課號或識別碼）；422 | W-24 | BR-07、BR-49 |
| API-54 | `PATCH /api/admin/courses/{course_code}` | `course_name`、`credits`、`dept_code`（不含 `merged_into`，整併走 API-48） | `200` `{course_code}` | 404；422 | W-24 | BR-07、BR-43、BR-49 |
| API-55 | `POST /api/admin/offerings` | `course_code`、`academic_year`、`term`、`serial_no`、`class_code`、`offering_course_name`（該課該學期還沒有課程學期時必填；已有時可省略）、`schedule_text`、`location_text`、`instructor_ids`（至少一個） | `201` `{offering_id}` | 409 `duplicate`（學期＋流水號，或同課同學期的分班代碼）；409 `name_conflict`（已有的當期課名與請求不同）；422（沒有教師、課程或教師不存在、需要時沒給課名） | W-24 | BR-08～BR-10、BR-12、BR-49 |
| API-56 | `PATCH /api/admin/offerings/{offering_id}` | 上列除 `course_code` 外的欄位；`instructor_ids` 有給時整批取代（至少一個）；`offering_course_name` 改的是課程學期的課名，同課同學期的所有班次一起改（BR-09） | `200` `{offering_id}` | 404；409 `duplicate`；422 | W-24 | BR-10、BR-49 |
| API-64 | `PUT /api/admin/departments/{dept_code}/status` | `status`（`Active` 或 `Deleted`） | `200` `{dept_code, status}` | 404；409 `state_conflict`（已是該狀態，或不符合刪除前提：仍有 Active 的課程） | W-30（M2、M3） | BR-49、BR-59 |
| API-65 | `PUT /api/admin/instructors/{instructor_id}/status` | `status`（`Active` 或 `Deleted`） | `200` `{instructor_id, status}` | 404；409 `state_conflict`（已是該狀態；刪除時仍參與班次；恢復時系所已刪除） | W-30（M4、M5） | BR-49、BR-59 |
| API-66 | `PUT /api/admin/courses/{course_code}/status` | `status`（`Active` 或 `Deleted`） | `200` `{course_code, status}` | 404；409 `state_conflict`（已是該狀態；刪除時仍有班次、已併入他課或有課程併入；恢復時系所已刪除） | W-30（M6、M7） | BR-43、BR-49、BR-59 |
| API-67 | `PUT /api/admin/offerings/{offering_id}/status` | `status`（`Active` 或 `Cancelled`） | `200` `{offering_id, status}` | 404；409 `state_conflict`（已是該狀態；恢復時課程已刪除） | W-30（M8、M9） | BR-49、BR-59 |

以上端點的身分皆為「管」，另適用共通錯誤。

修改課程（API-54）的課名、學分或系所，或修改班次（API-56）的 `academic_year`、`term` 時，W-24 在同一交易讓該課程的 AI 摘要失效（`transactions.md` 第 5 節），由下一輪批次重新生成；班次的其他欄位 S01 沒有用到，修改時不失效（11/12 裁決，P0-r3 問題 3）。修改系所名稱（API-50）不讓摘要失效，這是已知限制：摘要中的系所名稱可能過時，直到該課下次重新生成，需要時由 Admin 以 API-59 逐課重新生成。修改教師（API-52）不影響摘要，S01 不使用教師姓名。

`COURSE.course_name` 是最新學期課名的刻意冗餘（12/1 補記，藍圖 3.0.11 P4-33）：API-54 改課名時同步最新學期的 `COURSE_TERM`，API-55、API-56 寫入的 `COURSE_TERM` 是最新學期時同步 `COURSE.course_name`，都在同一交易（`transactions.md` W-24）。

### 7.7 帳號管理

#### API-57 `PUT /api/admin/users/{username}/status` 停權或恢復帳號

- 身分：管
- 請求：`status`（`Active` 或 `Suspended`）
- 回應：`200` `{user_id, username, account_status}`
- 錯誤：404；409 `state_conflict`（對象已刪除，或不允許的轉移）；422（對象是自己或 `system`）
- 寫入：W-25（U2、U3）　BR：BR-04、BR-46

#### API-58 `POST /api/admin/users/{username}/admin` 設為 Admin

- 身分：管
- 回應：`201` `{user_id, admin_id}`
- 錯誤：404；409 `duplicate`（已是 Admin）；409 `state_conflict`（對象不是 Active）；422（`system`）
- 寫入：W-26　BR：BR-03、BR-46

### 7.8 AI 摘要

#### API-59 `POST /api/admin/courses/{course_code}/ai-summary` 立即重新生成某課的摘要

- 身分：管
- 回應：`202` `{course_code, queued: true}`；實際生成在背景執行（第 9 節）
- 錯誤：404；409 `state_conflict`（課程已併入他課，不生成摘要）。兩者都以 U02 判斷（0 列為 404；`final_course_code` 不是自己為 409）
- 查詢與寫入：U02、S01、W-27　BR：BR-40、BR-41

### 7.9 分析

#### API-60 `GET /api/admin/analytics/{query_id}` 分析報表

- 身分：管
- 路徑參數 `query_id`：`X01`～`X05`、`N01`、`N02`；請求參數與回應欄位依 `query_catalog.md` 該查詢的參數與回傳欄位，回應為 `{"query_id": ..., "params": {...}, "items": [...]}`
- 錯誤：404（`query_id` 不在清單內）
- 查詢：X01～X05、N01、N02（N02 先跑 MongoDB 部分，再把結果當參數交給 SQL 部分）　BR：見各查詢
- 說明：N01、N02 的 MongoDB 部分經 `transactions.md` AL-23 執行。後端沒有設定 `MONGODB_URI`（例如刻意不接 MongoDB 的本機開發）時，N01、N02 與查詢檔空白時相同，回 501 `query_not_implemented` 與查詢代號，前端顯示等待查詢完成；這時的 501 表示行為資料庫沒有設定，不表示查詢尚未撰寫。開發、測試與正式環境都有設定，不會出現這種情況（12/6，藍圖 3.0.23 P9-3）

## 8 同步（D-08）

### API-61 `GET /api/events` Server-Sent Events

- 身分：訪
- 回應：`text/event-stream`；每 25 秒送一次註解行保持連線；斷線由瀏覽器自動重連
- 事件：後端在**交易提交後**才廣播，內容只帶代號，前端收到後讓相關的 TanStack Query 快取失效並重新讀取，因此事件本身不會洩漏未公開的內容或匿名作者

| `event` | `data` | 觸發的寫入 |
|---|---|---|
| `remark.changed` | `{remark_id, course_code}` | W-04～W-06、W-14～W-18、W-23、W-28 |
| `remark.liked` | `{remark_id, course_code}` | W-07 |
| `comment.changed` | `{remark_id, comment_id}` | W-09～W-11、W-19、W-29 |
| `grade.changed` | `{course_code, offering_id}` | W-12、W-22 |
| `article.changed` | `{article_id}` | W-20、W-21 |
| `course.changed` | `{course_code}` | W-16（跨課移動時的來源課程）、W-23、W-24（API-53～56）、W-27、W-30（API-66、67） |
| `department.changed` | `{dept_code}` | W-24（API-49、50）、W-30（API-64）；前端讓 M01（API-07）的列表重新讀取 |
| `instructor.changed` | `{instructor_id}` | W-24（API-51、52）、W-30（API-65）；前端讓 M02（API-08）的搜尋結果重新讀取 |
| `queue.changed` | `{queue: "remarks" \| "grades"}` | 會改變後臺佇列內容的寫入：W-04～W-06、W-14～W-18、W-21、W-23、W-28（`remarks`）；W-12、W-22（`grades`） |

- 錯誤：僅共通錯誤
- 實作約束：Neon pooled 連線不能 `LISTEN/NOTIFY`，廣播在後端行程內完成；展示時只有一個後端行程。

## 9 背景工作（不是端點）

| 工作 | 觸發 | 讀取 | 寫入 | 失敗處理 |
|---|---|---|---|---|
| 站內評價標籤抽取 | W-14 核准提交後排入 | U05（Admin 身分讀取內文） | W-28：覆寫 `REMARK_TAG` | 失敗不影響核准；記錄錯誤，把該評價放進後端行程記憶體中的重試清單，下一輪 AI 摘要批次開始前先重試清單中的評價（12/2，藍圖 3.0.12 P5-8）。讀取內文（U05）、呼叫 Gemini、寫回（W-28）任一步失敗都放進清單；重試時遇到 Gemini 配額用盡就停止本輪剩下的重試，留在清單中（藍圖 3.0.12 P5-13）。不新增查詢，重試仍經 U05 與 W-28；後端重新啟動時清單清空，寫進已知限制 |
| AI 摘要批次 | 每小時一次，或 API-59 | S01（只取需要更新的課程） | W-27（T-07） | 單門課失敗不影響其他課；Gemini 配額用盡時停止本輪 |
| 爬蟲與匯入 | P4 腳本，手動執行 | 可直接讀取資料庫，但不得重做查詢清單的功能（Q-08，`transactions.md` 4.1） | 文章、單課站外評價（E1）、成績匯入（`system`）；只在 Active 的班次上建立評價與成績，重跑時也要檢查（Admin 可能已停開班次，BR-59） | 可重跑且不產生重複（藍圖 P4）；已存在的站外評價（包括 Admin 依 BR-29 改過分數或標籤的）一律不動，只新增（藍圖 3.0.3） |

## 10 健康檢查

### API-62 `GET /api/health`

- 身分：訪
- 回應：`200` `{"postgres": "ok", "mongodb": "ok" | "down"}`；PostgreSQL 連不上時回 `503`
- 錯誤：503 `service_unavailable`（PostgreSQL 連不上）；MongoDB 連不上不視為錯誤
- 說明：只執行連線測試，不讀業務資料（P1 關卡）
