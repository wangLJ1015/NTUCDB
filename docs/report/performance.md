# 效能分析

> 藍圖 P11（任務 J27）；裁決見藍圖 3.0.26。對最複雜的查詢比較有無索引，涵蓋每位組員的調校對象（wangLJ1015：X02；SuperYoruko：U01；MC-Chiang-777：U04、X01）。組員的替代寫法在 J28 以同一套工具、在同一個 `perf` branch 上量測（第 7 節）。
> 原始數據在 [`perf/`](perf/)：[`perf/results.md`](perf/results.md) 是 `scripts/perf.py export` 由原始結果產生的完整表格，[`perf/plans/`](perf/plans/) 是每個案例、每組索引設定的 `EXPLAIN (ANALYZE, BUFFERS)` 全文。本文件只摘錄。
> 正式數據的量測 commit 是 `be29a87`（工作目錄乾淨），2026-12-07 07:56～08:26 UTC。

## 1 實驗環境與資料量

### 1.1 `perf` branch

- wangLJ1015 從 Neon 的 `main` 另開 `perf` branch（PostgreSQL 18.7），連線放在不進版控的 `.env.perf`（`--env-file` 慣例，藍圖 3.0.3 P4-1）。量測工具只連這個設定檔的 `DATABASE_URL_DIRECT`，與 `.env`、`.env.prod` 中任何一個資料庫相同時拒絕執行。
- 主資料庫（`main`）與其他 branch 不受影響，維持 MVP 資料量；P11 沒有對它們寫入任何資料。
- **`perf` branch 保留到 J28 結束**（藍圖 3.0.26 P11-2）：J28 在同一個 `perf` branch 上量測替代寫法，不重開。J28 量測完成、數據寫進本文件後，**由 wangLJ1015 在 Neon console 刪除**，並在 J28 的 Issue（#30）留言確認；實際刪除由 P12 的檢查確認。

### 1.2 大量資料的產生

以 [`backend/etl/perfdata.py`](../../backend/etl/perfdata.py) 產生，`scripts/perf.py load` 執行。亂數種子固定（`PERF_SEED = 20261207`），一個交易以 `COPY` 寫入，之後 `VACUUM ANALYZE`。

1. 在既有資料（P4 的真實課程、站外評價與 `syn_` 合成資料，`docs/report/data_provenance.md`）之上，以 P4 的合成規則（`etl/synthetic.py`）再產生一批 `perf_` 使用者與他們的站內評價、標籤、管理紀錄、留言與收藏。分布（冪律）、狀態比例與時間順序和 P4 相同。
2. 按讚另外以 `COPY` 串流寫入，補到 `REMARK_LIKE` 總數恰好 3,000,000 筆（D-07）。按讚者只取 `perf_` 使用者，評價取所有已公開的站內評價，兩者都依冪律抽選；按讚時間不早於評價公開與使用者註冊。
3. 依 `REMARK_LIKE` 重算 `REMARK.like_count`。

寫入花了 208 秒，加上 `VACUUM ANALYZE` 共 211 秒。新增的筆數（[`perf/load.json`](perf/load.json)）：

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

量測結束後以 `scripts/perf.py counts` 取得（2026-12-07 08:26 UTC，[`perf/counts.json`](perf/counts.json)）；大小含索引與 TOAST。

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
| `remark_like` | 3,000,000 | 284.8 |
| `moderation_log` | 152,764 | 18.7 |
| `comment_moderation_log` | 5,914 | 0.9 |
| `grade_report` | 2,795 | 0.5 |

### 1.4 儲存量與免費額度

免費方案的上限是每個 branch 500 MB（藍圖 3.0.26 P11-1）。

| 時間點 | `pg_database_size` |
|---|---|
| 從 `main` 開出時 | 40,255,488 bytes（38.4 MiB） |
| 灌入後 | 496,508,928 bytes（473.5 MiB） |
| 量測結束後（含採用的索引 I1） | 494,583,808 bytes（471.7 MiB，494.6 MB） |

- 不論 500 MB 指的是 10⁶ 還是 2²⁰ bytes，都在額度內，所以**沒有縮小資料量**（P11-1）。
- 量測時一次只建立一個候選索引（每個 2.7～5.4 MiB），量完就拿掉；寫入成本的量測在交易中執行後 `ROLLBACK`，並立刻 `VACUUM`，不累積死列。整個量測過程沒有任何寫入因為額度而失敗。
- 量測結束後 `perf` branch 留有採用的索引 I1（5.4 MiB），供 J28 在相同的條件下量測。
- 上表是資料庫內看到的大小；Neon console 的 branch 儲存量另外計入 WAL 等歷史資料，以 console 為準，請 wangLJ1015 在 console 確認。

## 2 量測程序

工具是 [`scripts/perf.py`](../../scripts/perf.py)，每個子命令都加 `--env-file .env.perf`：

```bash
uv run --project backend python scripts/perf.py check   --env-file .env.perf   # 健康檢查：連線、版本、目前資料量
uv run --project backend python scripts/perf.py load    --env-file .env.perf   # 灌入大量資料（1.2 節）
uv run --project backend python scripts/perf.py counts  --env-file .env.perf   # 各表筆數與儲存量
uv run --project backend python scripts/perf.py measure --env-file .env.perf   # 量測每組索引設定（中斷時加 --resume）
uv run --project backend python scripts/perf.py export                         # 結果輸出到 docs/report/perf/
```

每一組索引設定（第 3 節）都依下列步驟量測：

1. **回到 migration 的狀態再套用這組設定**：拿掉所有候選索引、補回被暫時拿掉的外鍵基本索引，再建立這組的索引，記下建立時間與大小。
2. **`VACUUM ANALYZE`**：灌入資料後、每次新增或刪除索引後，都先做這一步才量測。
   - `ANALYZE` 更新統計資訊。planner 依統計選計畫，統計過期時可能選錯計畫或不用該用的索引，「有無索引」的比較就會混進「統計新舊」的差異。
   - `VACUUM` 更新 visibility map。index-only scan 靠它判斷資料頁是否全部可見，否則仍要回表，計畫上會顯示成 Heap Fetches。
3. **讀取**：
   - 每個案例先暖機 2 次，再以 `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` 執行 7 次，取伺服器端 Execution Time 的中位數。
   - 另外不加 `EXPLAIN` 直接執行 10 次，記錄用戶端看到的時間（含到 Neon 的網路往返，約 80 ms）的中位數與 p95（最近秩法，10 次的 p95 即最大值）。
   - 第一次執行超過 5 秒的案例（只有 U01-tags）只跑藍圖要求的最少 5 次 `EXPLAIN`，不另外直接執行，所以沒有用戶端時間。
   - 查詢本體直接讀 `backend/app/sql/queries/` 中組員的查詢檔；參數與 API、後臺的預設值相同，以具名參數交給 psycopg，和 API 一樣由伺服器依實際參數規劃。
4. **寫入**：在交易中以 `EXPLAIN ANALYZE` 執行批次寫入，讀 `pg_stat_xact_user_tables` 的更新數與 HOT 更新數，然後 `ROLLBACK`，資料不變；之後立刻 `VACUUM` 該表。重複 5 次取中位數。
5. **結果與接續**：每組設定的結果寫成一個檔，含 commit 與是否有未提交的更動。中途斷線時以 `--resume` 只重跑缺少的設定，條件是 commit 相同且工作目錄乾淨（`AGENTS.md`「長時間執行的檢查腳本」）；連線錯誤以結束碼 3 回報，和查詢錯誤分開。

### 2.1 快取與索引效果的區分

- 所有設定都在同樣的暖機之後比較，比的是資料已經在快取時的中位數。
- 每個案例同時記錄 `shared hit`（從 shared buffers 讀到的頁數）與 `shared read`（要從儲存層讀進來的頁數）。所有正式數據的 `shared read` 中位數都是 0，所以各組設定之間的時間差異不是「這次剛好在快取裡」造成的。
- 判斷索引有沒有效果時，主要看**讀到的頁數**有沒有變少、計畫有沒有改變（第 4 節逐一對照），時間只當作輔助。頁數不受網路與伺服器負載影響，同一個計畫每次都一樣（2.2 節）。
- 讀到的頁數在冷快取時才會變成儲存層的讀取。這次量的是熱快取，所以索引減少頁數的效果，在冷快取時會比表中的時間差異更明顯。

### 2.2 可重現性

正式數據之前，用同一份工具與資料先試量了一次 `baseline` 與 `I1`（2026-12-07 07:24～07:52 UTC）。當時的 commit 之後 rebase 到 `main`，和正式數據的 `be29a87` 只差「慢查詢只跑 5 次 EXPLAIN」這一項。兩次的比較：

| 案例 | 設定 | 試量（ms） | 正式（ms） | 試量 shared hit | 正式 shared hit |
|---|---|---:|---:|---:|---:|
| U04-top-newest | baseline | 21.0 | 22.7 | 36,536 | 36,536 |
| U01-all | baseline | 651.5 | 689.1 | 20,416 | 20,416 |
| U01-tags | baseline | 37,823.4 | 37,330.5 | 19,924 | 19,924 |
| X01-both | baseline | 100.9 | 94.4 | 4,036 | 4,036 |
| X02-all | baseline | 95.5 | 94.8 | 4,051 | 4,051 |
| X01-both | I1 | 77.8 | 77.9 | 1,023 | 1,023 |
| X02-all | I1 | 81.9 | 82.9 | 1,038 | 1,038 |
| X02-one | I1 | 11.8 | 11.1 | 25,140 | 25,140 |

- `baseline` 與 `I1` 的 9 個案例，兩次的頁數全部相同；時間大多相差在 10% 以內，只有本身只要 1～3 ms 的 U04-typical-newest 相對差異較大（I1：2.7 對 1.3 ms）。上表只列部分案例，其餘見原始結果。
- 正式數據中，`I1` 與 `adopted` 是同一個索引分兩次建立、分別量測，兩者的數字也一致（例如 X01-both 77.9 對 78.7 ms、X02-all 82.9 對 81.3 ms）。

## 3 案例與候選索引

### 3.1 案例

案例參數中依資料而定的值，都由組員的查詢本身決定，不另外寫查詢：

- 「評價最多的課程」取 U01 依評價數排序的第 1 名（`PHIM7005`，已公開評價 8,351 份）。
- 「一般課程」取第 500 名（`Music5127`）。
- 「評價最多的教師」取 X02 的第 1 名（`instructor_id` 2417）。
- 檢視者是 `perf_u00001`。

| 案例 | 查詢 | 參數 | 目標（查詢檔的 performance） |
|---|---|---|---|
| U04-top-newest | U04 | 評價最多的課程，依時間排序第 1 頁（API 預設，`limit` 21 是 API 的 limit + 1） | p95 < 300 ms |
| U04-top-likes-p10 | U04 | 同上，依讚數排序第 10 頁（`offset` 180） | p95 < 300 ms |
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

以下的時間都是伺服器端 Execution Time 的中位數（ms），頁數是 `shared hit` 的中位數；完整數字見 [`perf/results.md`](perf/results.md)。

### 4.1 X01、X02（wangLJ1015：X02；MC-Chiang-777：X01）

| 案例 | baseline | I1 | I2 | I3 | adopted（I1） |
|---|---:|---:|---:|---:|---:|
| X01-both 時間 | 94.4 | 77.9 | 96.0 | 98.3 | 78.7 |
| X01-both 頁數 | 4,036 | 1,023 | 4,036 | 4,036 | 1,023 |
| X02-all 時間 | 94.8 | 82.9 | 95.2 | 96.1 | 81.3 |
| X02-all 頁數 | 4,051 | 1,038 | 4,051 | 4,051 | 1,038 |
| X02-one 時間 | 5.9 | 11.1 | 6.0 | 5.9 | 11.3 |
| X02-one 頁數 | 2,642 | 25,140 | 2,642 | 2,642 | 25,140 |

**X01-both、X02-all：I1 把讀 `remark` 的方式從 Seq Scan 換成 Index Only Scan**，讀到的頁數少了約 75%，時間少了 13～17%。`baseline`（[`X01-both__baseline.txt`](perf/plans/X01-both__baseline.txt) 第 53 行）：

```text
->  Seq Scan on remark r  (actual time=0.014..15.611 rows=138035.00 loops=1)
      Filter: ((status)::text = 'Published'::text)
      Rows Removed by Filter: 24413
      Buffers: shared hit=3700
```

加上 I1（[`X01-both__adopted.txt`](perf/plans/X01-both__adopted.txt) 第 53 行）：

```text
->  Index Only Scan using ix_remark_published_offering_scores on remark r  (actual time=0.071..12.967 rows=138035.00 loops=1)
      Heap Fetches: 0
      Buffers: shared hit=687
```

- partial index 只收 Published 的列，所以不必再逐列過濾 24,413 列。
- covering 的 `INCLUDE` 帶了需要的分數，加上 `VACUUM` 之後 visibility map 全部可見（Heap Fetches 0），所以完全不讀 `remark` 的資料頁：3,700 頁變成 687 頁。
- 時間只少了 13～17%，因為這兩個查詢的其他步驟（和 `course_offering` 的 hash join、彙總、window function）沒有變。在熱快取下每頁都是記憶體讀取；冷快取時頁數的差異會直接變成儲存層的讀取次數（2.1 節）。

**X02-one：I1 讓指定單一教師的查詢變慢**（5.9 → 11.1 ms，頁數 2,642 → 25,140）。原因是 planner 的列數估計錯誤：

- `baseline`（[`X02-one__baseline.txt`](perf/plans/X02-one__baseline.txt)）依序是：教師的 6 個班次 → 每個班次以 `ix_remark_offering_id` 取評價（估計每班 17 列，實際平均 1,392 列）。
- 有了 I1（[`X02-one__I1.txt`](perf/plans/X02-one__I1.txt)），planner 估計這位教師的已公開評價只有 44 列，於是把 join 順序改成先取評價、再為**每一份評價**到 `course_offering` 查一次主鍵，實際做了 8,353 次。
- 統計資訊記的是平均，而資料依冪律分布，最熱門的教師與課程遠高於平均。這是統計資訊對偏斜資料估計不準的例子：新增索引也可能讓 planner 換成更差的計畫，所以每個索引都要對所有相關查詢量測。
- 即使變慢，11 ms 仍遠低於 2 秒的目標。

I2、I3 對 X01、X02 沒有作用：planner 沒有用它們，頁數與 `baseline` 相同，時間差異在誤差範圍內。

### 4.2 U01（SuperYoruko）

| 案例 | baseline | I1 | I2 | I3 | adopted（I1） | 目標 |
|---|---:|---:|---:|---:|---:|---|
| U01-all | 689.1 | 659.4 | 656.7 | 683.8 | 685.7 | p95 < 300 |
| U01-q | 678.5 | 675.4 | 656.3 | 682.5 | 680.5 | p95 < 300 |
| U01-tags | 37,330.5 | 36,098.1 | 36,603.6 | 36,545.0 | 36,813.2 | p95 < 300 |
| U01-all 頁數 | 20,416 | 17,403 | 20,416 | 20,416 | 17,403 | |

**有無索引的差異都在誤差範圍內，U01 在 `perf` 的資料量下沒有達到目標。** I1 一樣讓讀 `remark` 改成 index-only scan（頁數少 15%），但 U01 的時間不在讀取，而在查詢的結構，索引改變不了：

1. **U01-all、U01-q 約 0.66～0.69 秒**（[`U01-all__baseline.txt`](perf/plans/U01-all__baseline.txt)）。
   - 每次搜尋都要先算出**所有** 8,306 門課的分數與前 5 個標籤：彙總 138,035 份已公開評價與 254,048 列標籤，兩者都要先排序再分組，這兩段彙總佔了計畫的大部分時間。
   - 之後才依平均分數排序、取前 21 門。
   - 這是「先全部算完再取前幾名」的寫法，彙總的量隨評價數成長，與索引無關。
2. **U01-tags 約 37 秒**（[`U01-tags__baseline.txt`](perf/plans/U01-tags__baseline.txt) 第 81～93 行）。
   - 標籤條件寫成相關子查詢 `NOT EXISTS (... FROM tag_counts tc WHERE tc.course_code = c.course_code ...)`。`tag_counts` 是被引用兩次的 CTE，PostgreSQL 會把它 materialize 成一份沒有索引的暫存結果。
   - 這份暫存結果有 59,541 列。子查詢對每門課、每個標籤都從頭掃一次，找到符合的列才停（`CTE Scan on tag_counts tc ... loops=13108`，平均每次丟掉 41,158 列），合計約 5.4 億次比較：

     ```text
     Filter: ((merged_into IS NULL) AND ((status)::text = 'Active'::text) AND (NOT EXISTS(SubPlan 4)))
     SubPlan 4
       ->  CTE Scan on tag_counts tc  (actual time=0.631..2.756 rows=5.26 loops=13108)
             Filter: ((course_code)::text = (c.course_code)::text)
             Rows Removed by Filter: 41158
     ```

   - materialize 後的 CTE 上不能建索引，所以任何索引都無效。
   - 掃描量是「課程數 × 標籤數 × `tag_counts` 的列數」，會隨評價數成長。`perf` 的已公開評價約是 MVP 的 13 倍，`tag_counts` 也跟著變大，才變成 37 秒。

兩者都要改寫查詢才能解決，屬於 J28 的範圍，由 SuperYoruko 撰寫（D-03、H-01；第 7 節）。

### 4.3 U04（MC-Chiang-777）

| 案例 | baseline | I1 | I2 | I3 | adopted（I1） |
|---|---:|---:|---:|---:|---:|
| U04-top-newest 時間 | 22.7 | 20.0 | 19.7 | 19.7 | 20.0 |
| U04-top-newest 頁數 | 36,536 | 35,562 | 35,562 | 35,529 | 35,562 |
| U04-top-likes-p10 時間 | 23.5 | 20.4 | 19.8 | 20.4 | 20.0 |
| U04-typical-newest 時間 | 2.7 | 1.3 | 1.2 | 1.3 | 1.2 |
| U04-top-newest 用戶端中位數／p95 | 112.2／361.1 | 102.0／186.1 | 102.1／202.3 | 105.9／184.6 | 107.5／187.4 |

**U04 在所有設定下都遠低於目標**：伺服器端 20 ms 左右。用戶端中位數約 110 ms，其中約 85 ms 是到 Neon 的網路往返。用戶端 p95 只有 10 次，即最大值，容易受網路抖動影響：例如 `baseline` 的用戶端 p95 是 361 ms，但同一組伺服器端 7 次 EXPLAIN 的最大值只有 26.4 ms。

三個候選索引都會被 U04 使用（取代 `ix_remark_offering_id` 加上 status 過濾），各少讀約 1,000 頁、快約 3 ms，但都沒有改變計畫的主要成本。從 [`U04-top-newest__baseline.txt`](perf/plans/U04-top-newest__baseline.txt) 看：

- 取該課程的 8,351 份已公開評價只讀了 2,597 頁。
- 但查詢在分頁（`LIMIT 21`）**之前**就為每一份評價到 `internal_review` 查一次主鍵（`loops=8351`，33,404 頁），因為第一個 CTE 需要 `kind`、作者與內文才能篩選。整份查詢 36,536 頁中有 91% 來自這裡。

```text
->  Index Scan using pk_internal_review on internal_review ir  (actual time=0.001..0.001 rows=1.00 loops=8351)
      Index Cond: (remark_id = r.remark_id)
      Buffers: shared hit=33404
```

- I2 的排序順序也用不上：U04 跨該課程的多個班次排序，而 I2 只在同一個班次內依時間排序，planner 仍要把所有評價取出後排序（top-N heapsort）。
- I3 的 `like_count` 也用不上：U04 依讚數排序時排的是 `CASE WHEN sort = 'likes' THEN like_count END` 這個運算式，不是欄位本身。
- 要再快，需要改寫查詢（例如先分頁、再為那 21 份評價取內文），屬於 J28，而且 U04 已經達到目標，優先順序低於 U01。

## 5 索引的寫入成本與空間

| 設定 | 索引大小（MiB） | 建立時間（秒） | W1 新增 20,000 筆按讚（ms） | W2 5,000 份評價 like_count + 1（ms） | W2 的 HOT 更新 |
|---|---:|---:|---:|---:|---:|
| baseline | — | — | 239.9 | 26.8 | 26／5,000 |
| I1 | 5.4 | 0.42 | 237.7 | 35.3 | 26／5,000 |
| I2 | 5.4 | 0.15 | 238.1 | 38.9 | 26／5,000 |
| I3 | 2.7 | 0.14 | 243.4 | 37.0 | **0**／5,000 |
| adopted（I1） | 5.4 | 0.15 | 251.3 | 40.2 | 26／5,000 |
| no_like_remark_idx | （拿掉 30.2） | — | 220.7 | 26.4 | 26／5,000 |

W1、W2 對應按讚交易（`transactions.md` T-01）的兩個寫入：新增 `REMARK_LIKE`，以及同一交易中的 `like_count` 更新。

- **W1 新增按讚**：
  - 主要成本是外鍵檢查。兩個外鍵（`user_id`、`remark_id`）的檢查合計約 180 ms，佔 240 ms 中的 75%（原始結果的 `trigger_ms`）。
  - `remark` 上的候選索引不影響 W1，差異在誤差內。
  - 拿掉 `remark_like (remark_id)` 的外鍵基本索引可以快 8%（239.9 → 220.7 ms，每筆約 1 µs）。但這個索引是資料字典規定的外鍵基本索引：刪除評價時的 Cascade，以及「某份評價的按讚」都要靠它，否則每次都要掃描 300 萬列，所以保留。
- **W2 更新 `like_count`**：`remark` 上每多一個索引，更新就慢 30～45%（26.8 → 35～39 ms，每列多約 2 µs）。
  - 原因是這批更新幾乎都不是 HOT（heap-only tuple）更新：只有 26／5,000。
  - HOT 的條件是「沒有任何被索引的欄位改變」且「新版本放得進原本的資料頁」。`like_count` 原本不在任何索引中，第一個條件成立；但 `remark` 以 `COPY` 灌入，資料頁都是滿的（fillfactor 100），新版本只能放到別頁，於是每個索引都要多寫一筆新項目。索引越多，每次按讚的成本越高。
  - I3 把 `like_count` 放進索引，連第一個條件都不成立，HOT 更新降為 0。在這份滿頁的資料上，I3 和 I1、I2 的時間差異不大；但在資料頁有空位（一般的線上寫入）時，I3 會讓本來可以 HOT 的按讚全部變成要更新所有索引。
  - 依讚數排序本來就用不上 I3（4.3 節），所以不採用。
- **空間**：I1、I2 各 5.4 MiB，I3 2.7 MiB，相對 `remark` 本身（含索引 44 MiB）不大。`remark_like` 的兩個索引合計約 135 MiB（主鍵 112.7 MiB、`remark_id` 22.8 MiB；後者在 `no_like_remark_idx` 量完後重建，比灌入後的 30.2 MiB 小），佔整個 `perf` branch 的 29%。如果要再加索引，`remark_like` 是最需要謹慎的表。

## 6 結論

### 6.1 採用的索引

**採用 I1**，寫在 [`backend/migrations/0005_perf_indexes.sql`](../../backend/migrations/0005_perf_indexes.sql)。DDL 與 `scripts/perf.py` 的 `ADOPTED` 一致，`scripts/tests/test_perf.py` 會比對。

```sql
CREATE INDEX IF NOT EXISTS ix_remark_published_offering_scores ON remark (offering_id) INCLUDE (remark_id, quality_score, coolness_score, sweetness_score, substance_score) WHERE status = 'Published';
```

依據：

- X01、X02-all 讀到的頁數少 75%、時間少 13～17%（4.1 節）；U01 少讀 15% 的頁數（4.2 節）。
- 其餘案例沒有變差，除了 X02-one 因估計錯誤換了計畫，但仍只有 11 ms。
- 代價是 5.4 MiB，以及按讚時 `like_count` 更新每列多約 2 µs（5 節）。
- 它把 partial index、covering index 與 index-only scan 結合在一起，可以在展示時用執行計畫說明（D-03）。

### 6.2 不採用的索引

- **I2**：U04 用了它，但沒有省掉排序，只快約 3 ms，而 `like_count` 更新慢 45%。
- **I3**：U04 的運算式排序用不上它，而且讓按讚失去 HOT 更新。

### 6.3 達不到目標的查詢

**U01 在 `perf` 的資料量下達不到 300 ms 的目標**（0.66 秒；標籤篩選 37 秒）。原因在查詢的寫法，不是缺索引（4.2 節），交給 J28。U04、X01、X02 在所有設定下都達到目標。

### 6.4 套用到其他資料庫

0005 要套用到 `main`（production）與各開發 branch 時，由 wangLJ1015 執行：

```bash
uv run --project backend python scripts/migrate.py --env-file .env.prod
```

這個 migration 可以重複執行。`perf` branch 已經有這個索引。

### 6.5 另外觀察到、沒有實作的事

`remark` 的資料頁是滿的，所以按讚的 `like_count` 更新幾乎都不是 HOT 更新（5 節）。把 `remark` 的 fillfactor 調低（例如 90）可以讓更新留在原頁，但這是 schema 的儲存參數，要經 wangLJ1015 同意（H-07），也還沒有量測，這裡只記錄觀察。

## 7 J28：組員的替代寫法

依藍圖 3.0.26 P11-2，J28 在同一個 `perf` branch 上量測，數據補進本文件後，再由 wangLJ1015 刪除 `perf` branch。

- **寫法放在哪裡**：替代寫法由組員本人撰寫（H-01、D-03），放在 [`scripts/perf_variants/`](../../scripts/perf_variants/README.md)，檔名 `<查詢代號>_<寫法名稱>.sql`，參數與原查詢相同。
- **怎麼量**：`scripts/perf.py measure --env-file .env.perf --config baseline --config adopted` 會在這兩組索引設定下，以原查詢的案例量測每個替代寫法，並先確認結果與原查詢完全相同（含順序）；結果不同時 `results.md` 會標示，速度不列入比較。
- **各調校對象的切入點**（從第 4 節的執行計畫整理，寫法由本人決定）：

| 調校對象 | 負責 | 目前（adopted） | 計畫中的主要成本 |
|---|---|---|---|
| U01 | SuperYoruko | 0.69 s；標籤篩選 36.8 s | 標籤條件對 materialize 的 `tag_counts` 做相關子查詢，每門課、每個標籤掃一次（4.2 節 2）；不論條件都先彙總全部課程再取前 21 門（4.2 節 1） |
| U04 | MC-Chiang-777 | 20 ms | 分頁前為所有符合的評價查 `internal_review`（4.3 節）；也可以比較 keyset 分頁（藍圖 3.0.1 檢查 10） |
| X01 | MC-Chiang-777 | 79 ms | 已用 I1 的 index-only scan；其餘是 hash join 與 window function |
| X02 | wangLJ1015 | 81 ms；單一教師 11 ms | 單一教師時，偏斜資料讓 planner 低估列數而換了 join 順序（4.1 節） |
