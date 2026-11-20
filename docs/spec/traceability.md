# 追溯表

> 2026-11-11 新增，2026-11-12 依藍圖 3.0.1 節的 P0 裁決與 3.0.2 節的補充修訂（R-01～R-13）修訂，2026-11-16 依 3.0.4 節（P4 剖析裁決）修訂，供 P0 查核「每條 BR 都能對應到 API、約束或查詢」與「課程要求對照沒有空缺」。
> 簡寫：DD＝`data_dictionary.md`、API＝`api_spec.md`、QC＝`query_catalog.md`、SM＝`state_machines.md`、TX＝`transactions.md`、NS＝`nosql_spec.md`、PG＝`pages.md`、DR＝`design_rationale.md`。

## 1 業務規則

| 規則 | 約束（DD） | API | 查詢（QC） | 其他 |
|---|---|---|---|---|
| BR-01 訪客可瀏覽、不存訪客 | 沒有訪客的表 | 身分「訪」的端點：API-07～15 | M01～M03、U01～U06 | NS 3：訪客只以 cookie 識別碼記錄行為 |
| BR-02 註冊後才能互動 | `app_user` | API-01；身分「註」的端點：API-16～28 | — | PG 3 |
| BR-03 Admin 為額外授權 | `ADMIN.user_id` Not Null, Unique | API-58 | A01、A02 的 `admin_id` | SM 6 |
| BR-04 密碼雜湊（bcrypt）、帳號狀態 | `password_hash`；`account_status` CHECK | API 1.2（每次請求檢查、bcrypt）、API-02、API-05 | A01、A02 | TX W-02、W-03；DR 10 |
| BR-05 | 已刪除 | | | |
| BR-06 只能改自己的 | `INTERNAL_REVIEW.author_id`、`COMMENT.user_id` | API-17、18、24、25 回 403 | U07 | TX AL-02、AL-04；SM 3 投稿不能修改 |
| BR-07 課號與識別碼唯一 | `COURSE` PK、`course_identifier` Unique | API-53 回 409 | M01、U02 | |
| BR-08 班次以學期＋流水號識別 | `COURSE_OFFERING` Unique* | API-55 回 409 | M03、U03 | |
| BR-09 當期課名 | `COURSE_TERM.course_name` Not Null；`COURSE_OFFERING` 以複合外鍵參照 `COURSE_TERM` | API-55、56（409 `name_conflict`） | QC 通用要求 15；U01 要求 2、U03 | TX W-24、AL-21 |
| BR-10 至少一位教師 | 交易內檢查（DD COURSE_OFFERING 註） | API-55、56 回 422 | M03、U03 | TX W-24 |
| BR-11 教師系所可空、姓名不唯一 | `INSTRUCTOR.dept_code` 可空、Set Null | API-51、52 | M02 | |
| BR-12 學期表示 | `term` CHECK {1, 2, 3} | API 1.1 | X02 要求 2 | |
| BR-13 互斥且完全特化 | G-01 deferred constraint trigger | API-16、42 在同一交易建立兩張表 | U04 的 `kind` | TX W-04、W-18 |
| BR-14 四項分數 1–5 | 四個分數欄 CHECK | API-16、17、36、42 回 422 | U04 | |
| BR-15 涼度方向 | DD REMARK 註 | — | — | PG P-07 顯示說明 |
| BR-16 平均分數不存 | 沒有 `avg_score` 欄 | RemarkItem 的 `avg_score` | QC 通用要求 6 | |
| BR-17 AI 標籤 | `REMARK_TAG` | API-37 | U01、U04、X05 | API 9 標籤抽取；TX W-28 |
| BR-18 分數來源與 AI 標註 | `score_source` CHECK | RemarkItem `is_ai_generated`、API-36 | U04 | SM E7；PG P-03 |
| BR-19 評價狀態 | `REMARK.status` CHECK | API-29～35 | U04 要求 1、U05 要求 1 | SM 1、2 |
| BR-20 站內評價由使用者或 Admin 發表 | `INTERNAL_REVIEW.author_id` | API-16 | — | SM R1 |
| BR-21 | 已刪除 | | | |
| BR-22 須審核、不能審自己 | — | API-30、31 回 403 `self_review` | B01 `is_own` | SM R5、R6；TX W-14 |
| BR-23 修改後回待審、不保留舊版 | 沒有版本表 | API-17 | U04 只回 Published | SM R3 |
| BR-24 匿名 | `is_anonymous` | API 1.4 RemarkItem | QC 通用要求 10；U04、U05、B01 | |
| BR-25 不存全文、網址只收一次 | `original_url` Unique；DD 標準化規則 | API-40 回 409 | B02 | AGENTS.md H-14 |
| BR-26 站外評價來自文章、評論班次 | `EXTERNAL_REVIEW.article_id`、`REMARK.offering_id` Not Null | API-42 | U04 文章欄位 | |
| BR-27 AI 抽取或估算分數 | `score_source = AI` | — | — | 藍圖 P4；SM E1 |
| BR-28 多課文章由 Admin 建立 | `is_multi_course` | API-42 | B02 | SM E2 |
| BR-29 Admin 改站外分數與標籤 | `action` 含 `EditScore`、`EditTag` | API-36、37 | B04 | SM E7、E8 |
| BR-30 來源平台 | `platform` CHECK {PTT, Dcard} | API-40 | B02 | |
| BR-31 互動需登入 | — | API-19～23 身分「註」 | — | PG 3 |
| BR-32 留言單層 | `COMMENT` 沒有上層留言欄位 | API-23 | U05 `comments` | |
| BR-33 收藏一次、歷史另記 | `BOOKMARK` PK | API-21、22 | U08 | TX T-01；NS 2.3；DR 3 |
| BR-34 讚一次、可取消、讚數另存 | `REMARK_LIKE` PK；`REMARK.like_count` ≥ 0 | API-19、20 | U04 `like_count`；QC 通用要求 12 | TX T-01、W-07；NS 2.3；DR 6 |
| BR-35 成績對應班次 | `GRADE_REPORT.offering_id` Not Null | API-26 | M03、U06 | BR-47 |
| BR-36 十等第比例、人數可空 | `pct_*`、`class_size` 可空 | API-26 | U06 | |
| BR-37 不可全空、0–100、加總 ≤ 102 | `pct_*` CHECK、不可全空、加總 CHECK | API-26 回 422 | — | Q-05 |
| BR-38 第一份直接公開、Admin 投稿直接公開 | `status`、`reviewer_id` 可空 | API-26、44、45 | B03、X04 | SM 4（G1a～G1c）；TX T-03、W-12、W-22 |
| BR-39 不累加、預設最新一份 | DD GRADE_REPORT 註 | API-14 | U06 `is_latest`、X01 要求 2、B03 | PG P-03 |
| BR-40 AI 摘要 | `ai_summary` | API-11、59 | S01 | API 9 |
| BR-41 只存最新、依版本時間覆寫、失效後重新生成 | `ai_summary_updated_at` | API-59 | S01 要求 1、3 | TX T-07、W-27、第 5 節（摘要失效） |
| BR-42 Admin 管理評價 | `action` 含 `Move` | API-29～37、42 | B01 | SM 1、2 |
| BR-43 課程整併與舊課名導向 | `merged_into`；`COURSE_TERM` 主鍵 | API-11 `redirect_to`、API-47、48（409 `term_conflict`） | U01 要求 2、3；U02；B05 | TX T-05、W-23、AL-20 |
| BR-44 軟刪除、Cascade 限核准名單 | DD 共通約定 | 沒有硬刪除的端點（主檔以 API-64～67 變更狀態） | — | AGENTS.md H-06；DR 3 |
| BR-45 管理紀錄 | `MODERATION_LOG`（評價）、`COMMENT_MODERATION_LOG`（留言）、兩者的 `action` CHECK（R-10） | 7.1～7.2 節的寫入端點 | B04（合併兩張紀錄表）、X04 | TX T-06 |
| BR-46 不解除 Admin | 不提供 `ADMIN` 刪除 | API-57 停權 | A02 | SM U2 |
| BR-47 `system` 使用者 | DD USER 註、種子資料 | API-02 拒絕 | A01、B03 `is_system_submitter` | |
| BR-48 刪除帳號 | `username`、`email` Unique 不釋出 | API-06；API-01 回 409 | QC 通用要求 10 | SM U4 |
| BR-49 主檔新增、修改與狀態變更 | 四張主檔的 `status` CHECK；DD 共通約定 | API-49～56、API-64～67 | M01、M02（`include_deleted`）、U02、U03 的 `status` | SM 第 7 節；TX W-24、W-30、AL-18、AL-19 |
| BR-50 併入不成環 | G-12 trigger | API-48 回 409 `merge_cycle` | U01、U02 的併入鏈 | TX W-23 |
| BR-51 近期未開課 | — | API-11 `is_recently_offered` | U02 `last_offered_*`（只算 Active 班次，QC 通用要求 14） | PG P-03 |
| BR-59 已刪除與已停開的主檔 | 四張主檔的 `status` | API 1.1「主檔狀態」；API-07～14、16、26、35、42、48 | QC 通用要求 14；M01～M03、U01～U03、S01、X03、N02 | SM M8；TX AL-10、AL-18；PG P-03 |
| BR-52 課程分數同權、顯示筆數 | — | API-10、11 | QC 通用要求 6；U01 要求 6 | |
| BR-53 撤回、退回重送、恢復 | — | API-17、18、33 | — | SM R4、R8、R9；TX AL-08 |
| BR-54 同文章同班次唯一 | G-10 trigger | API-35、42 回 409 | B02 | TX W-16、W-18 |
| BR-55 爬蟲建立單課評價 | `is_multi_course` | — | — | SM E1；藍圖 P4 |
| BR-56 對不到班次進待處理 | 不建立 `REMARK` | API-39、42 | B02 `is_pending` | SM 5 |
| BR-57 文章狀態與下架 | `EXTERNAL_ARTICLE.status` CHECK | API-41 | B02 | SM A4、E4；TX W-21 |
| BR-58 留言隱藏與恢復 | `COMMENT.status`；`COMMENT_MODERATION_LOG`（R-10） | API-38、63 | U05 `comments`、B04 | SM C4、C5；TX W-19、W-29 |

## 2 課程要求

依 `CLAUDE.md`「課程對實作的硬性要求」（摘自 `docs/course/DB115-1_project.pdf`）。

| 課程要求 | 規格位置 | 落實階段 |
|---|---|---|
| 圖形介面（網站），前後端分離、透過 API 溝通，client-server 架構 | API 全文；PG 全文；AGENTS.md 技術棧 | P5、P8 |
| 至少兩個前端連同一個後端，展示資料同步與併行控制 | API 8（SSE）；TX 2（T-01～T-07）；PG 5 | P10 |
| 至少一個關聯式資料庫（交易資料）與一個 NoSQL 資料庫（行為資料，至少被一項分析使用） | DD 全文；NS 1、2；QC N01、N02 | P2、P6 |
| 關聯式資料庫至少 10 張表、至少一張表上萬筆 | DD 19 張表（R-10 新增 `COMMENT_MODERATION_LOG`，3.0.4 新增 `COURSE_TERM`）；藍圖 P4 關卡（各表筆數達標）、D-07（`REMARK_LIKE`） | P2、P4 |
| 盡量使用真實資料，取不到就生成合理資料；效能分析放大量資料 | BR-55、BR-56；NS 6（合成資料）；QC 1.1（perf branch）；藍圖 P4、P11 | P4、P6、P11 |
| 建立索引 | DD 實作約定（索引）；NS 5；QC 1.1 | P2、P6、P11 |
| 交易管理與併行控制 | TX 全文（2.1、3.1 節防止的併行異常，第 6 節讀取交易）；DR 8 | P5、P10 |
| 刪除以 status 處理，不無差別 Cascade | DD 共通約定；BR-44、BR-49；SM 全文（含第 7 節主檔）；DR 3 | P2 |
| 只涵蓋一般使用者與業務經營者 | API 1.2（三種身分）；PG 3 | P5、P8 |
| GitHub 有程式碼、資料庫備份、README | NS 8（MongoDB 備份）；藍圖 P2（備份腳本）、P12 | P12 |
| 報告列出至少 10 個功能的 SQL／NoSQL 指令（≥ 5 操作、≥ 5 分析、≥ 1 NoSQL） | QC 6（7 個操作、7 個分析，其中 2 個用 MongoDB） | P3、T 軌、P12 |
| 12/14 繳交、12/16 現場展示 | 藍圖第 6 節 | P12 |

## 3 藍圖決策與規格缺口

| 編號 | 落實位置 |
|---|---|
| D-01 MongoDB Atlas | NS 全文 |
| D-02 讀取由組員寫，交易內的鎖定與檢查由 agent 寫 | QC 全文；TX 4（允許清單） |
| D-03 索引由 agent、改寫由組員 | QC 1.1 |
| D-04 檢查者只讀 | 不在 `docs/spec/` 範圍（`docs/roles/checker.md`） |
| D-05 Docker Compose 還原 | 不在 `docs/spec/` 範圍（藍圖 P12） |
| D-06 最新兩個學期全部（11/20 改，3.0.7 P4-19）、歷史只補被引用的 | BR-51、BR-56；藍圖 P4 |
| D-07 `REMARK_LIKE` 大量資料只在 perf branch | QC 1.1；QC U04 效能目標 |
| D-08 SSE | API 8；PG 5 |
| D-09 報告與影片在專案外 | 不在 `docs/spec/` 範圍 |
| D-10 JWT httpOnly cookie、每次檢查狀態 | API 1.2；BR-04 |
| G-01 互斥且完全特化 | DD REMARK 註（trigger）；BR-13 |
| G-02 `Move`、`EditTag` | DD MODERATION_LOG；BR-29、BR-42、BR-45 |
| G-03 管理紀錄涵蓋留言、文章下架、整併 | DD MODERATION_LOG 註；BR-43、BR-45、BR-57；SM C4、E4 |
| G-04 主檔的刪除；BR-10 改寫 | 11/12 由 R-01 改寫：主檔以狀態欄位軟刪除。DD 共通約定；BR-10、BR-44、BR-49、BR-59；SM 第 7 節 |
| G-05 不解除 Admin | BR-46；DD ADMIN 註 |
| G-06 `system` 使用者 | BR-47；DD USER 註 |
| G-07 爬蟲評價的初始狀態 | BR-55；SM E1 |
| G-08 評價狀態轉移 | BR-19、BR-53；SM 1、2 |
| G-09 成績規則 | BR-37～BR-39；DD GRADE_REPORT 註；SM 4 |
| G-10 同文章同班次唯一、網址標準化 | BR-25、BR-54；DD EXTERNAL_ARTICLE、EXTERNAL_REVIEW 註 |
| G-11 刪除帳號、沒有忘記密碼 | BR-48；SM U4；API-05、06 |
| G-12 併入不成環 | BR-50；DD COURSE 註；U01、U02 |
| G-13 `ai_summary_updated_at`、批次更新 | BR-41；DD COURSE；S01；TX T-07 |
| G-14 課程分數算法 | BR-52；QC 通用要求 6 |
| G-15 對不到班次只存文章 | BR-56；B02 |
| G-16 `app_user`、`timestamptz`、`CHECK` | DD 實作約定 |
| G-17 真實資料剖析 | BR-07、BR-11 備註（P4 處理） |
| G-18 中文搜尋 | QC U01 要求 2（部分比對，11/15 定案） |
| BR-15、BR-23、BR-37 的推論 | 已確認，見 `business_rules.md` 備註 |

## 4 P0 待決定事項的裁決（11/12）

P0 實作者列出的 Q-01～Q-10、第一輪檢查的建議 5、10 與第三輪檢查的問題 1～3，已由 wangLJ1015 裁決，全文見 `docs/plan/roadmap.md` 3.0.1 節；補充修訂期間列出的 Q-11 的裁決記在 3.0.2 節（R-11）。全部已定案，規格已依裁決修訂。

| 編號 | 問題 | 裁決 | 落實位置 |
|---|---|---|---|
| Q-01 | 爬蟲自動建立的單課站外評價沒有執行的 Admin，要不要記錄 `Create`？ | 不寫 `MODERATION_LOG`，以 `score_source = AI` 辨識 | BR-45、BR-55；DD MODERATION_LOG 註；SM E1 |
| Q-02 | 作者的修改不寫管理紀錄，單憑紀錄無法判斷隱藏前的狀態 | 只有 Published 可以隱藏，恢復一律回到 Published；Deleted 不能恢復 | BR-53；SM R7、R8、E5；TX AL-08；API-32、33 |
| Q-03 | 成績投稿能否修改或撤回？ | 送出後不能修改或撤回，有誤時重新投稿 | BR-06 備註；SM 4；TX W-13（保留編號） |
| Q-04 | Admin 能否審核自己投稿的成績？ | Admin 的投稿直接公開，`reviewer_id` 填自己、審核時間等於送出時間；站內評價維持 BR-22 | BR-38；DD GRADE_REPORT 註；SM G1c；TX W-12、W-22；API-26、44、45；QC B03、S01、X04 |
| Q-05 | 比例加總 ≤ 102 是否加 schema 的 `CHECK`？ | schema 加 `CHECK`，API 也驗證（已核准的 schema 變更） | BR-37；DD GRADE_REPORT 註 \*\*；API-26 |
| Q-06 | 停權、恢復帳號、設為 Admin 沒有對應的評價 | 本期不記錄 | BR-45；SM U2、U3 與第 6 節 |
| Q-07 | 後臺是否提供成績匯入介面？ | 成績匯入以 P4 腳本執行，後臺不提供匯入介面 | BR-35 備註；API 9；PG P-14 |
| Q-08 | H-03 是否涵蓋 ETL 與自動測試的讀取？ | H-03 只適用 `backend/app/`；ETL 與測試可以讀取資料庫，但不得重做查詢清單中任何查詢的功能 | TX 4.1；API 9 |
| Q-09 | 被隱藏的留言能否恢復？ | 可以：`MODERATION_LOG` 新增可為空的 `comment_id`（外鍵指向留言），值域新增 `RestoreComment`（已核准的 schema 變更）（`comment_id` 的做法已由 R-10 取代：留言的紀錄改存 `COMMENT_MODERATION_LOG`） | BR-45、BR-58；DD MODERATION_LOG；SM C4、C5；TX W-19、W-29；API-15、38、46、63；QC U05、B04 |
| 檢查 5 | 健康檢查的連線測試不在寫入交易內 | 列為 H-03 允許清單中唯一的非交易例外 | TX AL-17 |
| Q-10 | Q-09 的 `comment_id` 是否加約束：(1) `comment_id` 有值若且唯若 `action` 為 `HideComment` 或 `RestoreComment`；(2) 留言確實屬於同一列的 `remark_id` | 兩項都加（已核准的 schema 變更）：`MODERATION_LOG` 加 `CHECK`；`COMMENT` 加 (`comment_id`, `remark_id`) Unique，`MODERATION_LOG` 以複合外鍵參照。寫入交易只負責寫入正確的值（已由 R-10 取代：兩項約束與 `COMMENT` 的 Unique 都撤銷） | DD COMMENT、MODERATION_LOG；TX 1.1、W-19、W-29；SM C4 |
| Q-11 | R-01 只決定主檔新增 `status`，沒有規定什麼情況下可以刪除或停開，以及刪除後參照它的寫入如何處理 | 照暫定做法定案，記為藍圖 3.0.2 節的 R-11 | BR-49、BR-59；SM 第 7 節；API-64～67；TX W-30、AL-18、AL-19 |
| P0-r3 問題 1 | 摘要失效以交易開始時間記錄，晚開始的摘要工作仍可能用失效前的資料蓋掉失效 | 改用樂觀鎖：S01 回傳讀取當下的 `ai_summary_updated_at`，W-27 只在該值未變時寫入；失效時以 `clock_timestamp()` 更新該欄位。讀取後發生過任何失效，寫回一律被拒絕。不改 schema | TX 1、T-07、W-27、第 5 節；QC S01；DD COURSE 註 |
| P0-r3 問題 2 | 修改班次（API-56）先鎖班次再更新課程，與全域鎖定順序相反 | 改為先鎖課程、後鎖班次 | TX W-24、AL-15、第 5 節 |
| P0-r3 問題 3 | 修改系所名稱與修改班次時摘要失效的範圍 | 修改系所名稱不讓摘要失效（已知限制）；修改班次只有 S01 用到的欄位改變才讓摘要失效 | BR-41；TX W-24、第 5 節；API 7.6 節 |
| 檢查 10 | U04 依讚數排序在 300 萬筆讚下的效能；藍圖範例用 cursor 分頁 | 保留 `REMARK_LIKE`，`REMARK` 新增 `like_count`，按讚與取消在同一交易更新兩者（刻意的反正規化，已核准的 schema 變更）；U04 用 limit／offset，效能目標只要求前 10 頁；keyset 分頁留到 P11 比較 | BR-34；DD 共通約定、REMARK；TX T-01、W-07；API-13；QC 通用要求 12、U04 |

## 5 P0 補充修訂（11/12）

wangLJ1015 依課程簡報檢視凍結後的規格，裁決的補充修訂 R-01～R-13，全文見 `docs/plan/roadmap.md` 3.0.2 節。R-10 取代 R-02 與 Q-10；R-11 是 Q-11 的裁決。

| 編號 | 內容 | 落實位置 |
|---|---|---|
| R-01 主檔狀態 | `DEPARTMENT`、`INSTRUCTOR`、`COURSE` 新增 `status` {Active, Deleted}，`COURSE_OFFERING` 新增 `status` {Active, Cancelled} | DD 四張主檔、共通約定；BR-44、BR-49、BR-51、BR-59；SM 第 7 節；API 1.1、API-07～14、16、26、35、42、48、64～67；QC 通用要求 14、M01～M03、U01～U03、S01、X03、N02；TX W-04、W-12、W-16、W-18、W-23、W-24、W-30、AL-05、AL-10、AL-12、AL-15、AL-18、AL-19；PG P-03、P-17；DR 3 |
| R-02 管理紀錄的冗餘 | `comment_id → remark_id` 為遞移相依，列為第二處刻意反正規化（已由 R-10 取代，不再適用） | DR 5（R-10 的分解）、DR 6 |
| R-03 按讚與收藏的歷史 | 目前狀態存關聯式資料庫，事件存 MongoDB | NS 1、2.3、4、5、6；API-19～22；TX 1（廣播）；BR-33、BR-34；DR 3 |
| R-04 空值 | 每個可為空欄位的理由 | DR 7 |
| R-05 隔離等級 | 每個情境防止的併行異常；多查詢的讀取端點用 `REPEATABLE READ READ ONLY` | TX 1、2.1、3.1、第 6 節；API 1.1（讀取交易）；DR 8 |
| R-06 待驗證的函數相依 | (`course_code`, `academic_year`, `term`) → 當期課名，P4 剖析證實成立，11/16 拆出 `COURSE_TERM`（藍圖 3.0.4 節 P4-3） | DD COURSE_TERM、COURSE_OFFERING；BR-09、BR-43；DR 4、5、11；TX W-23、W-24 |
| R-07 Admin 直接公開的辨識 | 以審核者的 `user_id` 等於 `submitter_id` 辨識 | DD GRADE_REPORT 註；QC X04 要求 3、6 |
| R-08 密碼雜湊 | bcrypt | API 1.2、API-01、API-05；BR-04；DR 10 |
| R-09 設計說明 | 新增 `design_rationale.md` | DR 全文 |
| R-10 拆出留言的管理紀錄 | 新增 `COMMENT_MODERATION_LOG`；`MODERATION_LOG` 只記評價的動作，拿掉 `comment_id` 與 `HideComment`、`RestoreComment`；撤銷 Q-10 的兩項約束與 `COMMENT` 的 Unique；取代 R-02 與 Q-10，讓每張表都達到 BCNF 與 4NF | DD 共通約定、COMMENT、MODERATION_LOG、COMMENT_MODERATION_LOG；BR-45、BR-58；SM 第 3 節；TX 1.1、T-06、W-19、W-29；API-46；QC B04、S01；PG P-15；DR 1、2、3、4、5、6、7 |
| R-11 主檔刪除的前提（Q-11） | 系所底下沒有 Active 的課程、教師沒有參與任何班次、課程沒有任何班次且沒有併入關係，才能刪除；班次停開不設前提，但停開後不能再發表評價、建立站外評價、投稿成績或移入評價；參照非 Active 主檔的寫入回 422，修改非 Active 的主檔回 409；主檔的狀態變更不寫管理紀錄 | BR-49、BR-59；SM 第 7 節；API 1.1、7.6 節、API-64～67；TX W-24、W-30、AL-18、AL-19 |
| R-12 整併目標已刪除 | 來源課程非 Active 回 409，目標課程非 Active 回 422 | API-48；TX W-23 |
| R-13 成績不得審核自己的投稿 | Admin 核准或退回自己投稿的成績回 403 `self_review`，含投稿後才被設為 Admin 的情況 | BR-38；SM G2、G3；API 1.3、API-44、45；TX W-22、AL-07；QC B03、X04；DD GRADE_REPORT 註；PG P-14 |

## 6 仍待決定的事項

目前沒有。Q-11 已照暫定做法定案，記為 R-11（見第 4、5 節）。新的待決定事項依序從 Q-12 編號。
