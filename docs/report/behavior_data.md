# 行為資料（P6）

> 2026-12-02，藍圖 P6、J18；12/3 依 P6 第一、二輪檢查的裁決（藍圖 3.0.13 P6-3～P6-8）修訂。規格見 [`docs/spec/nosql_spec.md`](../spec/nosql_spec.md)；本文件記錄實作方式、合成資料的統計與實測資料量，供檢查與報告使用。

## 1 記錄方式

| 項目 | 做法 | 程式 |
|---|---|---|
| 時機 | 搜尋（API-10，`offset = 0`）、課程瀏覽（API-11，`redirect_to` 為空）在產生回應時；按讚與收藏（API-19～22）在交易提交後、真的新增或刪除了一列時 | `backend/app/api/public.py`、`members.py`（P5） |
| 背景寫入 | 請求的執行緒只組出文件放進佇列（上限 1 萬筆，滿了就略過並寫日誌）；背景執行緒驗證後 `insert_one`，`w: 1`、不用交易、不重試 | `backend/app/behavior.py` 的 `MongoBehaviorSink` |
| 失敗 | 連線、伺服器選擇與 socket 逾時都是 500 ms；任何錯誤只寫日誌，不回錯誤給前端 | `MongoEventWriter` |
| 驗證 | 三個集合的 `$jsonSchema`（`validationAction: "warn"`）與後端寫入前的檢查用同一份定義 `SCHEMAS`；不符合的文件不寫入 | `validate_event`、`scripts/mongo_setup.py` |
| 訪客識別碼 | 每個 `/api/` 請求在 middleware 中讀 `ntucdb_vid`；沒有或格式不是 UUID v4 時產生新的，回應時發 cookie（`HttpOnly`、`SameSite=Lax`、`Path=/api`、180 天）。登入、登出都不換 | `backend/app/main.py`、`begin_request` |
| `ts` | 搜尋與瀏覽是 middleware 收到請求的時間；按讚與收藏是交易提交後組文件的時間 | |
| `is_registered` | 端點已判斷過身分時沿用（停權也算已登入）；沒判斷過時只驗證登入 cookie 的簽章與期限，不為了記錄多查一次資料庫 | `_is_registered` |
| 沒有設定 MongoDB | `MONGODB_URI` 為空時用 `NullBehaviorSink`，不記錄；API 測試因此不依賴 MongoDB | `create_app` |

P6 關卡「API 延遲不受記錄影響」由 `backend/tests/api/test_behavior_events.py::test_slow_event_writes_do_not_delay_the_api` 驗證：每筆事件要寫 3 秒時，API 仍立即回應，事件在回應之後才寫入。MongoDB 連不上的情況見 `backend/tests/test_behavior.py::test_unreachable_mongodb_does_not_affect_the_api`。

## 2 欄位的用途與個資

不記錄 IP、User-Agent、`user_id`、email；`visitor_id` 是隨機 UUID，不寫進關聯式資料庫，單從搜尋與瀏覽事件無法反推使用者（規格第 3 節）。互動事件可以和關聯式資料庫比對出使用者，見第 6 節。

| 集合 | 欄位 | 用途 |
|---|---|---|
| 共通 | `_id`、`schema_version` | 唯一識別；之後格式變更時區分版本 |
| 共通（選填） | `synthetic` | 只有合成資料帶 `true`；重新產生時只刪除這些文件（P6-5）。分析時可以用它排除或只看合成資料 |
| 共通 | `ts` | N01、N02 的時間範圍；時段分析 |
| 共通 | `visitor_id` | N01、N02 的不同訪客數；同一位訪客的搜尋與點擊串起來 |
| 共通 | `is_registered` | 比較訪客與註冊使用者的行為（訪客也會被記錄，BR-01） |
| `search_events` | `q_norm`、`result_count` | N01：依關鍵字分組、找出零結果的詞 |
| `search_events` | `q_raw` | 檢查正規化是否合理（例如全形、大小寫） |
| `search_events` | `filters`、`sort` | 哪些篩選條件常用、哪些組合容易查無結果 |
| `search_events` | `has_more`、`latency_ms` | 結果量的粗估；U01 實際執行時間，P11 效能分析的參考 |
| `course_view_events` | `course_code` | N02：依課程分組 |
| `course_view_events` | `referrer`、`search_event_id` | 從搜尋到點擊的轉換率；搜尋結果的點擊位置 |
| `interaction_events` | `event_type`、`remark_id`、`course_code` | 按讚後又取消的比例、讚數隨時間的變化、被收藏最多的課程（R-03）。不存評價種類，需要時以 `remark_id` 對回 PostgreSQL（藍圖 3.0.13 P6-1，評價種類不會變） |

## 3 合成資料

`scripts/gen_behavior.py`，種子 `20261125`，`--end 2026-12-02`（期間 2026-08-04 ～ 2026-12-02，120 天）。來源是開發 branch 的 PostgreSQL：8,306 門課、80,000 個讚、15,000 個收藏、3,002 位使用者（Active 2,916、Suspended 57、Deleted 29）。每筆文件都帶 `synthetic: true`。

| 項目 | 結果 | 規格（第 6 節） |
|---|---|---|
| `search_events` | 200,000 筆 | 約 20 萬 |
| `course_view_events` | 300,000 筆，其中 124,335 筆（41%）從搜尋結果點進來（帶 `search_event_id`） | 約 30 萬 |
| `interaction_events` | 122,808 筆：like 91,716、unlike 11,716、bookmark 17,188、unbookmark 2,188 | 現存列數加約 10% 的取消事件對 |
| 時間分布 | 臺灣時間白天多、凌晨少；2026-09-07 起兩週（加退選）權重 3 倍 | 白天多、深夜少，學期初兩週較多 |
| 零結果搜尋 | 8.4%：錯字、課名舊稱與俗稱，以及篩選條件太多；約 1 成的零結果詞在期間中段之後查得到 | 5–10%，部分是錯字或舊稱 |
| 冪律 | 關鍵字（16,527 個）、課程瀏覽量、每位訪客的事件數都呈冪律；瀏覽最多的課 9,236 次 | 冪律 |
| 訪客 | 19,975 個 `visitor_id`；2,916 位 Active 使用者各對應固定的識別碼（由 `user_id` 的雜湊產生），其餘為隨機；`is_registered = true` 的搜尋與瀏覽 55,635 筆 | 約 2 萬 |
| 註冊時間與帳號狀態（P6-r1 建議 4） | `is_registered = true` 的搜尋與瀏覽不早於該使用者的註冊時間；同一個識別碼在註冊前的事件記為訪客（`false`）。停權與刪除的帳號不產生搜尋、瀏覽、之前多出的一組 like／unlike 與取消事件對；它們在關聯式資料庫中仍有的 1,213 個讚與 242 個收藏，照樣有最後一筆 like／bookmark，維持與關聯式資料庫一致（P6-7；資料庫沒有記錄停權時間，這筆事件不保證早於停權時間）。開發 branch 沒有早於註冊時間的讚或收藏，所以互動事件也都不早於註冊時間 | 對應到註冊使用者的事件不早於註冊時間；只用 Active 的帳號 |
| 瀏覽的課號 | 只用 `COURSE` 中存在的課號；已刪除的課不出現；已併入他課的舊課號只出現在期間前半段 | 含部分已併入他課的舊課號 |
| 與關聯式資料庫一致 | 每一列現存的讚與收藏，該使用者對該評價的最後一筆事件是 like／bookmark（時間即該列的 `created_at`）；5% 的列之前另有一組 like、unlike；取消事件對的評價為 Published，取消後關聯式資料庫沒有該列；事件時間都不早於評價公開時間與使用者的註冊時間 | 同左 |
| 可重現 | 同樣的關聯式資料、種子與 `--end` 產生完全相同的文件（含 `_id`） | 固定亂數種子 |

開發 branch 目前沒有整併過的課程（`merged_into` 全為空），所以實際寫入的資料中沒有舊課號的瀏覽。依藍圖 3.0.13 P6-4 接受這個落差：規則由 `scripts/tests/test_gen_behavior.py::test_views_use_existing_courses` 以測試資料驗證，N02 的對應規則另由 `backend/tests/queries/test_n02.py` 的資料集測試；展示時現場整併課程，之後的瀏覽就會產生這類事件。

重新產生（`--replace`）時只刪除 `synthetic: true` 的文件，後端記錄的真實事件不動（P6-5）；集合中已有合成資料而沒有加 `--replace` 時拒絕寫入。刪除合成資料後集合變空時，整個刪除並重建 validator 與索引，先寫資料、後建索引（P6-6，原因見第 4 節）。確認沒有真實事件與刪除集合是兩個步驟，所以重新產生前要先停止後端（P6-8）。

## 4 實測資料量

2026-12-03 寫入 Atlas 免費叢集的 `ntucdb`（`gen_behavior.py --end 2026-12-02`）：先寫資料（約 10 分鐘），再設定 validator、建立第 5 節的索引（6 秒）。寫入後以伺服器端的 `$jsonSchema` 查詢不符合的文件，三個集合都是 0 筆；三個集合都沒有非合成文件。

| 集合 | 筆數 | 平均文件大小 | 資料量（未壓縮） | 儲存量（壓縮後） | 索引 |
|---|---|---|---|---|---|
| `search_events` | 200,000 | 317 bytes | 60.5 MB | 27.0 MB | 19.2 MB |
| `course_view_events` | 300,000 | 193 bytes | 55.5 MB | 27.2 MB | 28.3 MB |
| `interaction_events` | 122,808 | 201 bytes | 23.6 MB | 6.7 MB | 10.0 MB |
| 合計 | 622,808 | | 139.6 MB | 60.9 MB | 57.5 MB |

- Atlas 免費叢集的上限 512 MB 計算的是儲存量加索引。`ntucdb` 佔 119.0 MB，低於規格預估的 255 MB（文件比預估小，WiredTiger 壓縮後不到一半）。
- 同一個叢集上另有 Atlas 的範例資料庫 `sample_mflix`（141.5 MB），不是本專案的資料；整個叢集合計 260.5 MB，低於規格的警戒線 350 MB。
- 重新產生的經過（P6-6）：依 P6-5 在原集合中刪除舊合成資料再寫入時，叢集一度到 362.6 MB。筆數只多約 5%，但刪除後的空間沒有釋放（約 38 MB），而且索引已存在時逐筆寫入，索引由 58 MB 漲到 126 MB。因此三個集合全是合成文件時改為整個刪除，先寫資料、後建索引，用量回到上表。
- 展示期間的真實事件每筆約 200～300 bytes，即使記錄 10 萬筆也只增加約 30 MB。

## 5 P6 期間的裁決（wangLJ1015，12/2～12/3）

- P6-1 `interaction_events` 不存 `remark_kind`：取消按讚、取消收藏的寫入語句不讀評價種類（AL-03 不改），四種事件都不存，需要時以 `remark_id` 對回 PostgreSQL。`nosql_spec.md` 2.3 已同步修改（藍圖 3.0.13）。
- P6-2 API-60 執行 N01、N02 的 MongoDB pipeline（`app.state.mongo_runner`）延到 P9：要呼叫 `.aggregate()`，需先新增允許清單項目並調整 `scripts/gate.py`。P6 期間 API-60 的 N01、N02 回 501。已於 P9 以 AL-23 接上（藍圖 3.0.21 P9-1）。
- P6-3 互動事件可以反推使用者：修正規格第 3 節的說法，列為已知限制（第 6 節），程式不變。
- P6-4 合成資料沒有舊課號的瀏覽：接受，見第 3 節。
- P6-5 合成資料帶 `synthetic: true`，重新產生時只刪除這些文件。
- P6-r1 建議 4（註冊時間與帳號狀態）改程式並重新產生；建議 2、6 寫進第 6 節。
- P6-6 `--replace` 刪除合成資料後集合變空時整個刪除重建（12/3，見第 4 節）。
- P6-7 停權與刪除的帳號現存的讚與收藏仍產生最後一筆事件（第 3 節）；P6-8 重新產生前要先停止後端。兩者程式都不變。

## 6 已知限制

- **互動事件可以對出使用者**（P6-3）：`interaction_events` 的 `remark_id` 與 `ts`（毫秒）可以和 `REMARK_LIKE`、`BOOKMARK` 的 (`user_id`, `remark_id`, `created_at`) 比對，幾乎可以唯一對出使用者，再把同一個 `visitor_id` 的搜尋與瀏覽事件歸到這位使用者身上。MongoDB 只有後端能存取，系統只開放給一般使用者與業務經營者；N01、N02 與其他分析都不做這種串接。
- **合成資料的識別碼可以由 `user_id` 算出**（P6-r1 建議 2）：合成資料中使用者的 `visitor_id` 是 `sha256("ntucdb-synthetic-visitor:" + user_id)` 的前 16 bytes，這個字串在版控中，任何人都能列舉 `user_id` 算出對應的識別碼。只影響合成資料（為了可重現而固定）；後端記錄的真實事件是隨機產生的 UUID，與 `user_id` 無關。
- **`is_registered` 的判斷依端點而不同**（P6-r1 建議 6）：課程瀏覽（API-11）的端點會解析身分，沿用其結果：token 有效但帳號已刪除時記為 `false`，停權記為 `true`。搜尋（API-10）不解析身分，為了不多查一次資料庫，只驗證登入 cookie 的簽章與期限：帳號已刪除但 token 還沒過期（最多 1 天）時記為 `true`。兩者只在帳號剛被刪除的這段期間不同，對「訪客與註冊使用者的比例」這類分析影響很小。
- **不同訪客數是近似值**：清除 cookie 後會得到新的識別碼（規格第 3 節）。
