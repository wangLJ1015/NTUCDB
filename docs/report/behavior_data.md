# 行為資料（P6）

> 2026-12-02，藍圖 P6、J18。規格見 [`docs/spec/nosql_spec.md`](../spec/nosql_spec.md)；本文件記錄實作方式、合成資料的統計與實測資料量，供檢查與報告使用。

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

不記錄 IP、User-Agent、`user_id`、email；`visitor_id` 是隨機 UUID，不寫進關聯式資料庫，無法反推使用者（規格第 3 節）。

| 集合 | 欄位 | 用途 |
|---|---|---|
| 共通 | `_id`、`schema_version` | 唯一識別；之後格式變更時區分版本 |
| 共通 | `ts` | N01、N02 的時間範圍；時段分析 |
| 共通 | `visitor_id` | N01、N02 的不同訪客數；同一位訪客的搜尋與點擊串起來 |
| 共通 | `is_registered` | 比較訪客與註冊使用者的行為（訪客也會被記錄，BR-01） |
| `search_events` | `q_norm`、`result_count` | N01：依關鍵字分組、找出零結果的詞 |
| `search_events` | `q_raw` | 檢查正規化是否合理（例如全形、大小寫） |
| `search_events` | `filters`、`sort` | 哪些篩選條件常用、哪些組合容易查無結果 |
| `search_events` | `has_more`、`latency_ms` | 結果量的粗估；U01 實際執行時間，P11 效能分析的參考 |
| `course_view_events` | `course_code` | N02：依課程分組 |
| `course_view_events` | `referrer`、`search_event_id` | 從搜尋到點擊的轉換率；搜尋結果的點擊位置 |
| `interaction_events` | `event_type`、`remark_id`、`course_code` | 按讚後又取消的比例、讚數隨時間的變化、被收藏最多的課程（R-03）。不存評價種類，需要時以 `remark_id` 對回 PostgreSQL（藍圖 3.0.13 裁決，評價種類不會變） |

## 3 合成資料

`scripts/gen_behavior.py`，種子 `20261125`，`--end 2026-12-02`（期間 2026-08-04 ～ 2026-12-02，120 天）。來源是開發 branch 的 PostgreSQL：8,306 門課、80,000 個讚、15,000 個收藏。

| 項目 | 結果 | 規格（第 6 節） |
|---|---|---|
| `search_events` | 200,000 筆 | 約 20 萬 |
| `course_view_events` | 300,000 筆，其中 124,859 筆（42%）從搜尋結果點進來（帶 `search_event_id`） | 約 30 萬 |
| `interaction_events` | 122,766 筆：like 91,675、unlike 11,675、bookmark 17,208、unbookmark 2,208 | 現存列數加約 10% 的取消事件對 |
| 時間分布 | 臺灣時間白天多、凌晨少；2026-09-07 起兩週（加退選）權重 3 倍 | 白天多、深夜少，學期初兩週較多 |
| 零結果搜尋 | 8.1%：錯字、課名舊稱與俗稱，以及篩選條件太多；約 1 成的零結果詞在期間中段之後查得到 | 5–10%，部分是錯字或舊稱 |
| 冪律 | 關鍵字（16,597 個）、課程瀏覽量、每位訪客的事件數都呈冪律；瀏覽最多的課 9,483 次 | 冪律 |
| 訪客 | 19,978 個 `visitor_id`；3,002 位使用者各對應固定的識別碼（由 `user_id` 的雜湊產生），其餘為隨機 | 約 2 萬 |
| 瀏覽的課號 | 只用 `COURSE` 中存在的課號；已刪除的課不出現；已併入他課的舊課號只出現在期間前半段 | 含部分已併入他課的舊課號 |
| 與關聯式資料庫一致 | 每一列現存的讚與收藏，該使用者對該評價的最後一筆事件是 like／bookmark（時間即該列的 `created_at`）；5% 的列之前另有一組 like、unlike；取消事件對的評價為 Published，取消後關聯式資料庫沒有該列；事件時間都不早於評價公開時間 | 同左 |
| 可重現 | 同樣的關聯式資料、種子與 `--end` 產生完全相同的文件（含 `_id`） | 固定亂數種子 |

開發 branch 目前沒有整併過的課程（`merged_into` 全為空），所以實際寫入的資料中沒有舊課號的瀏覽；規則由 `scripts/tests/test_gen_behavior.py::test_views_use_existing_courses` 以測試資料驗證，N02 的對應規則另由 `backend/tests/queries/test_n02.py` 的資料集測試。之後在開發 branch 整併課程，重新產生（`--replace`）就會包含。

## 4 實測資料量

2026-12-03 寫入 Atlas 免費叢集的 `ntucdb`（`gen_behavior.py --end 2026-12-02 --replace`，寫入約 10 分鐘）。寫入後以伺服器端的 `$jsonSchema` 查詢不符合的文件，三個集合都是 0 筆；第 5 節的索引都已建立。

| 集合 | 筆數 | 平均文件大小 | 資料量（未壓縮） | 儲存量（壓縮後） | 索引 |
|---|---|---|---|---|---|
| `search_events` | 200,000 | 302 bytes | 57.8 MB | 27.7 MB | 18.3 MB |
| `course_view_events` | 300,000 | 181 bytes | 52.1 MB | 25.4 MB | 29.7 MB |
| `interaction_events` | 122,766 | 189 bytes | 22.2 MB | 6.0 MB | 10.0 MB |
| 合計 | 622,766 | | 132.0 MB | 59.0 MB | 58.0 MB |

- Atlas 免費叢集的上限 512 MB 計算的是儲存量加索引。`ntucdb` 佔 117.5 MB，低於規格預估的 255 MB（文件比預估小，WiredTiger 壓縮後約剩一半）。
- 同一個叢集上另有 Atlas 的範例資料庫 `sample_mflix`（141.5 MB），不是本專案的資料；整個叢集合計 258.5 MB，低於規格的警戒線 350 MB。刪除 `sample_mflix` 可再空出 141.5 MB，是否刪除由 wangLJ1015 決定，P6 沒有動它。
- 展示期間的真實事件每筆約 200～300 bytes，即使記錄 10 萬筆也只增加約 30 MB。

## 5 P6 期間的裁決（wangLJ1015，12/2）

- `interaction_events` 不存 `remark_kind`：取消按讚、取消收藏的寫入語句不讀評價種類（AL-03 不改），四種事件都不存，需要時以 `remark_id` 對回 PostgreSQL。`nosql_spec.md` 2.3 由協調者另以 docs PR 修改，記入藍圖 3.0.13。
- API-60 執行 N01、N02 的 MongoDB pipeline（`app.state.mongo_runner`）延到 P9：要呼叫 `.aggregate()`，需先新增允許清單項目並調整 `scripts/gate.py`。P6 期間 API-60 的 N01、N02 回 501。
