# 效能分析

> 藍圖 P11（任務 J27）；裁決見藍圖 3.0.26、3.0.27（儲存量額度依 3.0.27 P11-3）。對最複雜的查詢比較有無索引，涵蓋每位組員的調校對象（wangLJ1015：X02；SuperYoruko：U01；MC-Chiang-777：U04、X01）。組員的替代寫法在 J28 以同一套工具、在同一個 `perf` branch 上量測（第 7 節；數據在 [`perf/j28/`](perf/j28/)，量測 commit `03526f7`）。P12 另外在 MVP 資料量上量測全部 26 個查詢的效能目標（第 8 節；數據在 [`perf/mvp/`](perf/mvp/)，量測 commit `0f72d2e`，替代寫法換進查詢檔之前的量測在 [`perf/mvp-0f9b928/`](perf/mvp-0f9b928/)）。
> 原始數據在 [`perf/`](perf/)：[`perf/results.md`](perf/results.md) 是 `scripts/perf.py export` 由原始結果產生的完整表格，[`perf/plans/`](perf/plans/) 是每個案例、每組索引設定（與替代寫法）的 `EXPLAIN (ANALYZE, BUFFERS)` 全文。本文件只摘錄。
> 正式數據的量測 commit 是 `b49e0f8`（工作目錄乾淨），2026-12-07 11:59～13:22 UTC。之後對 `scripts/perf.py` 的更動只有兩行註解（額度的說法依 3.0.27 P11-3 更正），不影響量測。第一輪檢查前的量測（commit `be29a87`，07:56～08:26 UTC）保留在 [`perf/run-be29a87/`](perf/run-be29a87/)，只用來核對可重現性（2.3 節）。

## 1 實驗環境與資料量

### 1.1 `perf` branch

- wangLJ1015 從 Neon 的 `main` 另開 `perf` branch（PostgreSQL 18.7），連線放在不進版控的 `.env.perf`（`--env-file` 慣例，藍圖 3.0.3 P4-1）。量測工具只連這個設定檔的 `DATABASE_URL_DIRECT`，只讀設定檔本身的值，shell 中的 `DATABASE_URL_DIRECT` 等環境變數不會蓋過它；與 `.env`、`.env.prod` 中任何一個資料庫或環境變數中的資料庫相同時拒絕執行。
- 主資料庫（`main`）與其他 branch 不受影響，維持 MVP 資料量；P11 沒有對它們寫入任何資料。
- **`perf` branch 保留到課程評分結束**（藍圖 3.0.33，更正 3.0.26 P11-2 原先「J28 量完就刪除」的做法）：J28 已在同一個 `perf` branch 上量測替代寫法；助教之後可能要求重現效能實驗，而 `main` 的資料之後還會變動（例如 12/16 現場展示的寫入），直接保留 `perf` 是最確定能重現原數據的做法。**課程評分結束後由 wangLJ1015 在 Neon console 刪除。**
- **儲存量的優先順序**：免費方案整個專案共用 1 GB（1.4 節）。評分結束前，儲存量逼近 1 GB 時**優先刪除 `perf`**，確保 production（`main`）的寫入不受影響，尤其是 12/16 的現場展示；刪除後改以產生腳本重現（1.2 節；本機以 Docker 重現的步驟見 `README.md`「重現效能實驗的大量資料」），並在 J28 的 Issue（#30）留言。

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

這些條件是依程式邏輯整理的；重新產生一份 300 萬筆的資料來比對，需要另一個 branch 與一倍的儲存量，這次沒有做。P12 的繳交備份（`backups/`，12/10 套用 0005 後匯出）各表筆數和上表的 `before` 相同，12/10 套用 I1 之前量測時 production 的 `pg_database_size` 也相同（8.1 節），可以作為重現的起點；README 寫了在本機 Docker 重現的步驟。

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
| `perf` | 518.68 MB | P11 的大量資料，保留到課程評分結束（1.1 節） |
| `test` | 52 MB | 約略值 |
| 開發 branch（3 個） | 約 64 MB × 3 ≈ 192 MB | 約略值：wangLJ1015 提供的是「各約 64 MB」，沒有各自的精確數字 |
| **合計** | **約 827 MB** | 在專案共用的 1 GB 內 |

- 合計中 `test` 與開發 branch 是約略值，所以合計也是約略值；即使開發 branch 各多 10%，合計仍在 1 GB 內。
- console 的數字比資料庫內的 `pg_database_size`（下表，量測結束後 498.7 MB）大約 20 MB，因為 console 另外計入 WAL 等歷史資料。判定額度以 console 為準。
- 保留 `perf` 時合計約 830 MB，仍在 1 GB 內（藍圖 3.0.33）。評分結束後刪除 `perf`，合計會回到約 310 MB；評分結束前若逼近 1 GB，依 1.1 節先刪除 `perf`。

**P12 的再確認（2026-12-10）**：wangLJ1015 在 Neon console 讀取所有 branch 的儲存量**合計為 709 MB**，由協調者轉交。這次只讀了合計值，各 branch 的明細沒有重新讀取，所以上表仍是 12/7 的明細，無法從 709 MB 分出 `perf` 等各 branch 的大小。合計仍在專案共用的 1 GB 內（藍圖 3.0.33）。709 MB 比 12/7 的約略合計（約 827 MB）少，但因為沒有明細，這次不推論是哪個 branch 變小。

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
- **J28 的量測**（7.1 節）只建立 I1，峰值 499,974,144 bytes，和 P11 的峰值相同，專案合計仍約在 830 MB 以內，沒有任何寫入因為額度而失敗。

## 2 量測程序

工具是 [`scripts/perf.py`](../../scripts/perf.py)，每個子命令都加 `--env-file .env.perf`：

```bash
uv run --project backend python scripts/perf.py check   --env-file .env.perf   # 健康檢查：連線、版本、目前資料量
uv run --project backend python scripts/perf.py load    --env-file .env.perf   # 灌入大量資料（1.2 節；重現時加 --as-of）
uv run --project backend python scripts/perf.py counts  --env-file .env.perf   # 各表筆數與儲存量
uv run --project backend python scripts/perf.py measure --env-file .env.perf   # 量測每組索引設定（中斷時加 --resume）
uv run --project backend python scripts/perf.py export                         # 結果輸出到 docs/report/perf/（--config 只匯出指定的設定）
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

兩者都要改寫查詢才能解決，屬於 J28 的範圍。依藍圖 3.0.31，替代寫法由實作者撰寫、SuperYoruko 審閱（H-01 的例外）；改寫後 temp read/written 全部消失，三個案例都達到目標（7.3 節）。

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

- **I2 沒有省掉排序，原因是 planner 低估了列數**（P11 第二輪檢查的建議 1 更正了原先「跨多個班次排序」的說法；藍圖 3.0.28 P11-r2-1）。從 [`U04-top-newest__I2.txt`](perf/plans/U04-top-newest__I2.txt) 看：
  - 案例課程 PHIM7005 只有 1 個班次（第 43 行，實際 `rows=1`），planner 卻估計有 2 個班次、每個班次只有 17 份已公開評價（第 55、59 行），實際是 8,351 份。
  - 以為只有幾十列，planner 就選了 Bitmap Heap Scan：先從索引收集所有符合的列位置，再依資料頁的順序讀取。I2 的 `(published_at DESC, remark_id DESC)` 順序在這一步就打亂了，只能把 8,351 列全部取出，再做 top-N heapsort（第 33～35 行）。`baseline` 是同樣的計畫，只是改用 `ix_remark_offering_id` 再過濾 status（[`U04-top-newest__baseline.txt`](perf/plans/U04-top-newest__baseline.txt) 第 55～61 行）。
  - 而且 `internal_review` 的 join（上一點）也在 `LIMIT` 之前，8,351 列每一列都要做。
  - 這和 4.1 節的 X02-one 一樣：統計資訊記的是平均，資料卻依冪律分布，評價最多的課程遠高於平均，偏斜的資料讓 planner 估錯列數。不採用 I2 的結論不受影響（6.2 節）。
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
- keyset 沒有解決 4.3 節的主要成本：游標**之後**的所有評價仍要在分頁前查 `internal_review` 並排序，所以越前面的頁省得越少，第 1 頁完全不省。原因和 4.3 節相同：planner 把這門課在游標之後的評價估成 10 列（實際 6,371 列，[`U04-top-newest-p100__I2__U04_keyset.txt`](perf/plans/U04-top-newest-p100__I2__U04_keyset.txt) 第 55、59 行），選了不保留索引順序的 Bitmap Heap Scan，所以無法「依序讀到第 21 列就停」。這是偏斜資料造成的估計錯誤，不是課程有多個班次（P11-r2-1 更正）。
- 改用 keyset 時，API-13 的分頁參數要從 `offset` 改成游標，前端也不能直接跳到第 N 頁，這是規格的變更，不是只換查詢檔。

## 5 索引的寫入成本與空間

W1、W2 對應按讚交易（`transactions.md` T-01）的兩個寫入：W1 新增 20,000 筆 `REMARK_LIKE`；W2 是同一交易中的 `like_count` 更新，5,000 份評價各 + 1。每組設定重複 7 次（第一輪 5 次），單位 ms。J28 在 `baseline`、`adopted` 兩組設定又量了一輪（7.1 節），列在下表之後。

| 設定 | 索引大小（MiB） | 建立時間（秒） | W1 中位數（最小～最大） | W1 第一輪 | W2 中位數（最小～最大） | W2 第一輪 | W2 的 HOT 更新 |
|---|---:|---:|---|---|---|---|---:|
| baseline | — | — | 253.4（243.6～268.0） | 239.9（237.6～253.2） | 27.4（26.0～29.0） | 26.8（26.4～30.4） | 26／5,000 |
| I1 | 5.4 | 0.18 | 247.0（237.6～256.3） | 237.7（236.0～249.5） | 35.5（34.8～39.9） | 35.3（34.7～39.2） | 26／5,000 |
| I2 | 5.4 | 0.21 | 247.9（240.7～253.3） | 238.1（233.7～244.0） | 40.7（38.0～50.5） | 38.9（38.5～51.0） | 26／5,000 |
| I3 | 2.7 | 0.18 | 247.7（239.7～249.8） | 243.4（237.8～252.3） | 38.4（35.1～58.3） | 37.0（34.9～45.3） | **0**／5,000 |
| adopted（I1） | 5.4 | 0.19 | 247.2（239.1～278.0） | 251.3（241.5～532.1） | 38.0（35.5～42.7） | 40.2（36.5～45.0） | 26／5,000 |
| no_like_remark_idx | （拿掉 22.8） | — | 230.5（226.1～240.3） | 220.7（216.3～232.8） | 26.5（26.1～27.0） | 26.4（26.0～26.7） | 26／5,000 |

J28 的一輪（commit `03526f7`，[`perf/j28/results.md`](perf/j28/results.md) 的「寫入」）：

| 設定 | W1 中位數（最小～最大） | W2 中位數（最小～最大） | W2 相對 `baseline` | W2 的 HOT 更新 |
|---|---|---|---:|---:|
| baseline | 269.5（260.1～278.6） | 30.0（28.6～32.4） | — | 26／5,000 |
| adopted（I1） | 256.1（250.9～258.7） | 38.1（37.7～41.5） | +27% | 26／5,000 |

**變動範圍**：同一組設定 7 次之間，W1 差 3～16%、W2 差 4～61%；`I1` 與 `adopted` 是同一個索引，W2 的中位數卻是 35.5 對 38.0 ms（第一輪 35.3 對 40.2 ms）。所以下面只把**超出範圍**的差異當作結論：

- **W1 新增按讚**：
  - 主要成本是外鍵檢查。兩個外鍵（`user_id`、`remark_id`）的檢查合計約 190 ms，佔約 75%（原始結果的 `trigger_ms`）。
  - `remark` 上的候選索引不影響 W1：各組的範圍都和 `baseline` 重疊。
  - 拿掉 `remark_like (remark_id)` 的外鍵基本索引，兩輪都比 `baseline` 快約 8～9%（230.5 對 253.4、220.7 對 239.9 ms），而且同一輪中兩者的範圍不重疊。但這個索引是資料字典規定的外鍵基本索引：刪除評價時的 Cascade，以及「某份評價的按讚」都要靠它，否則每次都要掃描 300 萬列，所以保留。
- **W2 更新 `like_count`**：`remark` 上**多一個索引**，更新就從約 27～30 ms 變成約 35～41 ms（中位數，每列多約 2 µs）。P11 兩輪中 `baseline` 的最大值（30.4 ms）都低於任何一組候選索引的最小值（34.7 ms）；J28 那一輪 `baseline` 的最大值（32.4 ms）也低於 `adopted` 的最小值（37.7 ms），這個差異超出變動範圍。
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
- 代價是 5.4 MiB，以及按讚時 `like_count` 更新變慢：同一個索引五次量測（P11 的 `I1`、`adopted` 各兩輪，加上 J28 的 `adopted`）的中位數是 35.3～40.2 ms，相對同一輪的 `baseline` 約 +27～50%（每列多約 1.6～2.7 µs；5 節）。五次之間的差異在變動範圍內，所以寫成範圍（P11 第二輪檢查的建議 2，藍圖 3.0.28 P11-r2-2；J28 第一輪檢查的建議 1）。
- 它把 partial index、covering index 與 index-only scan 結合在一起，可以在展示時用執行計畫說明（D-03）。

### 6.2 不採用的索引

- **I2**：U04 用了它，但沒有省掉排序；時間的差異在變動範圍內，等於沒有讀取上的好處。而多一個索引的寫入成本是超出變動範圍的（5 節），所以不採用。它和 I1 之間的寫入成本差異在範圍內，不作為理由。
- **I3**：U04 的運算式排序用不上它（4.3 節），而且讓按讚失去 HOT 更新（5 節）。

### 6.3 是否達到目標

依 `query_catalog.md` 1.1 的指標：

| 查詢 | 指標 | 目標 | P11 的原查詢（所有索引設定） | 目前的查詢檔（12/10 起，`adopted`） |
|---|---|---|---|---|
| U01 | p95 | < 300 ms | **未達成**：一般搜尋 0.58～0.66 s，標籤篩選 37～38 s | 達成：一般搜尋 80.7～85.6 ms，標籤篩選 162.3 ms |
| U04 | p95（前 10 頁） | < 300 ms | 達成：26 ms 以下 | 同左（查詢檔沒有換） |
| X01 | 中位數 | < 2 s | 達成：56～73 ms | 達成：30.8 ms |
| X02 | 中位數 | < 2 s | 達成：5～77 ms | 達成：1.1～44.8 ms |

**U01 的原查詢在 `perf` 的資料量下達不到目標**，原因在查詢的寫法與溢寫到磁碟的暫存結果，不是缺索引（4.2 節），交給 J28。J28 的替代寫法 `U01_page_tags.sql` 在相同的資料與索引下達到目標（7.2 節）。依藍圖 3.0.37，U01、X01、X02 的替代寫法已在 12/10 換進查詢檔（PR #142），換進去的內容和 J28 量測的替代寫法逐字相同，所以右欄（7.2 節 `adopted` 的數字）就是目前 API 執行的查詢在 `perf` 上的表現；四個調校對象都達到目標。U04 的 keyset 寫法沒有換（7.7 節）。

### 6.4 套用到其他資料庫

0005 要套用到 `main`（production）與各開發 branch 時，由 wangLJ1015 執行：

```bash
uv run --project backend python scripts/migrate.py --env-file .env.prod
```

這個 migration 可以重複執行。`perf` branch 已經有這個索引。

**production 的實際狀態**：P11、J28 合併後，production 一直沒有套用 0005，P12 第一輪檢查才發現（`docs/reviews/P12-r1.md` 建議 1）。所以第 8 節兩次 MVP 量測時，production 都**沒有 I1**。12/10 量測後由 wangLJ1015 以上面的指令套用（藍圖 3.0.38），繳交的備份 `backups/` 也在套用後重新匯出，所以現在 production、備份與 migration 0001～0005 一致。

### 6.5 另外觀察到、沒有實作的事

- `remark` 的資料頁是滿的，所以按讚的 `like_count` 更新幾乎都不是 HOT 更新（5 節）。把 `remark` 的 fillfactor 調低（例如 90）可以讓更新留在原頁，但這是 schema 的儲存參數，要經 wangLJ1015 同意（H-07），也還沒有量測，這裡只記錄觀察。
- U01 的暫存結果超過預設的 `work_mem`（4.2 節）。調整 `work_mem` 是伺服器設定，沒有量測，也不在本階段的範圍。

## 7 J28：組員的替代寫法

依藍圖 3.0.26 P11-2，J28 在同一個 `perf` branch、同一份資料上量測替代寫法。`perf` branch 依 3.0.33 保留到課程評分結束，之後由 wangLJ1015 在 Neon console 刪除（1.1 節）。

### 7.1 寫法、量測範圍與條件

- **寫法放在哪裡**：[`scripts/perf_variants/`](../../scripts/perf_variants/README.md)，檔名 `<查詢代號>_<寫法名稱>.sql`，參數與原查詢相同。這些查詢不會被 API 執行；要不要換進 `backend/app/sql/queries/` 的查詢檔，由負責的組員決定並在自己的 `sql/` 分支提交（H-01）。

  | 寫法 | 調校對象（負責） | 撰寫者 |
  |---|---|---|
  | [`X02_preagg.sql`](../../scripts/perf_variants/X02_preagg.sql) | X02（wangLJ1015） | wangLJ1015 本人 |
  | [`U01_page_tags.sql`](../../scripts/perf_variants/U01_page_tags.sql) | U01（SuperYoruko） | 實作者；藍圖 3.0.31 J28-1 對 H-01 的例外，由 SuperYoruko 審閱 |
  | [`X01_graded_first.sql`](../../scripts/perf_variants/X01_graded_first.sql) | X01（MC-Chiang-777） | 實作者；藍圖 3.0.31 J28-2 對 H-01 的例外，由 MC-Chiang-777 審閱 |
  | [`U04_keyset.sql`](../../scripts/perf_variants/U04_keyset.sql) | U04（MC-Chiang-777） | 實作者；藍圖 3.0.27 對 H-01 的例外（4.4 節） |

- **量了哪些設定**：只量 `baseline`（migration 0001～0004）與 `adopted`（加上 0005 的 I1）。替代寫法比的是「同樣的索引下，原寫法與替代寫法的差別」，`adopted` 是 migration 0005 規定的索引（production 直到 12/10 才補上，6.4 節），`baseline` 用來看替代寫法是否依賴 I1。I2、I3 已經不採用（6.2 節），沒有重量。

  ```bash
  uv run --project backend python scripts/perf.py measure --env-file .env.perf --config baseline --config adopted
  uv run --project backend python scripts/perf.py export --export-dir docs/report/perf/j28
  ```

  P12 起 `export` 要加 `--config baseline --config adopted`，只匯出這兩組；`.perf/results/` 中若還留著其他 commit 的結果（例如 P11 的 I1～I3），不會混進來，不同 commit 的結果也不能一起匯出（藍圖 3.0.32 J28-variants-r1-3）。J28 匯出時 `.perf/results/` 只有這兩組，所以 `perf/j28/` 沒有混入其他結果。

- **程序**：和第 2 節相同（每組設定先 `VACUUM ANALYZE`；暖機 2 次；U 開頭的案例 20 次取 p95，X 開頭的 7 次取中位數；`TIMING OFF`；另跑一次 `TIMING ON` 留下計畫全文）。原查詢與替代寫法在同一組設定、同一條連線中依序量測。每個替代寫法先和原查詢比對回傳的結果（含順序），**2 組設定 × 11 個案例，22 組的結果全部相同**。
- **原始數據**：[`perf/j28/results.md`](perf/j28/results.md)（完整表格）與 [`perf/j28/plans/`](perf/j28/plans/)（計畫全文，檔名 `<案例>__<設定>__<寫法>.txt`）。另外匯出到子目錄，`perf/` 中 P11 的完整結果（第 3～6 節的依據）沒有被覆蓋。
- **量測 commit** 是 `03526f7`（工作目錄乾淨），`baseline` 2026-12-08 13:26～13:44 UTC、`adopted` 14:02～14:20 UTC。`adopted` 第一次量測（13:44～14:01）時工作目錄有未提交的文件修改，結果標記為 dirty，已捨棄並以乾淨的工作目錄重量；之後的 commit 只改文件與匯出的結果。
- **和 P11 的一致性**：原查詢與 `U04_keyset` 在兩組設定下共 32 組，`shared hit` 的中位數與用到的索引都和 P11 的正式數據（`b49e0f8`）**完全相同**，所以資料與計畫沒有改變，兩次量測可以對照；時間的差異在各次的變動範圍附近（例如 X01-both `adopted` 56.4 對 57.3 ms），表中原查詢的數字一律取這次（J28）的量測，和替代寫法同一輪。
- **儲存量**：這次量測的峰值是 499,974,144 bytes（`adopted` 的寫入交易中），和 P11 的峰值相同，專案合計仍約在 830 MB 以內（1.4 節）。
- **寫入**：這次也量了按讚的寫入成本（W1、W2），數字和 P11 的兩輪一起列在第 5 節，I1 的寫入成本範圍（6.1 節）已納入這一輪。

### 7.2 結果總表

時間是資料庫端的執行時間（ms），U 開頭是 20 次的 p95，X 開頭是 7 次的中位數；頁數是 `shared hit` 的中位數。

| 案例 | 設定 | 原查詢 | 替代寫法 | 變化 | 頁數：原 → 替代 | temp read：原 → 替代 | 目標 |
|---|---|---:|---:|---:|---:|---:|---|
| U01-all | baseline | 589.3 | 97.7 | −83% | 20,416 → 13,491 | 3,411 → 0 | p95 < 300 |
| U01-all | adopted | 665.8 | **85.6** | −87% | 17,403 → 10,513 | 3,411 → 0 | p95 < 300 |
| U01-q | baseline | 614.4 | 107.9 | −82% | 20,332 → 14,628 | 3,411 → 0 | p95 < 300 |
| U01-q | adopted | 652.3 | **80.7** | −88% | 17,319 → 11,816 | 3,411 → 0 | p95 < 300 |
| U01-tags | baseline | 38,236.1 | 217.5 | −99.4% | 19,924 → 19,714 | 3,402,560 → 0 | p95 < 300 |
| U01-tags | adopted | 38,826.3 | **162.3** | −99.6% | 16,911 → 13,219 | 3,402,560 → 0 | p95 < 300 |
| X01-both | baseline | 77.3 | 36.9 | −52% | 4,036 → 4,239 | 0 → 0 | 中位數 < 2 s |
| X01-both | adopted | 57.3 | **30.8** | −46% | 1,023 → 1,226 | 0 → 0 | 中位數 < 2 s |
| X02-all | baseline | 76.5 | 55.7 | −27% | 4,051 → 4,051 | 0 → 0 | 中位數 < 2 s |
| X02-all | adopted | 61.0 | **44.8** | −27% | 1,038 → 1,038 | 0 → 0 | 中位數 < 2 s |
| X02-one | baseline | 5.3 | 4.5 | −15% | 2,642 → 2,630 | 0 → 0 | 中位數 < 2 s |
| X02-one | adopted | 10.4 | **1.1** | −89% | 25,140 → 79 | 0 → 0 | 中位數 < 2 s |

- **U01 的替代寫法三個案例都達到目標**（p95 < 300 ms），原寫法三個都沒有達到；`baseline` 也達到，所以不依賴 I1。
- X01、X02 原本就達到目標，替代寫法再快 27～52%；X02-one 在 `adopted` 下避開了 4.1 節的估計錯誤。
- 表中每一列，原查詢與替代寫法 20 次（或 7 次）的最小～最大值都不重疊（`perf/j28/results.md`），以上差異都超出變動範圍。X02-one 在 `baseline` 的差異（5.3 對 4.5 ms）也不重疊，但只差 0.8 ms，實際上沒有意義。

### 7.3 U01（SuperYoruko；替代寫法由實作者撰寫）

[`U01_page_tags.sql`](../../scripts/perf_variants/U01_page_tags.sql) 依 4.2 節的計畫改了四處，搜尋、併入鏈、其他篩選與排序都和原寫法相同。

1. **`top_tags` 只為這一頁的課程計算。** 原寫法先為全部 8,306 門課數完標籤（25 萬列標籤的 join、排序與彙總，再加 window function），才排序取前 21 門，中間結果還溢寫到磁碟（4.2 節 1）。替代寫法把 `top_tags` 寫成輸出欄位中的子查詢。查詢有 `LIMIT` 時，PostgreSQL 會把這種成本高、又不是排序鍵的輸出欄位延到排序與 `LIMIT` 之後才算，所以只為這一頁的 21 門課各算一次（[`U01-all__adopted__U01_page_tags.txt`](perf/j28/plans/U01-all__adopted__U01_page_tags.txt) 第 106～107 行）：

   ```text
   SubPlan 3
     ->  Aggregate  (actual time=0.023..0.023 rows=1.00 loops=21)
   ```

   每門課只讀它自己的班次、評價與標籤（`ix_course_offering_course_code`、I1、`pk_remark_tag`），21 次合計不到 1 ms。
2. **分數先依班次小計再加總到課程。** 原寫法的 `published` CTE 被引用兩次而 materialize 到磁碟，還為了 `internal_count` 對 16 萬列的 `internal_review` 做 hash join。替代寫法直接在 `remark` 上依 `offering_id` 小計（13.8 萬列 → 12,682 個班次，第 71～78 行），再加總到 8,185 門課（第 57 行）；平均 = 總和 ÷ 評價數，和 `AVG` 相同。`REMARK` 是互斥且完全的特化（資料字典 REMARK 的 trigger，G-01），每份評價恰好屬於一個子類別，所以 `internal_count` = 評價數 − 站外評價數，只需要 join 448 列的 `external_review`（第 85 行）。這一段在計畫中約 70 ms 完成（第 57 行），而且不再溢寫到磁碟。
3. **標籤篩選只讀指定的標籤。** 原寫法對 materialize 的 `tag_counts` 做相關子查詢，每門課、每個標籤重掃一次，從暫存檔讀回約 26 GiB（4.2 節 2）。替代寫法只讀 `tag = ANY(tags)` 的列，每門課收成一個陣列 `tag_hits`，篩選改成陣列包含 `tag_hits @> tags`（[`U01-tags__adopted__U01_page_tags.txt`](perf/j28/plans/U01-tags__adopted__U01_page_tags.txt) 第 112～114、128 行）：26 萬列標籤只留下 44,771 列，對每門課只比一次。另外多寫了 `tags IS NOT NULL` 這個條件：沒有給標籤時，它在規劃時就是假，planner 直接判斷這一步沒有資料，完全不讀 `remark_tag`（U01-all 的第 96 行 `One-Time Filter: false`）。
4. **標籤與分數門檻放在 `results` 之外。** 這是設計上的考量：`tag_hits @> tags` 與 `avg_score >= min_avg` 都作用在彙總之後的值上，統計資訊沒有這些值的分布，planner 只能用預設的選擇率估計符合的課程數。條件若推進 `results` 的 join 中，planner 可能把符合的課程估得很少而改用 nested loop，為每一門課重做一次內層的彙總；這和 4.1、4.3 節一樣，是偏斜或無法估計的列數讓 planner 選錯計畫。所以 `results` 寫成 `MATERIALIZED`，讓 join 不受這兩個條件影響，條件在外層篩選。一般的建議是只引用一次的 CTE 讓 PostgreSQL 內嵌（inline），以便把條件下推；這裡刻意不下推，代價是把 8,306 門課的中間結果存在記憶體中（第 130 行，約 1.8 MB）。從已提交的計畫可以看到效果：U01-tags 的 `results` 和不給條件的 U01-all 一樣是 hash join（兩個計畫的第 17～26 行），先組好 8,306 門課，再在 CTE Scan 上篩掉 7,283 門（U01-tags 第 127～129 行）。

結果：temp read/written 全部歸零，U01-all、U01-q 約 80～110 ms，U01-tags 約 160～220 ms。剩下的時間主要是分數彙總（約 70 ms，隨評價數成長）；給了標籤時，再加上讀取指定標籤與彙總（U01-tags 第 92 行，約 95 ms 完成）。

**驗證**：除了量測工具的 22 組比對，替代寫法另外以 U01 的合約測試（`backend/tests/queries/test_u01.py` 的 sql 模式，在 test branch 上把查詢檔的本體換成替代寫法）全部通過，並在 `perf` 上以 25 組參數（各種排序與升降冪、空的或含空值的標籤陣列、分數門檻、關鍵字、系所、學年度、offset）和原查詢比對，結果與順序全部相同。

### 7.4 X01（MC-Chiang-777；替代寫法由實作者撰寫）

[`X01_graded_first.sql`](../../scripts/perf_variants/X01_graded_first.sql) 改變的是**先算什麼**。X01 只回傳「評價數達門檻**而且**有 Published 成績」的課程（要求 1），但原寫法先為所有課程彙總評價，再和成績 join：

- 原寫法（[`X01-both__adopted.txt`](perf/j28/plans/X01-both__adopted.txt) 第 44、53 行）：13.8 萬份評價全部進入 join 與 HashAggregate，得到 7,031 門課，其中只有約 1,000 門有成績，其餘在之後的 join 被丟掉。
- 替代寫法（[`X01-both__adopted__X01_graded_first.txt`](perf/j28/plans/X01-both__adopted__X01_graded_first.txt)）先算成績：每個班次最新一份 Published 成績彙總到 1,244 門課（第 8 行），再只取這些課程的 5,207 個班次（第 103 行）去 join 評價。評價仍是整個 I1 讀一遍（第 96 行，頁數相同），但 hash join 之後只剩 21,921 列（第 93 行），彙總的列數少了 84%。先依班次小計（3,222 個班次，第 89 行）再加總到課程，平均 = 總和 ÷ 評價數。
- 參與百分位排名的課程集合不變，所以排名、`gap` 與排序都和原寫法相同。
- 頁數多了約 200 頁（1,023 → 1,226），是 `course_offering` 多讀一次；時間主要省在彙總，所以頁數略多、時間仍少了 46%。

**驗證**：X01 的合約測試（sql 模式）全部通過；在 `perf` 上以 9 組參數（三種方向、`min_remarks` 0～50、三個系所）和原查詢比對，結果全部相同。

### 7.5 X02（wangLJ1015）

[`X02_preagg.sql`](../../scripts/perf_variants/X02_preagg.sql) 先依班次彙總評價，再 join 授課教師與教師（aggregate before join）。

- **X02-all**：原寫法把 13.8 萬份評價逐列 join 到 `offering_instructor`、`instructor` 之後才分組（[`X02-all__adopted.txt`](perf/j28/plans/X02-all__adopted.txt) 第 14 行，hash join 輸出 138,035 列）。替代寫法先在 I1 上依班次 `GroupAggregate`（I1 依 `offering_id` 排序，可以邊讀邊彙總，不用排序或雜湊，[`X02-all__adopted__X02_preagg.txt`](perf/j28/plans/X02-all__adopted__X02_preagg.txt) 第 35～38 行），進入 join 的列數降為 12,682 個班次（第 14 行）。讀的頁數相同，時間少 27%。
- **X02-one**：4.1 節中，I1 讓 planner 低估指定教師的評價數，改成「每份評價查一次 `course_offering`」（8,353 次），讀了 25,140 頁。替代寫法先用 `ARRAY(...)` 算出這位教師的班次清單，再以 `offering_id = ANY(清單)` 當作 I1 的索引條件（[`X02-one__adopted__X02_preagg.txt`](perf/j28/plans/X02-one__adopted__X02_preagg.txt) 第 35～39 行），一次讀出 8,353 份評價並先彙總到班次，之後的 join 只處理幾個班次：頁數 25,140 → 79，時間 10.4 → 1.1 ms。

### 7.6 U04 的 keyset 分頁（重量）

`U04_keyset.sql` 已在 4.4 節比較過，這次在同一輪重量（p95，ms）：

| 案例 | baseline 原查詢 | baseline keyset | adopted 原查詢 | adopted keyset |
|---|---:|---:|---:|---:|
| U04-top-newest（第 1 頁） | 23.3 | 24.5 | 21.9 | 19.4 |
| U04-top-likes-p10 | 26.9 | 22.9 | 26.4 | 19.3 |
| U04-top-score-p10 | 27.0 | 25.9 | 26.5 | 21.0 |
| U04-top-newest-p100 | 26.4 | 20.0 | 22.1 | 16.5 |
| U04-typical-newest（第 1 頁） | 2.1 | 2.1 | 2.2 | 1.2 |

- 頁數與 4.4 節完全相同（例如 p100 在 `baseline` 是 36,748 → 28,631）。第 100 頁的差異和 4.4 節一致（快約 25%）。
- 前 10 頁：只有 `adopted` 的 U04-top-score-p10 與 U04-typical-newest 兩種寫法的範圍不重疊，`baseline` 下都重疊。U04-typical-newest 是第 1 頁，兩種寫法讀的頁數相同（745 頁），P11 也沒有這個差異（2.3 對 2.4 ms）；所以和 4.4 節一樣，前 10 頁視為沒有差別，不據此下結論。
- 慢的原因依 P11-r2-1 更正（4.3、4.4 節）：偏斜資料讓 planner 把評價估成幾十列，選了不保留索引順序的 Bitmap Heap Scan，而且 `internal_review` 的 join 在 `LIMIT` 之前。要不要換成 keyset，由 MC-Chiang-777 決定（3.0.27）；換的話 API-13 的分頁參數也要改。

### 7.7 換進查詢檔（藍圖 3.0.37）

- **已換進**：`U01_page_tags`、`X01_graded_first`、`X02_preagg` 在 12/10 換進 `backend/app/sql/queries/` 的 U01、X01、X02（PR #142，由另一個實作者依 3.0.37 對 H-01、H-11 的例外處理）。只換查詢檔中 `-- BEGIN SQL` 與 `-- END SQL` 之間的內容，參數與回傳欄位不變，三個查詢檔的合約測試都通過。換進去的內容和 `scripts/perf_variants/` 中量測的寫法逐字相同，所以 7.2～7.5 節的數字與說明就是目前 API 執行的查詢。
- **沒有換**：`U04_keyset`。keyset 分頁要以上一頁最後一列當游標，要改 API-13 與前端的分頁參數，不是直接替換；U04 已達到目標，前 10 頁的差距在變動範圍內（7.6 節）。
- **MVP 資料量的結果**：換進之後在 production 上重量，U01、X01、X02 都比原查詢快，U01 的標籤篩選也達到 MVP 的目標（8.2 節）。
- U01 的新寫法依賴「REMARK 互斥且完全特化」這條 trigger 來算 `internal_count`（7.3 節）。SuperYoruko、MC-Chiang-777 在 PR 上審閱，並在 12/16 現場展示時說明自己查詢的新寫法為什麼比較快（J28 的完成條件，`tasks.md` J28）；之後要修改時仍在自己的 `sql/` 分支提交（H-01）。

## 8 MVP 資料量的效能目標（P12）

> 藍圖 3.0.28 P11-r2-3：依 `query_catalog.md` 1.1，在 MVP 資料量上量測各查詢的效能目標。第 3～7 節只量 `perf` branch 上的調校對象，本節補上全部 26 個查詢。量了兩次：第一次在 J28 的替代寫法換進查詢檔之前，第二次在換進之後（藍圖 3.0.37）。目前的結果是第二次：完整表格在 [`perf/mvp/results.md`](perf/mvp/results.md)，計畫全文在 [`perf/mvp/plans/`](perf/mvp/plans/)；第一次保留在 [`perf/mvp-0f9b928/`](perf/mvp-0f9b928/) 作為對照。

### 8.1 環境與程序

- **資料庫**：production（Neon `main`，PostgreSQL 18.7）與 production 的 MongoDB Atlas。依 3.0.35，由 wangLJ1015 以 `.env.prod` 執行 [`scripts/perf_mvp.py`](../../scripts/perf_mvp.py) `measure`，實作者沒有讀取連線資訊。
- **不寫入 production**（3.0.28）：PostgreSQL 連線一開始就 `SET default_transaction_read_only = on`，確認生效後才量測，每個案例量完再確認一次；只執行查詢檔本身與它的 `EXPLAIN ANALYZE`，以及挑選案例參數的幾個 `SELECT`；不建索引，也不做 `VACUUM`／`ANALYZE`。MongoDB 只執行 N01、N02 的 aggregation pipeline。
- **兩次量測**（工作目錄都乾淨）：

  | | commit | 時間（2026-12-10，UTC） | 查詢檔 | 結果 |
  |---|---|---|---|---|
  | 第一次 | `0f9b928` | 05:24～05:28 | U01、X01、X02 是原寫法；N02 已依 3.0.36 修正 | [`perf/mvp-0f9b928/`](perf/mvp-0f9b928/) |
  | 第二次 | `0f72d2e` | 06:54～06:58 | U01、X01、X02 換成 J28 的替代寫法（3.0.37，PR #142），其他查詢檔不變 | [`perf/mvp/`](perf/mvp/) |

- **索引：兩次量測時 production 都還沒有 I1。** production 一直沒有套用 migration 0005（6.4 節），計畫中用到的是外鍵基本索引 `ix_remark_offering_id`，不是 I1（例如 [`perf/mvp/plans/U01-all.txt`](perf/mvp/plans/U01-all.txt) 第 139 行）。12/10 量測後才由 wangLJ1015 補上（藍圖 3.0.38）。21 個訂有 MVP 目標的查詢在沒有 I1 時已全部達標，所以補上 I1 之後不重量；本節的數字是「只有 migration 0001～0004 的索引」時的結果。
- **資料量**：兩次都是 `pg_database_size` 40,255,488 bytes，各表筆數和 `backups/manifest.json` 相同（`remark` 12,448、`remark_like` 80,000 等），MongoDB 三個集合合計 622,838 筆，案例參數也相同。這和 12/7 從 `main` 開出 `perf` 時的大小與筆數（1.2 節、`perf/load.json` 的 `before`）完全相同。
- **程序**和第 2 節相同：每個案例先暖機 2 次，再以 `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)` 量資料庫端的執行時間。查詢檔的目標寫 p95 的（使用者操作與後臺列表）連續執行 20 次取 p95，寫中位數的（分析）執行 7 次取中位數；另外跑一次 `TIMING ON` 留下計畫全文，並不加 `EXPLAIN` 直接執行 10 次量用戶端時間。S01 的目標沒有寫統計量，以較嚴格的 p95 判定。
- **MongoDB**（N01、N02）只量用戶端時間：和 API 一樣經由 `MongoQueryRunner` 執行查詢檔，暖機 2 次後執行 7 次取中位數，包含到 Atlas 的網路往返，所以比資料庫端的時間保守。N02 的 SQL 部分以 MongoDB 部分的結果當參數，和 API-60 相同。
- **案例參數**和 API、後臺分析頁的預設值相同（第 1 頁、`limit` 為 20＋1、分析頁的日期區間等）；依資料而定的值取評價最多的課程（`EnvE7001`）、評價數排名第 100 的課程、收藏最多的使用者、留言最多的評價、admin1。

### 8.2 結果

時間單位為 ms；「指標」是判定目標用的統計量，「目前」是第二次量測。只訂 `perf` 目標的查詢（U04、X01、X02、X03、X05）在 MVP 上沒有目標，表中列出 MVP 的數字供參考，它們在 `perf` 上的結果見第 4、6、7 節。

| 查詢 | 案例 | 指標 | 換進前（第一次） | 目前 | MVP 目標 | 目前達到 |
|---|---|---|---:|---:|---:|---|
| A01 | 以帳號查詢 | p95 | 0.5 | 0.4 | 20 | 是 |
| A02 | Admin 的身分 | p95 | 0.1 | 0.1 | 10 | 是 |
| M01 | 系所列表 | p95 | 3.2 | 2.9 | 50 | 是 |
| M02 | 教師搜尋「王」 | p95 | 2.5 | 2.2 | 50 | 是 |
| M03 | 115-1、關鍵字「微積分」 | p95 | 4.0 | 5.3 | 50 | 是 |
| **U01** | 不給條件（API 預設） | p95 | 78.0 | **39.4** | 200 | 是 |
| **U01** | 關鍵字「微積分」 | p95 | 65.3 | **33.3** | 200 | 是 |
| **U01** | 標籤「涼課」「甜課」且平均 ≥ 3.5 | p95 | **705.9**（未達到） | **45.0** | 200 | 是 |
| U02 | 評價最多的課程 | p95 | 3.1 | 3.1 | 50 | 是 |
| U03 | 評價最多的課程 | p95 | 24.0 | 23.2 | 100 | 是 |
| U04 | 評價最多的課程，依時間第 1 頁 | p95 | 6.7 | 5.8 | （只訂 perf） | — |
| U04 | 評價最多的課程，依讚數第 1 頁 | p95 | 7.5 | 6.8 | （只訂 perf） | — |
| U04 | 評價數排名第 100 的課程 | p95 | 2.4 | 2.8 | （只訂 perf） | — |
| U05 | 留言最多的評價 | p95 | 5.2 | 4.9 | 50 | 是 |
| U06 | 評價最多的課程 | p95 | 0.1 | 0.1 | 100 | 是（8.3 節） |
| U07 | 收藏最多的使用者 | p95 | 5.5 | 5.1 | 100 | 是 |
| U08 | 收藏最多的使用者 | p95 | 3.2 | 2.2 | 100 | 是 |
| B01 | 待審評價佇列 | p95 | 17.1 | 14.4 | 200 | 是 |
| B02 | 站外文章管理 | p95 | 3.0 | 2.8 | 200 | 是 |
| B03 | 待審成績 | p95 | 8.2 | 3.2 | 200 | 是 |
| B04 | 管理紀錄（不加條件） | p95 | 50.7 | 47.2 | 200 | 是 |
| B05 | 整併預覽 | p95 | 16.0 | 18.0 | 200 | 是 |
| S01 | 一批 20 門課 | p95 | 67.8 | 70.5 | 2,000 | 是 |
| **X01** | 後臺預設 | 中位數 | 19.9 | **12.7** | （只訂 perf） | — |
| **X02** | 後臺預設 | 中位數 | 14.0 | **11.0** | （只訂 perf） | — |
| X03 | 113～114 學年度 | 中位數 | 16.4 | 16.6 | （只訂 perf） | — |
| X04 | 最近 28 天、每週 | 中位數 | 25.2 | 24.7 | 3,000 | 是 |
| X05 | 後臺預設 | 中位數 | 28.2 | 28.2 | （只訂 perf） | — |
| N01 | 最近 30 天（MongoDB，用戶端） | 中位數 | 210.9 | 238.7 | 1,000 | 是 |
| N02 | MongoDB 部分（用戶端） | 中位數 | 250.9 | 305.3 | 1,000 | 是 |
| N02 | SQL 部分 | p95 | 4.2 | 4.1 | 300 | 是 |

- **21 個訂有 MVP 目標的查詢目前全部達到目標。** 第一次量測唯一沒有達到的 U01 標籤篩選，在替代寫法換進查詢檔後從 p95 705.9 ms 降到 45.0 ms。只訂 `perf` 目標的五個查詢在 MVP 上都在 30 ms 以內。
- 粗體的三個查詢檔換了寫法，都比原寫法快：U01 −49%～−94%、X01 −36%、X02 −21%。其他查詢檔沒有改，兩次讀到的頁數（`shared hit` 中位數）全部相同，時間的差異（例如 M03 4.0 對 5.3 ms、B03 8.2 對 3.2 ms）是量測之間的變動，不是寫法造成的。
- 所有案例的 `shared read` 中位數都是 0，量到的是熱快取的時間（2.1 節）。
- N02 的 MongoDB 部分第一次量時（修正前）因為 `$group` 超過記憶體上限而失敗（`OperationFailure` code 292），已依藍圖 3.0.36 修正查詢檔（PR #140），兩次量測都是修正後的版本。N01、N02 的用戶端時間第二次比第一次多約 30～55 ms，兩個查詢檔都沒有改，這是到 Atlas 的網路往返的變動。

### 8.3 說明

- **U01 的標籤篩選為什麼變快**。原寫法的標籤條件是對 `tag_counts` CTE 的相關子查詢，CTE 被 materialize 成沒有索引的暫存結果，每一門候選課程都要從頭重掃一次（4.2 節）：第一次量測的計畫中重掃了 1,505 次、每次過濾掉約 8,238 列，`TIMING ON` 時這段 Nested Loop 佔了全部 1,157 ms 中的約 1,130 ms（[`perf/mvp-0f9b928/plans/U01-tags.txt`](perf/mvp-0f9b928/plans/U01-tags.txt) 第 75、89～104 行）。MVP 上這份暫存結果只有 841 kB、留在記憶體，所以沒有 `perf` 上的 temp read，但重掃的次數仍讓它超過目標。新寫法（7.3 節第 1、3 點）只讀指定的標籤，每門課收成一個陣列後比對一次，不再重掃；每門課的前幾個標籤（`top_tags`）也只為這一頁的課程計算，計畫中唯一的 SubPlan 只對回傳的 21 列各執行一次（[`perf/mvp/plans/U01-tags.txt`](perf/mvp/plans/U01-tags.txt) 第 133～136 行）。讀到的頁數從 4,033 降到 2,028，`TIMING ON` 的整體時間是 47.7 ms。U01 不加標籤條件的兩個案例讀到的頁數略多（856 → 1,039、1,268 → 1,596），時間仍減半：原寫法先為全部課程數完標籤才取一頁，新寫法只為這一頁計算（7.3 節第 1 點），分數也改成先依班次小計再加總（第 2 點）。
- **U06 的案例回傳 0 列**：評價最多的課程（`EnvE7001`）沒有任何成績投稿，所以這個案例只量到「沒有成績」時的成本（0.1 ms），不能代表有成績的課程；有成績的課程這次沒有另外量。`grade_report` 全部只有 2,795 筆，所以預期仍遠低於 100 ms 的目標，但這點沒有量測依據。
- **用戶端時間**比資料庫端多約 80 ms，是到 Neon 的網路往返與結果傳輸（2.2 節）。U05 的用戶端中位數超過 800 ms，但資料庫端不到 5 ms：這份評價有 708 則留言，查詢把所有留言一次組成一個 JSON 陣列回傳（計畫第 83 行），時間主要花在結果的傳輸。是否要分頁顯示留言是 API 與畫面的設計，不在本節範圍。
- **重現**：`uv run --project backend python scripts/perf_mvp.py measure --env-file <MVP 資料庫的設定檔>`，再以 `export` 輸出到 `docs/report/perf/mvp/`。工具只做唯讀查詢，所以也可以對 Docker Compose 還原的本機資料庫執行；時間會因機器而不同。
