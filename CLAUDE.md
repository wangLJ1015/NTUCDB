# NTUCDB：課程評價網站

開始任何工作前，先依 `AGENTS.md` 的固定流程進行：

@AGENTS.md

資料庫管理（115-1）期末專案，第 9 組（B13705002 梁世脩、B13705030 江明哲、B13705041 王荏甲）。
這個網站把散落在 PTT、Dcard 與口耳相傳的課程資訊收攏到同一門課底下：開課資訊、站內外評價、歷年成績分布與 AI 摘要。

## 目前階段：依任務拆分逐階段實作

- 計畫書已於 11/4 繳交，資料庫設計以 `docs/spec/` 為準（P0 已依決策更新，與計畫書不同處以 `docs/spec/` 為準）。
- 進度看 GitHub Issues；任務依賴未完成前不得開始（H-12）。規格有疑義時列出選項與取捨，讓使用者決定。
- 技術棧已定：前端 React（Vite + TypeScript）、後端 Python（FastAPI、psycopg 3，不用 ORM）、關聯式資料庫 Neon（PostgreSQL）、NoSQL 用 MongoDB Atlas。
- 開發藍圖見 `docs/plan/roadmap.md`；決策紀錄在其 3.0～3.0.9 節。
- 查詢類 SQL 由負責的組員在自己的 `sql/` 分支提交，組員可以請 AI 產出（H-01，roadmap 3.0.9）；實作者只留空並寫明要求，不得修改查詢檔的內容。實作與檢查分由兩個 session 負責，檢查者只讀文件和程式碼。
- 回覆使用繁體中文。

## 文件索引

| 檔案 | 內容 |
|---|---|
| `AGENTS.md` | 所有 AI agent 的固定流程、角色表、硬性規則、技術約定 |
| `CONTRIBUTING.md` | 每位組員負責的查詢與工作 |
| `docs/roles/*.md` | 各角色的職責與限制（協調者、實作者、檢查者、交叉審查者、學習助手） |
| `docs/plan/tasks.md` | 任務拆分 J01～J31：負責人、日期、依賴、完成條件；進度以 GitHub Issues 為準 |
| `docs/plan/roadmap.md` | 開發藍圖：決策清單、規格缺口、SQL 分工、雙 session 流程、各階段 workflow（11/11 定案） |
| `docs/spec/data_dictionary.md` | 19 張資料表的欄位、型態、鍵、限制、值域、trigger 與 referential triggers（實作的主要依據） |
| `docs/spec/business_rules.md` | 業務規則（含 11/3、11/11 修訂紀錄） |
| `docs/spec/api_spec.md`、`query_catalog.md`、`state_machines.md`、`transactions.md`、`nosql_spec.md`、`pages.md` | API、查詢要求、狀態轉移、交易與併行、MongoDB、前端頁面 |
| `docs/spec/traceability.md` | 業務規則與課程要求對應到的規格位置 |
| `docs/spec/design_rationale.md` | 依課程簡報的設計說明：鍵、主檔與交易檔、軟刪除、函數相依與正規式、刻意冗餘、空值、隔離等級 |
| `.course/slides/`（不進版控） | 課程簡報文字，實作者與檢查者對照設計標準用；著作權屬授課教師，不得 commit |
| `docs/reviews/` | 各階段的檢查報告 |
| `docs/figures/fig1～fig4_*.png` | ER Diagram 四張子圖（課程與開課、評價、使用者與互動、歷年成績） |
| `docs/figures/fig5_relational_schema.png` | Relational schema diagram |
| `docs/proposal/期末專案計畫書_課程評價網站.docx` / `.pdf` | 已繳交的計畫書（系統分析、ERD、schema、資料字典、正規化） |
| `docs/course/DB115-1_project.pdf` | 課程的期末專案說明（評分標準與繳交要求） |

## 課程對實作的硬性要求（摘自 `docs/course/DB115-1_project.pdf`）

- 圖形介面（網站或 App），前後端分離、透過 API 溝通，client-server 架構。
- Demo 時至少開兩個前端連同一個後端，展示資料同步與併行控制。
- 至少一個關聯式資料庫（交易資料）與一個 NoSQL 資料庫（行為資料，例如搜尋或瀏覽紀錄，且至少被一項分析使用）。
- 關聯式資料庫至少 10 張表、至少一張表上萬筆資料；盡量使用真實資料，取不到就生成合理資料。效能分析建議放入大量資料（幾百萬筆）。
- 要建立索引、處理交易管理與併行控制；刪除以 status 欄位處理，不要無差別 CASCADE。
- 系統只需涵蓋「一般使用者」與「業務經營者」；資料分析師與系統管理員不使用系統。
- GitHub 需有程式碼、資料庫備份檔，以及 README.md（專案簡介、安裝說明、簡短示例）。助教照 README 裝不起來會扣分。
- 報告要列出至少 10 個功能對應的 SQL／NoSQL 指令：至少 5 個使用者或業務經營者操作，至少 5 個分析功能，其中至少 1 個用到 NoSQL。
- 截止：完整報告、系統、影片 12/14 23:59；現場展示 12/16。

## 系統概要

**角色**
- 訪客（User）：查詢課程，閱讀公開評價、成績分布與 AI 摘要。不存在關聯式資料庫。
- 註冊使用者（User_registrant）：另外可以發表站內評價（可匿名）、留言、收藏、按讚、投稿成績。
- 業務經營者（Admin）：由後臺把註冊使用者設定為 Admin；審核與管理評價、管理站外文章、整併課程、審核與匯入成績、維護主檔。

**核心資料**
- 課程 `COURSE`（跨學期，課號與課程識別碼皆唯一）→ 課程學期 `COURSE_TERM`（某學期的當期課名）→ 開課班次 `COURSE_OFFERING`（某學期的一班，多位教師）。
- 評價 `REMARK` 互斥特化為站內 `INTERNAL_REVIEW` 與站外 `EXTERNAL_REVIEW`；兩者都評論一個開課班次，共用四項分數（品質、涼度、甜度、扎實度，各 1–5）、標籤、狀態、收藏、按讚、留言。
- 站外評價來自 `EXTERNAL_ARTICLE`（只存超連結與標題等，不存全文）；一篇文章可評論多個班次。
- 成績 `GRADE_REPORT`：對應一個開課班次，存十個等第的比例（不可全空、加總 ≤ 102）與上課人數（可空）；每班次第一份與 Admin 的投稿直接公開，其餘須審核。
- AI 摘要是 `COURSE.ai_summary`，課程資訊更新時重新生成並覆寫。
- 評價的管理動作寫入 `MODERATION_LOG`，留言的隱藏與恢復寫入 `COMMENT_MODERATION_LOG`（範圍見 BR-45）；爬蟲自動建立、帳號管理不記錄，成績審核記在 `GRADE_REPORT.reviewer_id`。

## 已定案的設計決策（改動前請先討論）

- 主檔用自然鍵（`dept_code`、`course_code`），交易檔與教師用自動遞增代理鍵。
- `COURSE_OFFERING` 用代理鍵 `offering_id`；(`academic_year`, `term`, `serial_no`) 與 (`course_code`, `academic_year`, `term`, `class_code`) 設為唯一。`COURSE_TERM` 用複合自然鍵 (`course_code`, `academic_year`, `term`)。
- `ADMIN` 在 ERD 是依附 `USER` 的弱實體，實作時給代理鍵 `admin_id`，並以唯一的 `user_id` 參照 `USER`。管理紀錄與成績審核參照 `ADMIN.admin_id`。
- 特化採父類別與子類別各一張表，子類別以 `remark_id` 同時作為主鍵與外部鍵。
- 平均分數 `avg_score` 是衍生屬性，不存欄位，查詢時計算。
- 讚數例外：`REMARK.like_count` 是刻意的反正規化，與 `REMARK_LIKE` 在同一交易中更新。
- 軟刪除：主檔（系所、教師、課程、班次）、評價、留言、帳號都用狀態欄位；主檔只有在沒有歷史資料參照時才能標為刪除，班次以停開表示（R-01、R-11）。只有離開所屬資料就沒有意義的列（`ADMIN`、`REMARK_TAG`、收藏、按讚、評價子類別、`OFFERING_INSTRUCTOR`）設 Cascade。
- 各表都達到 BCNF 與 4NF（`docs/spec/design_rationale.md`）；R-06 經 P4 剖析成立後拆出 `COURSE_TERM`（roadmap 3.0.4）。`like_count`、`ai_summary` 是跨表的衍生資料冗餘，不違反單表正規式。

## 待討論事項

目前沒有。決策見 `docs/plan/roadmap.md` 3.0～3.0.9 節。之後若有新的待討論事項，記在這裡。
