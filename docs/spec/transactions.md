# 交易與併行控制

> 2026-11-11 新增，依開發藍圖 P5 的 T-01～T-07、D-02、`AGENTS.md` 的資料庫約定、`state_machines.md`；2026-11-12 依藍圖 3.0.1 節的 P0 裁決修訂。
> 第 2 節是併行情境；第 3 節是每個寫入動作 W-xx 的步驟；第 4 節是寫入交易內由 agent 撰寫的鎖定與狀態檢查，也就是關卡腳本的允許清單（D-02、H-03）。
> 本檔描述做法，不寫出 SQL。寫入 SQL 由 agent 在 P5 撰寫；本檔以外的讀取一律屬於組員的查詢（`query_catalog.md`）。

## 1 共通約定

| 項目 | 約定 |
|---|---|
| 交易範圍 | 一個寫入 API 請求就是一個交易；MongoDB 寫入、Gemini 呼叫、SSE 廣播都在交易之外 |
| 隔離等級 | 一律 `READ COMMITTED`（PostgreSQL 預設）；本專案沒有需要 `SERIALIZABLE` 的情境 |
| 連線 | API 走 Neon pooled 端點：不用 session 層級的 `SET`、advisory lock、`LISTEN/NOTIFY`；需要時用交易層級的 `SET LOCAL` 與 `pg_advisory_xact_lock` |
| 時間 | 寫入的時間欄位一律取資料庫的 `now()`（同一交易內一致），不用應用程式時鐘。例外只有 `ai_summary_updated_at`：摘要失效時取 `clock_timestamp()`（第 5 節）；W-27 寫回時取 S01 讀取時的 `data_as_of`，由背景工作以參數傳入，不取寫回交易的 `now()`（T-07） |
| 鎖定順序 | 同一交易要鎖多種列時，一律依此順序：`app_user` → `course`（依 `course_code` 遞增）→ `course_offering`（依 `offering_id` 遞增）→ `external_article` → `remark`（依 `remark_id` 遞增）→ `comment` → `grade_report` |
| 重試 | 遇到死結（`40P01`）或序列化失敗（`40001`）時整筆交易重試，最多 3 次，仍失敗回 `409 concurrent_conflict` |
| 廣播 | 交易提交成功後才廣播 SSE 事件（`api_spec.md` 第 8 節）；回滾時不廣播 |

### 1.1 資料庫錯誤與 HTTP 的對應

| 來源 | SQLSTATE | HTTP 與 `code` |
|---|---|---|
| 唯一性（主鍵、Unique、G-10 trigger） | `23505` | 409 `duplicate`（T-01 用 `ON CONFLICT DO NOTHING`，不會走到這裡） |
| 外鍵不存在 | `23503` | 422 `validation_error`，`details.field` 填對應的請求欄位 |
| CHECK、Not Null | `23514`、`23502` | 422 `validation_error`（API 應先驗證，走到這裡表示驗證有遺漏） |
| 併入成環（G-12 trigger） | 自訂 `NT012` | 409 `merge_cycle` |
| 特化不完整（G-01 trigger，提交時） | 自訂 `NT001` | 500 `internal_error`（程式錯誤，測試必須抓到） |
| `MODERATION_LOG` 的留言約束（`moderation_log_comment_action_chk`、`moderation_log_comment_fk`，依約束名稱辨識） | `23514`、`23503` | 500 `internal_error`（寫入程式錯誤，不是使用者輸入的問題；測試必須抓到） |
| 死結、序列化失敗 | `40P01`、`40001` | 重試後 409 `concurrent_conflict` |

自訂 SQLSTATE 由 P2 的 trigger 使用，P5 依上表對應。

## 2 併行情境 T-01～T-07

| 編號 | 情境 | 寫入動作 | 隔離等級 | 鎖定方式 | 衝突時 |
|---|---|---|---|---|---|
| T-01 | 同一人連按兩次讚或收藏；多人同時對同一份評價按讚 | W-07、W-08 | READ COMMITTED | 靠主鍵 (`user_id`, `remark_id`)：新增時 `ON CONFLICT DO NOTHING`，取消時直接刪除該列。按讚另外在同一交易更新 `REMARK.like_count`（檢查 10）：只有真的新增一列時才加 1、真的刪除一列時才減 1，以「目前值加減 1」的單一 `UPDATE` 完成，同一份評價的計數更新由列鎖依序執行，不會遺失 | 兩次都回 200，結果只有一列、`like_count` 只加 1；取消不存在的讚也回 200、`like_count` 不變；多人同時按讚時 `like_count` 等於 `REMARK_LIKE` 的列數 |
| T-02 | 兩位 Admin 同時審同一份評價（成績同理） | W-14、W-22 | READ COMMITTED | 先 AL-02（AL-07）以 `FOR UPDATE` 鎖住該列並檢查，再條件式 `UPDATE ... WHERE status = 'Pending'`；後到的一方等鎖釋放後讀到新狀態 | 輸的一方回 409 `state_conflict`，不寫管理紀錄 |
| T-03 | 兩人同時送出同班次第一份成績 | W-12 | READ COMMITTED | AL-05 以 `FOR NO KEY UPDATE` 鎖住班次列，再用 AL-06 檢查是否已有 Published；同一班次的投稿與成績審核因此依序執行 | 不回錯誤：先拿到鎖的成為 Published，後到的看到已有 Published，存為 Pending |
| T-04 | 作者修改時 Admin 正在審核 | W-05、W-14 | READ COMMITTED | 樂觀鎖：請求帶 `expected_updated_at`，鎖列後比對，`UPDATE` 條件也包含 `updated_at = expected_updated_at` | 不相同回 409 `stale_version`；前端提示重新整理 |
| T-05 | 課程整併時有新評價寫入 | W-23 | READ COMMITTED | 單一交易：先取交易層級 advisory lock（所有整併共用一把），依序鎖兩門課（AL-12）、來源課程的所有班次（AL-13，`FOR UPDATE`）。新評價的外鍵檢查需要班次列的 `KEY SHARE` 鎖，會等整併提交後才寫入，因此每份在整併時已存在的評價都會被記到 `Move` | 來源已併入他課回 409 `state_conflict`；成環回 409 `merge_cycle`；新評價只是延後寫入，不回錯誤 |
| T-06 | 狀態變更與管理紀錄 | W-14～W-19、W-21、W-23、W-29 | READ COMMITTED | 狀態更新與 `MODERATION_LOG` 新增在同一交易；任一步失敗整筆回滾 | 回對應錯誤；不得出現有狀態變更卻沒有紀錄，或有紀錄卻沒有變更 |
| T-07 | 舊的 AI 摘要工作蓋掉新的；摘要工作與摘要失效交錯 | W-27 | READ COMMITTED | 樂觀鎖（11/12 裁決，P0-r3 問題 1）：S01 回傳讀取當下的 `ai_summary_updated_at`（`summary_version`），W-27 以條件式 `UPDATE` 寫回，條件是 `ai_summary_updated_at` 仍與 `summary_version` 相同（兩者皆為空也算相同）。S01 讀取之後，只要有另一個摘要工作寫入或任何一次失效（第 5 節）提交，這個欄位就已改變，寫回一律被拒絕 | 0 列被更新時丟棄這次結果並記錄，不視為錯誤；課程留待下一批重新生成（失效的課程仍符合 S01 要求 3） |

P5 關卡：T-01～T-07 都有多執行緒測試，重複跑 20 次皆穩定（藍圖 P5）。T-07 的測試至少涵蓋三種交錯：(1) 兩個摘要工作讀到同一版本，只有先寫回的成功；(2) 失效交易先開始、尚未提交時 S01 讀取（讀到失效前的資料），失效提交後 W-27 才寫回，寫回必須被拒絕，課程維持失效狀態；(3) S01 在失效提交之後才讀取，寫回成功。P10 把 T-01～T-05 做成可在畫面上重現的展示腳本。

## 3 寫入動作

「檢查」欄的 AL-xx 見第 4 節。所有動作都先通過 `api_spec.md` 的欄位驗證與身分檢查。

| 編號 | 動作（API） | 步驟 | 檢查與鎖定 | 失敗時 |
|---|---|---|---|---|
| W-01 | 註冊（API-01） | 新增 `app_user`（Active、email 轉小寫、密碼雜湊） | 無；依 Unique 判斷重複 | 409 `duplicate` |
| W-02 | 修改密碼（API-05） | 驗證目前密碼 → 更新 `password_hash` | AL-01 | 422 |
| W-03 | 刪除自己的帳號（API-06） | 驗證密碼 → `account_status` 改為 Deleted（條件：目前為 Active） | AL-01 | 422 |
| W-04 | 發表站內評價（API-16） | 新增 `REMARK`（Pending、User）與 `INTERNAL_REVIEW`，兩者同一交易（G-01 在提交時檢查） | 無；班次以外鍵檢查 | 422 |
| W-05 | 作者修改評價（API-17） | 鎖列檢查 → 條件式更新 `REMARK`（分數、`status = Pending`、`updated_at = now()`）與 `INTERNAL_REVIEW` | AL-02；本人、站內、狀態為 Pending／Published／Rejected、版本相同（T-04） | 403、404、409 |
| W-06 | 作者撤回（API-18） | 鎖列檢查 → `status` 改為 Deleted、`updated_at = now()` | AL-02；本人、不是 Deleted | 403、404、409 |
| W-07 | 按讚與取消（API-19、20） | 按讚：檢查評價為 Published → 新增 `REMARK_LIKE`（`ON CONFLICT DO NOTHING`）→ 有新增一列時 `REMARK.like_count` 加 1。取消：刪除該列 → 有刪除一列時 `like_count` 減 1。兩步在同一交易（T-01）；不更新 `updated_at` | AL-03（只在按讚時） | 404 |
| W-08 | 收藏與取消（API-21、22） | 收藏：檢查評價為 Published → 新增 `BOOKMARK`（`ON CONFLICT DO NOTHING`）。取消：刪除該列。沒有計數欄位 | AL-03（只在收藏時） | 404 |
| W-09 | 留言（API-23） | 檢查評價為 Published → 新增 `COMMENT`（Visible） | AL-03 | 404 |
| W-10 | 修改留言（API-24） | 鎖列檢查 → 更新內容與 `updated_at` | AL-04；本人、Visible | 403、404、409 |
| W-11 | 刪除留言（API-25） | 鎖列檢查 → `status` 改為 Deleted | AL-04；本人、不是 Deleted | 403、404、409 |
| W-12 | 投稿成績（API-26） | 鎖班次 → 投稿者是 Admin（A02 的 `admin_id`）時直接新增 Published、`reviewer_id` 為自己、`reviewed_at = submitted_at = now()`（Q-04）；否則檢查是否已有 Published → 新增 `GRADE_REPORT`，狀態為 Published 或 Pending（T-03） | AL-05；AL-06（只在投稿者不是 Admin 時） | 422（班次不存在、比例加總超過 102） |
| W-13 | （保留編號：成績投稿修改，Q-03 裁決不提供） | | | |
| W-14 | 核准、退回評價（API-30、31） | 鎖列檢查 → 條件式更新 `status`（核准時另設 `published_at = now()`）→ 新增 `Approve`／`Reject` 紀錄 → 提交後排入標籤抽取（核准時） | AL-02；不是作者本人、Pending、版本相同（T-02、T-04、T-06） | 403 `self_review`、404、409 |
| W-15 | 隱藏、恢復、刪除評價（API-32～34） | 恢復站外評價時先鎖文章（AL-09，`FOR SHARE`）→ 鎖評價檢查 → 恢復時另確認最近一筆狀態紀錄是 `Hide` → 更新 `status` → 新增 `Hide`／`Restore`／`Delete` 紀錄 | AL-09（只在恢復站外評價時）、AL-02、AL-08（只在恢復時） | 404、409 |
| W-16 | 移動評價（API-35） | 鎖目標班次（AL-10）→ 站外評價先鎖文章（AL-09，`FOR UPDATE`）→ 鎖評價檢查 → 更新 `offering_id`、`updated_at` → 新增 `Move` 紀錄 → 目標班次屬於另一門課時，讓原課程的 AI 摘要失效（第 5 節）；站外評價由 G-10 trigger 檢查 BR-54 | AL-10、AL-09（站外）、AL-02 | 404、409 `duplicate`、409 `state_conflict`、422 |
| W-17 | 修改站外評價分數、標籤（API-36、37） | 鎖列檢查 → 分數：更新四項分數、`score_source = Admin`、`updated_at`；標籤：刪除該評價全部 `REMARK_TAG` 後新增、更新 `updated_at` → 新增 `EditScore`／`EditTag` 紀錄 | AL-02；站外、不是 Deleted | 404、409、422 |
| W-18 | 建立站外評價（API-42） | 鎖文章檢查不是 Removed → 新增 `REMARK`（Published、Admin、`published_at = now()`）、`EXTERNAL_REVIEW`、`REMARK_TAG` → 新增 `Create` 紀錄；G-10 trigger 檢查 BR-54 | AL-09（`FOR UPDATE`） | 404、409、422 |
| W-19 | 隱藏留言（API-38） | 鎖列檢查 → `status` 改為 Hidden → 新增 `HideComment` 紀錄，`remark_id` 為留言所屬的評價（取自 AL-04）、`comment_id` 為該留言（T-06）。兩欄的一致性由 schema 約束保證（Q-10），交易只負責寫入正確的值 | AL-04；Visible | 404、409 |
| W-20 | 手動收錄文章（API-40） | 標準化網址 → 新增 `EXTERNAL_ARTICLE`（Active、`crawled_at = now()`） | 無；依 Unique 判斷重複 | 409 `duplicate`、422 |
| W-21 | 變更文章狀態（API-41） | 鎖文章檢查轉移 → 更新 `status` → 改為 Removed 時：鎖住該文章所有 Published 的站外評價（AL-11），改為 Hidden，每份新增一筆 `Hide` 紀錄 | AL-09（`FOR UPDATE`）、AL-11 | 404、409 |
| W-22 | 核准、退回、下架成績（API-44、45） | 鎖該成績所屬的班次（AL-05）→ 鎖成績列檢查（AL-07）→ 條件式更新 `status`、`reviewer_id`、`reviewed_at` | AL-05、AL-07；轉移合法（T-02）。Admin 的投稿不會是 Pending，因此不需檢查是否審核自己（Q-04） | 404、409 |
| W-23 | 課程整併（API-48） | 取 advisory lock → 鎖兩門課並檢查（AL-12）→ 鎖來源課程所有班次（AL-13）→ 為這些班次上的每份評價新增 `Move` 紀錄（AL-14）→ 班次的 `course_code` 改為目標課程 → 來源課程的 `merged_into` 設為目標（G-12 trigger 檢查成環）→ 讓目標課程的 AI 摘要失效（第 5 節，涵蓋只移入成績的情況）（T-05、T-06） | AL-12、AL-13、AL-14 | 404、409 `state_conflict`、409 `merge_cycle`、422 |
| W-24 | 主檔新增與修改（API-49～56） | 新增或更新單一主檔列。新增班次時，同一交易新增至少一列 `OFFERING_INSTRUCTOR`。修改課程（API-54）：以單一 `UPDATE` 完成，只有課名、學分或系所的值實際改變時才同時讓摘要失效（第 5 節）。修改班次（API-56）：依全域順序先鎖課程、再鎖班次（AL-15）→ 更新班次 → `instructor_ids` 有給時刪除該班次全部 `OFFERING_INSTRUCTOR` 再新增 → 只有 `academic_year` 或 `term` 實際改變時，才讓該課程的摘要失效 | AL-15（只在 API-56） | 404、409、422 |
| W-25 | 停權與恢復帳號（API-57） | 鎖對象帳號檢查 → 更新 `account_status` | AL-16；不是自己、不是 `system`、不是 Deleted | 404、409、422 |
| W-26 | 設為 Admin（API-58） | 鎖對象帳號檢查 → 新增 `ADMIN` | AL-16；Active、不是 `system`；已是 Admin 由 Unique 判斷 | 404、409、422 |
| W-27 | 寫入 AI 摘要（背景工作、API-59） | 交易外：S01 取得資料、`data_as_of` 與 `summary_version` → 課程已沒有公開評價與成績時不呼叫 Gemini，摘要為空值；否則呼叫 Gemini。交易內：條件式更新 `ai_summary`、`ai_summary_updated_at = data_as_of`，條件是 `ai_summary_updated_at` 仍等於 `summary_version`（T-07） | 無 | 0 列時丟棄結果 |
| W-28 | 寫入 AI 抽取的站內評價標籤（背景工作） | 交易外：U05 讀內文與 `updated_at`（讀取當下的版本）→ 呼叫 Gemini。交易內：鎖評價檢查仍為 Published 且 `updated_at` 與 U05 讀到的相同 → 刪除該評價全部 `REMARK_TAG` 後新增、`updated_at = now()`（讓摘要批次偵測到，S01 要求 3）；不寫管理紀錄 | AL-02 | 檢查不通過時丟棄結果 |
| W-29 | 恢復留言（API-63） | 鎖列檢查 → `status` 改為 Visible → 新增 `RestoreComment` 紀錄，`remark_id`、`comment_id` 與一致性保證同 W-19（T-06） | AL-04；Hidden | 404、409 |

- 主檔沒有版本欄位，兩位 Admin 同時修改同一列主檔時以後寫入者為準；這是已知取捨，主檔修改頻率很低。
- W-06、W-28 會更新 `updated_at`，讓 AI 摘要批次偵測到變動（S01 要求 3）。代價是作者若在標籤寫入前開啟編輯頁，送出時會得到 409 `stale_version`，重新整理即可；標籤通常在核准後數秒內寫入。
- 刪除列只出現在 W-07、W-08（取消）、W-17、W-28（覆寫標籤）、W-24（取代授課教師），都是 `data_dictionary.md` 允許 `DELETE` 的表。

## 4 寫入交易內的鎖定與狀態檢查（允許清單）

依 D-02，下列讀取由 agent 撰寫，只能出現在第 3 節對應的寫入交易內，P1 的 `scripts/gate.py` 以此為允許清單；清單以外的 `SELECT` 或 MongoDB 讀取一律違反 H-03。新增項目要先改本檔並經 wangLJ1015 同意（H-04）。

| 編號 | 用在 | 讀取內容 | 鎖定 |
|---|---|---|---|
| AL-01 | W-02、W-03 | 目前使用者自己的 `app_user` 列：`password_hash`、`account_status` | `FOR UPDATE` |
| AL-02 | W-05、W-06、W-14～W-17、W-28 | 一份評價：`status`、`updated_at`、`offering_id`、所屬 `course_code`、子類別（站內或站外）、站內的 `author_id`、站外的 `article_id` | `FOR UPDATE`（只鎖 `remark` 列） |
| AL-03 | W-07、W-08、W-09 | 一份評價的 `status` 與所屬 `course_code`（用於 SSE 事件） | 不鎖。與隱藏同時發生時，最多多一個讚或一則留言，不影響一致性 |
| AL-04 | W-10、W-11、W-19、W-29 | 一則留言：`user_id`、`status`、`remark_id` | `FOR UPDATE` |
| AL-05 | W-12、W-22 | 一個班次列（W-22 由成績代號找到其班次），確認存在 | `FOR NO KEY UPDATE`（不擋評價的外鍵檢查） |
| AL-06 | W-12 | 該班次是否已有 `status = Published` 的成績資料（只回答有或沒有） | 不另外鎖；由 AL-05 保證依序 |
| AL-07 | W-22 | 一份成績資料：`status`、`offering_id` | `FOR UPDATE` |
| AL-08 | W-15（恢復） | 該評價最近一筆 `action` 屬於狀態變更（`Create`、`Approve`、`Reject`、`Hide`、`Restore`、`Delete`）的管理紀錄的 `action` | 不鎖；評價列已由 AL-02 鎖住 |
| AL-09 | W-15（恢復站外）、W-16（站外）、W-18、W-21 | 一篇文章的 `status`；W-15、W-16 由評價代號找到其文章 | W-15 用 `FOR SHARE`；W-16、W-18、W-21 用 `FOR UPDATE` |
| AL-10 | W-16 | 目標班次列：確認存在、所屬 `course_code`（判斷是否跨課移動） | `FOR KEY SHARE` |
| AL-11 | W-21（下架） | 該文章所有 `status = Published` 的站外評價的 `remark_id` | `FOR UPDATE`，依 `remark_id` 遞增 |
| AL-12 | W-23 | 來源與目標兩門課：是否存在、`merged_into` | `FOR UPDATE`，依 `course_code` 遞增 |
| AL-13 | W-23 | 來源課程所有班次的 `offering_id` | `FOR UPDATE`，依 `offering_id` 遞增 |
| AL-14 | W-23 | 上述班次上所有評價（不論狀態）的 `remark_id`，直接作為 `Move` 紀錄的來源（新增並讀取在同一個語句） | 不另外鎖；班次已由 AL-13 鎖住 |
| AL-15 | W-24（API-56） | 先由班次代號找到其課程並鎖住課程列，再鎖班次列並讀取 `course_code`、`academic_year`、`term`（判斷是否要讓摘要失效）。兩次讀到的課程不同（期間發生整併）時整筆重試 | 課程列 `FOR NO KEY UPDATE`，班次列 `FOR UPDATE`；順序符合第 1 節 |
| AL-16 | W-25、W-26 | 依 `username` 找到的帳號：`user_id`、`account_status`、是否已有 `ADMIN` 列 | `FOR UPDATE`（只鎖 `app_user` 列） |
| AL-17 | API-62 健康檢查 | 不讀任何表的連線測試語句 | 無。這是允許清單中唯一不在寫入交易內的例外（11/12 裁決，檢查 5） |

### 4.1 H-03 的適用範圍（11/12 裁決，Q-08）

- H-03 與本允許清單只適用 `backend/app/`。`scripts/gate.py` 只掃描這個目錄。
- `backend/migrations/`（G-01、G-10、G-12 的 trigger 函式本體）、ETL 腳本（`scripts/`、`backend/` 下的 ETL 模組，P4 決定位置但不得放在 `backend/app/`）與自動測試可以讀取資料庫，但**不得重做 `query_catalog.md` 中任何查詢的功能**。例如 ETL 可以讀取班次做文章對應與去重，測試可以讀取寫入後的資料驗證狀態；但測試的預期結果必須由 Python 從測試資料獨立算出（藍圖第 4 節），不得用另一段 SQL 算出查詢的答案再比對。
- 這條界線無法完全由工具檢查，P4、P5 的檢查者需逐一確認 ETL 與測試中的讀取沒有重做查詢清單的功能。

## 5 AI 摘要失效

有些寫入會改變課程摘要的輸入，卻沒有留下 S01 可以比對的時間：評價跨課移動後，`Move` 紀錄與 `updated_at` 都跟著評價到了新課程；整併時若來源課程只有成績，成績的時間都是舊的；主檔沒有時間欄位。這些寫入在同一交易內讓相關課程的摘要「失效」：

- 做法：把該課程的 `ai_summary` 設為空值、`ai_summary_updated_at` 設為 `clock_timestamp()`（11/12 裁決，P0-r3 問題 1）。用語句執行當下的時間而不是交易開始時間，確保這個值和失效前任何摘要工作讀到的 `summary_version` 都不同。
- 效果：S01 要求 3 把「摘要為空、時間不為空、且課程仍有公開資料」判定為需要重新生成。S01 讀取時若還沒看到這次失效，它讀到的 `summary_version` 是失效前的值，失效提交後欄位已改變，W-27 寫回會被 T-07 的樂觀鎖拒絕，不論寫回發生在何時；所以失效狀態只會被「讀到失效後資料」的摘要工作取代。在下一輪批次（或 API-59）完成前，課程頁顯示「尚未產生摘要」，這是刻意的取捨：寧可暫時沒有摘要，也不顯示含有已移走評價的舊摘要。
- 使用的寫入：

| 寫入 | 失效的課程 |
|---|---|
| W-16 移動評價 | 目標班次屬於另一門課時，評價原本所屬的課程（移入的課程由 `Move` 紀錄偵測） |
| W-23 課程整併 | 目標課程 |
| W-24 主檔修改 | API-54 實際改變課名、學分或系所的課程；API-56 實際改變 `academic_year` 或 `term` 的班次所屬的課程（S01 只用到班次的這兩個欄位，P0-r3 問題 3） |

- 鎖定：W-23 的課程列已由 AL-12 鎖住；W-24 的 API-54 直接更新課程列，API-56 依 AL-15 先鎖課程再鎖班次，都符合第 1 節的順序。只有 W-16 在鎖住班次與評價之後才更新課程列，與第 1 節相反；和 W-23 同時處理同一門課時可能死結，依第 1 節重試。
- 不失效的情況：
  - 修改系所名稱（API-50）：已知限制（11/12 裁決，P0-r3 問題 3），摘要中的系所名稱可能過時，直到該課下次因其他原因重新生成，或 Admin 以 API-59 重新生成。
  - 修改教師（API-52）與班次的其他欄位：S01 不使用。

