# 追溯表

> 2026-11-11 新增，供 P0 查核「每條 BR 都能對應到 API、約束或查詢」與「課程要求對照沒有空缺」。
> 簡寫：DD＝`data_dictionary.md`、API＝`api_spec.md`、QC＝`query_catalog.md`、SM＝`state_machines.md`、TX＝`transactions.md`、NS＝`nosql_spec.md`、PG＝`pages.md`。

## 1 業務規則

| 規則 | 約束（DD） | API | 查詢（QC） | 其他 |
|---|---|---|---|---|
| BR-01 訪客可瀏覽、不存訪客 | 沒有訪客的表 | 身分「訪」的端點：API-07～15 | M01～M03、U01～U06 | NS 3：訪客只以 cookie 識別碼記錄行為 |
| BR-02 註冊後才能互動 | `app_user` | API-01；身分「註」的端點：API-16～28 | — | PG 3 |
| BR-03 Admin 為額外授權 | `ADMIN.user_id` Not Null, Unique | API-58 | A01、A02 的 `admin_id` | SM 6 |
| BR-04 密碼雜湊、帳號狀態 | `password_hash`；`account_status` CHECK | API 1.2（每次請求檢查）、API-02、API-05 | A01、A02 | TX W-02、W-03 |
| BR-05 | 已刪除 | | | |
| BR-06 只能改自己的 | `INTERNAL_REVIEW.author_id`、`COMMENT.user_id` | API-17、18、24、25 回 403 | U07 | TX AL-02、AL-04；SM 3 投稿不能修改 |
| BR-07 課號與識別碼唯一 | `COURSE` PK、`course_identifier` Unique | API-53 回 409 | M01、U02 | |
| BR-08 班次以學期＋流水號識別 | `COURSE_OFFERING` Unique* | API-55 回 409 | M03、U03 | |
| BR-09 當期課名 | `offering_course_name` Not Null | API-55、56 | U01 要求 2、U03 | |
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
| BR-33 收藏一次 | `BOOKMARK` PK | API-21、22 | U08 | TX T-01 |
| BR-34 讚一次、可取消 | `REMARK_LIKE` PK | API-19、20 | U04 `like_count` | TX T-01 |
| BR-35 成績對應班次 | `GRADE_REPORT.offering_id` Not Null | API-26 | M03、U06 | BR-47 |
| BR-36 十等第比例、人數可空 | `pct_*`、`class_size` 可空 | API-26 | U06 | |
| BR-37 不可全空、0–100、加總 ≤ 102 | `pct_*` CHECK、不可全空 | API-26 回 422 | — | Q-05 |
| BR-38 第一份直接公開 | `status`、`reviewer_id` 可空 | API-26、44、45 | B03 | SM 4；TX T-03、W-12、W-22 |
| BR-39 不累加、預設最新一份 | DD GRADE_REPORT 註 | API-14 | U06 `is_latest`、X01 要求 2、B03 | PG P-03 |
| BR-40 AI 摘要 | `ai_summary` | API-11、59 | S01 | API 9 |
| BR-41 只存最新、依版本時間覆寫 | `ai_summary_updated_at` | API-59 | S01 要求 1、3 | TX T-07、W-27 |
| BR-42 Admin 管理評價 | `action` 含 `Move` | API-29～37、42 | B01 | SM 1、2 |
| BR-43 課程整併與舊課名導向 | `merged_into` | API-11 `redirect_to`、API-47、48 | U01 要求 2、3；U02；B05 | TX T-05、W-23 |
| BR-44 軟刪除、Cascade 限核准名單 | DD 共通約定 | 沒有硬刪除的端點 | — | AGENTS.md H-06 |
| BR-45 管理紀錄 | `MODERATION_LOG`、`action` CHECK | 7.1～7.2 節的寫入端點 | B04、X04 | TX T-06 |
| BR-46 不解除 Admin | 不提供 `ADMIN` 刪除 | API-57 停權 | A02 | SM U2 |
| BR-47 `system` 使用者 | DD USER 註、種子資料 | API-02 拒絕 | A01、B03 `is_system_submitter` | |
| BR-48 刪除帳號 | `username`、`email` Unique 不釋出 | API-06；API-01 回 409 | QC 通用要求 10 | SM U4 |
| BR-49 主檔只新增修改 | DD 共通約定 | API-49～56（沒有刪除） | — | |
| BR-50 併入不成環 | G-12 trigger | API-48 回 409 `merge_cycle` | U01、U02 的併入鏈 | TX W-23 |
| BR-51 近期未開課 | — | API-11 `is_recently_offered` | U02 `last_offered_*` | PG P-03 |
| BR-52 課程分數同權、顯示筆數 | — | API-10、11 | QC 通用要求 6；U01 要求 6 | |
| BR-53 撤回、退回重送、恢復 | — | API-17、18、33 | — | SM R4、R8、R9；TX AL-08 |
| BR-54 同文章同班次唯一 | G-10 trigger | API-35、42 回 409 | B02 | TX W-16、W-18 |
| BR-55 爬蟲建立單課評價 | `is_multi_course` | — | — | SM E1；藍圖 P4 |
| BR-56 對不到班次進待處理 | 不建立 `REMARK` | API-39、42 | B02 `is_pending` | SM 5 |
| BR-57 文章狀態與下架 | `EXTERNAL_ARTICLE.status` CHECK | API-41 | B02 | SM A4、E4；TX W-21 |

## 2 課程要求

依 `CLAUDE.md`「課程對實作的硬性要求」（摘自 `docs/course/DB115-1_project.pdf`）。

| 課程要求 | 規格位置 | 落實階段 |
|---|---|---|
| 圖形介面（網站），前後端分離、透過 API 溝通，client-server 架構 | API 全文；PG 全文；AGENTS.md 技術棧 | P5、P8 |
| 至少兩個前端連同一個後端，展示資料同步與併行控制 | API 8（SSE）；TX 2（T-01～T-07）；PG 5 | P10 |
| 至少一個關聯式資料庫（交易資料）與一個 NoSQL 資料庫（行為資料，至少被一項分析使用） | DD 全文；NS 1、2；QC N01、N02 | P2、P6 |
| 關聯式資料庫至少 10 張表、至少一張表上萬筆 | DD 17 張表；藍圖 P4 關卡（各表筆數達標）、D-07（`REMARK_LIKE`） | P2、P4 |
| 盡量使用真實資料，取不到就生成合理資料；效能分析放大量資料 | BR-55、BR-56；NS 6（合成資料）；QC 1.1（perf branch）；藍圖 P4、P11 | P4、P6、P11 |
| 建立索引 | DD 實作約定（索引）；NS 5；QC 1.1 | P2、P6、P11 |
| 交易管理與併行控制 | TX 全文 | P5、P10 |
| 刪除以 status 處理，不無差別 Cascade | DD 共通約定；BR-44；SM 全文 | P2 |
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
| D-06 最新一學期全部、歷史只補被引用的 | BR-51、BR-56；藍圖 P4 |
| D-07 `REMARK_LIKE` 大量資料只在 perf branch | QC 1.1；QC U04 效能目標 |
| D-08 SSE | API 8；PG 5 |
| D-09 報告與影片在專案外 | 不在 `docs/spec/` 範圍 |
| D-10 JWT httpOnly cookie、每次檢查狀態 | API 1.2；BR-04 |
| G-01 互斥且完全特化 | DD REMARK 註（trigger）；BR-13 |
| G-02 `Move`、`EditTag` | DD MODERATION_LOG；BR-29、BR-42、BR-45 |
| G-03 管理紀錄涵蓋留言、文章下架、整併 | DD MODERATION_LOG 註；BR-43、BR-45、BR-57；SM C4、E4 |
| G-04 主檔不刪除；BR-10 改寫 | DD 共通約定；BR-10、BR-44、BR-49 |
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
| G-18 中文搜尋 | QC U01 要求 2（P1 實測後補上） |
| BR-15、BR-23、BR-37 的推論 | 已確認，見 `business_rules.md` 備註 |

## 4 待決定事項

以下是藍圖沒有決定、也無法從現有規格推得的問題。規格中先寫了「暫定」做法以便其他部分能完成，需要 wangLJ1015 確認或改決定；改決定時同步修訂標示的位置。

| 編號 | 問題 | 暫定做法 | 影響的位置 |
|---|---|---|---|
| Q-01 | 爬蟲自動建立的單課站外評價（G-07）沒有執行的 Admin，`MODERATION_LOG.admin_id` 是 Not Null。要不要記錄 `Create`？ | 不記錄：BR-45 只涵蓋 Admin 的動作，這類評價以 `score_source = AI` 辨識。若要記錄，需讓 `system` 使用者同時擔任 Admin | SM E1；BR-45、BR-55 |
| Q-02 | G-08 要求「恢復回到隱藏前狀態，從 `MODERATION_LOG` 判斷」，但作者的修改不寫管理紀錄，若允許隱藏 Pending 的評價，單憑紀錄無法判斷隱藏前狀態 | 只有 Published 可以隱藏，恢復一律回到 Published；Deleted 為終止狀態，不能恢復 | SM R7、R8、E5；TX AL-08；API-32、33 |
| Q-03 | BR-06 提到「投稿」，但規格沒有說成績投稿能否修改或撤回；`GRADE_REPORT` 沒有可當版本的修改時間 | 送出後不能修改或撤回，有誤時重新投稿再由 Admin 退回舊的一份 | SM 4；TX W-13（保留編號） |
| Q-04 | Admin 能否審核自己投稿的成績？BR-22 只規定評價 | 比照 BR-22，不能審自己的投稿（回 403 `self_review`） | SM G2、G3；API-44、45；TX W-22 |
| Q-05 | BR-37 的「比例加總 ≤ 102」（G-09）是否也加 schema 的 `CHECK`？它不在已核准的 schema 變更（G-02、G-03、G-13、G-16）內 | 只在 API 與匯入程式驗證，schema 不加 | DD GRADE_REPORT 註；API-26 |
| Q-06 | 停權、恢復帳號與設為 Admin 也是管理動作，但沒有對應的評價，無法寫入 `MODERATION_LOG` | 本期不記錄這三種動作 | SM U2、U3 與第 6 節 |
| Q-07 | 計畫書把「審核與匯入成績」列為 Admin 功能，但 BR-38 備註說校方與論壇資料在系統開放前匯入 | 匯入以 P4 腳本執行（投稿者為 `system`），後臺不提供匯入介面；Admin 仍可用一般投稿介面逐筆新增 | API 9；PG P-14 |
| Q-08 | H-03 禁止查詢檔以外的 `SELECT`。P4 的 ETL（對應文章到班次、去重）與自動測試（驗證寫入後的資料庫狀態）都需要讀取資料庫，是否在 H-03 的適用範圍內？ | 未暫定。建議 P1 撰寫 `gate.py` 前決定：例如只掃描 `backend/app/`，ETL 與測試的讀取另列清單 | TX 4 末段；藍圖 P1、P4 |
| Q-09 | G-03 只新增 `HideComment`，被隱藏的留言能否恢復？ | 本期不提供恢復留言 | SM C4 與第 3 節 |
