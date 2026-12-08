# 效能分析

> 藍圖 P11（任務 J27）；裁決見藍圖 3.0.26、3.0.27（儲存量額度依 3.0.27 P11-3）。對最複雜的查詢比較有無索引，涵蓋每位組員的調校對象（wangLJ1015：X02；SuperYoruko：U01；MC-Chiang-777：U04、X01）。組員的替代寫法在 J28 以同一套工具、在同一個 `perf` branch 上量測（第 7 節）。
> 原始數據在 [`perf/`](perf/)：[`perf/results.md`](perf/results.md) 是 `scripts/perf.py export` 由原始結果產生的完整表格，[`perf/plans/`](perf/plans/) 是每個案例、每組索引設定（與替代寫法）的 `EXPLAIN (ANALYZE, BUFFERS)` 全文。本文件只摘錄。
> 正式數據的量測 commit 是 `b49e0f8`（工作目錄乾淨），2026-12-07 11:59～13:22 UTC。之後對 `scripts/perf.py` 的更動只有兩行註解（額度的說法依 3.0.27 P11-3 更正），不影響量測。第一輪檢查前的量測（commit `be29a87`，07:56～08:26 UTC）保留在 [`perf/run-be29a87/`](perf/run-be29a87/)，只用來核對可重現性（2.3 節）。

## 1 實驗環境與資料量

### 1.1 `perf` branch

- wangLJ1015 從 Neon 的 `main` 另開 `perf` branch（PostgreSQL 18.7），連線放在不進版控的 `.env.perf`（`--env-file` 慣例，藍圖 3.0.3 P4-1）。量測工具只連這個設定檔的 `DATABASE_URL_DIRECT`，只讀設定檔本身的值，shell 中的 `DATABASE_URL_DIRECT` 等環境變數不會蓋過它；與 `.env`、`.env.prod` 中任何一個資料庫或環境變數中的資料庫相同時拒絕執行。
- 主資料庫（`main`）與其他 branch 不受影響，維持 MVP 資料量；P11 沒有對它們寫入任何資料。
- **`perf` branch 保留到 J28 結束**（藍圖 3.0.26 P11-2）：J28 在同一個 `perf` branch 上量測替代寫法，不重開。J28 量測完成、數據寫進本文件後，**由 wangLJ1015 在 Neon console 刪除**，並在 J28 的 Issue（#30）留言確認；實際刪除由 P12 的檢查確認。

### 1.2 大量資料的產生與重現條件

以 [`backend/etl/perfdata.py`](../../backend/etl/perfdata.py) 產生，`scripts/perf.py load` 執行。一個交易以 `COPY` 寫入，之後 `VACUUM ANALYZE`。

1. 在既有資料（P4 的真實課程、站外評價與 `syn_` 合成資料，`docs/report/data_provenance.md`）之上，以 P4 的合成規則（`etl/synthetic.py`）再產生一批 `perf_` 使用者與他們的站內評價、標籤、管理紀錄、留言與收藏。分布（冪律）、狀態比例與時間順序和 P4 相同。
2. 按讚另外以 `COPY` 串流寫入，補到 `REMARK_LIKE` 總數恰好 3,000,000 筆（D-07）。按讚者只取 `perf_` 使用者，評價取所有已公開的站內評價，兩者都依冪律抽選；按讚時間不早於評價公開與使用者註冊。
3. 依 `REMARK_LIKE` 重算 `REMARK.like_count`。

**重現所需的條件**。亂數種子固定，但產生的列還取決於另外兩件事，三者都相同才會得到同一份資料：

| 條件 | 這次的值 | 說明 |
|---|---|---|
| MVP 資料 | 2026-12-07 從 Neon `main` 開出 `perf` 時的資料：`app_user` 3,003、`remark` 12,448、`remark_like` 80,000 筆，`pg_database_size` 40,255,488 bytes（[`perf/load.json`](perf/load.json) 的 `before`） | 由 P4 的 ETL 載入（`docs/report/data_provenance.md`）。新列的代理鍵從既有的最大值往上編，合成資料也依既有的班次與 Admin 產生，所以 `main` 之後若有變動，要從同一個時間點的 `main` 開 branch |
| 亂數種子 | `PERF_SEED = 20261207`（`perfdata.py`），按讚用 `PERF_SEED + 1` | 量測時的程式版本是 `b49e0f8`；`perfdata.py` 與 `synthetic.py` 的產生邏輯自灌入後沒有改變 |
| `as_of`（資料的「現在」） | `2026-12-07 07:08:15.680950+00:00`（`load.json` 的 `as_of`） | 決定時間區間、哪些班次是當期、哪些按讚時間落在未來而被略過，因此會改變亂數的抽取序列。這次灌入時還沒有 `--as-of`，取的是資料庫的 `now()` |

重現的指令（P12 README 的重現步驟沿用這些條件）：

```bash
uv run --project backend python scripts/perf.py load --env-file .env.perf --as-of "2026-12-07 07:08:15.680950+00:00"
```

這些條件是依程式邏輯整理的；重新產生一份 300 萬筆的資料來比對，需要另一個 branch 與一倍的儲存量，這次沒有做。

寫入花了 208 秒，加上 `VACUUM ANALYZE` 共 211 秒。新增的筆數（`load.json`）：

| 表 | 新增 |
|---|---:|
| `app_user` | 50,000 |
| `remark`、`internal_review` | 各 150,000 |
| `remark_tag` | 243,432 |
| `moderation_log` | 141,405 |
| `remark_like` | 2,920,000（原有 80,000，合計 3,000,000） |
| `bookmark`、`comment` | 各 100,000 |
| `comment_moderation_log` | 4,943 |

### 1.3 各表筆數與儲存量

量測結束後以 `scripts/perf.py counts` 取得（2026-12-07 13:22 UTC，[`perf/counts.json`](perf/counts.json)）；大小含索引與 TOAST。

| 表 | 筆數 | 大小（MiB） |
|---|---:|---:|
| `app_user` | 53,003 | 13.2 |
| `admin` | 2 | 0.1 |
| `department` | 246 | 0.1 |
| `instructor` | 3,100 | 0.3 |
| `course` | 8,306 | 1.5 |
| `course_term` | 11,388 | 1.1 |
| `course_offering` | 18,858 | 3.7 |
| `offering_instructor` | 18,858 | 1.6 |
| `remark` | 162,448 | 44.3 |
| `remark_tag` | 265,452 | 22.8 |
| `internal_review` | 162,000 | 37.6 |
| `external_article` | 713 | 0.3 |
| `external_review` | 448 | 0.1 |
| `comment` | 120,000 | 19.4 |
| `bookmark` | 115,000 | 12.1 |
| `remark_like` | 3,000,000 | 288.8 |
| `moderation_log` | 152,764 | 18.7 |
| `comment_moderation_log` | 5,914 | 0.9 |
| `grade_report` | 2,795 | 0.5 |

### 1.4 儲存量與免費額度

**免費方案的儲存量是整個 Neon 專案共用 1 GB**，以所有 branch 的合計判定（藍圖 3.0.27 P11-3，更正 3.0.26 P11-1 原先「每個 branch 各 500 MB」的說法）。`perf` 本身超過 500 MB 不算違反。

**Neon console 上各 branch 的儲存量**（2026-12-07，wangLJ1015 在 Neon console 讀取後由協調者轉交；`perf` 的數字含量測結束後留下的 I1）：

| branch | console 的 Storage | 說明 |
|---|---:|---|
| `main`（production） | 64.27 MB | |
| `perf` | 518.68 MB | P11 的大量資料，保留到 J28 結束（1.1 節） |
| `test` | 52 MB | 約略值 |
| 開發 branch（3 個） | 約 64 MB × 3 ≈ 192 MB | 約略值：wangLJ1015 提供的是「各約 64 MB」，沒有各自的精確數字 |
| **合計** | **約 827 MB** | 在專案共用的 1 GB 內 |

- 合計中 `test` 與開發 branch 是約略值，所以合計也是約略值；即使開發 branch 各多 10%，合計仍在 1 GB 內。
- console 的數字比資料庫內的 `pg_database_size`（下表，量測結束後 498.7 MB）大約 20 MB，因為 console 另外計入 WAL 等歷史資料。判定額度以 console 為準。
- 刪除 `perf` 之後（J28 結束，1.1 節），合計會回到約 310 MB。

**量測期間 `perf` 的大小**。下表是資料庫內的 `pg_database_size`；量測期間每組設定記錄三個時間點（建立索引後、寫入量測的交易中 `ROLLBACK` 前、量完），完整數字見 `perf/results.md` 的「儲存量」（該表四捨五入到 0.1 MB）。

| 時間點 | bytes | MB（10⁶） | MiB（2²⁰） |
|---|---:|---:|---:|
| 從 `main` 開出時 | 40,255,488 | 40.3 | 38.4 |
| 灌入後 | 496,508,928 | 496.5 | 473.5 |
| 第一輪量測結束後（`be29a87`，含 I1） | 494,583,808 | 494.6 | 471.7 |
| 正式量測：`baseline` 建立後（沒有候選索引） | 488,964,096 | 489.0 | 466.3 |
| **正式量測期間的峰值**（`I1`、`adopted` 的寫入交易中） | **499,974,144** | **499.97** | **476.8** |
| 正式量測結束後（含 I1） | 498,745,344 | 498.7 | 475.6 |

- 量測期間的峰值比量測結束後只多約 1.2 MB，所以量測期間的專案合計也約在 830 MB 以內，沒有超過 1 GB。第一輪量測沒有記錄峰值，依當時的索引大小推算約 502 MB，同樣不影響合計是否在 1 GB 內。兩輪量測都沒有任何寫入因為額度而失敗。
- 量完後比量測前大約 4 MB：寫入量測 `ROLLBACK` 後的 `VACUUM` 會把空間標成可重用，但不一定把檔案縮回去，所以 `remark_like` 從 284.8 增加到 288.8 MiB。
- 量測時一次只建立一個候選索引（每個 2.7～5.4 MiB），量完就拿掉。量測結束後 `perf` branch 留有採用的索引 I1，供 J28 在相同的條件下量測。
- **J28 注意**：再跑一次 `measure`，`perf` 的峰值約多 1～5 MB，專案合計仍有約 170 MB 的餘裕。新增替代寫法不會增加儲存量；若要加新的候選索引，先估算大小。合計超過 1 GB 時，依 P11-1 縮小資料量。

## 2 量測程序

工具是 [`scripts/perf.py`](../../scripts/perf.py)，每個子命令都加 `--env-file .env.perf`：

```bash
uv run --project backend python scripts/perf.py check   --env-file .env.perf   # 健康檢查：連線、版本、目前資料量
uv run --project backend python scripts/perf.py load    --env-file .env.perf   # 灌入大量資料（1.2 節；重現時加 --as-of）
uv run --project backend python scripts/perf.py counts  --env-file .env.perf   # 各表筆數與儲存量
uv run --project backend python scripts/perf.py measure --env-file .env.perf   # 量測每組索引設定（中斷時加 --resume）
uv run --project backend python scripts/perf.py export                         # 結果輸出到 docs/report/perf/
```

每一組索引設定（第 3 節）都依下列步驟量測：

1. **回到 migration 的狀態再套用這組設定**：拿掉所有候選索引、補回被暫時拿掉的外鍵基本索引，再建立這組的索引，記下建立時間與大小。
2. **`VACUUM ANALYZE`**：灌入資料後、每次新增或刪除索引後，都先做這一步才量測。
   - `ANALYZE` 更新統計資訊。planner 依統計選計畫，統計過期時可能選錯計畫或不用該用的索引，「有無索引」的比較就會混進「統計新舊」的差異。
   - `VACUUM` 更新 visibility map。index-only scan 靠它判斷資料頁是否全部可見，否則仍要回表，計畫上會顯示成 Heap Fetches。
3. **讀取**（`docs/spec/query_catalog.md` 1.1）：
   - 每個案例先暖機 2 次。
   - 再以 `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)` 量**資料庫端的執行時間**（Execution Time）：**使用者操作的查詢（U01、U04）連續執行 20 次取 p95**（最近秩法，20 次的 p95 是第 19 小的值），**分析查詢（X01、X02）執行 7 次取中位數**，並以這個指標判定是否達到查詢檔的目標。次數不因查詢慢而減少（U01-tags 每組設定也跑 20 次）。
   - `TIMING OFF` 不量每個節點的時間，只量整份查詢，避免 EXPLAIN ANALYZE 本身的計時開銷（2.2 節）。另外以 `TIMING ON` 跑一次，留下含各節點時間的計畫全文（`perf/plans/`）。
   - 另外不加 `EXPLAIN` 直接執行 10 次，記錄用戶端看到的時間（含到 Neon 的網路往返）。第一次執行超過 5 秒的案例（只有 U01-tags）不另外直接執行。
   - 查詢本體直接讀 `backend/app/sql/queries/` 中組員的查詢檔；參數與 API、後臺的預設值相同，以具名參數交給 psycopg，和 API 一樣由伺服器依實際參數規劃。
4. **寫入**：在交易中以 `EXPLAIN ANALYZE` 執行批次寫入，讀 `pg_stat_xact_user_tables` 的更新數與 HOT 更新數，然後 `ROLLBACK`，資料不變；之後立刻 `VACUUM` 該表。重複 7 次，取中位數並記錄最小～最大值。
5. **儲存量**：每組設定記錄建立索引後、寫入交易中與量完時的 `pg_database_size`（1.4 節）。
6. **結果與接續**：每組設定的結果寫成一個檔，含 commit 與是否有未提交的更動。中途斷線時以 `--resume` 只重跑缺少的設定，條件是 commit 相同且工作目錄乾淨（`AGENTS.md`「長時間執行的檢查腳本」）；連線錯誤以結束碼 3 回報，和查詢錯誤分開。

### 2.1 快取與索引效果的區分

- 所有設定都在同樣的暖機之後比較，比的是資料已經在快取時的數字。
- 每個案例同時記錄 `shared hit`（從 shared buffers 讀到的頁數）、`shared read`（要從儲存層讀進來的頁數），以及 `temp read`／`temp written`（排序、雜湊或 CTE 的暫存結果超過 `work_mem` 而寫到暫存檔、再讀回來的頁數）。每頁 8 KiB。
- 所有正式數據的 `shared read` 中位數都是 0，所以各組設定之間的時間差異不是「這次剛好在快取裡」造成的。
- **temp 讀寫只出現在 U01**，而且每組設定都相同（`work_mem` 是預設的 4 MB）：

  | 案例 | temp read | temp written | 來源 |
  |---|---:|---:|---|
  | U01-all、U01-q | 3,411（26.6 MiB） | 3,788（29.6 MiB） | `published` CTE（138,035 列）materialize 後超過 `work_mem`（`Storage: Disk`，6,257 kB），兩個排序是 `external merge`（磁碟 5,208 kB、2,384 kB） |
  | U01-tags | 3,402,560（約 26 GiB） | 3,789 | 同上，加上 `tag_counts` CTE（4,096 kB，存在磁碟）被相關子查詢重掃 13,108 次，每次都從暫存檔讀回（4.2 節） |

  索引改變不了這些暫存結果的大小，所以 temp 讀寫不會混進「有無索引」的比較；但它是 U01 本身的成本，J28 改寫時要一起考慮（4.2 節）。暫存檔在 Neon 計算節點的本機磁碟，重複讀的部分多半來自作業系統的快取，所以 26 GiB 的 temp read 沒有變成 26 GiB 的實際磁碟讀取，但每一頁仍要經過檔案讀取與複製。
- 判斷索引有沒有效果時，主要看**讀到的頁數**有沒有變少、計畫有沒有改變（第 4 節逐一對照），時間只當作輔助。頁數不受網路與伺服器負載影響，同一個計畫每次都一樣（2.3 節）。
- 讀到的頁數在冷快取時才會變成儲存層的讀取。這次量的是熱快取，所以索引減少頁數的效果，在冷快取時會比表中的時間差異更明顯。

### 2.2 EXPLAIN ANALYZE 的計時開銷

第一輪檢查指出，U01 的用戶端時間比伺服器端 EXPLAIN ANALYZE 的時間還短。原因是第一輪用的是 `TIMING ON`：每個節點每處理一列都要讀一次時鐘，列數多的查詢會被拖慢。這次三種時間都有記錄（中位數，ms；`TIMING ON` 是一次的值）：

| 案例 | 設定 | 資料庫端（TIMING OFF） | TIMING ON | 用戶端（含網路） |
|---|---|---:|---:|---:|
| U01-all | baseline | 563.0 | 694.3 | 643.8 |
| U01-q | baseline | 574.0 | 682.3 | 639.1 |
| X01-both | baseline | 71.3 | 102.6 | 168.6 |
| X02-all | baseline | 77.3 | 116.9 | 182.0 |
| U04-top-newest | baseline | 20.1 | 22.0 | 130.0 |

- U01、X01、X02 要處理十幾萬列，`TIMING ON` 多了約 20～50%；U04 只處理幾千列，差異很小。
- 用戶端時間 ≈ 資料庫端（`TIMING OFF`）+ 約 65～110 ms 的網路往返與結果傳輸，彼此一致。
- 所以效能指標用 `TIMING OFF`；`TIMING ON` 的計畫全文只用來看各節點的時間分布。

### 2.3 可重現性

`be29a87` 與 `b49e0f8` 兩輪量測用同一份資料，工具的差別只在次數、`TIMING OFF` 與新增的紀錄項目。原始數據都在版控中（`perf/run-be29a87/` 與 `perf/*.json`）。

- **讀取**：兩輪共同的 9 個案例 × 5 組設定，45 組的 `shared hit` 中位數與用到的索引**全部相同**。
- **時間**：兩輪的計時方式不同（第一輪 `TIMING ON`），不直接比較；同一輪中，`I1` 與 `adopted` 是同一個索引分兩次建立、分別量測，X01-both 是 56.2 對 56.4 ms、X02-all 61.5 對 64.1 ms。
- **寫入**的變動比讀取大，第 5 節列出兩輪的範圍，取捨時不拿範圍內的差異當依據。

## 3 案例與候選索引

### 3.1 案例

案例參數中依資料而定的值，都由組員的查詢本身決定，不另外寫查詢：

- 「評價最多的課程」取 U01 依評價數排序的第 1 名（`PHIM7005`，已公開評價 8,351 份）。
- 「一般課程」取第 500 名（`Music5127`）。
- 「評價最多的教師」取 X02 的第 1 名（`instructor_id` 2417）。
- 檢視者是 `perf_u00001`。

| 案例 | 查詢 | 參數 | 指標與目標（查詢檔的 performance） |
|---|---|---|---|
| U04-top-newest | U04 | 評價最多的課程，依時間排序第 1 頁（API 預設，`limit` 21 是 API 的 limit + 1） | p95 < 300 ms |
| U04-top-likes-p10 | U04 | 同上，依讚數排序第 10 頁（`offset` 180） | p95 < 300 ms |
| U04-top-score-p10 | U04 | 同上，依平均分數排序第 10 頁（`offset` 180） | p95 < 300 ms |
| U04-top-newest-p100 | U04 | 同上，依時間排序第 100 頁（`offset` 1,980），用來比較 keyset 分頁 | 超過前 10 頁，不設目標 |
| U04-typical-newest | U04 | 一般課程，依時間排序第 1 頁 | p95 < 300 ms |
| U01-all | U01 | 不給條件，依平均分數排序第 1 頁（API 預設） | p95 < 300 ms |
| U01-q | U01 | 關鍵字「微積分」 | p95 < 300 ms |
| U01-tags | U01 | 標籤「涼課」「甜課」且平均 ≥ 3.5 | p95 < 300 ms |
| X01-both | X01 | 後臺預設：至少 3 篇、兩個方向、前 20 門 | 中位數 < 2 s |
| X02-all | X02 | 後臺預設：每學期至少 3 篇、前 10 位教師 | 中位數 < 2 s |
| X02-one | X02 | 指定評價最多的教師 | 中位數 < 2 s |

### 3.2 候選索引

migration 0001～0004 只有主鍵、Unique 與外鍵的基本索引（`baseline`）。候選索引依執行計畫中讀取 `remark` 的方式挑選：

| 代號 | DDL | 想解決的問題 |
|---|---|---|
| I1 | `CREATE INDEX ix_remark_published_offering_scores ON remark (offering_id) INCLUDE (remark_id, quality_score, coolness_score, sweetness_score, substance_score) WHERE status = 'Published'` | **partial + covering**。U01、X01、X02 都要彙總所有已公開評價的分數，`baseline` 是對 `remark` 做 Seq Scan，並丟掉 24,413 列不是 Published 的評價。只收已公開評價、帶齊需要的欄位，就可以只讀索引（index-only scan） |
| I2 | `CREATE INDEX ix_remark_published_offering_time ON remark (offering_id, published_at DESC, remark_id DESC) WHERE status = 'Published'` | **partial + 多欄**。U04 依公開時間由新到舊排序，看能不能省掉排序 |
| I3 | `CREATE INDEX ix_remark_published_offering_likes ON remark (offering_id, like_count DESC) WHERE status = 'Published'` | **partial + 多欄**。U04 依讚數排序；同時用來量 `like_count` 進了索引之後，按讚更新的寫入成本 |

另外量一組 `no_like_remark_idx`：暫時拿掉 `remark_like (remark_id)` 的外鍵基本索引，只量寫入成本，量完補回。

`pg_trgm` 這類搜尋索引不列入候選。U01 的關鍵字比對依 G-18 的裁決用 `strpos(lower(...))` 部分比對，B+ tree 與 trigram 索引都用不上（`docs/reviews/P1-spike.md` 第 3、5.3 節）；而且從 4.2 節的計畫看，U01 的時間不在比對課名，而在彙總。

## 4 結果：逐一對照

以下的時間都是資料庫端的執行時間（ms）：U 開頭的案例是 20 次的 p95，X 開頭的是 7 次的中位數；頁數是 `shared hit` 的中位數。完整數字（含最小～最大、用戶端時間、temp 讀寫）見 [`perf/results.md`](perf/results.md)。

### 4.1 X01、X02（wangLJ1015：X02；MC-Chiang-777：X01）

| 案例 | baseline | I1 | I2 | I3 | adopted（I1） |
|---|---:|---:|---:|---:|---:|
| X01-both 時間 | 71.3 | 56.2 | 73.0 | 71.0 | 56.4 |
| X01-both 頁數 | 4,036 | 1,023 | 4,036 | 4,036 | 1,023 |
| X02-all 時間 | 77.3 | 61.5 | 73.6 | 74.4 | 64.1 |
| X02-all 頁數 | 4,051 | 1,038 | 4,051 | 4,051 | 1,038 |
| X02-one 時間 | 5.3 | 9.2 | 5.2 | 5.1 | 9.4 |
| X02-one 頁數 | 2,642 | 25,140 | 2,642 | 2,642 | 25,140 |

**X01-both、X02-all：I1 把讀 `remark` 的方式從 Seq Scan 換成 Index Only Scan**，讀到的頁數少了約 75%，時間少了約 20%。`baseline`（[`X01-both__baseline.txt`](perf/plans/X01-both__baseline.txt) 第 53 行）：

```text
->  Seq Scan on remark r  (actual time=0.012..16.292 rows=138035.00 loops=1)
      Filter: ((status)::text = 'Published'::text)
      Rows Removed by Filter: 24413
      Buffers: shared hit=3700
```

加上 I1（[`X01-both__adopted.txt`](perf/plans/X01-both__adopted.txt) 第 53 行）：

```text
->  Index Only Scan using ix_remark_published_offering_scores on remark r  (actual time=0.064..11.901 rows=138035.00 loops=1)
      Heap Fetches: 0
      Buffers: shared hit=687
```

- partial index 只收 Published 的列，所以不必再逐列過濾 24,413 列。
- covering 的 `INCLUDE` 帶了需要的分數，加上 `VACUUM` 之後 visibility map 全部可見（Heap Fetches 0），所以完全不讀 `remark` 的資料頁：3,700 頁變成 687 頁。
- 時間只少了約 20%，因為這兩個查詢的其他步驟（和 `course_offering` 的 hash join、彙總、window function）沒有變。在熱快取下每頁都是記憶體讀取；冷快取時頁數的差異會直接變成儲存層的讀取次數（2.1 節）。

**X02-one：I1 讓指定單一教師的查詢變慢**（5.3 → 9.2 ms，頁數 2,642 → 25,140）。原因是 planner 的列數估計錯誤：

- `baseline`（[`X02-one__baseline.txt`](perf/plans/X02-one__baseline.txt) 第 36 行）依序是：教師的 6 個班次 → 每個班次以 `ix_remark_offering_id` 取評價（估計每班 17 列，實際平均 1,392 列）。
- 有了 I1（[`X02-one__I1.txt`](perf/plans/X02-one__I1.txt) 第 13～37 行），planner 估計這位教師的已公開評價只有 44 列，於是把 join 順序改成先取評價、再為**每一份評價**到 `course_offering` 查一次主鍵，實際做了 8,353 次。
- 統計資訊記的是平均，而資料依冪律分布，最熱門的教師與課程遠高於平均。這是統計資訊對偏斜資料估計不準的例子：新增索引也可能讓 planner 換成更差的計畫，所以每個索引都要對所有相關查詢量測。
- 即使變慢，9 ms 仍遠低於 2 秒的目標。

I2、I3 對 X01、X02 沒有作用：planner 沒有用它們，頁數與 `baseline` 相同，時間差異在各次的變動範圍內。

### 4.2 U01（SuperYoruko）

| 案例（p95） | baseline | I1 | I2 | I3 | adopted（I1） | 目標 |
|---|---:|---:|---:|---:|---:|---|
| U01-all | 585.1 | 580.0 | 598.4 | 587.2 | 588.6 | p95 < 300 |
| U01-q | 658.2 | 614.3 | 632.8 | 609.1 | 622.5 | p95 < 300 |
| U01-tags | 37,732.1 | 37,689.1 | 37,273.0 | 38,044.4 | 37,388.8 | p95 < 300 |
| U01-all 頁數 | 20,416 | 17,403 | 20,416 | 20,416 | 17,403 | |

**有無索引的差異都在變動範圍內，U01 在 `perf` 的資料量下沒有達到目標。** I1 一樣讓讀 `remark` 改成 index-only scan（頁數少 15%），但 U01 的時間不在讀取，而在查詢的結構與暫存結果，索引改變不了：

1. **U01-all、U01-q 的 p95 約 0.58～0.66 秒**（[`U01-all__baseline.txt`](perf/plans/U01-all__baseline.txt)）。
   - 每次搜尋都要先算出**所有** 8,306 門課的分數與前 5 個標籤：彙總 138,035 份已公開評價與 254,048 列標籤，兩者都要先排序再分組，這兩段彙總佔了計畫的大部分時間。
   - 這些中間結果超過 `work_mem`（4 MB）而寫到暫存檔：`published` CTE 存在磁碟（第 99 行 `Storage: Disk  Maximum Storage: 6257kB`），兩個排序是 `external merge`（第 96 行 5,208 kB、第 111 行 2,384 kB），整份查詢 temp read 3,411 頁、temp written 3,788 頁（約 27～30 MiB）。
   - 之後才依平均分數排序、取前 21 門。這是「先全部算完再取前幾名」的寫法，彙總的量隨評價數成長，與索引無關。
2. **U01-tags 約 37 秒**（[`U01-tags__baseline.txt`](perf/plans/U01-tags__baseline.txt) 第 91～95 行）。
   - 標籤條件寫成相關子查詢 `NOT EXISTS (... FROM tag_counts tc WHERE tc.course_code = c.course_code ...)`。`tag_counts` 是被引用兩次的 CTE，PostgreSQL 會把它 materialize 成一份沒有索引的暫存結果（59,541 列）。
   - 子查詢對每門課、每個標籤都從頭掃一次這份暫存結果，找到符合的列才停：`loops=13108`，平均每次丟掉 41,158 列，合計約 5.4 億次比較。
   - 而且這份暫存結果是 4,096 kB，**超過 `work_mem` 而存在磁碟**（`Storage: Disk`）。每次重掃都要從暫存檔讀回來，13,108 次累積 temp read 3,400,453 頁（約 26 GiB）：

     ```text
     ->  CTE Scan on tag_counts tc  (actual time=0.640..2.796 rows=5.26 loops=13108)
           Filter: ((course_code)::text = (c.course_code)::text)
           Rows Removed by Filter: 41158
           Storage: Disk  Maximum Storage: 4096kB
           Buffers: shared hit=6001, temp read=3400453 written=2836
     ```

   - 所以 37 秒是「重掃次數 × 每次的列數」與「每次重掃都讀暫存檔」兩者疊加的結果。materialize 後的 CTE 上不能建索引，所以任何索引都無效。
   - 掃描量會隨評價數成長。`perf` 的已公開評價約是 MVP 的 13 倍，`tag_counts` 也跟著變大，才超過 `work_mem`、變成 37 秒（MVP 上的計畫這次沒有量）。
   - 調高 `work_mem` 可能讓 `tag_counts` 留在記憶體、省掉暫存檔的讀取，但 5.4 億次比較還在；這點沒有量測。`work_mem` 是伺服器或連線層級的設定，API 走 pooled 連線時不能用 session 層級的 `SET`（`AGENTS.md` 技術約定），所以根本的解法仍是改寫查詢，讓子查詢不必重掃。

兩者都要改寫查詢才能解決，屬於 J28 的範圍，由 SuperYoruko 撰寫（D-03、H-01；第 7 節）。改寫時除了計畫的結構，也要看 temp read/written 是否消失（`results.md` 有這兩欄）。

### 4.3 U04（MC-Chiang-777）

| 案例（p95） | baseline | I1 | I2 | I3 | adopted（I1） |
|---|---:|---:|---:|---:|---:|
| U04-top-newest | 21.6 | 21.1 | 22.5 | 21.4 | 20.8 |
| U04-top-likes-p10 | 23.8 | 24.5 | 25.3 | 22.6 | 22.4 |
| U04-top-score-p10 | 25.1 | 22.4 | 25.5 | 24.1 | 25.3 |
| U04-top-newest-p100 | 25.3 | 22.6 | 26.2 | 23.8 | 22.4 |
| U04-typical-newest | 2.5 | 2.8 | 2.5 | 2.5 | 2.3 |
| U04-top-newest 頁數 | 36,536 | 35,562 | 35,562 | 35,529 | 35,562 |

**U04 在所有設定下都達到目標**：前 10 頁的 p95 都在 26 ms 以下（目標 300 ms）。用戶端中位數約 85～140 ms，其中大部分是到 Neon 的網路往返（2.2 節）。

三個候選索引都會被 U04 使用（取代 `ix_remark_offering_id` 加上 status 過濾），各少讀約 1,000 頁，但時間的差異都在各次的變動範圍內，也沒有改變計畫的主要成本。從 [`U04-top-newest__baseline.txt`](perf/plans/U04-top-newest__baseline.txt) 看：

- 取該課程的 8,351 份已公開評價只讀了約 2,600 頁。
- 但查詢在分頁（`LIMIT 21`）**之前**就為每一份評價到 `internal_review` 查一次主鍵（第 65 行，`loops=8351`，33,404 頁），因為第一個 CTE 需要 `kind`、作者與內文才能篩選。整份查詢 36,536 頁中有 91% 來自這裡。

```text
->  Index Scan using pk_internal_review on internal_review ir  (actual time=0.001..0.001 rows=1.00 loops=8351)
      Index Cond: (remark_id = r.remark_id)
      Buffers: shared hit=33404
```

- I2 的排序順序也用不上：U04 跨該課程的多個班次排序，而 I2 只在同一個班次內依時間排序，planner 仍要把所有評價取出後排序（top-N heapsort）。
- I3 的 `like_count` 也用不上：U04 依讚數排序時排的是 `CASE WHEN sort = 'likes' THEN like_count END` 這個運算式，不是欄位本身。
- 要再快，需要改寫查詢（例如先分頁、再為那 21 份評價取內文），屬於 J28，而且 U04 已經達到目標，優先順序低於 U01。

### 4.4 U04 的 keyset 分頁（藍圖 3.0.27）

`query_catalog.md` 的 U04 寫明「keyset 分頁留到 P11 比較」。依 3.0.27 的裁決（H-01 的例外，只限這一項），由實作者寫出替代寫法 [`scripts/perf_variants/U04_keyset.sql`](../../scripts/perf_variants/U04_keyset.sql)，`backend/app/sql/queries/U04.sql` 沒有修改。要不要換進 U04，由 MC-Chiang-777 在 J28 決定並自行提交。

- **寫法**：其餘和 U04 完全相同，只把 `OFFSET` 換成游標條件。游標是上一頁最後一列的排序欄位（`like_count`、`avg_score`、`published_at`、`remark_id`）。三種排序都是全部由大到小，所以可以寫成列比較，例如依時間排序時是 `(r.published_at, r.remark_id) < (游標的 published_at, 游標的 remark_id)`。第一頁沒有游標。
- **量測方式**：量測工具用 U04 原查詢取得 `offset - 1` 那一列（上一頁的最後一列）當游標，再以同樣的參數執行 keyset 寫法，先確認回傳的結果和原查詢完全相同（含順序），再量時間。**5 個案例 × 5 組設定，25 組的結果全部相同。**

| 案例（p95） | baseline 原查詢 | baseline keyset | adopted 原查詢 | adopted keyset | 頁數：原查詢 → keyset（baseline） |
|---|---:|---:|---:|---:|---:|
| U04-top-newest（第 1 頁） | 21.6 | 23.7 | 20.8 | 21.3 | 36,536 → 36,536 |
| U04-top-likes-p10 | 23.8 | 21.7 | 22.4 | 21.4 | 36,791 → 35,874 |
| U04-top-score-p10 | 25.1 | 24.3 | 25.3 | 25.0 | 36,738 → 35,821 |
| U04-top-newest-p100 | 25.3 | 19.6 | 22.4 | 16.7 | 36,748 → 28,631 |
| U04-typical-newest（第 1 頁） | 2.5 | 2.4 | 2.3 | 2.4 | 747 → 747 |

- **前 10 頁沒有差別**：第 1 頁兩種寫法相同；第 10 頁只少讀約 900 頁，時間差異在變動範圍內。
- **第 100 頁快了約 20～25%**（p95：baseline 25.3 → 19.6 ms、adopted 22.4 → 16.7 ms），頁數少 22%。從計畫看（[`U04-top-newest-p100__baseline__U04_keyset.txt`](perf/plans/U04-top-newest-p100__baseline__U04_keyset.txt) 第 65 行），省下來的是游標之前那 1,980 份評價的 `internal_review` 查詢（`loops` 從 8,351 降到 6,371）。
- keyset 沒有解決 4.3 節的主要成本：游標**之後**的所有評價仍要在分頁前查 `internal_review` 並排序，所以越前面的頁省得越少，第 1 頁完全不省。U04 跨多個班次排序，沒有一個索引的順序能直接對應，planner 無法「依序讀到第 21 列就停」，這是 keyset 在這裡效果有限的原因。
- 改用 keyset 時，API-13 的分頁參數要從 `offset` 改成游標，前端也不能直接跳到第 N 頁，這是規格的變更，不是只換查詢檔。

## 5 索引的寫入成本與空間

W1、W2 對應按讚交易（`transactions.md` T-01）的兩個寫入：W1 新增 20,000 筆 `REMARK_LIKE`；W2 是同一交易中的 `like_count` 更新，5,000 份評價各 + 1。每組設定重複 7 次（第一輪 5 次），單位 ms。

| 設定 | 索引大小（MiB） | 建立時間（秒） | W1 中位數（最小～最大） | W1 第一輪 | W2 中位數（最小～最大） | W2 第一輪 | W2 的 HOT 更新 |
|---|---:|---:|---|---|---|---|---:|
| baseline | — | — | 253.4（243.6～268.0） | 239.9（237.6～253.2） | 27.4（26.0～29.0） | 26.8（26.4～30.4） | 26／5,000 |
| I1 | 5.4 | 0.18 | 247.0（237.6～256.3） | 237.7（236.0～249.5） | 35.5（34.8～39.9） | 35.3（34.7～39.2） | 26／5,000 |
| I2 | 5.4 | 0.21 | 247.9（240.7～253.3） | 238.1（233.7～244.0） | 40.7（38.0～50.5） | 38.9（38.5～51.0） | 26／5,000 |
| I3 | 2.7 | 0.18 | 247.7（239.7～249.8） | 243.4（237.8～252.3） | 38.4（35.1～58.3） | 37.0（34.9～45.3） | **0**／5,000 |
| adopted（I1） | 5.4 | 0.19 | 247.2（239.1～278.0） | 251.3（241.5～532.1） | 38.0（35.5～42.7） | 40.2（36.5～45.0） | 26／5,000 |
| no_like_remark_idx | （拿掉 22.8） | — | 230.5（226.1～240.3） | 220.7（216.3～232.8） | 26.5（26.1～27.0） | 26.4（26.0～26.7） | 26／5,000 |

**變動範圍**：同一組設定 7 次之間，W1 差 4～16%、W2 差 4～61%；`I1` 與 `adopted` 是同一個索引，W2 的中位數卻是 35.5 對 38.0 ms（第一輪 35.3 對 40.2 ms）。所以下面只把**超出範圍**的差異當作結論：

- **W1 新增按讚**：
  - 主要成本是外鍵檢查。兩個外鍵（`user_id`、`remark_id`）的檢查合計約 190 ms，佔約 75%（原始結果的 `trigger_ms`）。
  - `remark` 上的候選索引不影響 W1：各組的範圍都和 `baseline` 重疊。
  - 拿掉 `remark_like (remark_id)` 的外鍵基本索引，兩輪都比 `baseline` 快約 8～9%（230.5 對 253.4、220.7 對 239.9 ms），而且同一輪中兩者的範圍不重疊。但這個索引是資料字典規定的外鍵基本索引：刪除評價時的 Cascade，以及「某份評價的按讚」都要靠它，否則每次都要掃描 300 萬列，所以保留。
- **W2 更新 `like_count`**：`remark` 上**多一個索引**，更新就從約 27 ms 變成約 35～41 ms（中位數，每列多約 2 µs）。兩輪中 `baseline` 的最大值（30.4 ms）都低於任何一組候選索引的最小值（34.7 ms），這個差異超出變動範圍。
  - 但 I1、I2、I3 之間的差異（35.3～40.7 ms）在範圍內，**不能據此排出哪個索引的寫入成本較高**。
  - 原因是這批更新幾乎都不是 HOT（heap-only tuple）更新：只有 26／5,000。HOT 的條件是「沒有任何被索引的欄位改變」且「新版本放得進原本的資料頁」。`like_count` 原本不在任何索引中，第一個條件成立；但 `remark` 以 `COPY` 灌入，資料頁都是滿的（fillfactor 100），新版本只能放到別頁，於是每個索引都要多寫一筆新項目。索引越多，每次按讚要寫的索引項目越多。
  - I3 把 `like_count` 放進索引，連第一個條件都不成立，HOT 更新降為 0。在這份滿頁的資料上，時間看不出差別；但在資料頁有空位（一般的線上寫入）時，I3 會讓本來可以 HOT 的按讚全部變成要更新所有索引。這一點是從 HOT 更新數（0 對 26）而不是時間得出的。
- **空間**：I1、I2 各 5.4 MiB，I3 2.7 MiB，相對 `remark` 本身（含索引 44 MiB）不大。`remark_like` 的兩個索引合計約 135 MiB（主鍵 112.7 MiB、`remark_id` 22.8 MiB），佔整個 `perf` branch 的 28%。如果要再加索引，`remark_like` 是最需要謹慎的表；整個專案的儲存量合計約 827 MB，餘裕約 170 MB（1.4 節）。

## 6 結論

### 6.1 採用的索引

**採用 I1**，寫在 [`backend/migrations/0005_perf_indexes.sql`](../../backend/migrations/0005_perf_indexes.sql)。DDL 與 `scripts/perf.py` 的 `ADOPTED` 一致，`scripts/tests/test_perf.py` 會比對。

```sql
CREATE INDEX IF NOT EXISTS ix_remark_published_offering_scores ON remark (offering_id) INCLUDE (remark_id, quality_score, coolness_score, sweetness_score, substance_score) WHERE status = 'Published';
```

依據：

- X01、X02-all 讀到的頁數少 75%、時間少約 20%，兩輪的頁數相同（4.1、2.3 節）；U01 少讀 15% 的頁數（4.2 節）。
- 其餘案例沒有超出變動範圍的變差，除了 X02-one 因估計錯誤換了計畫，但仍只有 9 ms。
- 代價是 5.4 MiB，以及按讚時 `like_count` 更新變慢（多一個索引約 +30%，每列約 2 µs；5 節）。
- 它把 partial index、covering index 與 index-only scan 結合在一起，可以在展示時用執行計畫說明（D-03）。

### 6.2 不採用的索引

- **I2**：U04 用了它，但沒有省掉排序；時間的差異在變動範圍內，等於沒有讀取上的好處。而多一個索引的寫入成本是超出變動範圍的（5 節），所以不採用。它和 I1 之間的寫入成本差異在範圍內，不作為理由。
- **I3**：U04 的運算式排序用不上它（4.3 節），而且讓按讚失去 HOT 更新（5 節）。

### 6.3 是否達到目標

依 `query_catalog.md` 1.1 的指標：

| 查詢 | 指標 | 目標 | 結果（所有索引設定） |
|---|---|---|---|
| U01 | p95 | < 300 ms | **未達成**：一般搜尋 0.58～0.66 s，標籤篩選 37～38 s |
| U04 | p95（前 10 頁） | < 300 ms | 達成：26 ms 以下 |
| X01 | 中位數 | < 2 s | 達成：56～73 ms |
| X02 | 中位數 | < 2 s | 達成：5～77 ms |

**U01 在 `perf` 的資料量下達不到目標**，原因在查詢的寫法與溢寫到磁碟的暫存結果，不是缺索引（4.2 節），交給 J28。

### 6.4 套用到其他資料庫

0005 要套用到 `main`（production）與各開發 branch 時，由 wangLJ1015 執行：

```bash
uv run --project backend python scripts/migrate.py --env-file .env.prod
```

這個 migration 可以重複執行。`perf` branch 已經有這個索引。

### 6.5 另外觀察到、沒有實作的事

- `remark` 的資料頁是滿的，所以按讚的 `like_count` 更新幾乎都不是 HOT 更新（5 節）。把 `remark` 的 fillfactor 調低（例如 90）可以讓更新留在原頁，但這是 schema 的儲存參數，要經 wangLJ1015 同意（H-07），也還沒有量測，這裡只記錄觀察。
- U01 的暫存結果超過預設的 `work_mem`（4.2 節）。調整 `work_mem` 是伺服器設定，沒有量測，也不在本階段的範圍。

## 7 J28：組員的替代寫法

依藍圖 3.0.26 P11-2，J28 在同一個 `perf` branch 上量測，數據補進本文件後，再由 wangLJ1015 刪除 `perf` branch。

- **寫法放在哪裡**：替代寫法由組員本人撰寫（H-01、D-03），放在 [`scripts/perf_variants/`](../../scripts/perf_variants/README.md)，檔名 `<查詢代號>_<寫法名稱>.sql`，參數與原查詢相同；keyset 分頁這類需要上一頁資料的寫法，以 `-- cursor:` 宣告游標。唯一的例外是 3.0.27 裁決由實作者撰寫的 `U04_keyset.sql`（4.4 節）。
- **怎麼量**：`scripts/perf.py measure --env-file .env.perf` 會在每組量讀取的索引設定下，以原查詢的案例量測每個替代寫法，並先確認結果與原查詢完全相同（含順序）；結果不同時 `results.md` 會標示，速度不列入比較。只想量部分設定時加 `--config baseline --config adopted`。U01-tags 一組設定約 14 分鐘，整套約 1 小時 25 分鐘。
- **儲存量**：專案合計約 827 MB，1 GB 的額度還有約 170 MB 餘裕（1.4 節）。
- **各調校對象的切入點**（從第 4 節的執行計畫整理，寫法由本人決定）：

| 調校對象 | 負責 | 目前（adopted） | 計畫中的主要成本 |
|---|---|---|---|
| U01 | SuperYoruko | p95 0.59 s；標籤篩選 37.4 s | 標籤條件對 materialize 的 `tag_counts` 做相關子查詢，每門課、每個標籤掃一次，而且每次都從暫存檔讀回（4.2 節 2）；不論條件都先彙總全部課程再取前 21 門，中間結果溢寫到磁碟（4.2 節 1） |
| U04 | MC-Chiang-777 | p95 21～25 ms | 分頁前為所有符合的評價查 `internal_review`（4.3 節）。**keyset 分頁已比較（4.4 節），要不要換進 U04 由 MC-Chiang-777 在 J28 決定**（3.0.27） |
| X01 | MC-Chiang-777 | 56 ms | 已用 I1 的 index-only scan；其餘是 hash join 與 window function |
| X02 | wangLJ1015 | 64 ms；單一教師 9 ms | 單一教師時，偏斜資料讓 planner 低估列數而換了 join 順序（4.1 節） |
