結果：PASS
階段：J28 perf.py 修正（藍圖 3.0.29 P11-r3-1）
commit：19c53dce4cee599643e2cde52390c961bcf23ef2

附註：
- 協調者的訊息開頭多了一句「你是本專案的檢查者。請先讀 AGENTS.md 與 docs/roles/checker.md，再依其規定檢查。」。這句不屬於固定範本的欄位，只是開始工作的指示，判斷時沒有參考它。
- 我只有 Read、Grep、Glob 可用，無法看 commit 的實際 diff、Issue 與 PR 的狀態。本輪的變更範圍是從關卡輸出的 base（3f3a5c8）和檔案內容推斷的。
- 關卡輸出的 phase 欄寫 P11。J28 本身沒有登記關卡，協調者沿用了 P11 的關卡，artifacts 一項是 n/a，我認為可以接受。

逐項查核
| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| 關卡輸出：passed=true、uncommitted_changes=false、commit 和指定的 SHA 相同（base 3f3a5c8 是含 3.0.29 的 main） | 通過 | .gate/J28-perf.json:3-7 |
| 關卡：1768 個測試全部通過、待完成 0；npm ci、前端建置、前端測試、E2E 都通過（比 P11-r3 的 1767 多 1 個） | 通過 | .gate/J28-perf.json:16-20 |
| 3.0.29 要求一：只讀設定檔本身的值。perf_conninfo 改用 file_only_settings，它把 Settings 的來源限定為 init 和 dotenv，不再讀環境變數；resolve_env_file 收到明確的 env_file 參數，所以不會改讀 NTUCDB_ENV_FILE | 通過 | scripts/perf.py:614-629,639-654；backend/app/config.py:78-91 |
| 參考設定檔（.env、.env.prod）也只讀檔案本身的值，環境變數不會把參考檔的資料庫換掉而漏掉比對 | 通過 | scripts/perf.py:657-662 |
| 額外的保護：perf 的資料庫和環境變數 DATABASE_URL、DATABASE_URL_DIRECT、TEST_DATABASE_URL、TEST_DATABASE_URL_DIRECT 中任何一個相同時拒絕執行（比對時忽略 -pooler） | 通過 | scripts/perf.py:606-611,632-636,663-669,562-569 |
| 原有的保護都還在：必須指定 --env-file、不可以就是參考檔本身、不可以和 test 資料庫相同、缺少 DATABASE_URL_DIRECT 時拒絕執行 | 通過 | scripts/perf.py:645-659 |
| 3.0.29 要求二：補上對應的測試。新測試涵蓋三種情形：沒有參考檔而 shell 中有另一個資料庫時，仍取設定檔的值；參考檔只讀檔案本身；環境變數中的三個資料庫變數分別相同時拒絕執行。關卡顯示這個測試在實際安裝的 pydantic-settings 上通過 | 通過 | scripts/tests/test_perf.py:162-193；.gate/J28-perf.json:16 |
| 3.0.29 要求三：performance.md 的說明和實際行為一致（只讀設定檔、不被環境變數蓋過、與 .env、.env.prod 或環境變數中的資料庫相同時拒絕執行） | 通過 | docs/report/performance.md:11；scripts/perf.py:4-7 |
| tasks.md J28 的要求：先修 perf.py，再量測替代寫法 | 通過（本輪只修這一項；r2 建議 1、2 和替代寫法的量測不在本輪範圍） | docs/plan/tasks.md:167-168 |
| H-01：查詢檔沒有被改（27 個，空白 0 個） | 通過 | .gate/J28-perf.json:74-80 |
| H-02、H-03：沒有 ORM；backend/app/ 中沒有允許清單以外的讀取 | 通過 | .gate/J28-perf.json:23-88 |
| H-04：規格、計畫、角色檔與關卡腳本都沒有被改 | 通過 | .gate/J28-perf.json:90-95 |
| H-05：沒有機密。測試用的是不含密碼的假主機；.env.* 已列在 .gitignore | 通過 | .gate/J28-perf.json:97-104；scripts/tests/test_perf.py:131-133,171-173；.gitignore:9-11 |
| H-06、H-07：沒有硬刪除，也沒有 schema 變更（無法看 diff，只依檔案內容判斷） | 通過 | scripts/perf.py 的修改只涉及連線設定 |
| H-08：沒有放寬測試。原測試的斷言都還在，另外新增一個測試，測試數 +1 | 通過 | scripts/tests/test_perf.py:121-159,162-193 |
| H-13、H-14：本次沒有人工標註，也沒有存文章全文 | 通過 | 無相關變更 |
| H-15：commit 訊息只寫做了什麼與為什麼（「perf.py 只讀 --env-file 本身的值，不被環境變數蓋過（J28，P11-r3 建議 1）」） | 通過 | commit 19c53dc 的訊息 |
| H-09、H-10、H-12：需要 PR 與 Issue 的資訊（關卡輸出的 branch 是 null） | 無法驗證 | 無 |
| 課程簡報 | 沒有直接對應的項目。本次是量測工具的連線安全修正，不涉及鍵、正規式、交易或隔離等級；簡報只提到連線需要設定憑證與組態 | DB1-05_bridging p18 |

問題（沒有必須修正的項目，以下是建議）
| 編號 | 嚴重度 | 檔案:行號 | 違反的規格或規則 | 說明 |
|---|---|---|---|---|
| 1 | 建議 | scripts/perf.py:599-603；backend/app/config.py:16,78-91 | 沒有違反規格。這是 perf_conninfo「不可以和其他資料庫相同」這項用意的延伸 | 參考設定檔只有 .env 和 .env.prod。如果 shell 中設了 NTUCDB_ENV_FILE，後端與其他腳本（migrate、pgtools 等）會改讀它指向的設定檔，但 perf 不會拿那份檔案的資料庫來比對。現在 perf 只讀 .env.perf 本身，風險只剩把錯誤的連線字串寫進 .env.perf，影響很小。可以考慮在 NTUCDB_ENV_FILE 有設定時，把它指向的檔案也加入參考清單，由 wangLJ1015 決定要不要處理。 |
| 2 | 建議 | scripts/perf.py:562-569,663-665 | 沒有違反規格 | 環境變數中如果有無法解析的連線字串，conninfo_to_dict 會丟出 psycopg 的錯誤，main 會把它回報成「查詢錯誤」（結束碼 1），而不是用法錯誤。程式仍會停下，不會寫入資料，只是錯誤訊息容易讓人誤解。不影響本輪結論。 |

相關檔案：
- C:\Project\NTUCDB\.claude\worktrees\check-j28-r1\scripts\perf.py
- C:\Project\NTUCDB\.claude\worktrees\check-j28-r1\scripts\tests\test_perf.py
- C:\Project\NTUCDB\.claude\worktrees\check-j28-r1\docs\report\performance.md
- C:\Project\NTUCDB\.claude\worktrees\check-j28-r1\backend\app\config.py
- C:\Project\NTUCDB\.claude\worktrees\check-j28-r1\.gate\J28-perf.json
