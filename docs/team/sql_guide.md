# 查詢撰寫指南

給負責撰寫查詢的組員。照著這份文件，不需要 AI agent 也能完成：找到自己的查詢、寫、跑測試、開 PR。

- 每個人負責哪些查詢、批次與建議完成日：[`CONTRIBUTING.md`](../../CONTRIBUTING.md)
- 每個查詢的完整要求：[`docs/spec/query_catalog.md`](../spec/query_catalog.md)（查詢檔的檔頭就是從這裡抄的）
- 資料表與欄位：[`docs/spec/data_dictionary.md`](../spec/data_dictionary.md)、[`backend/migrations/0001_schema.sql`](../../backend/migrations/0001_schema.sql)

## 1 先知道這幾件事

1. 一個查詢一個檔，放在 `backend/app/sql/queries/`，檔名是查詢代號，例如 `U04.sql`。檔案已經建好，裡面只有註解（檔頭）和兩行標記，中間是空的。
2. 你只在 `-- BEGIN SQL` 和 `-- END SQL` 之間寫一個 `SELECT` 語句。標記和檔頭都不要改。
3. 每個查詢有一個測試檔 `backend/tests/queries/test_<代號小寫>.py`。查詢檔還是空白時，測試顯示為 `xfailed`（待完成）；寫了之後就必須通過。
4. 可以問 AI，也可以讓 AI 直接產出查詢（`AGENTS.md` H-01）。但提交前要自己跑過測試、看懂每一段在做什麼；現場展示時助教會問每個人寫的內容，要能自己說明寫法。

## 2 環境準備（只做一次）

需要 Git、[uv](https://docs.astral.sh/uv/)（會自動安裝 Python 3.12），怎麼安裝與取得專案見 [`README.md`](../../README.md) 的「開發環境」。在專案根目錄：

1. 複製 `.env.example` 為 `.env`，填入 wangLJ1015 私下給你的連線資訊。寫查詢會用到：

   | 變數 | 用途 |
   |---|---|
   | `TEST_DATABASE_URL_DIRECT` | 跑查詢測試用（direct 端點，主機名稱不含 `-pooler`） |
   | `DATABASE_URL_DIRECT` | 自己的開發 branch，試寫查詢時用（第 6 節） |
   | `MONGODB_URI`、`MONGODB_TEST_DB` | 只有 N01、N02 的 MongoDB 部分會用到 |

2. 安裝套件：

   ```bash
   uv sync --project backend
   ```

3. 確認環境沒問題（應該全部通過，約十幾秒）：

   ```bash
   uv run --project backend python -m pytest backend/tests/queries/test_mechanism.py
   ```

   這個測試用一個示範查詢 [`backend/tests/queries/demo/D01.sql`](../../backend/tests/queries/demo/D01.sql) 跑完整個流程。示範查詢不在查詢目錄內，可以打開來看一個填好的查詢檔長什麼樣子。

測試不會留下任何資料：每次執行會在資料庫建立一個名稱隨機的 schema，結束時刪除，所以多人同時跑也不會互相影響。

## 3 讀懂查詢檔

以 `backend/app/sql/queries/U08.sql` 為例（節錄）：

```sql
-- id: U08
-- feature: 我的收藏
-- owner: MC-Chiang-777（T2，簡單）
-- api: API-28
-- rules: BR-33
-- params:
--   user_id bigint
--   limit int
--   offset int
-- returns:
--   bookmarked_at timestamptz
--   is_available boolean
--   remark_id bigint
--   ...
-- order: `bookmarked_at` 由新到舊、`remark_id` 由大到小；`limit`、`offset`
-- performance: MVP p95 < 100 ms
-- requirements:
--   1. 回傳該使用者的所有收藏。`is_available` 表示評價目前為 Published。
--   ...
-- test points:
--   收藏的評價被隱藏後仍列出但不含內容；匿名；排序。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 14 條）……
-- tests: backend/tests/queries/test_u08.py
-- BEGIN SQL

-- END SQL
```

| 檔頭 | 意思 |
|---|---|
| `params` | 查詢可以使用的參數與型態。標 `NULL` 的參數可能是空值，空值表示「不套用這個條件」 |
| `returns` | 查詢要回傳的欄位：**名稱、順序、型態都要完全一樣**，不能多也不能少。標 `NULL` 的欄位可以是空值；沒標的原則上不為空值，但 `requirements` 明文規定某欄位在特定情況為空值時以該要求為準（通用要求 3，例如 U05 要求 4、B01 要求 5、U08 要求 2） |
| `order` | 排序與分頁 |
| `requirements` | 這個查詢特有的要求，逐條都要滿足 |
| `edge cases`、`test points` | 容易漏掉的情況；測試會檢查這些 |
| `general` | 提醒你還有 14 條通用要求（`query_catalog.md` 第 1 節），**開始寫之前請先讀一遍** |
| `rules` | 相關的業務規則，內容在 [`docs/spec/business_rules.md`](../spec/business_rules.md) |

通用要求中最常被忽略的：

- 「已公開評價」只算 `remark.status = 'Published'`；「課程的評價」是評論該課程目前所有班次的評價。
- 排序要完全確定：排序鍵相同時，用最後列出的代號欄位分出先後。
- 匿名評價在任何欄位都不能出現作者的代號、名稱或信箱；顯示名稱一律是 `匿名`。
- 讚數取 `remark.like_count`，不要自己數 `remark_like`。
- 同時連接多張表（標籤、按讚、留言、教師）時，計數不能被放大。
- 沒有元素的陣列欄位回傳空陣列，不是空值。
- 表名 `USER` 在資料庫中叫 `app_user`。

## 4 撰寫規則

### 4.1 參數

用具名參數 `%(名稱)s`，名稱必須是檔頭 `params` 列出的。不可以把值直接拼進字串。

示範查詢 `D01.sql` 的寫法（它的參數是 `include_deleted boolean`、`min_depts int`）：

```sql
WHERE status = 'Active' OR %(include_deleted)s
GROUP BY college_name
HAVING count(*) >= %(min_depts)s
```

同一個參數可以出現多次。標 `NULL` 的參數是空值時代表「不套用這個條件」，怎麼在 SQL 裡表達由你決定。

資料庫有時無法判斷空值參數的型態，出現 `could not determine data type of parameter` 時，替參數加上型態：`%(course_code)s::text`。

### 4.2 百分號要寫兩個

查詢中的 `%` 有特殊意義（參數的開頭），所以一般的百分號要寫成 `%%`。例如 `LIKE` 的萬用字元：

```sql
LIKE '%%' || ... || '%%'
```

只寫一個 `%` 時，測試會告訴你是查詢本體的第幾行。

另外，通用要求 9 規定使用者輸入的 `%`、`_`、`\` 要當成一般字元，不能變成萬用字元。做法不只一種，請自己查 PostgreSQL 文件中 `LIKE` 的 `ESCAPE`，或其他不使用樣式比對的字串函式。

### 4.3 一個唯讀語句

只能有一個語句，可以用 `WITH`（CTE）、子查詢、window function。不能寫入資料、不能建立暫存表、不能用 `SET`。測試在唯讀交易中執行查詢，寫入會直接報錯。語句結尾不要加分號以外的東西。

### 4.4 欄位名稱、順序與型態

測試會檢查查詢結果的欄位是否和 `returns` 一模一樣。型態對應如下，不符合時用 `CAST(... AS 型態)` 或 `::型態`：

| `returns` 寫的型態 | PostgreSQL 型態 | 常見的不符合 |
|---|---|---|
| `text` | `text` 或 `varchar` | 資料表的 `varchar` 欄位可以直接回傳 |
| `bigint` | `bigint` | `like_count` 欄位是 `integer`；`ROW_NUMBER()`、`COUNT(*)`、`RANK()` 已經是 `bigint` |
| `int` | `integer` | |
| `smallint` | `smallint` | |
| `numeric` | `numeric` | `AVG(smallint)` 已經是 `numeric`；除法前要注意整數相除會捨去小數 |
| `boolean` | `boolean` | |
| `timestamptz` | `timestamptz` | |
| `text[]` | `text[]` 或 `varchar[]` | 空陣列要寫明型態 |
| `bigint[]` | `bigint[]` | |
| `jsonb` | `jsonb` | `json` 不行 |

### 4.5 計算約定

計算與排序的規則都寫在 `query_catalog.md`，這裡只列出最容易寫錯的幾條，內容以目錄為準：

- 通用要求 6：先用完整的精確度算出結果，最後才四捨五入。課程的 `avg_score` 是所有已公開評價四項分數的總平均再四捨五入，不是把四個已經四捨五入的平均再平均一次。
- 通用要求 6：排序鍵沒寫方向的是遞增；「依 A、B 由大到小」表示 A、B 都遞減（例如 U07、B04）。
- U01 要求 6：`min_*` 以四捨五入後的回傳值比較。
- X01 要求 1、3：沒有已公開評價的課程一律不列入；百分位排名用四捨五入後的回傳值。
- X04 要求 1：第一個區間從 `from_time` 所在那一天（或那一週）的開頭起算。
- S01 要求 5、6：`recent_remarks` 與 `grade_summary` 同順位時的排序，以及 `pct` 的鍵名（`a_plus`、`a`、`a_minus`……`f`）。
- M02：「完全相同者在前」的比對也要去掉前後空白、英文不分大小寫。
- `jsonb` 欄位中的時間用 ISO 8601 含時區的字串（[`api_spec.md`](../spec/api_spec.md) 1.1 節的時間格式）。

測試在比對時的容許範圍（不是另外的規定）：

- X01 的 `gap`、X02 的 `delta` 與 `moving_avg_3`、X05 的 `score_diff` 這四個由其他數值再算出來的欄位，容許最後一位差 1（例如 0.01）。
- S01 `recent_remarks` 每個元素中 `tags` 的順序不比對；站內評價的 `article_title`、站外評價的 `content` 省略或給空值都可以。

你認為目錄的意思和測試不一樣時，在 Issue 提出，由 wangLJ1015 決定，不要自己改測試。

## 5 跑測試

```bash
uv run --project backend python -m pytest backend/tests/queries/test_u08.py
```

每個測試會跑兩次，名稱後面的方括號標明是哪一次：

| 標記 | 做什麼 | 你需要在意嗎 |
|---|---|---|
| `[fake]` | 用 Python 算出的預期結果自己比對自己，確認測試和測試資料沒有寫錯 | 不用，永遠是通過 |
| `[sql]` | 把測試資料寫進資料庫，執行你的查詢檔，逐列逐欄比對 | **這是你的成績** |

查詢檔空白時，`[sql]` 顯示 `XFAIL … 等待 U08：查詢檔仍是空白`。只要標記之間有內容，`[sql]` 就會真的執行。全部 `passed`、沒有 `failed` 才算完成。

只看 `[sql]`，並在第一個失敗時停下來：

```bash
uv run --project backend python -m pytest backend/tests/queries/test_u08.py -k sql -x
```

### 看懂失敗訊息

| 訊息 | 意思 |
|---|---|
| `回傳欄位與檔頭的 returns 不同（缺少 …；多了 …）` 或 `（順序不同）` | `SELECT` 的欄位名稱或順序不對，訊息會列出預期與實際 |
| `回傳欄位的型態與檔頭的 returns 不同` | 見 4.4 的型態表 |
| `用了檔頭沒有列出的參數` | 參數名稱打錯，或用了不存在的參數 |
| `查詢中的百分號要寫成 %%` | 見 4.2 |
| `U08 的結果與預期不同` | 內容不對。接著列出參數，以及「第幾列的哪一欄：預期多少，實際多少」；列數不同時會列出兩邊第一欄的值 |
| `psycopg.errors.SyntaxError` 等 | SQL 本身有錯，訊息是 PostgreSQL 給的，會標出位置 |
| `ReadOnlySqlTransaction` | 查詢寫入了資料，見 4.3 |

「預期」是怎麼來的：測試檔開頭的 `DATASET` 是一份小型資料，測試裡多數的預期值直接寫在程式中（可以對照資料手算），其餘由 [`backend/tests/queries/support/oracles.py`](../../backend/tests/queries/support/oracles.py) 依目錄的要求用 Python 算出。那個檔案沒有任何 SQL，但你可以讀它來確認某條要求的意思。

## 6 邊看資料邊寫

測試資料是用 Python 寫的，多數查詢共用 [`backend/tests/queries/support/scenarios.py`](../../backend/tests/queries/support/scenarios.py) 的「校園」資料（檔案開頭列出所有使用者、系所、教師、課程、班次；`reviews()` 再加上評價、留言、成績），各測試檔開頭再補上自己需要的資料。

想在資料庫裡實際看到這些資料，可以把它放進自己開發 branch 的 `query_sandbox` schema：

```bash
uv run --project backend python scripts/query_sandbox.py U08
```

之後在 Neon 的 SQL Editor（或 psql）先執行 `SET search_path TO query_sandbox;`，就能查看資料、試寫查詢。在 SQL Editor 試寫時，把 `%(user_id)s` 這類參數暫時換成實際的值，`%%` 換回 `%`；貼回查詢檔時記得改回來。

也可以直接執行查詢檔看結果。先把參數寫成一個 JSON 檔（沒列出的參數視為空值）：

```json
{"user_id": 4, "limit": 20, "offset": 0}
```

```bash
uv run --project backend python scripts/query_sandbox.py U08 --run params.json
```

`query_sandbox` 每次執行第一個指令都會重建，不影響 `public` 的資料。`params.json` 不要 commit。

## 7 MongoDB 查詢（N01、N02）

N01 與 N02 的 MongoDB 部分寫在 `N01.mongo.jsonc`、`N02.mongo.jsonc`；N02 另有 SQL 部分 `N02.sql`，寫法同前幾節。

- 標記是 `// BEGIN MONGO`、`// END MONGO`，中間寫一個 **JSON 陣列**，就是 aggregation pipeline 的各個階段。要在資料庫端用 aggregation 完成，不能把事件全部讀回來再算。
- 必須是合法的 JSON：鍵和字串都用雙引號，不能有結尾多餘的逗號。以 `//` 開頭的整行可以當註解。
- 參數寫成內容恰好是 `%(名稱)s` 的字串，執行時整個字串會換成參數的值，型態不變（日期仍是日期、整數仍是整數）。
- pipeline 執行在檔頭 `collection` 指定的集合上，欄位見 [`docs/spec/nosql_spec.md`](../spec/nosql_spec.md)。
- 結果的每筆文件要恰好有 `returns` 列出的欄位，所以最後要去掉 `_id`。型態：`string`、`int`、`double`、`date`。

填好的例子見示範查詢 [`backend/tests/queries/demo/D02.mongo.jsonc`](../../backend/tests/queries/demo/D02.mongo.jsonc)。測試方式相同，`[mongo]` 是執行你的查詢檔的那一次：

```bash
uv run --project backend python -m pytest backend/tests/queries/test_n01.py
```

## 8 交出查詢

1. 一個批次的 Issue 開一個分支，從最新的 `main` 開出來，名稱固定為 `sql/<GitHub 帳號>/<任務代號>`（任務代號見 Issue 標題，例如 `[J15]`）：

   ```bash
   git switch main
   ```

   ```bash
   git pull
   ```

   ```bash
   git switch -c sql/MC-Chiang-777/J15
   ```

2. 寫查詢、跑測試，直到該查詢的測試全部通過。
3. 一個查詢一個 commit，每個 commit 只含那一個查詢檔（N02 是兩個檔）。同一批的下一個查詢繼續在這個分支上寫。

   ```bash
   git add backend/app/sql/queries/U08.sql
   ```

   ```bash
   git commit -m "U08 我的收藏"
   ```

   ```bash
   git push -u origin sql/MC-Chiang-777/J15
   ```

4. 在 GitHub 開 PR 到 `main`，一個 Issue 一個 PR。可以在第一個查詢推上去後先開 draft PR，讓 CI 跑；這批查詢都通過測試後再按 **Ready for review**。說明要寫：替誰工作（自己）、角色（查詢撰寫）、任務代號與這批的查詢代號、是否用了 AI 工具與用途，以及 `Closes #<該批次的 Issue 編號>`。
5. Reviewer 依 `CONTRIBUTING.md` 的表（wangLJ1015 → SuperYoruko → MC-Chiang-777 → wangLJ1015）。Review 看三件事：是否符合檔頭的每條要求、看不看得懂、有沒有明顯的效能問題。
6. 合併後到批次的 Issue 勾選這批查詢。整批要一起合併，某個查詢卡住時要早點提出，P9 開始前全部都要合併。

CI 會在 PR 上重跑測試與關卡。關卡只允許 `sql/` 開頭的分支修改查詢檔標記之間的內容，所以分支名稱不能取錯；也不要改檔頭、測試或其他人的查詢檔（`AGENTS.md` H-08、H-11）。

查詢合併後不代表結束：P11 會在大量資料上量測效能，未達檔頭 `performance` 的目標時，會請你提供替代寫法。

## 9 常見問題

**測試一開始就失敗，說缺少環境變數。** `.env` 要放在專案根目錄（不是 `backend/`），變數名稱見第 2 節。

**`[sql]` 一直是 xfailed。** 查詢檔標記之間還是空的，或內容寫到標記外面了。

**我覺得測試的預期是錯的。** 先對照測試檔開頭的資料手算一次；仍然認為有問題時，開一個 `bug` Issue 指派給 wangLJ1015，附上測試名稱與你的算法。不要修改測試。

**我覺得目錄的要求有矛盾或寫不出來。** 在該批次的 Issue 留言。規格只有 wangLJ1015 能改，改了之後檔頭會跟著更新。

**想知道某張表有哪些欄位。** `docs/spec/data_dictionary.md` 有說明與值域；`backend/migrations/0001_schema.sql` 是實際的建表語句。

**可以加索引嗎？** 不用。索引在 P11 依量測結果統一加，你只要在 PR 說明提到你覺得哪裡會慢。
