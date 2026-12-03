# NoSQL 規格（MongoDB Atlas）

> 2026-11-11 新增，依開發藍圖 D-01、P6 與課程對 NoSQL 的要求（`docs/course/DB115-1_project.pdf` 3.2.2 節）；2026-11-12 依藍圖 3.0.2 節 R-03 新增按讚與收藏事件；2026-12-02 依藍圖 3.0.13 節 P6-1 移除 `interaction_events.remark_kind`；2026-12-03 依 3.0.13 節 P6-3～P6-8 補上反推使用者的已知限制、合成資料的範圍、`synthetic` 標記與重新產生的方式。
> 讀取（N01、N02 的 MongoDB 部分）由組員撰寫；寫入、索引、合成資料與備份由 agent 在 P6 實作。

## 1 為什麼放 NoSQL

| 考量 | 說明 |
|---|---|
| 資料性質 | 搜尋與瀏覽是行為資料：大量、只新增、不修改，和評價、成績這些交易資料無關 |
| 一致性需求 | 不需要外鍵與交易；少記一筆不影響任何業務規則，所以寫入失敗可以直接放棄 |
| 結構彈性 | 搜尋條件的組合多（關鍵字、系所、教師、學期、標籤、分數門檻、排序），以巢狀文件存放比拆成多張表自然，之後新增篩選條件也不用改 schema |
| 負載隔離 | 每次搜尋與瀏覽都會寫一筆；放在 MongoDB 不會增加 Neon 的寫入與儲存量 |
| 分析使用 | N01、N02 直接在 MongoDB 以 aggregation 分析；N02 再把結果交給 PostgreSQL 比對評價數 |
| 互動歷史（R-03） | `REMARK_LIKE`、`BOOKMARK` 只存目前的關係，取消時刪列（`data_dictionary.md` 共通約定）；按讚、取消按讚、收藏、取消收藏的歷史以只新增的事件記在 MongoDB，關聯式資料庫不必保存每一次切換，歷史仍可供分析 |

## 2 資料庫與集合

資料庫名稱 `ntucdb`（測試用 `ntucdb_test`）。三個集合都只新增，不更新、不刪除。唯一的例外是 P6 的合成資料：每筆合成文件都帶 `synthetic: true`，重新產生合成資料時只刪除 `synthetic: true` 的文件；後端記錄的真實事件不帶這個欄位，任何情況都不刪除（藍圖 3.0.13 P6-5）。刪除後集合如果已經沒有任何文件，就整個刪除後重建（validator 與索引），避免刪除留下的空間與索引膨脹（P6-6）。

三個集合共用的選填欄位：

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `synthetic` | bool | 否 | 只有合成資料寫入，值一律為 `true`；後端記錄的事件不寫這個欄位 |

### 2.1 `search_events`：搜尋事件

每次呼叫 API-10 且 `offset = 0` 時寫一筆（翻頁不重複記錄）。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `_id` | ObjectId | 是 | MongoDB 自動產生 |
| `schema_version` | int | 是 | 目前為 `1` |
| `ts` | date | 是 | 後端收到請求的時間（UTC） |
| `visitor_id` | string | 是 | 匿名訪客識別碼（第 3 節），登入與否都用它 |
| `is_registered` | bool | 是 | 這次請求是否為已登入的使用者；不存 `user_id` |
| `q_raw` | string | 是 | 使用者輸入的關鍵字，截到 100 字元；沒有關鍵字時為空字串 |
| `q_norm` | string | 是 | 正規化後的關鍵字：Unicode NFKC、去掉前後空白、連續空白合併為一個、英文轉小寫；沒有關鍵字時為空字串 |
| `filters` | object | 是 | 搜尋條件：`dept_code`、`instructor_id`、`academic_year`、`term`、`tags`（陣列）、`min_quality`、`min_coolness`、`min_sweetness`、`min_substance`、`min_avg`；沒用到的條件不寫入 |
| `sort` | object | 是 | `{field, order}`，與 API-10 的 `sort`、`order` 相同 |
| `result_count` | int | 是 | 這一頁回傳的筆數（未截斷前，最多 `limit`）；`0` 表示查無結果 |
| `has_more` | bool | 是 | API-10 回應的 `has_more` |
| `latency_ms` | int | 是 | U01 執行時間（毫秒） |

`result_count` 記的是第一頁筆數而非總數，因為 API-10 不計算總數；N01 只需要分辨是否為 0。

### 2.2 `course_view_events`：課程瀏覽事件

每次呼叫 API-11 且回應的 `redirect_to` 為空時寫一筆（導向前的舊課程不記錄）。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `_id` | ObjectId | 是 | |
| `schema_version` | int | 是 | 目前為 `1` |
| `ts` | date | 是 | 後端收到請求的時間（UTC） |
| `visitor_id` | string | 是 | 同上 |
| `is_registered` | bool | 是 | 同上 |
| `course_code` | string | 是 | 瀏覽的課程（最終課程） |
| `referrer` | string | 是 | 前端帶的來源：`search`、`remark`、`bookmark`、`direct`、`other` |
| `search_event_id` | ObjectId | 否 | 從搜尋結果點進來時，前端帶上 API-10 回應中的搜尋事件代號 |

課程整併後，舊課號的歷史瀏覽事件不改寫；N02 在 SQL 部分把舊課號對應到最終課程（`query_catalog.md` N02 要求 3）。

### 2.3 `interaction_events`：按讚與收藏事件（11/12 新增，R-03）

API-19～22 的交易提交後，只有真的新增或刪除了一列時才寫一筆（重複按讚、取消不存在的讚不寫，T-01）。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `_id` | ObjectId | 是 | |
| `schema_version` | int | 是 | 目前為 `1` |
| `ts` | date | 是 | 交易提交後、寫入事件時的時間（UTC） |
| `event_type` | string | 是 | `like`、`unlike`、`bookmark`、`unbookmark` |
| `visitor_id` | string | 是 | 同上；不存 `user_id`（第 3 節） |
| `is_registered` | bool | 是 | 一律為 `true`（這些操作需要登入，BR-31） |
| `remark_id` | long | 是 | 評價代號 |
| `course_code` | string | 是 | 事件發生時評價所屬的課程（AL-03 讀到的值）；整併後不改寫 |

- 不存評價種類（站內或站外）：種類在評價建立後不會改變，需要時以 `remark_id` 對回關聯式資料庫的 `INTERNAL_REVIEW`、`EXTERNAL_REVIEW`。取消按讚、取消收藏的交易只經由班次讀出 `course_code`（`transactions.md` AL-03），不讀種類（2026-12-02，藍圖 3.0.13 P6-1）。
- 關聯式資料庫中的 `REMARK_LIKE`、`BOOKMARK` 與 `REMARK.like_count` 才是目前狀態的依據；事件只記歷史。事件寫入失敗時歷史會少一筆，但不影響目前狀態與任何業務規則（第 4 節）。
- 可供分析的例子：按讚後又取消的比例、讚數隨時間的變化、某段期間被收藏最多的課程。查詢清單（`query_catalog.md`）目前沒有使用這個集合的查詢；之後若要新增，依 AGENTS.md H-04 先改規格。

## 3 訪客匿名識別碼

- 後端在第一次收到沒有 `ntucdb_vid` cookie 的請求時，產生一個隨機 UUID v4，放進 cookie `ntucdb_vid`：`HttpOnly`、`SameSite=Lax`、`Path=/api`、有效期 180 天。
- 識別碼與帳號無關：登入、登出、註冊都不換，也不寫進關聯式資料庫，所以單從搜尋與瀏覽事件無法反推使用者。
- 已知限制（藍圖 3.0.13 P6-3）：`interaction_events` 的 `remark_id` 與 `ts`，可以和 `REMARK_LIKE`、`BOOKMARK` 的使用者、評價與建立時間比對，推出註冊使用者是誰，再把同一個 `visitor_id` 的搜尋與瀏覽事件歸到這位使用者身上。MongoDB 只有後端能存取，系統也只開放給一般使用者與業務經營者；N01、N02 與其他分析都不做這種串接。報告中說明這項限制。
- 不記錄 IP、User-Agent、`user_id`、email。
- 清除 cookie 後會得到新的識別碼；N01、N02 的「不同訪客數」因此是近似值，報告中說明。

## 4 寫入方式

| 項目 | 做法 |
|---|---|
| 時機 | API 產生回應後，以背景工作寫入，不延遲回應（P6 關卡：API 延遲不受記錄影響）。`interaction_events` 一定在關聯式資料庫的交易提交之後才寫，交易回滾時不寫 |
| 失敗 | 連線失敗、逾時（500 ms）或寫入錯誤只記錄到後端日誌，不重試、不回錯誤給前端 |
| 寫入確認 | `w: 1`；不使用 MongoDB 交易 |
| 驗證 | 集合設定 `$jsonSchema` validator（`validationAction: "warn"`），欄位與型態依第 2 節；後端寫入前也以同一份定義檢查 |
| 測試 | 測試環境使用 `ntucdb_test`；MongoDB 無法連線時 API 測試仍須通過 |

## 5 索引

| 集合 | 索引 | 用途 |
|---|---|---|
| `search_events` | `{ts: -1}` | 依時間範圍篩選（N01） |
| `search_events` | `{q_norm: 1, ts: -1}` | 依關鍵字分組、取最近一次（N01） |
| `course_view_events` | `{ts: -1}` | 依時間範圍篩選（N02） |
| `course_view_events` | `{course_code: 1, ts: -1}` | 依課程分組（N02） |
| `interaction_events` | `{ts: -1}` | 依時間範圍篩選 |
| `interaction_events` | `{remark_id: 1, ts: -1}` | 依評價回溯互動歷史 |

索引由 P6 的腳本建立；組員撰寫 N01、N02 後，若 P11 量測需要，再調整索引並記錄依據。

## 6 資料量預估

| 集合 | 合成資料（P6） | 平均文件大小 | 資料量 | 索引 |
|---|---|---|---|---|
| `search_events` | 約 20 萬筆 | 約 400 bytes | 約 80 MB | 約 20 MB |
| `course_view_events` | 約 30 萬筆 | 約 250 bytes | 約 75 MB | 約 25 MB |
| `interaction_events` | 與 MVP 的 `REMARK_LIKE`、`BOOKMARK` 列數同量級，另加約 10% 的取消事件；以 20 萬筆估 | 約 200 bytes | 約 40 MB | 約 15 MB |
| 合計 | 約 70 萬筆 | | 約 195 MB | 約 60 MB |

Atlas 免費叢集上限 512 MB（藍圖 D-01），合計約 255 MB，保留足夠空間給展示期間的實際事件。若實測超過 350 MB，先減少合成資料筆數再回報。

合成資料的要求（P6）：

- 時間分布在近 120 天，白天多、深夜少，選課期間（學期初兩週）明顯較多。
- 關鍵字與課程瀏覽量呈冪律分布；約 5–10% 的搜尋為零結果，其中一部分是錯字或課名舊稱，讓 N01 有可分析的結果。
- 瀏覽事件的 `course_code` 只用 `COURSE` 中存在的課號，並包含部分已併入他課的舊課號（整併前的瀏覽），讓 N02 的對應規則有測試資料。產生資料的 branch 沒有整併過的課程時不產生這類事件，N02 的對應規則改以測試資料驗證（藍圖 3.0.13 P6-4）。
- 對應到註冊使用者的事件（`is_registered = true` 的搜尋與瀏覽、`interaction_events`），時間不早於該使用者的註冊時間；只用帳號狀態為 Active 的使用者產生。例外：停權或已刪除的帳號仍保有讚與收藏（BR-04 只改帳號狀態），這些現存的 `REMARK_LIKE`、`BOOKMARK` 列仍產生最後一筆 `like`、`bookmark` 事件，讓帳號復權（`state_machines.md` U3）後的狀態與歷史一致；這些帳號不產生其他事件（藍圖 3.0.13 P6-7）。
- `visitor_id` 約 2 萬個，每位訪客的事件數也呈冪律分布。
- `interaction_events` 要和關聯式資料庫一致：每一列現存的 `REMARK_LIKE`、`BOOKMARK`，該使用者對該評價的最後一筆事件必須是 `like`、`bookmark`；另產生部分「按讚後取消」的事件對，取消後關聯式資料庫中不存在該列。事件時間不早於評價公開時間（藍圖 P4 查核）。合成資料中的 `visitor_id` 以使用者對應到固定的識別碼產生。
- 固定亂數種子，可重現。
- 每筆文件都帶 `synthetic: true`（第 2 節）；重新產生時只刪除 `synthetic: true` 的文件，集合因此變空時整個刪除後重建。寫入大量合成資料時先寫資料、後建索引（P6-6）。
- 重新產生前要先停止後端：確認集合中沒有真實事件與整個刪除集合是兩個步驟，後端在兩步之間寫入的真實事件會跟著被刪除（P6-8）。

## 7 N01、N02 需要的欄位

| 查詢 | 集合 | 使用的欄位 |
|---|---|---|
| N01 零結果搜尋詞排行 | `search_events` | `ts`、`q_norm`、`result_count`、`visitor_id` |
| N02 高瀏覽但評價少的課程 | `course_view_events` | `ts`、`course_code`、`visitor_id` |

其餘欄位（`q_raw`、`filters`、`sort`、`latency_ms`、`referrer` 等）與 `interaction_events` 供報告與之後的分析使用，P6 查核時需說明每個欄位的用途。

## 8 備份

- P6 提供 `mongodump` 與 `mongorestore` 腳本，只備份 `ntucdb` 資料庫。
- P12 繳交的備份為 MVP 資料量（約 50 萬筆），與 `pg_dump` 一起放在 GitHub（超過 100 MB 時改用 Git LFS 或 GitHub Release，藍圖 P12）。
