# 設計說明

> 2026-11-12 新增，依開發藍圖 3.0.2 節（R-04、R-06、R-09、R-10；R-02 已由 R-10 取代）；2026-11-16 依 3.0.4 節（R-06 成立，拆出 `COURSE_TERM`）修訂。說明 `data_dictionary.md` 的設計理由，概念與定義以課程簡報為準：DB2-02（資料模型）、DB2-03（正規化）、DB2-04（交易與併行控制）、DB2-05（實作）。本檔只標出簡報的檔名與頁碼，不轉載內容。
> 欄位、型態與約束以 `data_dictionary.md` 為準；本檔與資料字典不一致時，以資料字典為準並回報。

## 1 鍵的選擇

簡報把主鍵分成自然鍵與代理鍵，代理鍵又分自動遞增與 UUID，並比較各自的優缺點與適用情境（DB2-02 p31–35）。本專案的原則與簡報的建議一致：主檔優先用自然鍵，交易檔用自動遞增的代理鍵；資料庫只有一個集中的 Neon 實例，所以不用 UUID。

| 表 | 主鍵 | 類型 | 理由 |
|---|---|---|---|
| `DEPARTMENT` | `dept_code` | 自然鍵 | 學校給的系所代碼，穩定、短，溝通時本來就用它 |
| `COURSE` | `course_code` | 自然鍵 | 官方課號穩定、唯一（BR-07）；課號真的改變時以整併處理（BR-43），不修改主鍵，避開自然鍵「不能改」的缺點 |
| `INSTRUCTOR` | `instructor_id` | 代理鍵（自動遞增） | 主檔，但沒有可取得的穩定自然鍵：學校公開資料沒有教師代碼，姓名會重複（BR-11） |
| `COURSE_TERM` | (`course_code`, `academic_year`, `term`) | 複合自然鍵 | R-06 拆表的結果（第 11 節）；三欄都是學校資料本來就有的值，只被 `COURSE_OFFERING` 參照，而班次本來就存這三欄，不會讓其他表變寬 |
| `COURSE_OFFERING` | `offering_id` | 代理鍵（自動遞增） | 有自然鍵 (`academic_year`, `term`, `serial_no`)，但它被 `REMARK`、`GRADE_REPORT`、`OFFERING_INSTRUCTOR` 參照，三欄的外鍵會讓這些表變寬、連接變慢（DB2-02 p33 自然鍵「欄位太多」的缺點）。自然鍵保留為 Unique |
| `app_user` | `user_id` | 代理鍵（自動遞增） | `username`、`email` 都是候選鍵，但被大量交易檔參照，用短整數比較有效率，也保留日後讓使用者改名稱或信箱的彈性 |
| `ADMIN` | `admin_id` | 代理鍵（自動遞增） | ERD 中是依附 `USER` 的弱實體；給自己的代號，讓管理紀錄與成績審核參照「業務經營者」而不是任何使用者（CLAUDE.md 已定案的決策） |
| `REMARK`、`COMMENT`、`MODERATION_LOG`、`COMMENT_MODERATION_LOG`、`GRADE_REPORT`、`EXTERNAL_ARTICLE` | 各自的 `*_id` | 代理鍵（自動遞增） | 交易檔，沒有自然鍵（DB2-02 p35）；`EXTERNAL_ARTICLE` 的網址是候選鍵，但長度可達 500 字元，不適合當外鍵 |
| `INTERNAL_REVIEW`、`EXTERNAL_REVIEW` | `remark_id` | 父類別的鍵 | 特化採父類別與子類別各一張表，子類別以父類別的鍵同時作為主鍵與外鍵 |
| `OFFERING_INSTRUCTOR`、`REMARK_TAG`、`BOOKMARK`、`REMARK_LIKE` | 兩個欄位的組合 | 複合自然鍵 | 表示多對多關係或多值屬性，組合本身就唯一，不需要另加代理鍵 |

自動遞增的已知缺點是會透露資料筆數（DB2-02 p33）。評價代號會出現在網址上，可以從中推估評價數量；本專案的資料不涉及商業機密，接受這個取捨。

## 2 主檔與交易檔

簡報依資料對應的是實體還是營運紀錄，把資料表分成主檔與交易檔，兩者的新增、刪除、修改頻率不同（DB2-02 p22、p29–30）。

| 類型 | 表 | 說明 |
|---|---|---|
| 主檔 | `DEPARTMENT`、`INSTRUCTOR`、`COURSE`、`COURSE_TERM`、`COURSE_OFFERING` | 對應真實的系所、教師、課程、課程的各學期與班次；偶爾新增與修改，很少刪除 |
| 主檔（帳號） | `app_user`、`ADMIN` | 對應使用者與業務經營者身分 |
| 主檔（外部來源） | `EXTERNAL_ARTICLE` | 對應站外的一篇文章；收錄後只改連結狀態 |
| 交易檔 | `REMARK`（含兩個子類別與 `REMARK_TAG`）、`COMMENT`、`GRADE_REPORT`、`MODERATION_LOG`、`COMMENT_MODERATION_LOG` | 使用者與 Admin 的營運紀錄，新增頻繁 |
| 關係（目前狀態） | `OFFERING_INSTRUCTOR`、`BOOKMARK`、`REMARK_LIKE` | 表示兩個實體之間「目前」是否有關係（第 3 節） |

評價、留言、成績與簡報描述的交易檔有一點不同：它們有審核流程，狀態會改變（`state_machines.md`），所以會被更新，但從不刪除。

**原地覆寫的取捨。** 簡報建議交易檔不修改、要沖銷時新增紀錄（DB2-02 p30、p37）。本專案有幾處刻意原地覆寫內容：作者修改評價（BR-23，不保留舊版）、Admin 改站外評價的分數與標籤（E7、E8）、AI 標籤寫入（W-28）、成績下架覆寫 `reviewer_id` 與 `reviewed_at`（G4），以及只存最新一份的 AI 摘要（BR-41）。保留歷史需要每一種各多一張版本表或紀錄表，對 MVP 的成本過高；評價的覆寫至少在 `MODERATION_LOG` 留下動作、時間與原因，但不留舊值。G4 的代價是 X04 的兩個已知限制（`query_catalog.md` X04 要求 3、6）；成績審核本來就不寫管理紀錄（G-03），所以沒有另外記錄下架前的審核資訊。

## 3 軟刪除政策

簡報建議實務上很少硬刪除：主檔加狀態欄位，交易檔原則上不刪除也不需要刪除用的狀態，需要沖銷時新增另一筆紀錄（DB2-02 p36–37）。本專案的做法：

| 對象 | 做法 | 理由 |
|---|---|---|
| 主檔 | `DEPARTMENT`、`INSTRUCTOR`、`COURSE` 的 `status` 為 {Active, Deleted}；`COURSE_OFFERING` 為 {Active, Cancelled}（R-01） | 依簡報為主檔加狀態欄位；班次的狀態不只是刪除，而是業務上的「停開」（簡報提到狀態可以不只「已刪除」）。刪除有前提，避免歷史資料指向不顯示的主檔（`state_machines.md` 第 7 節） |
| 課程學期（`COURSE_TERM`） | 沒有狀態欄位，也不刪除（11/16，3.0.4） | 只記一門課在某學期的課名，是 R-06 分解出來的表；班次停開由班次的 `status` 表示，課程學期列保留，課名照常顯示 |
| 帳號 | `account_status` 為 {Active, Suspended, Deleted} | 使用者刪除帳號後，評價與留言仍要保留（課程說明的註腳正是這個例子） |
| 業務經營者（`ADMIN`） | 沒有狀態欄位，也不刪除 | 本期不提供解除 Admin（BR-46），需要時把該帳號停權，由 `account_status` 處理；`ADMIN` 被管理紀錄與成績以 Restrict 參照，本來就不能刪除（`data_dictionary.md` ADMIN 註） |
| 評價、留言、成績、站外文章 | 各自的 `status` | 這些狀態是業務流程（待審、公開、隱藏、退回、下架），刪除只是其中一個狀態 |
| 管理紀錄（`MODERATION_LOG`、`COMMENT_MODERATION_LOG`） | 只新增，不修改也不刪除 | 稽核紀錄；恢復也是新增一筆 `Restore`，符合簡報「以新紀錄沖銷」的做法 |
| 收藏、按讚 | 取消時刪除該列（R-03） | 見下方說明 |
| 標籤、班次授課教師 | 覆寫時刪列 | 是評價與班次的多值屬性，只描述目前的內容；歷史不具業務意義 |

**收藏與按讚為何刪列（R-03）。** 簡報建議交易檔不要刪除，以新紀錄沖銷。`BOOKMARK`、`REMARK_LIKE` 若照這個建議，就要改成事件表（每次按讚、取消各一列），「目前有沒有按讚」與讚數都要從事件推算，或另存一份目前狀態，等於再多一處冗餘。我們把這兩張表定位為「使用者與評價之間目前的關係」，主鍵 (`user_id`, `remark_id`) 本身就保證每人最多一個讚（BR-33、BR-34），取消即刪列；按讚、取消按讚、收藏、取消收藏的歷史另以只新增的事件寫入 MongoDB（`nosql_spec.md` 2.3），歷史仍保留並可供分析。代價是歷史放在另一個沒有交易保證的資料庫，事件寫入失敗時歷史會少一筆，但目前狀態不受影響。

## 4 候選鍵與函數相依

依 DB2-03 p26–37 的定義：函數相依 X → Y、候選鍵（最小超鍵）、主要屬性（屬於任一候選鍵的屬性）。下表列出每張表的所有候選鍵，以及候選鍵以外會影響正規式判斷的非平凡函數相依；「由候選鍵決定所有屬性」的相依不重複列出。函數相依來自業務規則，不是從資料推得（DB2-03 p29）。

| 表 | 候選鍵 | 其他函數相依 | 說明 |
|---|---|---|---|
| `app_user` | {`user_id`}、{`username`}、{`email`} | 無 | username、email 都唯一，且刪除帳號後仍佔用（BR-48） |
| `ADMIN` | {`admin_id`}、{`user_id`} | 無 | 一位使用者最多一個業務經營者身分（BR-03） |
| `DEPARTMENT` | {`dept_code`}、{`dept_name`} | 無 | 系所名稱唯一；`college_name` 由系所決定，不決定其他屬性 |
| `INSTRUCTOR` | {`instructor_id`} | 無 | 姓名不唯一（BR-11） |
| `COURSE` | {`course_code`}、{`course_identifier`} | 無 | 兩者皆唯一（BR-07）。`ai_summary` 由其他表的資料生成，是跨表的衍生資料（第 6 節），不是表內的函數相依 |
| `COURSE_TERM` | {`course_code`, `academic_year`, `term`} | 無 | 一門課一個學期一個當期課名（BR-09，第 11 節） |
| `COURSE_OFFERING` | {`offering_id`}、{`academic_year`, `term`, `serial_no`}、{`course_code`, `academic_year`, `term`, `class_code`}（第 11 節） | 無 | 流水號在一個學期內唯一（BR-08）；同課同學期的分班代碼不重複，空值視為同一個值（NULLS NOT DISTINCT）。當期課名已移到 `COURSE_TERM`，本表不再有 R-06 的相依 |
| `OFFERING_INSTRUCTOR` | {`offering_id`, `instructor_id`} | 無 | 全鍵關係 |
| `REMARK` | {`remark_id`} | 無 | `like_count` 是 `REMARK_LIKE` 的計數，跨表衍生（第 6 節）；`avg_score` 不存（BR-16） |
| `REMARK_TAG` | {`remark_id`, `tag`} | 無 | 全鍵關係 |
| `INTERNAL_REVIEW` | {`remark_id`} | 無 | |
| `EXTERNAL_ARTICLE` | {`article_id`}、{`original_url`} | 無 | 標準化後的網址唯一（BR-25） |
| `EXTERNAL_REVIEW` | {`remark_id`} | 無 | 「同文章同班次最多一份」跨 `EXTERNAL_REVIEW` 與 `REMARK` 兩張表，不是表內的函數相依，以 trigger 保證（G-10） |
| `COMMENT` | {`comment_id`} | 無 | 一則留言屬於一份評價，`remark_id` 由 `comment_id` 決定 |
| `BOOKMARK` | {`user_id`, `remark_id`} | 無 | `created_at` 完全相依於整個鍵 |
| `REMARK_LIKE` | {`user_id`, `remark_id`} | 無 | 同上 |
| `MODERATION_LOG` | {`log_id`} | 無 | 只記評價的動作（R-10）。同一份評價可以有多筆紀錄，`remark_id` 不是超鍵，也不決定其他屬性 |
| `COMMENT_MODERATION_LOG` | {`log_id`} | 無 | 只記留言的動作（R-10）。只存 `comment_id`，不重複存放留言所屬的評價，所以沒有 R-02 那種經由 `comment_id` 的遞移相依 |
| `GRADE_REPORT` | {`report_id`} | 無 | 同一班次可有多份成績（BR-38），`offering_id` 不決定比例 |

## 5 正規式分析

依 DB2-03 p22（1NF）、p38（2NF）、p41（3NF）、p48（BCNF）、p56（4NF）的定義。這些定義都以「所有候選鍵」與「超鍵」判斷，不只看主鍵（簡報特別說明這比只看主鍵的定義更嚴格）。整個 schema 的正規式取所有表中最低的一級（DB2-03 p22）。

| 表 | 最高正規式 | 判斷 |
|---|---|---|
| 19 張表 | 4NF | 所有非平凡函數相依的左邊都是超鍵（BCNF）。多值屬性已各自拆成表（`REMARK_TAG`、`OFFERING_INSTRUCTOR`），沒有一張表同時放兩組互相獨立的多值資料，所以沒有非平凡的多值相依（4NF；對照 DB2-03 p54–56 的反例） |

結論：19 張表都達到 BCNF 與 4NF，整個 schema 是 BCNF 與 4NF。

**R-06 的分解（11/16，3.0.4）。** P4 剖析證實當期課名由 {`course_code`, `academic_year`, `term`} 決定，而且 {`course_code`, `academic_year`, `term`, `class_code`} 是 `COURSE_OFFERING` 的候選鍵；當期課名若留在班次表，就是候選鍵真子集決定非主要屬性的局部相依，違反 2NF（DB2-03 p38），同一門課同一學期開幾班就重複存幾次課名。依 DB2-03 p40–42 的做法，把這個相依拆成 `COURSE_TERM`，班次以 (`course_code`, `academic_year`, `term`) 參照它。代價是查詢當期課名要多連接一張表，以及課程整併多一條限制：兩門課在同一學期都有列時不能整併（BR-43，回 409 `term_conflict`），否則同一個鍵會有兩個課名。

**R-10 的分解。** Q-09 曾讓 `MODERATION_LOG` 加入可為空的 `comment_id`，R-02 再把它列為刻意的反正規化：留言的紀錄同時存 `comment_id` 與 `remark_id`，而 {`comment_id`} → {`remark_id`} 的左邊不是超鍵、右邊不是主要屬性，違反 3NF，`MODERATION_LOG` 只達 2NF，整個 schema 也因此只有 2NF。R-10 依 DB2-03 p40–42 的做法分解：把留言的紀錄拆成 `COMMENT_MODERATION_LOG`，只存 `comment_id`，留言所屬的評價由 `COMMENT` 取得；`MODERATION_LOG` 只記評價的動作。分解後兩張表都只有由候選鍵出發的函數相依，也不再需要 Q-10 的 `CHECK` 與複合外鍵。代價是 B04 要合併兩張表查詢（`query_catalog.md` B04）。

1NF：所有欄位都是單一值。`tags` 與授課教師這兩個多值屬性已拆成 `REMARK_TAG`、`OFFERING_INSTRUCTOR`；十個等第比例是十個不同意義的單值欄位，不是重複群組。JSON 型態只出現在查詢的回傳欄位，不存在資料表中。`schedule_text`、`location_text` 可能包含多個時段或地點，但被當成不可分割的顯示字串：系統不解析、不依其內容篩選或計算（第 7 節），所以視為單一值；之後若要依上課時間搜尋，應拆成「班次時段」表。

## 6 跨表的衍生資料冗餘

簡報以「員工目前所在門市」說明冗餘欄位的取捨：冗餘會浪費空間並可能不一致，但能讓查詢更簡單快速，一致性可以靠交易管理維持（DB2-02 p20–21）；正規化過度也會讓查詢需要太多連接，必要時可以反正規化（DB2-03 p60）。

本專案有三處這類冗餘，都是**跨表的衍生資料**：欄位的值可以由其他表的資料算出來。函數相依與正規式是在單一關聯內定義的（DB2-03 p26），在所屬的表中，這些欄位都只由該表的候選鍵決定，所以不違反單表的正規式（第 5 節）；它們的問題是跨表的冗餘與可能的不一致，由下表的方式處理：


| 項目 | 冗餘的內容 | 為何保留 | 如何維持一致 |
|---|---|---|---|
| `REMARK.like_count`（檢查 10） | `REMARK_LIKE` 中該評價的列數 | U04 依讚數排序並分頁，若每次即時計數，P11 約 300 萬筆讚時無法達到 p95 < 300 ms | 按讚、取消與 `like_count` 在同一交易更新（`transactions.md` T-01）；批次匯入後重算；P2、P5 的測試比對兩者一致 |
| `COURSE.ai_summary`、`ai_summary_updated_at`（衍生資料） | 由評價、站外文章標題、成績生成的摘要 | 生成要呼叫 Gemini，不能在查詢時即時計算；只存最新一份（BR-41） | 以時間比對與摘要失效偵測過期，批次重新生成，樂觀鎖避免舊結果覆蓋（`transactions.md` T-07、第 5 節）。它允許暫時過期，這是與 `like_count` 不同之處 |
| `COURSE.course_name`（12/1 補記，藍圖 3.0.11 P4-33） | 該課最新學期的 `COURSE_TERM.course_name`，與簡報「員工目前所在門市」的例子相同：目前值可以由歷史表的最新一列查出 | R-06 拆出 `COURSE_TERM`（藍圖 3.0.4）前，課名只存在 `COURSE`；保留它讓課程搜尋、課程頁與摘要不必為了顯示課名而找出最新學期，也讓沒有任何 `COURSE_TERM` 的課程仍有課名 | 寫入交易同步（`transactions.md` W-24）：修改課程課名（API-54）時同一交易更新最新學期的 `COURSE_TERM`；修改或新增的 `COURSE_TERM` 是該課最新學期時，同一交易更新 `COURSE.course_name`。P4 匯入時以最新學期的課名為目前課名 |

取捨：前兩者都是為了讀取效率或外部服務的成本而保留，`COURSE.course_name` 則是為了查詢簡單，並與 `like_count` 一樣用交易保證一致。`like_count` 用交易保證一致；`ai_summary` 接受暫時過期，換取不在每次寫入時呼叫 AI。另外，`avg_score` 也是衍生屬性，但計算便宜，依 BR-16 不存欄位，查詢時計算。

R-02 曾把 `MODERATION_LOG` 的 `comment_id → remark_id` 列為第二處刻意反正規化，這是單表內的遞移相依，已由 R-10 分解取消（第 5 節）。

## 7 可為空的欄位

簡報指出空值會讓聚合計算變複雜、浪費空間，而且意義可能模糊（不適用、未知、已知但缺），應盡量避免，無法避免時只用在例外情況；例如只有少數員工有停車位時，另建一張表比加一個大多為空的欄位好（DB2-03 p15）。以下是每個可為空欄位的理由（R-04）：

| 欄位 | 空值的意義 | 為何允許空值 |
|---|---|---|
| `INSTRUCTOR.dept_code` | 不適用：兼任或校外教師沒有主要所屬系所 | 計畫書 ERD 中 AFFILIATES 在教師端是部分參與；空值只出現在少數教師 |
| `COURSE.merged_into` | 不適用：課程沒有併入他課 | 大多數課程為空，照簡報的建議本可另建一張「併入關係」表；但併入是一對至多一的自身關係，放在 `COURSE` 讓遞迴跟隨（U01、U02）只需一張表，成環檢查（G-12）也只需在同一張表上做。這是取捨，計畫書的 ERD 與 schema 已採用 |
| `COURSE.ai_summary` | 未知：尚未生成，或摘要失效等待重新生成，或課程沒有可摘要的資料 | 摘要是非同步生成的衍生資料（第 6 節），新課程一定先經過沒有摘要的階段 |
| `COURSE.ai_summary_updated_at` | 不適用：從未生成過摘要 | 與 `ai_summary` 一起表示摘要的版本；從未生成與已失效需要區分（`query_catalog.md` S01 要求 3） |
| `COURSE_OFFERING.class_code` | 不適用：只有一個班的課程沒有分班代碼（BR-08） | 學校資料本來就沒有值。它也在候選鍵 {`course_code`, `academic_year`, `term`, `class_code`} 中，唯一性以 NULLS NOT DISTINCT 把空值視為同一個值，所以同課同學期最多一個沒有分班代碼的班次（第 11 節） |
| `COURSE_OFFERING.schedule_text`、`location_text` | 未知或不適用：時間地點未定、不定時，或回填的歷史班次查不到 | 學校資料與 P4 回填的歷史班次可能缺這兩項；它們只用於顯示，不參與計算 |
| `REMARK.published_at` | 不適用：從未公開過 | 待審與被退回的評價沒有公開時間；用 NULL 而不是預設值，才能區分「從未公開」 |
| `EXTERNAL_ARTICLE.posted_at` | 未知：爬蟲無法解析發文時間，或手動收錄時沒有提供 | 只有少數文章缺；不影響收錄與對應 |
| `MODERATION_LOG.reason`、`COMMENT_MODERATION_LOG.reason` | 已知但缺：Admin 選擇不填原因 | 核准、恢復、改分數等動作的原因是選填（`api_spec.md`）；退回、隱藏、刪除等動作由 API 要求必填 |
| `GRADE_REPORT.class_size` | 未知：投稿者或來源沒有提供上課人數 | BR-36 規定人數可以不填 |
| `GRADE_REPORT.pct_a_plus`～`pct_f` | 已知但缺：來源沒有提供這個等第的比例（與明確的 0% 不同） | 論壇整理的成績常只列部分等第；BR-37 要求至少一個有值。計算加總與高分比例時空值當作 0（`data_dictionary.md` 註 \*\*、`query_catalog.md` X01） |
| `GRADE_REPORT.reviewer_id`、`reviewed_at` | 不適用：直接公開的第一份不需審核；未知：待審中尚未審核 | 成績在 APPROVES 中是部分參與（計畫書圖 4） |

## 8 隔離等級

簡報說明四種併行異常、SQL 標準的四個隔離等級可能出現哪些異常，以及 PostgreSQL 的預設等級為 `READ COMMITTED`（DB2-04 p21–26、p53–55），也說明開發者可以降低隔離等級、改以明確的鎖自行控制要保護的範圍（DB2-04 p58、p64）。本專案的選擇（詳見 `transactions.md`）：

| 交易 | 隔離等級 | 防止異常的方式 |
|---|---|---|
| 寫入交易（W-01～W-31） | `READ COMMITTED` | 沒有 dirty read；先讀後寫的列在第一次讀取時就以 `FOR UPDATE`／`FOR SHARE` 鎖住並持有到交易結束，避免 unrepeatable read 與 lost update；以鎖住共同的上層列防止 phantom（T-03、T-05）；跨請求或跨交易的更新以版本欄位做樂觀鎖（T-04、T-07） |
| 依序呼叫多個查詢的讀取端點 | `REPEATABLE READ READ ONLY` | 整個回應看到同一個快照，避免兩次查詢之間的 unrepeatable read 與 phantom（`transactions.md` 第 6 節，R-05） |
| 只有一個查詢的讀取端點、背景工作的讀取 | `READ COMMITTED` | 單一語句本身就是一個快照 |

寫入交易不用更高的隔離等級，是因為 PostgreSQL 在 `REPEATABLE READ` 以上遇到併行更新同一列時會讓交易失敗，每個寫入都要重試；明確的鎖讓「誰等誰」可預期，也能把衝突轉成 409 回給使用者。死結由 PostgreSQL 偵測並回滾其中一個交易（DB2-04 p73），我們以固定的鎖定順序降低機率，並自動重試三次（`transactions.md` 第 1 節）。

## 9 不用 ORM

簡報比較了 ORM 與直接寫 SQL：ORM 程式碼較少、較易維護，也能降低 SQL injection 的風險；但複雜查詢幫助有限，效能關鍵時直接寫 SQL 較有效率，用 ORM 也放棄了自己優化 SQL 的機會（DB2-05 p20–25）。本專案不用 ORM（AGENTS.md H-02）：

- 查詢以分析與多條件搜尋為主（U01、U04、X01～X05），屬於簡報所說適合直接寫 SQL 的情況，P11 也要比較不同寫法的效能。
- 課程要求報告列出每個功能的 SQL；查詢由負責的組員提交並負責（藍圖第 4 節、3.0.9），ORM 自動產生查詢等於繞過這個安排。
- SQL injection 以具名參數（`%(name)s`）防止，不以字串拼接組 SQL（AGENTS.md 技術約定；簡報也提到直接寫 SQL 時仍有其他防止方式，DB2-05 p31）。

## 10 密碼雜湊

簡報說明密碼不可存明文，也不應使用可解密的加密演算法，而應使用不可逆的雜湊；MD5、SHA 系列太快而不適合，應使用刻意放慢、有 salt 與可調成本的 bcrypt（DB2-05 p33–39）。本專案依此定為 bcrypt（R-08）：

- cost 為 12；由後端以 Python 的 bcrypt 套件產生與驗證，資料庫只存雜湊值（`app_user.password_hash`）。比對在應用程式中完成，所以 A01 只需取回雜湊值，明文密碼不會出現在 SQL 中。
- bcrypt 只使用密碼的前 72 bytes，API 以 UTF-8 的 72 bytes 為長度上限（`api_spec.md` API-01）。
- 硬體進步時可以提高 cost；舊雜湊仍可驗證。使用者登入成功時，若雜湊記錄的 cost 低於目前設定，後端以目前 cost 重新雜湊並寫回（`transactions.md` W-31，藍圖 3.0.12 P5-3），所以提高 cost 不需要使用者重設密碼。
- 雜湊只能拖慢離線破解；線上的暴力嘗試另以登入失敗次數限制處理（`api_spec.md` 1.2，藍圖 3.0.12 P5-4）。

## 11 P4 驗證的函數相依與假設（R-06、G-17）

R-06 原本列為待驗證，由 P4 以台大課程網 115-1 的資料（12,024 個班次、6,272 個課號）剖析，結果與處理如下（藍圖 3.0.4 節）。

| 待驗證的項目 | 剖析結果 | 處理 |
|---|---|---|
| {`course_code`, `academic_year`, `term`} → {當期課名}：同一門課在同一學期的各班，當期課名都相同 | 成立，沒有反例 | 拆出 `COURSE_TERM`（第 5 節「R-06 的分解」） |
| {`course_code`, `academic_year`, `term`, `class_code`} 是 `COURSE_OFFERING` 的候選鍵 | 成立，沒有反例；分班代碼為空的單班課，每門課每學期最多一班 | 加上組合唯一，以 `UNIQUE NULLS NOT DISTINCT` 實作（第 4 節） |
| BR-07 課號與識別碼一對一 | 196 個課號各有兩個識別碼，只差在第 4 個字元是空白或 `E`；5 個識別碼對到多個課號，都是校際課程 | ETL 把識別碼第 4 個字元的 `E` 正規化為空白，校際課程不匯入；處理後一對一，約束不變 |
| BR-11 教師去重 | 學校的教師代號有共用值，不能當去重鍵 | ETL 以（姓名, 所屬系所）去重，schema 不變 |

剖析也發現 0 學分的課與超過 50 字的上課時間，分別放寬 `COURSE.credits` 與 `COURSE_OFFERING.schedule_text`（`data_dictionary.md` 11/16 的變更）。
